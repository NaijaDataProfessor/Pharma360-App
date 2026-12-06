import pandas as pd
import streamlit as st
from sqlalchemy import text
from config.database import engine


REVIEWER_ROLES = ("Administrator", "Pharmacy Manager")


def _current_user():
    return st.session_state.get("current_user", {})


def _require_execution_role():
    user = _current_user()
    if user.get("user_role") not in REVIEWER_ROLES:
        st.error("Only an Administrator or Pharmacy Manager can prepare campaign execution.")
        return False
    return True


def get_approved_campaigns():
    query = text("""
        SELECT
            c.campaign_id,
            c.campaign_name,
            c.campaign_objective,
            c.customer_segment,
            c.channel,
            c.approved_at,
            COUNT(cr.recipient_id) FILTER (
                WHERE cr.recipient_status = 'pending'
            ) AS pending_recipients,
            COUNT(cr.recipient_id) FILTER (
                WHERE cr.recipient_status = 'excluded'
            ) AS excluded_recipients
        FROM public.campaigns c
        LEFT JOIN public.campaign_recipients cr
            ON cr.campaign_id = c.campaign_id
        WHERE c.campaign_status = 'approved'
        GROUP BY c.campaign_id
        ORDER BY c.approved_at NULLS LAST, c.campaign_id;
    """)
    with engine.connect() as connection:
        return pd.read_sql_query(query, connection)


def get_execution_runs():
    query = text("""
        SELECT
            r.run_id,
            r.campaign_id,
            c.campaign_name,
            c.channel,
            r.execution_status,
            r.total_recipients,
            r.created_at,
            u.full_name AS prepared_by
        FROM public.campaign_execution_runs r
        JOIN public.campaigns c ON c.campaign_id = r.campaign_id
        LEFT JOIN public.app_users u ON u.user_id = r.created_by
        ORDER BY r.created_at DESC
        LIMIT 100;
    """)
    with engine.connect() as connection:
        return pd.read_sql_query(query, connection)


def prepare_campaign_for_execution(campaign_id, user_id):
    """
    Recheck channel-specific opt-in and contact details immediately before
    execution. This prepares a run only; it does not dispatch messages.
    """
    with engine.begin() as connection:
        campaign = connection.execute(text("""
            SELECT campaign_id, channel, campaign_status
            FROM public.campaigns
            WHERE campaign_id = :campaign_id
            FOR UPDATE;
        """), {"campaign_id": campaign_id}).mappings().one_or_none()

        if campaign is None:
            raise ValueError("Campaign not found.")

        if campaign["campaign_status"] != "approved":
            raise ValueError(
                "Only approved campaigns can be prepared. "
                f"Current status: {campaign['campaign_status']}."
            )

        channel = campaign["channel"]

        # Refresh each pending recipient's address and current consent.
        if channel == "WhatsApp":
            address_sql = """
                COALESCE(NULLIF(cc.whatsapp_number, ''), NULLIF(cc.phone_number, ''))
            """
            address_present = """
                COALESCE(NULLIF(cc.whatsapp_number, ''), NULLIF(cc.phone_number, '')) IS NOT NULL
            """
        elif channel == "SMS":
            address_sql = "NULLIF(cc.phone_number, '')"
            address_present = "NULLIF(cc.phone_number, '') IS NOT NULL"
        elif channel == "Email":
            address_sql = "NULLIF(cc.email_address, '')"
            address_present = "NULLIF(cc.email_address, '') IS NOT NULL"
        else:
            raise ValueError(f"Unsupported campaign channel: {channel}")

        # Exclude recipients whose channel-specific opt-in or contact address
        # is no longer valid. The checks are scoped to this campaign's channel.
        if channel == "WhatsApp":
            has_address = """
                EXISTS (
                    SELECT 1
                    FROM public.customer_contacts cc
                    WHERE cc.customer_id = cr.customer_id
                      AND COALESCE(NULLIF(cc.whatsapp_number, ''),
                                   NULLIF(cc.phone_number, '')) IS NOT NULL
                )
            """
        elif channel == "SMS":
            has_address = """
                EXISTS (
                    SELECT 1
                    FROM public.customer_contacts cc
                    WHERE cc.customer_id = cr.customer_id
                      AND NULLIF(cc.phone_number, '') IS NOT NULL
                )
            """
        else:  # Email
            has_address = """
                EXISTS (
                    SELECT 1
                    FROM public.customer_contacts cc
                    WHERE cc.customer_id = cr.customer_id
                      AND NULLIF(cc.email_address, '') IS NOT NULL
                )
            """

        connection.execute(text(f"""
            UPDATE public.campaign_recipients cr
            SET recipient_status = 'excluded',
                recipient_address = NULL,
                failure_reason = CASE
                    WHEN NOT EXISTS (
                        SELECT 1
                        FROM public.customer_marketing_consent mc
                        WHERE mc.customer_id = cr.customer_id
                          AND mc.channel = :channel
                          AND mc.consent_status = 'opted_in'
                    )
                    THEN 'Consent is not currently opted in'
                    ELSE 'No valid contact address is currently recorded'
                END
            WHERE cr.campaign_id = :campaign_id
              AND cr.recipient_status = 'pending'
              AND (
                    NOT EXISTS (
                        SELECT 1
                        FROM public.customer_marketing_consent mc
                        WHERE mc.customer_id = cr.customer_id
                          AND mc.channel = :channel
                          AND mc.consent_status = 'opted_in'
                    )
                    OR NOT ({has_address})
              );
        """), {"campaign_id": campaign_id, "channel": channel})

        # Recheck and refresh contact address for remaining pending recipients.
        connection.execute(text(f"""
            UPDATE public.campaign_recipients cr
            SET recipient_address = {address_sql},
                failure_reason = NULL
            FROM public.customer_contacts cc
            JOIN public.customer_marketing_consent mc
              ON mc.customer_id = cc.customer_id
             AND mc.channel = :channel
             AND mc.consent_status = 'opted_in'
            WHERE cr.campaign_id = :campaign_id
              AND cr.customer_id = cc.customer_id
              AND cr.recipient_status = 'pending'
              AND {address_present};
        """), {"campaign_id": campaign_id, "channel": channel})

        remaining = connection.execute(text("""
            SELECT COUNT(*)
            FROM public.campaign_recipients
            WHERE campaign_id = :campaign_id
              AND recipient_status = 'pending'
              AND recipient_address IS NOT NULL;
        """), {"campaign_id": campaign_id}).scalar_one()

        if remaining == 0:
            raise ValueError(
                "No recipients remain eligible after the final consent and "
                "contact recheck. The campaign has not been prepared."
            )

        run_id = connection.execute(text("""
            INSERT INTO public.campaign_execution_runs (
                campaign_id, execution_status, total_recipients, created_by
            )
            VALUES (:campaign_id, 'ready_to_send', :total_recipients, :created_by)
            RETURNING run_id;
        """), {
            "campaign_id": campaign_id,
            "total_recipients": int(remaining),
            "created_by": user_id
        }).scalar_one()

        connection.execute(text("""
            UPDATE public.campaigns
            SET campaign_status = 'ready_to_send'
            WHERE campaign_id = :campaign_id
              AND campaign_status = 'approved';
        """), {"campaign_id": campaign_id})

    return int(run_id), int(remaining)


def get_run_delivery_summary(run_id):
    query = text("""
        SELECT
            e.event_status,
            COUNT(*) AS event_count
        FROM public.campaign_delivery_events e
        WHERE e.run_id = :run_id
        GROUP BY e.event_status
        ORDER BY e.event_status;
    """)
    with engine.connect() as connection:
        return pd.read_sql_query(query, connection, params={"run_id": run_id})


def render_campaign_execution():
    st.title(":material/send_and_archive: Campaign Execution & Delivery Tracking")
    st.caption(
        "Prepare approved campaigns for dispatch and monitor provider-confirmed "
        "delivery events."
    )

    if not _require_execution_role():
        return

    queue_tab, runs_tab = st.tabs(["Execution Queue", "Execution & Delivery History"])

    with queue_tab:
        st.subheader(":material/approval: Approved campaigns")
        st.info(
            "Preparing a campaign rechecks consent and contact details and moves "
            "it to Ready to Send. It does not send messages."
        )
        try:
            campaigns = get_approved_campaigns()
        except Exception as error:
            st.error(f"Unable to load approved campaigns: {error}")
            st.caption(
                "If the execution tables have not been created, run the supplied "
                "database migration SQL first."
            )
            return

        if campaigns.empty:
            st.success("There are no approved campaigns waiting for preparation.")
        else:
            for _, campaign in campaigns.iterrows():
                campaign_id = int(campaign["campaign_id"])
                with st.expander(
                    f'Campaign #{campaign_id} — {campaign["campaign_name"]}'
                ):
                    col1, col2 = st.columns(2)
                    col1.write(f'**Channel:** {campaign["channel"]}')
                    col1.write(f'**Objective:** {campaign["campaign_objective"]}')
                    col2.write(
                        f'**Pending recipients:** {int(campaign["pending_recipients"]):,}'
                    )
                    col2.write(
                        f'**Previously excluded:** {int(campaign["excluded_recipients"]):,}'
                    )
                    if st.button(
                        "Run final validation & prepare",
                        key=f"prepare_campaign_{campaign_id}",
                        type="primary"
                    ):
                        try:
                            run_id, recipient_count = prepare_campaign_for_execution(
                                campaign_id=campaign_id,
                                user_id=int(_current_user()["user_id"])
                            )
                            st.success(
                                f"Run #{run_id} prepared with {recipient_count:,} "
                                "eligible recipients. No messages were sent."
                            )
                            st.rerun()
                        except Exception as error:
                            st.error(f"Campaign was not prepared: {error}")

    with runs_tab:
        st.subheader(":material/history: Execution history")
        try:
            runs = get_execution_runs()
            if runs.empty:
                st.info("No execution runs have been prepared.")
            else:
                st.dataframe(runs, use_container_width=True, hide_index=True)
                run_ids = runs["run_id"].astype(int).tolist()
                selected_run = st.selectbox("Inspect delivery events for run", run_ids)
                events = get_run_delivery_summary(int(selected_run))
                if events.empty:
                    st.info(
                        "No provider delivery events have been recorded for this run. "
                        "Connect a messaging provider and configure its webhook to "
                        "receive delivery confirmations."
                    )
                else:
                    st.dataframe(events, use_container_width=True, hide_index=True)
        except Exception as error:
            st.error(f"Unable to load execution history: {error}")

    st.divider()
    st.caption(
        "Pharma360 | Execution preparation is enabled. Provider dispatch and "
        "webhook-based delivery updates require provider integration."
    )
