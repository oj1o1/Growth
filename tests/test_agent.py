"""Tests for GTM Copilot — keeps the original 7 tests plus the brief's requirements."""
from __future__ import annotations

import json
import os
import sys
from datetime import date
from urllib.parse import urlparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from gtmcopilot.channels import ChannelRecord, load_channels
from gtmcopilot.config import ConfigError, load_config
from gtmcopilot.locate import extract_emails, find_contact, rank_emails
from gtmcopilot.outreach import generate_draft
from gtmcopilot.recommend import recommend
from gtmcopilot.score import rank_records, score_record
from gtmcopilot.tracker import Tracker

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
OFFLINE_SITES = {"www.demo-it.ac.in": "site_a", "example-commerce.edu.in": "site_b"}
CFG_DIR = os.path.join(os.path.dirname(__file__), "..", "configs")


def offline_fetch(url: str) -> str:
    parts = urlparse(url)
    folder = OFFLINE_SITES.get(parts.netloc)
    if not folder:
        raise ConnectionError("offline mode: site not in the demo set")
    page = parts.path.strip("/") or "index.html"
    with open(os.path.join(FIXTURES, folder, page), encoding="utf-8") as f:
        return f.read()


def _cfg():
    return load_config(os.path.join(CFG_DIR, "dhruva.yaml"))


def _run_pipeline(csv_path, cfg, top=None, db_path="pipeline.db"):
    tracker = Tracker(db_path)
    channels = load_channels(csv_path)
    scored = rank_records(channels, cfg, top=top)
    for ch, s in scored:
        contact_email = ch.contact
        contact_page = ch.source_url
        confidence = "none"
        if ch.channel_type == "placement_cell" and ch.url:
            c = find_contact(ch.url, fetch=offline_fetch, check_robots=False, delay=0)
            if c.email:
                contact_email = c.email
                contact_page = c.page
                confidence = c.confidence
                ch.contact = c.email
                ch.source_url = c.page
                ch.data_label = "verified"
        draft, sources = generate_draft(ch, cfg)
        tracker.upsert(
            key=ch.key, id=ch.id, channel_type=ch.channel_type,
            name=ch.name, city=ch.city, state=ch.state, url=ch.url,
            audience_size=ch.audience_size, contact_name=ch.contact_name,
            contact=contact_email, source_url=contact_page,
            data_label=ch.data_label, score=s["score"],
            score_details=json.dumps(s["factors"]),
            confidence=confidence, draft=draft,
            draft_sources="\n".join(sources), status="drafted",
        )
    return tracker


# ---- Original 7 tests (imports and field names updated) ----

def test_finds_tpo_email_and_skips_free_mail():
    c = find_contact("https://www.demo-it.ac.in/", fetch=offline_fetch,
                     check_robots=False, delay=0)
    assert c.email == "tpo@demo-it.ac.in"
    assert c.confidence == "high"


def test_reads_written_out_email():
    assert "placements@example-commerce.edu.in" in extract_emails(
        "<p>placements [at] example-commerce [dot] edu [dot] in</p>")


def test_placement_address_beats_principal():
    ranked = rank_emails({"principal@x.ac.in", "tpo@x.ac.in"},
                         "https://x.ac.in/", ["tpo"])
    assert ranked[0][0] == "tpo@x.ac.in"


def test_bigger_unranked_college_in_phase_one_scores_higher():
    cfg = _cfg()
    big = score_record(ChannelRecord(
        name="A", state="Maharashtra", channel_type="placement_cell",
        audience_size=3000, notes="Engineering"), cfg)
    small = score_record(ChannelRecord(
        name="B", state="Bihar", channel_type="placement_cell",
        audience_size=200, notes="Arts"), cfg)
    assert big["score"] > small["score"]


def test_follow_ups_stop_after_reply(tmp_path):
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert(key="k", name="A", contact="tpo@x.ac.in", status="drafted", score=50)
    t.set_status("k", "sent_manually", today=date(2027, 1, 4))
    assert len(t.due(date(2027, 1, 7))) == 1
    t.log_follow_up("k", today=date(2027, 1, 7))
    assert t.get("k")["next_action_on"] == "2027-01-11"
    t.set_status("k", "replied")
    assert t.due(date(2027, 1, 30)) == []


def test_pipeline_runs_offline(tmp_path):
    csv_path = os.path.join(os.path.dirname(__file__), "..", "data", "sample_colleges.csv")
    cfg = _cfg()
    t = _run_pipeline(csv_path, cfg, top=34, db_path=str(tmp_path / "p.db"))
    f = t.funnel()
    assert f["leads"] == 34 and f["with_contact"] == 2
    row = t.get("demo institute of technology, pune|pune")
    assert "training-placement.html" in row["draft_sources"]


def test_bounce_stops_follow_ups(tmp_path):
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert(key="k", name="A", contact="tpo@x.ac.in", status="drafted", score=50)
    t.set_status("k", "sent_manually", today=date(2027, 1, 4))
    t.set_status("k", "bounced")
    assert t.due(date(2027, 1, 30)) == []


# ---- New tests per the brief ----

def test_config_bad_weights_rejected(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "company:\n  name: x\n  website: https://x.com\n  one_liner: X\n"
        "  offer: X\n  audience: X\n"
        "channels:\n  placement_cell: {enabled: true, format: email}\n"
        "score_weights: {reach: 0.5, access: 0.5, relevance: 0.5, effort: 0.5}\n"
        "recommend:\n  min_contacted: 10\n  min_signups: 5\n",
        encoding="utf-8",
    )
    try:
        load_config(bad)
        assert False, "should have raised"
    except ConfigError as e:
        assert "sum to 1.0" in str(e)


def test_scoring_returns_reasons_and_missing():
    cfg = _cfg()
    result = score_record(ChannelRecord(
        name="Test", channel_type="placement_cell"), cfg)
    assert "reasons" in result and "missing" in result
    assert "audience_size" in result["missing"]
    assert "contact" in result["missing"]
    assert result["reasons"]["reach"] == "size unknown"
    assert result["reasons"]["access"] == "no contact yet"


def test_draft_contains_sourced_facts_and_optout():
    cfg = _cfg()
    record = ChannelRecord(name="Test College", city="Pune",
                           channel_type="placement_cell",
                           data_label="user_entered")
    draft, sources = generate_draft(record, cfg)
    assert "won't write again" in draft or "no thanks" in draft.lower()
    assert len(sources) > 0
    assert any("test college" in s.lower() or "record name" in s.lower()
               for s in sources)
    assert any(cfg["company"]["name"] in s for s in sources)


def test_optout_stops_follow_ups(tmp_path):
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert(key="k", name="A", contact="tpo@x.ac.in", status="drafted", score=50)
    t.set_status("k", "sent_manually", today=date(2027, 1, 4))
    t.set_status("k", "opted_out")
    assert t.due(date(2027, 1, 30)) == []


def test_recommender_not_enough_data(tmp_path):
    cfg = _cfg()
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert_experiment(id="e1", channel_type="placement_cell", name="Test",
                        contacted=5, replied=2, signed_up=1, active=1,
                        hours_spent=2, data_label="user_entered")
    result = recommend(t, cfg)
    assert "not enough data" in result["recommendation"].lower()
    assert result["confidence"] == "low"


def test_recommender_ignores_simulated(tmp_path):
    cfg = _cfg()
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert(key="pc1", name="Test PC", channel_type="placement_cell", score=70)
    t.upsert_experiment(id="e1", channel_type="placement_cell", name="Sim",
                        contacted=50, replied=20, signed_up=15, active=10,
                        hours_spent=5, data_label="simulated")
    off = recommend(t, cfg, demo_mode=False)
    assert off["confidence"] == "low"

    on = recommend(t, cfg, demo_mode=True)
    assert len(on["experiments"]) > 0


def test_recommender_picks_best_channel(tmp_path):
    cfg = _cfg()
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert_experiment(id="e1", channel_type="placement_cell", name="PC batch",
                        contacted=30, replied=10, signed_up=8, active=4,
                        hours_spent=10, data_label="user_entered")
    t.upsert_experiment(id="e2", channel_type="student_club", name="SC batch",
                        contacted=25, replied=15, signed_up=12, active=10,
                        hours_spent=5, data_label="user_entered")
    result = recommend(t, cfg)
    assert "student club" in result["recommendation"].lower()
    assert result["confidence"] in ("medium", "high")


def test_recommender_fallback_no_real_data(tmp_path):
    cfg = _cfg()
    t = Tracker(str(tmp_path / "p.db"))
    t.upsert(key="sim1", name="Sim Channel", channel_type="placement_cell",
             score=70, data_label="simulated")
    result = recommend(t, cfg, demo_mode=False)
    assert "no real data" in result["recommendation"].lower()
    assert result["confidence"] == "low"


def test_tal_config_loads():
    cfg = load_config(os.path.join(CFG_DIR, "tal.yaml"))
    assert cfg["company"]["name"] == "tal"
    assert "placement_cell" in cfg["channels"]
    assert abs(sum(cfg["score_weights"].values()) - 1.0) < 0.01
