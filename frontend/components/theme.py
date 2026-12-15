"""
Shared visual theme for the SIP Agent frontend.

Streamlit's stock chat widgets are functional but flat: full-width grey
bubbles, no sender identity, citations buried in default expanders. The CSS
here is the single place that restyles the app — page chrome, chat transcript,
citation cards and the input bar — so the components stay about content.
"""

# Palette. Deep navy for chrome, PNNL-ish blue for accents.
NAVY = "#111827"
NAVY_SOFT = "#1C2333"
BLUE = "#2563EB"
BLUE_DARK = "#1D4ED8"
CANVAS = "#F0F4FA"
BORDER = "#E3E8F0"
TEXT = "#111827"
TEXT_MUTED = "#5A6472"      # was #6B7280 — clears AA on the light card grounds
TEXT_MUTED_DARK = "#AEBACD"  # muted text on the navy sidebar

# Type scale. Every size in this file comes from here; FS_MICRO is the floor,
# because this app is read for long stretches by people checking numbers.
FS_BODY = "0.95rem"
FS_META = "12.5px"
FS_MICRO = "11.5px"
LH_BODY = "1.62"

# The transcript measure. Wide layout is kept for the sidebar, but technical
# prose past ~85 characters a line stops being readable, so the content column
# is capped here rather than left to fill a 2560px monitor.
MEASURE = "960px"
HALF_MEASURE = "480px"

GLOBAL_CSS = f"""
<style>
#MainMenu {{visibility: hidden;}}
footer {{visibility: hidden;}}
/* Streamlit's own chrome sits exactly where the context bar now is. */
[data-testid="stAppDeployButton"] {{ display: none !important; }}
[data-testid="stDecoration"] {{ display: none !important; }}
[data-testid="stStatusWidget"] {{ z-index: 300; }}

.stApp {{ background-color: {CANVAS}; }}

/* The content column is a fixed measure, centred; the header breaks out of it
   below. Wide layout only decides how much room the sidebar may take. */
.block-container {{
    padding-top: 0 !important;
    padding-bottom: 7rem !important;
    max-width: {MEASURE} !important;
    margin-inline: auto !important;
    padding-inline: 1.5rem !important;
}}
/* The composer follows the transcript rather than the window. */
div[data-testid="stBottomBlockContainer"] {{
    max-width: {MEASURE};
    margin-inline: auto;
    padding-inline: 1.5rem;
}}
header[data-testid="stHeader"] {{
    background: transparent !important;
    box-shadow: none !important;
}}

/* ---- Top header --------------------------------------------------- */
/* The band spans the main area, not the window: 100vw would run under the
   sidebar on the left and overflow by the sidebar's width on the right, so the
   breakout is measured in container units against stMain instead. */
section.stMain, [data-testid="stMain"] {{ container-type: inline-size; }}
.top-header {{
    background: linear-gradient(90deg, {NAVY} 0%, #1E3A5F 55%, #1E4E8C 100%);
    margin-inline: calc(50% - 50cqw);
    width: 100cqw;
    padding: 9px max(1.5rem, calc(50cqw - {HALF_MEASURE}));
    margin-bottom: 1.5rem;
    box-sizing: border-box;
    position: sticky; top: 0; z-index: 200;
    display: flex;
    align-items: center;
    gap: 14px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.18);
}}
/* Context bar: what you need at a glance while scrolling a long answer. */
.top-header .ctx {{
    display: flex; align-items: center; gap: 7px;
    font-size: {FS_META};
    color: rgba(226, 232, 240, 0.88);
    white-space: nowrap;
}}
.top-header .ctx + .ctx {{
    border-left: 1px solid rgba(255,255,255,0.16);
    padding-left: 14px;
}}
.top-header .ctx code {{
    background: rgba(255,255,255,0.10);
    border-radius: 4px; padding: 1px 6px;
    font-size: {FS_MICRO}; color: #E2E8F0;
}}
.top-header .dot {{
    width: 8px; height: 8px; border-radius: 50%;
    box-shadow: 0 0 0 3px rgba(255,255,255,0.08);
}}
.top-header .dot.up {{ background: #22C55E; }}
.top-header .dot.down {{ background: #EF4444; }}
.top-header .badge {{
    margin-left: auto;
    font-size: {FS_MICRO};
    background: rgba(255, 255, 255, 0.12);
    border: 1px solid rgba(255, 255, 255, 0.22);
    color: #E2E8F0;
    border-radius: 999px;
    padding: 3px 10px;
    font-weight: 600;
    letter-spacing: 0.06em;
}}

/* ---- Chat transcript ----------------------------------------------- */
.msg-user {{
    display: flex;
    justify-content: flex-end;
    margin: 14px 0;
}}
.msg-user .bubble {{
    background: linear-gradient(135deg, #3B82F6 0%, {BLUE_DARK} 100%);
    color: #fff;
    padding: 11px 16px;
    border-radius: 16px 16px 4px 16px;
    max-width: 72%;
    font-size: {FS_BODY};
    line-height: 1.5;
    box-shadow: 0 2px 6px rgba(37, 99, 235, 0.25);
    white-space: pre-wrap;
    word-wrap: break-word;
}}

/* Attachments (citations, plots, tool calls) hang under the card. */
.msg-attach {{ margin: -6px 0 18px 48px; }}
.msg-attach details {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    background: #FBFCFE;
    padding: 9px 12px;
    margin-bottom: 8px;
}}
.msg-attach details[open] {{ background: #fff; }}
.msg-attach summary {{
    cursor: pointer;
    font-weight: 600;
    color: {NAVY};
    font-size: 0.92rem;
}}
.msg-attach summary::marker {{ color: {BLUE}; }}
.msg-attach .cite-meta {{
    font-size: {FS_META};
    color: {TEXT_MUTED};
    margin: 6px 0 6px 0;
}}
.msg-attach .cite-body {{
    font-size: 13px;
    color: #333B49;
    line-height: 1.55;
    border-top: 1px dashed {BORDER};
    padding-top: 7px;
    margin-top: 6px;
}}
.msg-attach .fig {{
    margin: 8px 0 4px 0;
    background: #fff;
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 8px;
}}
.msg-attach .fig img {{ max-width: 100%; height: auto; border-radius: 6px; display: block; }}
.msg-attach .fig-title {{
    font-size: {FS_META};
    color: {TEXT_MUTED};
    margin-bottom: 6px;
    font-weight: 600;
}}
/* Evidence strip: figures and tables retrieved from the literature, kept
   visually distinct from plots the agent generated itself. */
.msg-attach .evidence {{
    border: 1px solid #D7E3F7;
    border-radius: 10px;
    background: #F7FAFF;
    padding: 10px 12px 4px 12px;
    margin-bottom: 8px;
}}
.msg-attach .evidence-head {{
    font-size: {FS_MICRO};
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #1E3A8A;
    margin-bottom: 8px;
}}
.msg-attach .ev-card {{ margin-bottom: 10px; }}
.msg-attach .ev-meta {{
    display: flex; align-items: center; flex-wrap: wrap; gap: 7px;
    font-size: {FS_META}; color: {TEXT_MUTED}; margin-bottom: 2px;
}}
.msg-attach .ev-tag {{ font-weight: 700; color: #2563EB; }}
.msg-attach .ev-kind {{
    font-size: {FS_MICRO}; font-weight: 700; letter-spacing: 0.03em;
    text-transform: uppercase; border-radius: 4px; padding: 1px 6px;
}}
.msg-attach .ev-kind-figure {{ background: #E8F0FE; color: #1E3A8A; }}
.msg-attach .ev-kind-table {{ background: #E8F6EE; color: #14532D; }}
.msg-attach .ev-link {{ font-size: {FS_META}; color: #1D4ED8; text-decoration: none; }}
.msg-attach .ev-link:hover {{ text-decoration: underline; }}
/* Corpus tables can be far wider than the column; scroll them, never the page. */
.msg-attach .ev-card .fig {{ overflow-x: auto; }}
.msg-attach .ev-card table {{
    border-collapse: collapse; font-size: {FS_META}; min-width: 100%;
}}
.msg-attach .ev-card th,
.msg-attach .ev-card td {{
    border: 1px solid #E3E8F0; padding: 5px 9px;
    text-align: left; white-space: nowrap;
}}
.msg-attach .ev-card th {{ background: #F1F5F9; font-weight: 650; color: #111827; }}
.msg-attach .ev-card tbody tr:nth-child(even) {{ background: #FAFBFD; }}
.msg-attach .ev-card .table-note {{
    font-size: {FS_MICRO}; color: #92400E; margin-top: 6px;
}}
.msg-attach .chips {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }}
.msg-attach .chip {{
    font-size: {FS_MICRO};
    font-weight: 600;
    color: #1E3A8A;
    background: #E8F0FE;
    border: 1px solid #C7DAFB;
    border-radius: 999px;
    padding: 3px 10px;
    text-decoration: none;
}}

/* ---- Error card ----------------------------------------------------- */
.msg-error {{
    display: flex; align-items: flex-start; gap: 12px; margin: 18px 0;
}}
.msg-error .avatar {{
    flex: 0 0 auto;
    width: 36px; height: 36px; border-radius: 10px;
    background: linear-gradient(135deg, #EF4444 0%, #B91C1C 100%);
    display: flex; align-items: center; justify-content: center; font-size: 17px;
}}
.msg-error .card {{
    flex: 1 1 auto;
    background: #FEF2F2;
    border: 1px solid #FECACA;
    border-left: 3px solid #EF4444;
    border-radius: 12px;
    padding: 10px 18px 12px 18px;
}}
.msg-error .who {{ font-weight: 650; color: #B91C1C; font-size: 0.92rem; }}
.msg-error .body {{ color: #7F1D1D; font-size: {FS_BODY}; margin-top: 3px; line-height: 1.55; }}

/* ---- Review items ----------------------------------------------------
   Deliberately distinct from citations/evidence: these are findings a tool
   detected, not sourced material, and a high-severity one must not be
   mistaken for a dismissible aside. */
.review-panel {{
    margin: 4px 0 20px 48px;
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 12px 16px 14px 16px;
    background: #fff;
}}
.review-panel-head {{
    font-weight: 650; font-size: 0.9rem; color: {NAVY}; margin-bottom: 8px;
    display: flex; align-items: center; gap: 8px;
}}
.review-item {{
    border-radius: 10px;
    padding: 9px 12px;
    margin-bottom: 8px;
    border-left: 3px solid;
}}
.review-item:last-child {{ margin-bottom: 0; }}
.review-item-high {{ background: #FEF2F2; border-left-color: #EF4444; }}
.review-item-medium {{ background: #FFFBEB; border-left-color: #F59E0B; }}
.review-item-low {{ background: #F0F4FA; border-left-color: #94A3B8; }}
.review-item-decided {{ opacity: 0.62; }}
.review-item-head {{
    display: flex; align-items: center; gap: 8px; font-size: 0.88rem; font-weight: 650;
}}
.review-badge {{
    font-size: {FS_MICRO}; font-weight: 700; letter-spacing: 0.02em;
    padding: 1px 7px; border-radius: 999px; text-transform: uppercase;
}}
.review-badge-high {{ background: #FECACA; color: #7F1D1D; }}
.review-badge-medium {{ background: #FDE68A; color: #78350F; }}
.review-badge-low {{ background: #E2E8F0; color: #334155; }}
.review-badge-status {{ background: #DCFCE7; color: #14532D; }}
.review-category {{ color: {TEXT_MUTED}; font-weight: 500; }}
.review-detected {{ font-size: 0.9rem; color: #1F2937; margin-top: 4px; line-height: 1.5; }}
.review-subject {{ font-size: {FS_MICRO}; color: {TEXT_MUTED}; margin-top: 3px; }}
.review-decision {{ font-size: {FS_MICRO}; color: #14532D; margin-top: 4px; font-style: italic; }}
.review-suggested {{ font-size: {FS_MICRO}; color: {TEXT_MUTED}; margin-top: 4px; }}

/* ---- Empty state ----------------------------------------------------- */
.hero {{
    text-align: center;
    padding: 26px 0 4px 0;
}}
.hero h2 {{
    font-size: 1.45rem;
    font-weight: 680;
    color: {NAVY};
    margin: 0 0 6px 0;
}}
.hero p {{
    color: {TEXT_MUTED};
    font-size: {FS_BODY};
    max-width: 620px;
    margin: 0 auto 6px auto;
    line-height: 1.6;
}}
.hero .eyebrow {{
    display: inline-block;
    font-size: {FS_MICRO};
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: {BLUE};
    font-weight: 700;
    margin-bottom: 8px;
}}

.hero-foot {{
    text-align: center;
    font-size: {FS_META};
    color: {TEXT_MUTED};
    margin: 18px 0 4px 0;
}}
.hero-foot b {{ color: {NAVY}; font-weight: 650; }}

/* Capability cards: what the agent can actually do, on first sight. */
.cap-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 12px;
    margin-top: 18px;
}}
.cap-card {{
    background: #fff;
    border: 1px solid {BORDER};
    border-top: 3px solid {BLUE};
    border-radius: 12px;
    padding: 12px 14px 6px 14px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
}}
.cap-eyebrow {{
    font-size: {FS_MICRO}; font-weight: 700; letter-spacing: 0.1em;
    text-transform: uppercase; color: {BLUE}; margin-bottom: 3px;
}}
.cap-title {{
    font-size: 0.95rem; font-weight: 650; color: {NAVY}; margin-bottom: 7px;
}}
.cap-list {{
    margin: 0 0 8px 0; padding-left: 17px;
    font-size: {FS_META}; color: {TEXT_MUTED}; line-height: 1.55;
}}
.cap-list li {{ margin: 4px 0; }}
.cap-list li::marker {{ color: #9DB4D8; }}

/* Buttons (upload, review decisions, figure actions). */
/* The label lives in a nested <p> that Streamlit sets to nowrap, so a long
   example prompt is ellipsized rather than wrapped; the rule has to reach the
   descendants, not just the button. */
div[data-testid="stButton"] > button p,
div[data-testid="stButton"] > button div,
div[data-testid="stButton"] > button span {{
    white-space: normal !important;
    overflow: visible !important;
    text-overflow: clip !important;
}}
div[data-testid="stButton"] > button {{
    white-space: normal;
    overflow-wrap: anywhere;
    height: auto;
    background: #fff;
    border: 1px solid {BORDER};
    border-radius: 10px;
    color: #1F2937;
    font-size: 0.9rem;
    font-weight: 500;
    text-align: left;
    padding: 11px 14px;
    line-height: 1.45;
    transition: border-color .12s ease, box-shadow .12s ease, transform .12s ease;
}}
div[data-testid="stButton"] > button:hover {{
    border-color: {BLUE};
    color: {BLUE_DARK};
    box-shadow: 0 3px 10px rgba(37, 99, 235, 0.14);
    transform: translateY(-1px);
}}

/* ---- Chat input ------------------------------------------------------ */
div[data-testid="stChatInput"] {{
    border-radius: 14px;
    border: 1px solid {BORDER};
    box-shadow: 0 3px 14px rgba(15, 23, 42, 0.09);
    background: #fff;
}}
div[data-testid="stBottomBlockContainer"] {{
    background: linear-gradient(180deg, rgba(240,244,250,0) 0%, {CANVAS} 32%);
    padding-bottom: 1.2rem;
}}

/* Streamlit's own expanders (tool calls) picked up to match the cards. */
details[data-testid="stExpander"] {{
    border: 1px solid {BORDER} !important;
    border-radius: 10px !important;
    background: #FBFCFE;
}}

/* ---- Agent card (native markdown body) --------------------------------
   The reply body is rendered with st.markdown rather than pre-converted HTML,
   so Streamlit's own KaTeX pass typesets the equations the agent writes at
   Technical and Expert depth. That means the card chrome has to be CSS on the
   keyed container instead of a hand-built <div>. */
[class*="st-key-agentcard"] {{
    position: relative;
    margin: 18px 0 18px 48px;
    background: #fff;
    border: 1px solid {BORDER};
    border-left: 3px solid {BLUE};
    border-radius: 12px;
    padding: 12px 18px 14px 18px;
    box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
    gap: 0.25rem !important;
}}
[class*="st-key-agentcard"]::before {{
    content: '⚡';
    position: absolute; left: -48px; top: 0;
    width: 36px; height: 36px; border-radius: 10px;
    background: linear-gradient(135deg, #3B82F6 0%, {BLUE_DARK} 100%);
    display: flex; align-items: center; justify-content: center;
    font-size: 17px;
    box-shadow: 0 2px 6px rgba(37, 99, 235, 0.28);
}}
[class*="st-key-agentcard"] .who {{
    font-weight: 650; color: {BLUE}; font-size: 0.92rem;
    letter-spacing: 0.01em; margin-bottom: 2px;
}}
[class*="st-key-agentcard"] .stMarkdown {{
    color: {TEXT}; font-size: {FS_BODY}; line-height: {LH_BODY};
}}
[class*="st-key-agentcard"] .stMarkdown p {{ margin: 0.5em 0; }}
[class*="st-key-agentcard"] .stMarkdown ul,
[class*="st-key-agentcard"] .stMarkdown ol {{ margin: 0.4em 0 0.6em 1.2em; }}
[class*="st-key-agentcard"] .stMarkdown li {{ margin: 0.18em 0; }}
[class*="st-key-agentcard"] .stMarkdown h1,
[class*="st-key-agentcard"] .stMarkdown h2,
[class*="st-key-agentcard"] .stMarkdown h3,
[class*="st-key-agentcard"] .stMarkdown h4 {{
    font-size: 1rem; font-weight: 650; padding: 0;
    margin: 0.9em 0 0.35em 0; color: {NAVY};
}}
[class*="st-key-agentcard"] .stMarkdown code {{
    background: #F1F5F9; border-radius: 4px; padding: 1px 5px;
    font-size: 0.87em; color: #9F1239;
}}
[class*="st-key-agentcard"] .stMarkdown pre {{
    background: #0F172A; border-radius: 8px; padding: 12px 14px;
    overflow-x: auto; font-size: 0.86rem;
}}
[class*="st-key-agentcard"] .stMarkdown pre code {{
    background: none; color: #E2E8F0; padding: 0;
}}
[class*="st-key-agentcard"] .stMarkdown table {{
    border-collapse: collapse; width: 100%; margin: 0.7em 0; font-size: 0.9rem;
}}
[class*="st-key-agentcard"] .stMarkdown th,
[class*="st-key-agentcard"] .stMarkdown td {{
    border: 1px solid {BORDER}; padding: 6px 10px; text-align: left;
}}
[class*="st-key-agentcard"] .stMarkdown th {{ background: #F8FAFC; font-weight: 650; }}
[class*="st-key-agentcard"] .stMarkdown blockquote {{
    border-left: 3px solid #CBD5E1; margin: 0.6em 0;
    padding: 0.1em 0 0.1em 12px; color: {TEXT_MUTED};
}}
/* A long derivation must scroll inside the card, never widen the page. */
[class*="st-key-agentcard"] .katex-display {{
    overflow-x: auto; overflow-y: hidden; padding: 2px 0;
}}

/* ---- Result figures ----------------------------------------------------
   Plots the agent made are the finding, not decoration: they get a frame, a
   numbered caption, and a way out of the 960px measure. */
[class*="st-key-figure"] {{
    margin: 0 0 12px 48px;
    background: #fff;
    border: 1px solid {BORDER};
    border-radius: 12px;
    padding: 10px 12px 8px 12px;
    gap: 0.35rem !important;
}}
[class*="st-key-figure"] .fig-caption {{
    font-size: {FS_META}; color: {TEXT_MUTED}; line-height: 1.45;
}}
[class*="st-key-figure"] .fig-caption b {{ color: {NAVY}; font-weight: 650; }}
[class*="st-key-figure"] div[data-testid="stButton"] > button,
[class*="st-key-figure"] div[data-testid="stDownloadButton"] > button {{
    font-size: {FS_MICRO}; padding: 4px 10px; text-align: center;
}}
[class*="st-key-figure"] svg {{ max-width: 100%; height: auto; }}

/* ---- Upload dialog: the filename convention ---------------------------
   Colour-coded so the three segments of the rule and the three fields the
   form would otherwise ask for are visibly the same three things. */
.up-naming {{
    border: 1px solid #D7E3F7;
    background: #F7FAFF;
    border-radius: 10px;
    padding: 11px 14px 12px 14px;
    margin-bottom: 14px;
}}
.up-naming-head {{
    font-size: 0.92rem; font-weight: 650; color: {NAVY}; margin-bottom: 8px;
}}
.up-naming-head code {{
    background: #E8F0FE; color: #1E3A8A; border-radius: 4px;
    padding: 1px 6px; font-size: 0.88em;
}}
.up-naming-example {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 15px; margin-bottom: 9px;
}}
.up-naming-example .seg {{ border-radius: 5px; padding: 2px 7px; font-weight: 600; }}
.up-naming-example .seg-date {{ background: #E8F0FE; color: #1E3A8A; }}
.up-naming-example .seg-col {{ background: #E8F6EE; color: #14532D; }}
.up-naming-example .seg-cond {{ background: #FEF3C7; color: #78350F; }}
.up-naming-example .sep {{ color: {TEXT_MUTED}; padding: 0 1px; }}
.up-naming-example .ext {{ color: {TEXT_MUTED}; }}
.up-naming-list {{
    margin: 0 0 8px 0; padding-left: 18px;
    font-size: {FS_META}; color: {TEXT_MUTED}; line-height: 1.6;
}}
.up-naming-list b {{ color: {TEXT}; font-weight: 600; }}
.up-naming-list code {{
    background: #F1F5F9; border-radius: 3px; padding: 0 4px; font-size: 0.95em;
}}
/* The note beside the cell-constant input: .up-note is styled for the dark
   sidebar, so the dialog needs its own light-ground version. */
.up-inline-note {{
    font-size: {FS_META}; line-height: 1.5; color: {TEXT_MUTED};
    padding-top: 30px;
}}
.up-inline-note code {{
    background: #E8F0FE; color: #1E3A8A; border-radius: 4px;
    padding: 1px 6px; font-size: 0.95em;
}}
.up-inline-note b {{ color: {NAVY}; font-weight: 650; }}
.up-naming-note {{
    font-size: {FS_META}; color: {TEXT_MUTED}; line-height: 1.5;
    border-top: 1px dashed #D7E3F7; padding-top: 8px;
}}
/* A selected file that is already in the store: shown in the light dialog. */
.up-known {{
    background: #F0FDF4; border: 1px solid #BBF7D0; border-radius: 9px;
    padding: 10px 14px; margin: 6px 0 10px 0;
}}
.up-known-head {{
    display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 4px;
}}
.up-known-badge {{
    font-size: {FS_MICRO}; font-weight: 700; letter-spacing: 0.03em;
    text-transform: uppercase; border-radius: 4px; padding: 2px 8px;
    background: #DCFCE7; color: #14532D;
}}
.up-known-file {{ font-size: {FS_META}; font-weight: 600; color: {TEXT}; }}
.up-known-note {{ font-size: {FS_META}; line-height: 1.5; color: {TEXT}; }}
.up-known-note b {{ color: {NAVY}; font-weight: 650; }}
.up-known-note code {{
    background: #E8F0FE; color: #1E3A8A; border-radius: 4px;
    padding: 1px 6px; font-size: 0.95em;
}}

/* ---- Print ------------------------------------------------------------
   Figures and transcripts end up in reports and reviews, so printing has to
   produce the content without the chrome. */
@media print {{
    [data-testid="stSidebar"],
    [data-testid="stSidebarCollapsedControl"],
    div[data-testid="stBottomBlockContainer"],
    div[data-testid="stChatInput"],
    .top-header,
    div[data-testid="stButton"],
    div[data-testid="stDownloadButton"] {{ display: none !important; }}
    .stApp {{ background: #fff !important; }}
    .block-container {{ max-width: 100% !important; padding: 0 !important; }}
    [class*="st-key-agentcard"],
    [class*="st-key-figure"],
    .msg-attach details,
    .review-panel {{
        box-shadow: none !important;
        break-inside: avoid;
    }}
    .msg-attach details {{ display: block; }}
    .msg-attach details > div {{ display: block !important; }}
}}
</style>
"""

SIDEBAR_CSS = f"""
<style>
[data-testid="stSidebar"] {{
    background: linear-gradient(180deg, {NAVY_SOFT} 0%, #131A29 100%) !important;
    border-right: 1px solid rgba(255,255,255,0.06);
}}
/* Scoped rather than `* {{ color }}`: the universal selector also repainted
   placeholder, disabled and focus states, so every sidebar input read as
   permanently active. */
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] li,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] .stMarkdown,
[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p,
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {{ color: #CBD5E1; }}
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3,
[data-testid="stSidebar"] h4 {{ color: #F8FAFC !important; }}
[data-testid="stSidebar"] input::placeholder,
[data-testid="stSidebar"] textarea::placeholder {{ color: #8592A6 !important; }}
[data-testid="stSidebar"] hr {{
    border-top: 1px solid rgba(255,255,255,0.14) !important;
    margin: 0.9rem 0 !important;
}}
[data-testid="stSidebar"] div[data-testid="stButton"] > button {{
    background: rgba(37, 99, 235, 0.16);
    border: 1px solid rgba(96, 165, 250, 0.45);
    color: #DBEAFE;
    text-align: center;
    font-weight: 600;
}}
[data-testid="stSidebar"] div[data-testid="stButton"] > button:hover {{
    background: rgba(37, 99, 235, 0.30);
    border-color: #60A5FA;
    color: #fff;
    box-shadow: none;
}}
.sb-brand {{ display: flex; align-items: center; gap: 12px; margin-bottom: 2px; }}
.sb-brand .mark {{
    width: 42px; height: 42px; border-radius: 11px; flex: 0 0 42px;
    background: linear-gradient(135deg, #3B82F6 0%, {BLUE_DARK} 100%);
    display: flex; align-items: center; justify-content: center; font-size: 22px;
}}
.sb-brand .name {{
    font-size: 1.5rem; font-weight: 700; line-height: 1.15;
    letter-spacing: -0.01em; color: #F8FAFC !important;
}}
.sb-tag {{
    /* Indented to the mark's width plus the brand gap, so it hangs under the
       name rather than under the mark. */
    font-size: {FS_META}; color: {TEXT_MUTED_DARK} !important;
    margin: 6px 0 2px 54px; line-height: 1.45;
}}
.sb-status {{
    display: flex; align-items: center; gap: 7px;
    font-size: {FS_META}; color: {TEXT_MUTED_DARK} !important;
    margin: 3px 0;
}}
.sb-status .dot {{
    width: 8px; height: 8px; border-radius: 50%;
    box-shadow: 0 0 0 3px rgba(255,255,255,0.06);
}}
.sb-status .dot.up {{ background: #22C55E; }}
.sb-status .dot.down {{ background: #EF4444; }}
.sb-status code {{
    background: rgba(255,255,255,0.07); border-radius: 4px;
    padding: 1px 5px; font-size: {FS_MICRO}; color: #E2E8F0 !important;
}}
.up-note {{
    font-size: {FS_MICRO}; line-height: 1.45;
    color: {TEXT_MUTED_DARK} !important;
    margin: 4px 0 8px 0;
}}
.up-note code {{
    background: rgba(255,255,255,0.08); border-radius: 3px;
    padding: 0 4px; font-size: {FS_MICRO}; color: #E2E8F0 !important;
}}
.up-series {{
    font-size: 0.92rem; font-weight: 650; color: #1E3A8A !important;
    word-break: break-all;
}}
.up-run {{
    font-size: {FS_MICRO}; color: {TEXT_MUTED_DARK} !important;
    line-height: 1.7;
}}
.up-run code {{
    background: rgba(255,255,255,0.08); border-radius: 3px;
    padding: 0 4px; color: #E2E8F0 !important;
}}
.up-id {{
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: {FS_MICRO}; color: #1E3A8A; margin-top: 4px; word-break: break-all;
}}
.up-inferred {{
    font-size: {FS_MICRO}; color: #92400E; margin-top: 4px;
}}
/* The panel lives in the dark sidebar, so its cards need their own ground. */
[data-testid="stSidebar"] .ev-card {{
    background: #FFFFFF; border: 1px solid #D7E3F7;
    border-radius: 9px; padding: 8px 10px; margin-bottom: 8px;
}}
[data-testid="stSidebar"] .ev-meta {{
    display: flex; align-items: center; flex-wrap: wrap; gap: 7px;
    font-size: {FS_META}; margin-bottom: 2px;
}}
[data-testid="stSidebar"] .ev-kind {{
    font-size: {FS_MICRO}; font-weight: 700; letter-spacing: 0.03em;
    text-transform: uppercase; border-radius: 4px; padding: 1px 6px;
}}
[data-testid="stSidebar"] .ev-kind-figure {{ background: #E8F0FE; color: #1E3A8A !important; }}
[data-testid="stSidebar"] .ev-kind-table {{ background: #FEF3C7; color: #78350F !important; }}
[data-testid="stSidebar"] .ev-card .ev-src,
[data-testid="stSidebar"] .ev-card .up-note {{ color: {TEXT_MUTED} !important; }}
[data-testid="stSidebar"] [data-testid="stFileUploader"] section {{
    background: rgba(255,255,255,0.05);
    border: 1px dashed rgba(148,163,184,0.5);
    border-radius: 9px;
}}
[data-testid="stSidebar"] .stForm {{
    border: 1px solid rgba(255,255,255,0.14);
    border-radius: 10px; padding: 10px 12px;
}}
/* The lockup sits at the foot of the sidebar, whatever the sidebar contains.
   Making the content column fill the sidebar's height and letting the footer
   take the leftover space (margin-top:auto) pins it there without leaving the
   sidebar's flow — a fixed footer sized from --sidebar-width drifts out of the
   sidebar the moment its width is dragged, and this one also collapses with
   it and follows a resize for free. */
/* Fill the sidebar exactly: guessing the height of Streamlit's own collapse
   header with a vh calculation leaves a gap under the plaque. */
[data-testid="stSidebarContent"] {{
    height: 100%;
    display: flex; flex-direction: column;
}}
[data-testid="stSidebarUserContent"] {{
    flex: 1 1 auto; min-height: 0;
    display: flex; flex-direction: column;
    /* Streamlit reserves ~6rem here; with the lockup pinned to the floor that
       reservation reads as a gap under the plaque. */
    padding-bottom: 1.25rem !important;
}}
/* Streamlit wraps the element list in an unmarked div, so the fill has to be
   passed down the chain before the last element can claim the slack. */
[data-testid="stSidebarUserContent"] > div {{
    flex: 1 1 auto; min-height: 0;
    display: flex; flex-direction: column;
}}
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"] {{
    flex: 1 1 auto;
}}
/* The lockup is rendered last (see sidebar.render_sidebar), so the last
   element takes the leftover height and the plaque lands on the floor. */
[data-testid="stSidebarUserContent"] [data-testid="stVerticalBlock"]
    > [data-testid="stElementContainer"]:last-child {{
    margin-top: auto;
}}
.sidebar-footer {{
    position: sticky; bottom: 0;
    width: 100%; margin-top: auto;
    padding: 0.75rem 0 0.25rem 0; box-sizing: border-box;
    /* Matches the foot of the sidebar gradient, so content scrolling
       underneath does not show through the sticky strip. */
    background: linear-gradient(180deg, rgba(19,26,41,0) 0%, #131A29 38%);
    z-index: 100; pointer-events: none;
}}
/* The DOE-EM mark is a full-colour lockup on white, so both logos sit on a
   light plaque rather than fighting the dark sidebar. */
.sidebar-footer .plaque {{
    background: #FFFFFF;
    border: 1px solid rgba(255,255,255,0.16);
    border-radius: 10px;
    padding: 10px 12px 11px 12px;
    box-shadow: 0 2px 10px rgba(0,0,0,0.28);
    text-align: center;
}}
.sidebar-footer .label {{
    font-size: 10.5px; font-weight: 700;
    color: {TEXT_MUTED} !important;
    letter-spacing: 0.14em; text-transform: uppercase;
    margin-bottom: 5px;
}}
.sidebar-footer .pnnl {{ max-width: 124px; width: 100%; height: auto; }}
.sidebar-footer .doe {{ max-width: 100%; width: 100%; height: auto; }}
.sidebar-footer .rule {{
    border: 0; border-top: 1px solid #E5E7EB;
    margin: 9px 0 8px 0 !important;
}}
</style>
"""

APP_VERSION = "v0.5"


def header_html(backend_up: bool, thread_id: str, expertise_level: str) -> str:
    """The sticky context bar.

    It deliberately carries no wordmark: the sidebar lockup is the identity, and
    repeating it here spent 66px of every screen on something the reader already
    knows. What earns the space is the state that changes — whether the backend
    is answering, which thread this is, and how the replies are being pitched.
    """
    dot = "up" if backend_up else "down"
    reach = "Backend reachable" if backend_up else "Backend unreachable"
    return (
        "<div class='top-header'>"
        f"<div class='ctx'><span class='dot {dot}'></span>{reach}</div>"
        f"<div class='ctx'>Thread <code>{thread_id}</code></div>"
        f"<div class='ctx'>Depth <code>{expertise_level}</code></div>"
        f"<span class='badge'>{APP_VERSION}</span>"
        "</div>"
    )
