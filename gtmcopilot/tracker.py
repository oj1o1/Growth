"""SQLite tracker for channel records, drafts, statuses, and experiments."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

STATUSES = [
    "new", "drafted", "approved", "sent_manually",
    "replied", "bounced", "opted_out", "declined",
]
FOLLOW_UPS = [3, 7]


class Tracker:
    def __init__(self, path: str = "pipeline.db"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS records (
            key TEXT PRIMARY KEY,
            id TEXT DEFAULT '',
            channel_type TEXT DEFAULT '',
            name TEXT DEFAULT '',
            city TEXT DEFAULT '',
            state TEXT DEFAULT '',
            url TEXT DEFAULT '',
            audience_size INTEGER DEFAULT 0,
            contact_name TEXT DEFAULT '',
            contact TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            data_label TEXT DEFAULT 'user_entered',
            score REAL DEFAULT 0,
            score_details TEXT DEFAULT '',
            confidence TEXT DEFAULT 'none',
            draft TEXT DEFAULT '',
            draft_sources TEXT DEFAULT '',
            status TEXT DEFAULT 'new',
            sent_on TEXT,
            follow_ups_done INTEGER DEFAULT 0,
            next_action_on TEXT,
            notes TEXT DEFAULT '')""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS experiments (
            id TEXT PRIMARY KEY,
            channel_type TEXT DEFAULT '',
            name TEXT DEFAULT '',
            start_date TEXT DEFAULT '',
            contacted INTEGER DEFAULT 0,
            replied INTEGER DEFAULT 0,
            signed_up INTEGER DEFAULT 0,
            active INTEGER DEFAULT 0,
            hours_spent REAL DEFAULT 0,
            data_label TEXT DEFAULT 'user_entered',
            notes TEXT DEFAULT '')""")
        self.db.commit()

    # -- Records --

    def upsert(self, **fields):
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        updates = ", ".join(
            f"{k}=excluded.{k}" for k in fields if k != "key"
        )
        self.db.execute(
            f"INSERT INTO records ({cols}) VALUES ({marks}) "
            f"ON CONFLICT(key) DO UPDATE SET {updates}",
            list(fields.values()),
        )
        self.db.commit()

    def set_status(
        self, key: str, status: str,
        today: date | None = None, note: str = "",
    ):
        assert status in STATUSES, status
        today = today or date.today()
        fields: dict = {"status": status}
        if status == "sent_manually":
            fields |= {
                "sent_on": today.isoformat(),
                "follow_ups_done": 0,
                "next_action_on": (
                    today + timedelta(days=FOLLOW_UPS[0])
                ).isoformat(),
            }
        if status in ("replied", "bounced", "opted_out", "declined"):
            fields["next_action_on"] = None
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(
            f"UPDATE records SET {sets}, notes = notes || ? WHERE key=?",
            [
                *fields.values(),
                f"\n{today}: {note}" if note else "",
                key,
            ],
        )
        self.db.commit()

    def log_follow_up(self, key: str, today: date | None = None):
        today = today or date.today()
        row = self.get(key)
        done = row["follow_ups_done"] + 1
        nxt = None
        if done < len(FOLLOW_UPS):
            sent = date.fromisoformat(row["sent_on"])
            nxt = (sent + timedelta(days=FOLLOW_UPS[done])).isoformat()
        self.db.execute(
            "UPDATE records SET follow_ups_done=?, next_action_on=? WHERE key=?",
            (done, nxt, key),
        )
        self.db.commit()

    def due(self, today: date | None = None) -> list[sqlite3.Row]:
        today = (today or date.today()).isoformat()
        return self.db.execute(
            "SELECT * FROM records "
            "WHERE status='sent_manually' AND next_action_on IS NOT NULL "
            "AND next_action_on <= ? ORDER BY next_action_on",
            (today,),
        ).fetchall()

    def get(self, key: str):
        return self.db.execute(
            "SELECT * FROM records WHERE key=?", (key,)
        ).fetchone()

    def all_records(self) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM records ORDER BY score DESC"
        ).fetchall()

    def funnel(self) -> dict:
        counts = dict(
            self.db.execute(
                "SELECT status, COUNT(*) FROM records GROUP BY status"
            ).fetchall()
        )
        reached = [
            "sent_manually", "replied", "bounced", "opted_out", "declined",
        ]
        return {
            "leads": sum(counts.values()),
            "with_contact": self.db.execute(
                "SELECT COUNT(*) FROM records WHERE contact <> ''"
            ).fetchone()[0],
            "approved_or_sent": sum(
                counts.get(s, 0) for s in ["approved", *reached]
            ),
            "sent": sum(counts.get(s, 0) for s in reached),
            "replied": counts.get("replied", 0),
        }

    # -- Experiments --

    def upsert_experiment(self, **fields):
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        updates = ", ".join(
            f"{k}=excluded.{k}" for k in fields if k != "id"
        )
        self.db.execute(
            f"INSERT INTO experiments ({cols}) VALUES ({marks}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}",
            list(fields.values()),
        )
        self.db.commit()

    def get_experiment(self, exp_id: str):
        return self.db.execute(
            "SELECT * FROM experiments WHERE id=?", (exp_id,)
        ).fetchone()

    def all_experiments(self) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM experiments ORDER BY start_date DESC"
        ).fetchall()

    def delete_experiment(self, exp_id: str):
        self.db.execute("DELETE FROM experiments WHERE id=?", (exp_id,))
        self.db.commit()
