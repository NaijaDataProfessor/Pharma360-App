import pandas as pd
import streamlit as st
from sqlalchemy import text
from config.database import engine

CHANNELS = ["WhatsApp", "SMS", "Email"]
OBJECTIVES = [
    "Appreciation", "Loyalty", "Retention",
    "Reactivation", "Promotion", "Product Announcement"
]
SEGMENTS = [
    "VIP & Priority Customers",
    "Regular & Loyal Customers",
    "Refill & Retention Watchlist",
    "Inactive & Lost Customers"
]


def get_campaign_overview():
    return pd.read_sql_query("""
        SELECT
            COUNT(*) AS total_campaigns,
            COUNT(*) FILTER (WHERE campaign_status = 'draft') AS draft_campaigns,
            COUNT(*) FILTER (WHERE campaign_status = 'pending_approval') AS pending_approval,
            COUNT(*) FILTER (WHERE campaign_status = 'completed') AS completed_campaigns
        FROM public.campaigns;
    """, engine)


def get_recent_campaigns():
    return pd.read_sql_query("""
        SELECT campaign_id, campaign_name, campaign_objective,
               customer_segment, channel, campaign_status, created_at
        FROM public.campaigns
        ORDER BY created_at DESC
        LIMIT 20;
    """, engine)


def get_customers_for_segment(segment):
    query = text("""
        SELECT customer_id, customer_name, customer_segment,
               rfm_score, recency, frequency, monetary
        FROM public.vw_customer_segments
        WHERE customer_segment = :segment
        ORDER BY customer_name, customer_id;
    """)
    return pd.read_sql_query(query, engine, params={"segment": segment})


def get_customer_audience(customer_ids, channel):
    if not customer_ids:
        return pd.DataFrame()

    query = text("""
        SELECT
            v.customer_id,
            v.customer_name,
            CASE
                WHEN :channel = 'WhatsApp'
                    THEN COALESCE(NULLIF(cc.whatsapp_number, ''),
                                  NULLIF(cc.phone_number, ''))
                WHEN :channel = 'SMS' THEN NULLIF(cc.phone_number, '')
                WHEN :channel = 'Email' THEN NULLIF(cc.email_address, '')
            END AS contact_address,
            COALESCE(mc.consent_status, 'not_given') AS consent_status,
            CASE
                WHEN COALESCE(mc.consent_status, 'not_given') <> 'opted_in'
                    THEN FALSE
                WHEN :channel = 'WhatsApp'
                    AND COALESCE(NULLIF(cc.whatsapp_number, ''),
                                 NULLIF(cc.phone_number, '')) IS NULL
                    THEN FALSE
                WHEN :channel = 'SMS' AND NULLIF(cc.phone_number, '') IS NULL
                    THEN FALSE
                WHEN :channel = 'Email' AND NULLIF(cc.email_address, '') IS NULL
                    THEN FALSE
                ELSE TRUE
            END AS eligible,
            CASE
                WHEN COALESCE(mc.consent_status, 'not_given') <> 'opted_in'
                    THEN 'No active consent for this channel'
                WHEN :channel = 'WhatsApp'
                    AND COALESCE(NULLIF(cc.whatsapp_number, ''),
                                 NULLIF(cc.phone_number, '')) IS NULL
                    THEN 'No WhatsApp/phone number recorded'
                WHEN :channel = 'SMS' AND NULLIF(cc.phone_number, '') IS NULL
                    THEN 'No phone number recorded'
                WHEN :channel = 'Email' AND NULLIF(cc.email_address, '') IS NULL
                    THEN 'No email address recorded'
                ELSE NULL
            END AS exclusion_reason
        FROM public.vw_customer_segments v
        LEFT JOIN public.customer_contacts cc
            ON cc.customer_id = v.customer_id
        LEFT JOIN public.customer_marketing_consent mc
            ON mc.customer_id = v.customer_id AND mc.channel = :channel
        WHERE v.customer_id = ANY(:customer_ids);
    """)
    with engine.connect() as connection:
        return pd.read_sql_query(
            query, connection,
            params={"customer_ids": list(customer_ids), "channel": channel}
        )


def create_campaign(
    campaign_name, objective, segment, channel, subject,
    message_body, audience_df, request_approval
):
    eligible = audience_df[audience_df["eligible"] == True]
    excluded = audience_df[audience_df["eligible"] == False]
    status = "pending_approval" if request_approval and not eligible.empty else "draft"

    insert_campaign = text("""
        INSERT INTO public.campaigns (
            campaign_name, campaign_objective, customer_segment,
            channel, subject, message_body, campaign_status
        )
        VALUES (
            :name, :objective, :segment, :channel,
            :subject, :body, :status
        )
        RETURNING campaign_id;
    """)

    insert_recipient = text("""
        INSERT INTO public.campaign_recipients (
            campaign_id, customer_id, recipient_address,
            recipient_status, failure_reason
        )
        VALUES (
            :campaign_id, :customer_id, :address, :recipient_status, :reason
        )
        ON CONFLICT (campaign_id, customer_id) DO NOTHING;
    """)

    with engine.begin() as connection:
        campaign_id = connection.execute(insert_campaign, {
            "name": campaign_name,
            "objective": objective,
            "segment": segment,
            "channel": channel,
            "subject": subject or None,
            "body": message_body,
            "status": status
        }).scalar_one()

        rows = []
        for _, row in eligible.iterrows():
            rows.append({
                "campaign_id": campaign_id,
                "customer_id": row["customer_id"],
                "address": row["contact_address"],
                "recipient_status": "pending",
                "reason": None
            })
        for _, row in excluded.iterrows():
            rows.append({
                "campaign_id": campaign_id,
                "customer_id": row["customer_id"],
                "address": None,
                "recipient_status": "excluded",
                "reason": row["exclusion_reason"]
            })
        if rows:
            connection.execute(insert_recipient, rows)

    return campaign_id, status, len(eligible), len(excluded)




def get_pending_campaigns():
    """Return campaigns awaiting review, with recipient eligibility counts."""
    query = text("""
        SELECT
            c.campaign_id,
            c.campaign_name,
            c.campaign_objective,
            c.customer_segment,
            c.channel,
            c.subject,
            c.message_body,
            c.created_at,
            COUNT(cr.recipient_id) FILTER (
                WHERE cr.recipient_status = 'pending'
            ) AS eligible_recipients,
            COUNT(cr.recipient_id) FILTER (
                WHERE cr.recipient_status = 'excluded'
            ) AS excluded_recipients
        FROM public.campaigns c
        LEFT JOIN public.campaign_recipients cr
            ON cr.campaign_id = c.campaign_id
        WHERE c.campaign_status = 'pending_approval'
        GROUP BY c.campaign_id
        ORDER BY c.created_at ASC;
    """)
    with engine.connect() as connection:
        return pd.read_sql_query(query, connection)


def review_campaign(campaign_id, reviewer_id, decision, rejection_reason=None):
    """Approve or reject a pending campaign and record the decision."""
    if decision not in ("approved", "rejected"):
        raise ValueError("Invalid campaign decision.")

    if decision == "rejected" and not (rejection_reason or "").strip():
        raise ValueError("A rejection reason is required.")

    new_status = decision

    with engine.begin() as connection:
        result = connection.execute(text("""
            UPDATE public.campaigns
            SET campaign_status = :new_status,
                approved_at = CASE
                    WHEN :decision = 'approved' THEN CURRENT_TIMESTAMP
                    ELSE approved_at
                END
            WHERE campaign_id = :campaign_id
              AND campaign_status = 'pending_approval'
            RETURNING campaign_id;
        """), {
            "new_status": new_status,
            "decision": decision,
            "campaign_id": campaign_id
        })

        updated_id = result.scalar_one_or_none()
        if updated_id is None:
            raise ValueError(
                "This campaign is no longer pending approval. Refresh the queue."
            )

        connection.execute(text("""
            INSERT INTO public.campaign_approval_audit (
                campaign_id, action, action_by, rejection_reason
            )
            VALUES (
                :campaign_id, :action, :action_by, :rejection_reason
            );
        """), {
            "campaign_id": campaign_id,
            "action": decision,
            "action_by": reviewer_id,
            "rejection_reason": (
                rejection_reason.strip()
                if decision == "rejected" else None
            )
        })


def get_campaign_approval_history(campaign_id):
    query = text("""
        SELECT
            a.action,
            a.action_at,
            a.rejection_reason,
            u.full_name AS reviewer_name,
            u.user_role AS reviewer_role
        FROM public.campaign_approval_audit a
        JOIN public.app_users u ON u.user_id = a.action_by
        WHERE a.campaign_id = :campaign_id
        ORDER BY a.action_at DESC;
    """)
    with engine.connect() as connection:
        return pd.read_sql_query(
            query, connection, params={"campaign_id": campaign_id}
        )


def render_campaign_approval_queue():
    """Approval controls are available only to authorised reviewer roles."""
    current_user = st.session_state.get("current_user", {})
    role = current_user.get("user_role")
    if role not in ("Administrator", "Pharmacy Manager"):
        st.error("You do not have permission to review campaigns.")
        return

    st.subheader("Campaign Approval Queue")
    st.caption(
        "Review campaign content and eligible recipients before approving. "
        "Approval does not send messages."
    )

    try:
        pending = get_pending_campaigns()
    except Exception as error:
        st.error(f"Unable to load pending campaigns: {error}")
        return

    if pending.empty:
        st.success("There are no campaigns waiting for approval.")
        return

    st.write(f"**{len(pending):,} campaign(s) awaiting review**")

    for _, campaign in pending.iterrows():
        campaign_id = int(campaign["campaign_id"])
        heading = f'Campaign #{campaign_id} — {campaign["campaign_name"]}'
        with st.expander(heading, expanded=(len(pending) == 1)):
            left, right = st.columns(2)
            left.write(f'**Objective:** {campaign["campaign_objective"]}')
            left.write(f'**Segment:** {campaign["customer_segment"]}')
            left.write(f'**Channel:** {campaign["channel"]}')
            right.write(
                f'**Eligible recipients:** {int(campaign["eligible_recipients"]):,}'
            )
            right.write(
                f'**Excluded recipients:** {int(campaign["excluded_recipients"]):,}'
            )
            if pd.notna(campaign["subject"]) and campaign["subject"]:
                st.write(f'**Subject:** {campaign["subject"]}')
            st.markdown("**Message preview**")
            st.text_area(
                "Campaign message",
                value=str(campaign["message_body"]),
                height=140,
                disabled=True,
                key=f"approval_message_{campaign_id}"
            )

            reason = st.text_area(
                "Rejection reason (required only when rejecting)",
                key=f"rejection_reason_{campaign_id}",
                placeholder="Explain what needs to be corrected."
            )
            approve_col, reject_col = st.columns(2)
            with approve_col:
                approve_clicked = st.button(
                    "Approve Campaign",
                    key=f"approve_{campaign_id}",
                    type="primary",
                    use_container_width=True
                )
            with reject_col:
                reject_clicked = st.button(
                    "Reject Campaign",
                    key=f"reject_{campaign_id}",
                    use_container_width=True
                )

            if approve_clicked or reject_clicked:
                decision = "approved" if approve_clicked else "rejected"
                try:
                    review_campaign(
                        campaign_id=campaign_id,
                        reviewer_id=int(current_user["user_id"]),
                        decision=decision,
                        rejection_reason=reason
                    )
                    st.success(
                        f"Campaign #{campaign_id} {decision} successfully."
                    )
                    st.rerun()
                except Exception as error:
                    st.error(f"Unable to record decision: {error}")

            try:
                audit = get_campaign_approval_history(campaign_id)
                if not audit.empty:
                    st.markdown("**Previous review activity**")
                    st.dataframe(audit, use_container_width=True, hide_index=True)
            except Exception as error:
                st.warning(f"Could not load review history: {error}")


def render_campaign_management():
    st.title(":material/campaign: Campaign Management")
    st.caption(
        "Create targeted campaigns using RFM segments and "
        "channel-specific customer consent."
    )

    try:
        overview = get_campaign_overview().iloc[0]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Campaigns", f'{int(overview["total_campaigns"]):,}')
        c2.metric("Drafts", f'{int(overview["draft_campaigns"]):,}')
        c3.metric("Pending Approval", f'{int(overview["pending_approval"]):,}')
        c4.metric("Completed", f'{int(overview["completed_campaigns"]):,}')
    except Exception as error:
        st.error(f"Unable to load campaign overview: {error}")
        return

    st.divider()
    current_user = st.session_state.get("current_user", {})
    can_review_campaigns = current_user.get("user_role") in (
        "Administrator", "Pharmacy Manager"
    )

    if can_review_campaigns:
        create_tab, approval_tab, history_tab = st.tabs([
            "Create Campaign", "Approval Queue", "Campaign History"
        ])
    else:
        create_tab, history_tab = st.tabs([
            "Create Campaign", "Campaign History"
        ])

    with create_tab:
        st.subheader(":material/edit_note: 1. Campaign Details")
        campaign_name = st.text_input(
            "Campaign name",
            placeholder="e.g. December Customer Appreciation"
        )
        col1, col2 = st.columns(2)
        with col1:
            objective = st.selectbox("Campaign objective", OBJECTIVES)
        with col2:
            channel = st.selectbox("Communication channel", CHANNELS)

        st.divider()
        st.subheader(":material/groups: 2. Audience Selection")
        segment = st.selectbox("Customer segment", SEGMENTS)

        try:
            segment_customers = get_customers_for_segment(segment)
        except Exception as error:
            st.error(f"Unable to retrieve segment customers: {error}")
            return

        st.caption(f"{len(segment_customers):,} customers belong to {segment}.")

        audience_mode = st.radio(
            "Choose audience",
            ["All customers in this segment", "Select specific customers"],
            horizontal=True
        )

        if audience_mode == "All customers in this segment":
            selected_customers = segment_customers.copy()
        else:
            labels = {
                f'{row["customer_name"]} ({row["customer_id"]})': row["customer_id"]
                for _, row in segment_customers.iterrows()
            }
            chosen = st.multiselect("Select customers", list(labels.keys()))
            chosen_ids = [labels[label] for label in chosen]
            selected_customers = segment_customers[
                segment_customers["customer_id"].isin(chosen_ids)
            ].copy()

        st.write(f"**Selected audience: {len(selected_customers):,} customers**")

        st.divider()
        st.subheader(":material/description: 3. Message Content")
        subject = (
            st.text_input("Email subject")
            if channel == "Email" else None
        )
        message_body = st.text_area(
            "Campaign message",
            height=160,
            placeholder="Write a general campaign message. Avoid disclosing medication or health information."
        )
        st.caption("This stage saves campaign content; it does not send messages.")

        st.divider()
        st.subheader(":material/verified_user: 4. Channel Consent Check")

        if selected_customers.empty:
            audience_check = pd.DataFrame()
            eligible_count = excluded_count = 0
            st.info("Select at least one customer.")
        else:
            try:
                audience_check = get_customer_audience(
                    selected_customers["customer_id"].tolist(), channel
                )
            except Exception as error:
                st.error(f"Unable to check consent: {error}")
                return

            eligible_count = int(audience_check["eligible"].sum())
            excluded_count = len(audience_check) - eligible_count

            a, b, c = st.columns(3)
            a.metric("Selected", len(audience_check))
            b.metric("Eligible", eligible_count)
            c.metric("Excluded", excluded_count)

            st.caption(
                "Eligibility requires opted-in consent for the selected "
                "channel and a usable contact address."
            )

            with st.expander("Review recipient eligibility"):
                st.dataframe(
                    audience_check[[
                        "customer_id", "customer_name", "contact_address",
                        "consent_status", "eligible", "exclusion_reason"
                    ]],
                    use_container_width=True,
                    hide_index=True
                )
                reasons = (
                    audience_check.loc[~audience_check["eligible"], "exclusion_reason"]
                    .value_counts()
                    .rename_axis("exclusion_reason")
                    .reset_index(name="customers")
                )
                if not reasons.empty:
                    st.markdown("**Exclusion reasons**")
                    st.dataframe(reasons, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader(":material/save: 5. Save Campaign")
        st.warning(
            "Customers without active channel-specific consent or a valid "
            "contact address are excluded from the approval audience."
        )

        can_save = (
            bool(campaign_name.strip())
            and bool(message_body.strip())
            and not selected_customers.empty
            and not audience_check.empty
        )

        left, right = st.columns(2)
        with left:
            save_draft = st.button(
                "Save as Draft", use_container_width=True, disabled=not can_save
            )
        with right:
            request_approval = st.button(
                "Save & Request Approval",
                type="primary",
                use_container_width=True,
                disabled=(not can_save or eligible_count == 0)
            )

        if save_draft or request_approval:
            try:
                with st.spinner("Saving campaign and recipients..."):
                    campaign_id, status, eligible_saved, excluded_saved = create_campaign(
                        campaign_name.strip(),
                        objective,
                        segment,
                        channel,
                        subject,
                        message_body.strip(),
                        audience_check,
                        request_approval
                    )

                st.success(
                    f"Campaign #{campaign_id} saved. Status: "
                    f"{status.replace('_', ' ').title()}."
                )
                st.write(f"Eligible recipients: **{eligible_saved:,}**")
                st.write(f"Excluded recipients: **{excluded_saved:,}**")
                st.info("No messages have been sent.")

            except Exception as error:
                st.error(f"Unable to save campaign: {error}")
                st.exception(error)

    if can_review_campaigns:
        with approval_tab:
            render_campaign_approval_queue()

    with history_tab:
        st.subheader(":material/history: Campaign History")
        try:
            history = get_recent_campaigns()
            if history.empty:
                st.info("No campaigns have been created yet.")
            else:
                st.dataframe(history, use_container_width=True, hide_index=True)
        except Exception as error:
            st.error(f"Unable to retrieve campaign history: {error}")

    st.divider()
    st.caption("Pharma360 | Campaign Management | Stage 1")
