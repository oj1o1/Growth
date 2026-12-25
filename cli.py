"""Command line for GTM Copilot.

Examples
  python cli.py run --config configs/dhruva.yaml
  python cli.py run --config configs/dhruva.yaml --csv data/dhruva/sample_channels.csv --top 10
  python cli.py due --config configs/dhruva.yaml
"""
from __future__ import annotations

import argparse
import json
import os
from urllib.parse import urlparse

from gtmcopilot.channels import load_channels
from gtmcopilot.config import load_config
from gtmcopilot.locate import find_contact
from gtmcopilot.outreach import generate_draft
from gtmcopilot.score import rank_records
from gtmcopilot.tracker import Tracker

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "fixtures")
OFFLINE_SITES = {"www.demo-it.ac.in": "site_a", "example-commerce.edu.in": "site_b"}


def offline_fetch(url: str) -> str:
    parts = urlparse(url)
    folder = OFFLINE_SITES.get(parts.netloc)
    if not folder:
        raise ConnectionError("offline mode: site not in the demo set")
    page = parts.path.strip("/") or "index.html"
    with open(os.path.join(FIXTURES, folder, page), encoding="utf-8") as f:
        return f.read()


def run_cmd(args):
    cfg = load_config(args.config)
    company = cfg["company"]["name"]
    csv_path = args.csv or os.path.join("data", company, "sample_channels.csv")
    db_path = args.db or f"{company}.db"
    tracker = Tracker(db_path)

    channels = load_channels(csv_path)
    print(f"Find:   {len(channels)} channels loaded from {os.path.basename(csv_path)}")
    scored = rank_records(channels, cfg, top=args.top)
    print(f"Score:  kept the top {len(scored)}")

    fetch = find_contact.__wrapped__ if hasattr(find_contact, "__wrapped__") else None
    for ch, s in scored:
        contact_email = ch.contact
        contact_page = ch.source_url
        confidence = "none"
        if ch.channel_type == "placement_cell" and ch.url:
            if args.live:
                from gtmcopilot.locate import http_fetch
                c = find_contact(ch.url, fetch=http_fetch, check_robots=True, delay=1.0)
            else:
                c = find_contact(ch.url, fetch=offline_fetch, check_robots=False, delay=0)
            if c.email:
                contact_email = c.email
                contact_page = c.page
                confidence = c.confidence
                ch.contact = c.email
                ch.source_url = c.page
                ch.data_label = "verified"
        draft, sources = generate_draft(ch, cfg, use_llm=args.llm)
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
        mark = contact_email or f"no contact ({ch.notes[:40]})"
        print(f"  {ch.name[:46]:<46} score {s['score']:>5.1f}  {mark}")

    f = tracker.funnel()
    print(f"Draft:  {f['leads']} drafts ready, {f['with_contact']} with a contact")
    print("Track:  approve drafts in the app; follow-ups on day 3 and day 7")


def main():
    p = argparse.ArgumentParser(description="GTM Copilot CLI")
    p.add_argument("--config", default="configs/dhruva.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run")
    r.add_argument("--csv", default=None)
    r.add_argument("--top", type=int, default=20)
    r.add_argument("--live", action="store_true")
    r.add_argument("--llm", action="store_true")
    r.add_argument("--db", default=None)

    d = sub.add_parser("due")
    d.add_argument("--db", default=None)

    for name in ("approved", "sent_manually", "replied", "bounced", "opted_out", "declined"):
        s = sub.add_parser(name)
        s.add_argument("key")
        s.add_argument("--db", default=None)

    a = p.parse_args()

    if a.cmd == "run":
        run_cmd(a)
    elif a.cmd == "due":
        cfg = load_config(a.config)
        db_path = a.db or f"{cfg['company']['name']}.db"
        rows = Tracker(db_path).due()
        print(f"{len(rows)} follow-ups due")
        for row in rows:
            print(f"- {row['name']} <{row['contact']}> follow-up #{row['follow_ups_done'] + 1}")
    else:
        cfg = load_config(a.config)
        db_path = a.db or f"{cfg['company']['name']}.db"
        Tracker(db_path).set_status(a.key, a.cmd)
        print(f"{a.key}: {a.cmd}")


if __name__ == "__main__":
    main()
