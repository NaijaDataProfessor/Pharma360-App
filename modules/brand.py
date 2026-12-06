"""Shared visual identity and attribution for Pharma360."""

import os

import streamlit as st


def _config_value(key: str, default: str = "") -> str:
    value = os.getenv(key)
    if value:
        return value
    try:
        return str(st.secrets.get(key, default) or default)
    except Exception:
        return default


def apply_brand_theme() -> None:
    """Apply the premium clinical design system used by both portals."""
    st.markdown("""
    <style>
    :root { --ink:#0B2239; --muted:#334E68; --teal:#087F72; --mint:#E8F7F4;
            --sky:#F5FAFF; --line:#D9E2EC; --gold:#E6A332; }
    .stApp { background: linear-gradient(180deg, #F8FCFC 0%, #FFFFFF 38%); color:var(--ink); font-family:Arial, Helvetica, sans-serif; }
    .block-container { max-width: 1240px; padding-top: 2.25rem; padding-bottom: 3rem; }
    h1, h2, h3 { color:var(--ink) !important; letter-spacing:-0.025em; }
    h1 { font-weight:750 !important; } h2, h3 { font-weight:700 !important; }
    [data-testid="stMain"] p, [data-testid="stMain"] li { color:var(--ink); font-weight:600; opacity:1; }
    [data-testid="stCaptionContainer"] { color:#243B53; font-weight:650; opacity:1; }
    [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p,
    [data-testid="stWidgetLabel"] span { color:var(--ink) !important; font-weight:750 !important; font-size:.95rem !important; }
    [data-baseweb="input"], [data-baseweb="base-input"], [data-baseweb="select"],
    [data-baseweb="textarea"] { background:#FFFFFF !important; border-radius:10px !important; border:1.5px solid #8FA7BA !important; }
    [data-baseweb="input"] input, [data-baseweb="base-input"] input,
    [data-baseweb="textarea"] textarea, [data-baseweb="select"] *,
    [data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea {
      color:#102A43 !important; -webkit-text-fill-color:#102A43 !important; font-weight:700 !important; opacity:1 !important; }
    input::placeholder, textarea::placeholder { color:#486581 !important; opacity:1 !important; font-weight:550 !important; }
    [data-testid="stForm"] label, [data-testid="stForm"] p { color:var(--ink) !important; font-weight:700; }
    [data-testid="stAlert"] {
      background:#E8F7F4 !important; color:#102A43 !important; border:1.5px solid #52A99D !important;
      border-radius:12px; font-weight:700 !important; }
    [data-testid="stAlert"] *, [data-testid="stAlert"] p,
    [data-testid="stAlert"] span, [data-testid="stAlert"] div {
      color:#102A43 !important; opacity:1 !important; font-weight:700 !important; }
    [data-testid="stTabs"] [role="tab"] { color:#243B53 !important; font-weight:750 !important; opacity:1 !important; }
    [data-testid="stTabs"] [aria-selected="true"] { color:#05665C !important; }
    [data-testid="stExpander"] summary, [data-testid="stExpander"] summary * {
      color:#102A43 !important; font-weight:750 !important; opacity:1 !important; }
    [data-testid="stExpander"] { background:#FFFFFF !important; border-color:#8FA7BA !important; }
    [data-testid="stMetric"] { background:#fff; border:1px solid var(--line); border-radius:16px;
      padding:1rem 1.1rem; box-shadow:0 8px 24px rgba(16,42,67,.05); }
    [data-testid="stMetricLabel"] { color:var(--muted); font-size:.82rem; }
    [data-testid="stMetricValue"] { color:var(--ink); font-weight:750; }
    .stButton > button, .stFormSubmitButton > button {
      min-height:44px; border-radius:10px; font-weight:750; background:#FFFFFF !important;
      color:#102A43 !important; border:1.5px solid #52758E !important; opacity:1 !important;
      box-shadow:0 2px 6px rgba(16,42,67,.08); }
    .stButton > button:hover, .stFormSubmitButton > button:hover {
      background:#E8F7F4 !important; color:#063B36 !important; border-color:var(--teal) !important; }
    .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {
      background:var(--teal) !important; color:#FFFFFF !important; border-color:var(--teal) !important; }
    .stButton > button[kind="primary"]:hover, .stFormSubmitButton > button[kind="primary"]:hover {
      background:#05665C !important; color:#FFFFFF !important; border-color:#05665C !important; }
    [data-testid="stDownloadButton"] > button {
      min-height:44px !important; border-radius:10px !important;
      background:#FFFFFF !important; color:#102A43 !important;
      -webkit-text-fill-color:#102A43 !important; border:1.5px solid #52758E !important;
      font-weight:800 !important; opacity:1 !important;
      box-shadow:0 2px 6px rgba(16,42,67,.12) !important;
    }
    [data-testid="stDownloadButton"] > button:hover {
      background:#E8F7F4 !important; color:#063B36 !important;
      -webkit-text-fill-color:#063B36 !important; border-color:#087F72 !important;
    }
    [data-testid="stDownloadButton"] > button *,
    [data-testid="stDownloadButton"] > button svg {
      color:#102A43 !important; fill:#102A43 !important;
      -webkit-text-fill-color:#102A43 !important; opacity:1 !important;
    }
    [data-testid="stDownloadButton"] > button:hover *,
    [data-testid="stDownloadButton"] > button:hover svg {
      color:#063B36 !important; fill:#063B36 !important;
      -webkit-text-fill-color:#063B36 !important;
    }
    [data-testid="stLinkButton"], a[data-testid="stLinkButton"] {
      min-height:44px !important; border-radius:10px !important; background:#087F72 !important;
      border:1.5px solid #087F72 !important; color:#FFFFFF !important; font-weight:750 !important;
      opacity:1 !important; box-shadow:0 2px 6px rgba(16,42,67,.12) !important; }
    [data-testid="stLinkButton"] *, a[data-testid="stLinkButton"] * {
      color:#FFFFFF !important; font-weight:750 !important; opacity:1 !important; }
    [data-testid="stLinkButton"]:hover, a[data-testid="stLinkButton"]:hover {
      background:#05665C !important; border-color:#05665C !important; }
    /* Streamlit link buttons render as anchors; force the public contact links to
       carry their contrast on every nested element, not only on hover. */
    a[href^="mailto:dataprofessor290@gmail.com"],
    a[href^="https://www.linkedin.com/in/tolulope-emuleomo-77a231270"],
    a[href^="https://x.com/naijadataprof"],
    a[href^="https://medium.com/@dataprofessor_"] {
      display:flex !important; align-items:center !important; justify-content:center !important;
      min-height:44px !important; border-radius:10px !important; background:#087F72 !important;
      border:1.5px solid #087F72 !important; color:#FFFFFF !important; opacity:1 !important; }
    a[href^="mailto:dataprofessor290@gmail.com"] *,
    a[href^="https://www.linkedin.com/in/tolulope-emuleomo-77a231270"] *,
    a[href^="https://x.com/naijadataprof"] *,
    a[href^="https://medium.com/@dataprofessor_"] * {
      background:#087F72 !important; color:#FFFFFF !important; -webkit-text-fill-color:#FFFFFF !important;
      font-weight:800 !important; opacity:1 !important; }
    [data-testid="stForm"] { border:1px solid var(--line); border-radius:18px; padding:1.25rem; background:#fff; }
    [data-testid="stSidebar"] { background:linear-gradient(180deg,#0B3B4A,#082D3A); }
    [data-testid="stSidebar"] * { color:#F7FEFD; }
    [data-testid="stSidebar"] .stButton > button {
      background:#FFFFFF !important; color:#0B3B4A !important; border-color:#FFFFFF !important;
      font-weight:750; }
    [data-testid="stSidebar"] .stButton > button:hover {
      background:#D7F5EE !important; color:#063B36 !important; border-color:#D7F5EE !important; }
    [data-testid="stSidebar"] .stRadio label { border-radius:8px; padding:.2rem .35rem; }
    [data-testid="stDataFrame"] { border:1px solid var(--line); border-radius:14px; overflow:hidden; }
    .pharma-hero { background:linear-gradient(125deg,#073B4C,#087F72 58%,#38BFA7);
      color:#fff; padding:2.6rem; border-radius:24px; margin-bottom:1.8rem;
      box-shadow:0 18px 45px rgba(8,127,114,.18); }
    .pharma-hero h1, .pharma-hero p { color:#fff !important; margin:0; }
    .pharma-hero p { opacity:.9; margin-top:.65rem; max-width:650px; font-size:1.05rem; }
    .portal-card { background:#fff; border:1px solid var(--line); border-radius:20px; padding:1.6rem;
      min-height:220px; box-shadow:0 10px 28px rgba(16,42,67,.06); }
    .portal-card h2 { margin-top:0; } .portal-card p { color:#243B53; line-height:1.55; font-weight:600; }
    .portal-icon { display:inline-flex; align-items:center; justify-content:center; width:46px;
      height:46px; background:var(--mint); border-radius:14px; font-size:1.45rem; margin-bottom:.7rem; }
    .portal-icon svg { width:26px; height:26px; fill:var(--teal); }
    .hero-image img { border-radius:24px; border:1px solid var(--line); box-shadow:0 18px 45px rgba(16,42,67,.15); }
    [data-testid="stImage"] img {
      border-radius:18px;
      border:1px solid var(--line);
      box-shadow:0 12px 30px rgba(16,42,67,.1);
      object-fit:cover;
    }
    [data-testid="stImage"] figcaption {
      color:#486581 !important;
      font-size:.88rem;
      font-weight:650;
      line-height:1.45;
      text-align:center;
    }
    .pharma-footer { border-top:1px solid var(--line); margin-top:3rem; padding-top:1.35rem;
      color:var(--muted); font-size:.88rem; }
    .pharma-footer strong { color:var(--ink); }

    /* 2026 readability and responsive refinements */
    .stApp, [data-testid="stAppViewContainer"] {
      font-family:"Inter","Segoe UI",Arial,sans-serif;
      -webkit-font-smoothing:antialiased;
    }
    .block-container {
      max-width:1320px;
      padding:2rem 2.25rem 3.5rem;
    }
    [data-testid="stMainBlockContainer"] {
      max-width:1320px;
    }
    h1 {
      font-size:clamp(2rem,3vw,2.55rem) !important;
      line-height:1.12 !important;
      margin-bottom:.55rem !important;
      letter-spacing:-.035em !important;
    }
    h2 {
      font-size:clamp(1.35rem,2vw,1.7rem) !important;
      line-height:1.25 !important;
      letter-spacing:-.025em !important;
    }
    h3, h4 {
      line-height:1.35 !important;
    }
    [data-testid="stCaptionContainer"] {
      font-size:.96rem !important;
      line-height:1.5 !important;
      color:#486581 !important;
    }
    [data-testid="stMain"] p,
    [data-testid="stMain"] li {
      font-size:1rem;
      line-height:1.65;
      font-weight:500;
    }
    [data-testid="stMetric"] {
      min-height:128px;
      padding:1.15rem 1.25rem;
      background:linear-gradient(180deg,#FFFFFF,#F9FCFC);
    }
    [data-testid="stMetricLabel"] {
      font-size:.86rem !important;
      line-height:1.35;
      font-weight:700;
    }
    [data-testid="stMetricValue"] {
      font-size:clamp(1.45rem,2.4vw,2rem) !important;
      line-height:1.18 !important;
      margin-top:.35rem;
      font-variant-numeric:tabular-nums;
    }
    [data-testid="stForm"] {
      border-radius:16px;
      padding:1.35rem 1.5rem;
      box-shadow:0 8px 24px rgba(16,42,67,.045);
    }
    [data-testid="stForm"] [data-testid="stMarkdownContainer"] h2,
    [data-testid="stForm"] [data-testid="stMarkdownContainer"] h3 {
      margin-top:.15rem;
    }
    [data-testid="stTextInput"] input,
    [data-testid="stTextArea"] textarea,
    [data-testid="stNumberInput"] input,
    [data-baseweb="select"] {
      min-height:46px;
      font-size:1rem !important;
    }
    [data-testid="stTextArea"] textarea {
      min-height:110px;
    }
    [data-testid="stDataFrame"] {
      border-radius:12px;
      box-shadow:0 5px 18px rgba(16,42,67,.035);
    }
    [data-testid="stDataFrame"] * {
      font-family:"Inter","Segoe UI",Arial,sans-serif;
    }
    [data-testid="stAlert"] {
      border-radius:12px;
      padding:.9rem 1rem;
      line-height:1.5;
    }
    [data-testid="stTabs"] [role="tab"] {
      min-height:44px;
      padding:.65rem .9rem;
      font-size:.95rem;
    }
    [data-testid="stExpander"] {
      border-radius:12px;
      overflow:hidden;
      box-shadow:0 4px 14px rgba(16,42,67,.035);
    }
    [data-testid="stSidebar"] {
      border-right:1px solid rgba(255,255,255,.08);
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
      line-height:1.45;
    }
    [data-testid="stSidebar"] [data-testid="stRadio"] {
      gap:.35rem;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label {
      min-height:42px;
      align-items:center;
    }
    .stButton > button,
    .stFormSubmitButton > button,
    [data-testid="stLinkButton"] {
      min-height:46px !important;
      border-radius:11px !important;
      font-size:.95rem !important;
      transition:background-color .15s ease,border-color .15s ease,transform .15s ease;
    }
    .stButton > button:active,
    .stFormSubmitButton > button:active {
      transform:translateY(1px);
    }
    .pharma-hero {
      min-height:230px;
      display:flex;
      flex-direction:column;
      justify-content:center;
      padding:2.75rem 3rem;
    }
    .pharma-hero h1 {
      font-size:clamp(2.35rem,5vw,3.6rem) !important;
    }
    .pharma-hero p {
      font-size:clamp(1.05rem,1.5vw,1.2rem) !important;
      line-height:1.55;
    }
    .portal-card {
      min-height:235px;
    }
    .portal-card p {
      max-width:34rem;
      font-size:1rem;
    }
    .pharma-footer {
      margin-top:2.5rem;
      font-size:.92rem;
      line-height:1.6;
    }

    /* Dark-fill contrast: text and nested labels must remain fully white and bold. */
    .pharma-hero,
    .pharma-hero h1,
    .pharma-hero h2,
    .pharma-hero h3,
    .pharma-hero p,
    .pharma-hero span,
    .pharma-hero strong {
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      font-weight:800 !important;
      opacity:1 !important;
      text-shadow:0 1px 2px rgba(0,0,0,.18);
    }
    .stButton > button[kind="primary"],
    .stButton > button[kind="primary"] *,
    .stFormSubmitButton > button[kind="primary"],
    .stFormSubmitButton > button[kind="primary"] *,
    [data-testid="stLinkButton"],
    [data-testid="stLinkButton"] *,
    a[data-testid="stLinkButton"],
    a[data-testid="stLinkButton"] * {
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      font-weight:800 !important;
      opacity:1 !important;
    }
    [data-testid="stSidebar"],
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] span,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] strong,
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      font-weight:750 !important;
      opacity:1 !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label {
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      font-weight:800 !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] label:hover {
      background:rgba(215,245,238,.14) !important;
    }
    [data-testid="stSidebar"] [role="radiogroup"] [aria-checked="true"] {
      background:#087F72 !important;
      border:1px solid #38BFA7 !important;
    }
    [data-baseweb="menu"],
    [data-baseweb="popover"] {
      background:#0B2239 !important;
      border:1px solid #486581 !important;
      color:#FFFFFF !important;
    }
    [data-baseweb="menu"] *,
    [data-baseweb="popover"] *,
    [role="option"],
    [role="option"] * {
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      font-weight:800 !important;
      opacity:1 !important;
    }
    [role="option"][aria-selected="true"] {
      background:#087F72 !important;
    }
    [role="option"]:hover {
      background:#155D62 !important;
    }
    [data-testid="stAlert"][data-baseweb] {
      font-weight:800 !important;
    }
    [data-testid="stAlert"] {
      background:#E8F7F4 !important;
      color:#102A43 !important;
      -webkit-text-fill-color:#102A43 !important;
      border:1.5px solid #52A99D !important;
      border-radius:12px !important;
      opacity:1 !important;
    }
    [data-testid="stAlert"] *,
    [data-testid="stAlert"] [data-baseweb],
    [data-testid="stAlert"] [data-testid="stMarkdownContainer"],
    [data-testid="stAlert"] p,
    [data-testid="stAlert"] span,
    [data-testid="stAlert"] div {
      background-color:transparent !important;
      background-image:none !important;
      color:#102A43 !important;
      -webkit-text-fill-color:#102A43 !important;
      font-weight:750 !important;
      opacity:1 !important;
      text-shadow:none !important;
    }
    [data-testid="stAlert"] svg {
      color:#087F72 !important;
      fill:#087F72 !important;
    }

    /* Dark text-entry surfaces: white, bold characters always. */
    [data-baseweb="input"],
    [data-baseweb="base-input"],
    [data-baseweb="textarea"],
    [data-baseweb="select"],
    [data-testid="stTextInput"],
    [data-testid="stTextArea"],
    [data-testid="stNumberInput"] {
      background:#0B2239 !important;
      border:1.5px solid #486581 !important;
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
    }
    [data-baseweb="input"] input,
    [data-baseweb="base-input"] input,
    [data-baseweb="textarea"] textarea,
    [data-baseweb="select"] *,
    [data-testid="stTextInput"] input,
    [data-testid="stTextArea"] textarea,
    [data-testid="stNumberInput"] input {
      background:transparent !important;
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      font-weight:800 !important;
      caret-color:#FFFFFF !important;
      opacity:1 !important;
    }
    [data-baseweb="input"] input::placeholder,
    [data-baseweb="textarea"] textarea::placeholder,
    [data-testid="stTextInput"] input::placeholder,
    [data-testid="stTextArea"] textarea::placeholder,
    input::placeholder,
    textarea::placeholder {
      color:#D9E2EC !important;
      -webkit-text-fill-color:#D9E2EC !important;
      font-weight:700 !important;
      opacity:1 !important;
    }
    [data-testid="stTextInput"] svg,
    [data-testid="stTextArea"] svg,
    [data-testid="stNumberInput"] svg,
    [data-baseweb="input"] svg,
    [data-baseweb="base-input"] svg {
      fill:#FFFFFF !important;
      color:#FFFFFF !important;
    }
    .stFormSubmitButton > button,
    .stFormSubmitButton > button * {
      background:#087F72 !important;
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
      border-color:#087F72 !important;
      font-weight:800 !important;
      opacity:1 !important;
    }
    .stFormSubmitButton > button:hover,
    .stFormSubmitButton > button:hover * {
      background:#05665C !important;
      color:#FFFFFF !important;
      -webkit-text-fill-color:#FFFFFF !important;
    }

    @media (max-width: 768px) {
      .block-container {
        padding:1.15rem 1rem 2.5rem;
      }
      h1 {
        font-size:1.8rem !important;
      }
      h2 {
        font-size:1.28rem !important;
      }
      [data-testid="stMain"] p,
      [data-testid="stMain"] li,
      [data-testid="stCaptionContainer"] {
        font-size:.95rem !important;
      }
      [data-testid="stMetric"] {
        min-height:112px;
        margin-bottom:.35rem;
      }
      [data-testid="stMetricValue"] {
        font-size:1.45rem !important;
      }
      [data-testid="stForm"] {
        padding:1rem;
      }
      [data-testid="stHorizontalBlock"] {
        gap:.65rem;
      }
      .pharma-hero {
        min-height:auto;
        padding:1.75rem 1.35rem;
        border-radius:18px;
      }
      .pharma-hero h1 {
        font-size:2.15rem !important;
      }
      .portal-card {
        min-height:auto;
        padding:1.25rem;
      }
      [data-testid="stSidebar"] {
        max-width:18rem;
      }
    }
    </style>
    """, unsafe_allow_html=True)


def render_brand_footer() -> None:
    """Render company and creator credit, plus configured public contact links."""
    st.markdown("""
    <div class="pharma-footer">
      <strong>Pharma360</strong> &nbsp;|&nbsp; Powered by Waterside Tree Limited<br>
      Created by Tolulope Emuleomo <em>(Naija Data Professor)</em>
    </div>
    """, unsafe_allow_html=True)

    contacts = [
        (
            "Email",
            _config_value("PHARMA360_CONTACT_EMAIL", "dataprofessor290@gmail.com"),
            "mailto:",
        ),
        (
            "LinkedIn",
            _config_value(
                "PHARMA360_LINKEDIN_URL",
                "https://www.linkedin.com/in/tolulope-emuleomo-77a231270/",
            ),
            "",
        ),
        ("X", _config_value("PHARMA360_X_URL", "https://x.com/naijadataprof"), ""),
        (
            "Medium",
            _config_value("PHARMA360_MEDIUM_URL", "https://medium.com/@dataprofessor_"),
            "",
        ),
    ]
    available = [(label, f"{prefix}{value}") for label, value, prefix in contacts if value]
    if available:
        columns = st.columns(len(available))
        for column, (label, url) in zip(columns, available):
            column.link_button(label, url, use_container_width=True)
