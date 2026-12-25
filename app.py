"""GTM Copilot — find channels, score them, draft outreach, track experiments,
and get a recommendation on what to do next.  Run:  streamlit run app.py"""
from __future__ import annotations

import json
import os
import uuid
from datetime import date
from urllib.parse import quote

import pandas as pd
import streamlit as st

from gtmcopilot.channels import ChannelRecord, load_channels, DATA_LABELS, channel_label
from gtmcopilot.config import ConfigError, list_configs, load_config
from gtmcopilot.locate import find_contact, http_fetch
from gtmcopilot.outreach import OUTREACH_STATUSES, generate_draft
from gtmcopilot.recommend import recommend
from gtmcopilot.score import rank_records, score_record
from gtmcopilot.tracker import Tracker

st.set_page_config(page_title="GTM Copilot", layout="wide")
st.title("GTM Copilot")
st.caption(
    "Find acquisition channels, score them, draft outreach, track experiments, "
    "and decide what to do next. A person approves every message; nothing is "
    "sent automatically."
)

# ---- Sidebar ----

with st.sidebar:
    configs = list_configs()
    if not configs:
        st.error("No config files found in configs/")
        st.stop()

    config_path = st.selectbox(
        "Company config", configs, format_func=lambda p: p.stem
    )
    try:
        cfg = load_config(config_path)
    except ConfigError as e:
        st.error(f"Config error: {e}")
        st.stop()

    company = cfg["company"]
    st.caption(company["one_liner"])

    demo_mode = st.toggle("Demo mode", value=False)
    if demo_mode:
        st.warning("Demo mode on — simulated data is included in recommendations.")

    st.divider()
    st.subheader("Data")
    upload = st.file_uploader("Upload channels (CSV)", type="csv")
    find_live = st.toggle(
        "Find contacts online", value=False,
        help="Reads websites to find official emails. Slow; respects robots.txt.",
    )
    use_llm = st.toggle(
        "Polish drafts with Claude", value=False,
        disabled=not os.environ.get("ANTHROPIC_API_KEY"),
        help="Needs ANTHROPIC_API_KEY in the environment.",
    )

# ---- DB ----

db_path = f"{company['name']}.db"
tracker = Tracker(db_path)

# ---- Offline fixtures for demo ----

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "tests", "fixtures")
OFFLINE_SITES = {"www.demo-it.ac.in": "site_a", "example-commerce.edu.in": "site_b"}


def offline_fetch(url: str) -> str:
    from urllib.parse import urlparse as _urlparse

    parts = _urlparse(url)
    folder = OFFLINE_SITES.get(parts.netloc)
    if not folder:
        raise ConnectionError("offline mode: site not in the demo set")
    page = parts.path.strip("/") or "index.html"
    with open(os.path.join(FIXTURES, folder, page), encoding="utf-8") as f:
        return f.read()


# ---- Load data ----

def _load_and_score(csv_path: str):
    channels = load_channels(csv_path)
    fetch = http_fetch if find_live else offline_fetch
    scored = rank_records(channels, cfg)
    for ch, s in scored:
        contact_email = ch.contact
        contact_page = ch.source_url
        confidence = "none"
        if ch.channel_type == "placement_cell" and ch.url:
            c = find_contact(
                ch.url, fetch=fetch,
                check_robots=find_live, delay=1.0 if find_live else 0,
            )
            if c.email:
                contact_email = c.email
                contact_page = c.page
                confidence = c.confidence
                ch.contact = c.email
                ch.source_url = c.page
                ch.data_label = "verified"
        draft, sources = generate_draft(ch, cfg, use_llm=use_llm)
        tracker.upsert(
            key=ch.key, id=ch.id, channel_type=ch.channel_type,
            name=ch.name, city=ch.city, state=ch.state, url=ch.url,
            audience_size=ch.audience_size, contact_name=ch.contact_name,
            contact=contact_email, source_url=contact_page,
            data_label=ch.data_label, score=s["score"],
            score_details=json.dumps({"factors": s["factors"], "reasons": s["reasons"]}),
            confidence=confidence, draft=draft,
            draft_sources="\n".join(sources), status="drafted",
        )


if upload:
    up_path = f"uploaded_{company['name']}.csv"
    with open(up_path, "wb") as f:
        f.write(upload.getbuffer())
    _load_and_score(up_path)
    st.sidebar.success(f"Loaded channels from upload.")

if not tracker.all_records():
    sample = os.path.join("data", company["name"], "sample_channels.csv")
    if os.path.exists(sample):
        with st.spinner("Loading sample data..."):
            _load_and_score(sample)
    else:
        st.info("Upload a CSV to get started, or add a sample file.")
        st.stop()

rows = [dict(r) for r in tracker.all_records()]
if not rows:
    st.info("No channel records yet. Upload data in the sidebar.")
    st.stop()

# ---- Data-label badge helper ----

LABEL_COLORS = {
    "verified": "#28a745",
    "user_entered": "#17a2b8",
    "simulated": "#dc3545",
}


def _badge(label: str) -> str:
    color = LABEL_COLORS.get(label, "#6c757d")
    return (
        f'<span style="background:{color};color:#fff;padding:2px 8px;'
        f'border-radius:4px;font-size:0.82em">{label}</span>'
    )


# ---- Tabs ----

tab_ch, tab_out, tab_exp, tab_rec, tab_due = st.tabs(
    ["Channels", "Outreach", "Experiments",
     "What should I do next?", "Follow-ups"]
)

# ---- Tab 1: Channels ----

with tab_ch:
    col_f1, col_f2, col_f3 = st.columns(3)
    types_in_data = sorted({r["channel_type"] for r in rows})
    states_in_data = sorted({r["state"] for r in rows if r["state"]})
    labels_in_data = sorted({r["data_label"] for r in rows if r["data_label"]})
    with col_f1:
        filt_type = st.multiselect("Channel type", types_in_data,
                                    format_func=channel_label)
    with col_f2:
        filt_state = st.multiselect("State", states_in_data)
    with col_f3:
        filt_label = st.multiselect("Data label", labels_in_data)

    filtered = rows
    if filt_type:
        filtered = [r for r in filtered if r["channel_type"] in filt_type]
    if filt_state:
        filtered = [r for r in filtered if r["state"] in filt_state]
    if filt_label:
        filtered = [r for r in filtered if r["data_label"] in filt_label]

    if filtered:
        show_cols = [c for c in ["name", "channel_type", "city", "state",
                                  "score", "data_label", "contact"]
                     if c in filtered[0]]
        df = pd.DataFrame(filtered)[show_cols]
        if "channel_type" in df.columns:
            df["channel_type"] = df["channel_type"].map(channel_label)
        st.dataframe(
            df, use_container_width=True, hide_index=True,
            column_config={
                "score": st.column_config.ProgressColumn(
                    "Score", min_value=0, max_value=100, format="%.0f"
                ),
            } if "score" in show_cols else {},
        )
    else:
        st.info("No channels match the current filters.")

    with st.expander("Adjust score weights"):
        w = cfg["score_weights"]
        w_reach = st.slider("Reach", 0.0, 1.0, w["reach"], 0.05, key="w_reach")
        w_access = st.slider("Access", 0.0, 1.0, w["access"], 0.05, key="w_access")
        w_relevance = st.slider("Relevance", 0.0, 1.0, w["relevance"], 0.05, key="w_rel")
        w_effort = st.slider("Effort", 0.0, 1.0, w["effort"], 0.05, key="w_eff")
        total_w = w_reach + w_access + w_relevance + w_effort
        if abs(total_w - 1.0) > 0.01:
            st.warning(f"Weights sum to {total_w:.2f} — should be 1.0")

    st.divider()
    st.subheader("Channel detail")
    pick_ch = st.selectbox(
        "Select a channel", filtered,
        format_func=lambda r: f"{r['name']}  ({channel_label(r['channel_type'])})",
        key="ch_detail",
    )
    if pick_ch:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(f"**Score:** {pick_ch['score']:.1f} / 100")
            st.markdown(f"**Data label:** {_badge(pick_ch['data_label'])}",
                        unsafe_allow_html=True)
            if pick_ch["contact"]:
                st.markdown(f"**Contact:** {pick_ch['contact']}")
            if pick_ch["source_url"]:
                st.markdown(f"**Source:** {pick_ch['source_url']}")
        with c2:
            try:
                details = json.loads(pick_ch["score_details"]) if pick_ch["score_details"] else {}
            except (json.JSONDecodeError, TypeError):
                details = {}
            if "factors" in details and "reasons" in details:
                for key in ("reach", "access", "relevance", "effort"):
                    val = details["factors"].get(key, 0)
                    reason = details["reasons"].get(key, "")
                    st.markdown(f"**{key.title()}** {val:.2f} — {reason}")
                miss = details.get("missing", [])
                if miss:
                    st.info(f"Missing fields: {', '.join(miss)}")

# ---- Tab 2: Outreach ----

with tab_out:
    pick = st.selectbox(
        "Channel", rows,
        format_func=lambda r: f"{r['name']}  ({r['status']})",
        key="out_pick",
    )
    if pick:
        left, right = st.columns([3, 2])
        with left:
            text = st.text_area("Draft (edit freely)", pick["draft"], height=350)
        with right:
            st.markdown(
                f"**Score** {pick['score']:.1f}  \n"
                f"**Label** {_badge(pick['data_label'])}",
                unsafe_allow_html=True,
            )
            if pick["contact"]:
                st.markdown(f"**To:** {pick['contact']}")
                if pick["source_url"]:
                    st.markdown(f"Found on: {pick['source_url']}")
                with st.expander("Sources for every fact"):
                    st.text(pick.get("draft_sources") or "")

                channel_cfg = cfg["channels"].get(pick["channel_type"], {})
                fmt = channel_cfg.get("format", "email")
                if fmt == "email":
                    subject, _, body = text.partition("\n")
                    link = (
                        f"mailto:{pick['contact']}"
                        f"?subject={quote(subject.removeprefix('Subject: '))}"
                        f"&body={quote(body.strip())}"
                    )
                    st.link_button("Open in my email app", link,
                                   use_container_width=True)
                else:
                    if st.button("Copy to clipboard", use_container_width=True):
                        st.code(text)
            else:
                st.warning("No contact yet — find or enter one first.")

            status = st.selectbox(
                "Status", OUTREACH_STATUSES,
                index=OUTREACH_STATUSES.index(pick["status"])
                if pick["status"] in OUTREACH_STATUSES else 0,
                key="out_status",
            )
            note = st.text_input("Note (optional)", key="out_note")
            if st.button("Save", use_container_width=True, key="out_save"):
                tracker.upsert(key=pick["key"], draft=text)
                if status != pick["status"]:
                    tracker.set_status(pick["key"], status, note=note)
                st.success("Saved")
                st.rerun()

# ---- Tab 3: Experiments ----

with tab_exp:
    exps = [dict(e) for e in tracker.all_experiments()]
    if exps:
        st.dataframe(
            pd.DataFrame(exps)[
                ["id", "channel_type", "name", "start_date",
                 "contacted", "replied", "signed_up", "active",
                 "hours_spent", "data_label"]
            ],
            use_container_width=True, hide_index=True,
        )
    else:
        st.info("No experiments yet. Add one below.")

    with st.form("add_experiment", clear_on_submit=True):
        st.subheader("Add / edit experiment")
        ex_id = st.text_input("ID (leave blank for new)", value="")
        ex_type = st.selectbox(
            "Channel type",
            sorted(cfg["channels"].keys()),
            format_func=channel_label,
            key="ex_type",
        )
        ex_name = st.text_input("Experiment name")
        ex_date = st.date_input("Start date", value=date.today())
        c1, c2, c3, c4 = st.columns(4)
        ex_contacted = c1.number_input("Contacted", min_value=0, value=0)
        ex_replied = c2.number_input("Replied", min_value=0, value=0)
        ex_signedup = c3.number_input("Signed up", min_value=0, value=0)
        ex_active = c4.number_input("Active", min_value=0, value=0)
        ex_hours = st.number_input("Hours spent", min_value=0.0, value=0.0, step=0.5)
        ex_label = st.selectbox("Data label", DATA_LABELS, key="ex_label")
        ex_notes = st.text_input("Notes", key="ex_notes")
        submitted = st.form_submit_button("Save experiment")
        if submitted:
            if not ex_id:
                ex_id = str(uuid.uuid4())[:8]
            tracker.upsert_experiment(
                id=ex_id, channel_type=ex_type, name=ex_name,
                start_date=ex_date.isoformat(), contacted=int(ex_contacted),
                replied=int(ex_replied), signed_up=int(ex_signedup),
                active=int(ex_active), hours_spent=float(ex_hours),
                data_label=ex_label, notes=ex_notes,
            )
            st.success(f"Experiment {ex_id} saved.")
            st.rerun()

# ---- Tab 4: Recommendation ----

with tab_rec:
    result = recommend(tracker, cfg, demo_mode=demo_mode)
    conf = result["confidence"]
    conf_colors = {"low": "#E0921A", "medium": "#4A90D9", "high": "#28a745"}
    st.markdown(
        f"### Recommendation &nbsp; "
        f'<span style="background:{conf_colors.get(conf, "gray")};'
        f'color:#fff;padding:2px 10px;border-radius:4px;font-size:0.85em">'
        f"confidence: {conf}</span>",
        unsafe_allow_html=True,
    )
    st.markdown(result["recommendation"])
    st.caption(result["reasoning"])
    if demo_mode:
        st.info("Demo mode is on — simulated data is included.")
    if result["experiments"]:
        with st.expander("Evidence: experiment rows"):
            st.dataframe(
                pd.DataFrame(result["experiments"]),
                use_container_width=True, hide_index=True,
            )

# ---- Tab 5: Follow-ups ----

with tab_due:
    due = tracker.due(date.today())
    if not due:
        st.write("No follow-ups due today.")
    for r in due:
        r = dict(r)
        c1, c2 = st.columns([4, 1])
        c1.write(
            f"**{r['name']}** <{r['contact']}>, "
            f"follow-up #{r['follow_ups_done'] + 1}, sent {r['sent_on']}"
        )
        if c2.button("Mark done", key=f"fu_{r['key']}"):
            tracker.log_follow_up(r["key"])
            st.rerun()
