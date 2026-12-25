"""Recommender: "What should I do next?" based on experiment data."""
from __future__ import annotations

from .channels import channel_label
from .tracker import Tracker

_REAL_LABELS = ("verified", "user_entered")


def _cap(text: str) -> str:
    return text[0].upper() + text[1:] if text else text


def recommend(
    tracker: Tracker, config: dict, demo_mode: bool = False,
) -> dict:
    min_contacted = config["recommend"]["min_contacted"]
    min_signups = config["recommend"]["min_signups"]

    experiments = [dict(r) for r in tracker.all_experiments()]

    if not demo_mode:
        experiments = [
            e for e in experiments if e["data_label"] in _REAL_LABELS
        ]

    demo_note = "\n\nBased on simulated sample data." if demo_mode else ""

    if not experiments:
        records = [dict(r) for r in tracker.all_records()]
        if not demo_mode:
            records = [r for r in records if r["data_label"] in _REAL_LABELS]
        if records:
            top = records[0]
            return {
                "recommendation": (
                    f"Start testing {channel_label(top['channel_type'])} "
                    f"\u2014 {top['name']} scores highest at "
                    f"{top['score']:.0f}.{demo_note}"
                ),
                "reasoning": (
                    "No experiments yet. Begin with the highest-scored "
                    "channel to establish a baseline."
                ),
                "confidence": "low",
                "experiments": [],
            }
        if demo_mode:
            return {
                "recommendation": (
                    "Add channel records and run experiments to get "
                    "a recommendation." + demo_note
                ),
                "reasoning": "No data to work with.",
                "confidence": "low",
                "experiments": [],
            }
        return {
            "recommendation": (
                "No real data yet. Add a verified or user-entered "
                "channel, or turn on demo mode to explore with "
                "sample data."
            ),
            "reasoning": "No verified or user-entered records found.",
            "confidence": "low",
            "experiments": [],
        }

    by_type: dict[str, dict] = {}
    for exp in experiments:
        ct = exp["channel_type"]
        if ct not in by_type:
            by_type[ct] = {
                "contacted": 0, "replied": 0, "signed_up": 0,
                "active": 0, "hours_spent": 0.0, "rows": [],
            }
        by_type[ct]["contacted"] += exp["contacted"]
        by_type[ct]["replied"] += exp["replied"]
        by_type[ct]["signed_up"] += exp["signed_up"]
        by_type[ct]["active"] += exp["active"]
        by_type[ct]["hours_spent"] += exp["hours_spent"]
        by_type[ct]["rows"].append(exp)

    total_contacted = sum(d["contacted"] for d in by_type.values())

    if total_contacted < min_contacted:
        gap = min_contacted - total_contacted
        best_ct = max(by_type, key=lambda ct: by_type[ct]["contacted"])
        return {
            "recommendation": (
                f"Not enough data yet: contact {gap} more "
                f"{channel_label(best_ct)} before comparing "
                f"channels.{demo_note}"
            ),
            "reasoning": (
                f"Need at least {min_contacted} contacted across all "
                f"channels (currently {total_contacted})."
            ),
            "confidence": "low",
            "experiments": experiments,
        }

    with_aph: dict[str, dict] = {}
    for ct, data in by_type.items():
        entry: dict = {
            "channel_type": ct,
            "contacted": data["contacted"],
            "replied": data["replied"],
            "signed_up": data["signed_up"],
            "active": data["active"],
            "hours_spent": data["hours_spent"],
        }
        if data["contacted"] >= min_contacted:
            entry["reply_rate"] = data["replied"] / data["contacted"]
        if data["signed_up"] >= min_signups:
            entry["activation_rate"] = (
                data["active"] / data["signed_up"]
                if data["signed_up"] > 0 else 0
            )
        if data["hours_spent"] > 0:
            entry["active_per_hour"] = data["active"] / data["hours_spent"]
            with_aph[ct] = entry

    if not with_aph:
        return {
            "recommendation": (
                "Track hours spent on each channel to compare "
                "efficiency." + demo_note
            ),
            "reasoning": "No channel has hours_spent recorded yet.",
            "confidence": "low",
            "experiments": experiments,
        }

    ranked = sorted(
        with_aph.items(),
        key=lambda x: x[1]["active_per_hour"],
        reverse=True,
    )
    best_ct, best = ranked[0]

    best_data = by_type[best_ct]
    ratio = best_data["contacted"] / min_contacted
    if ratio < 1:
        confidence = "low"
    elif ratio <= 2:
        confidence = "medium"
    else:
        confidence = "high"

    best_name = channel_label(best_ct)
    parts = [
        f"{_cap(best_name)} bring {best['active_per_hour']:.1f} "
        f"active users per hour."
    ]
    if len(ranked) > 1:
        runner_ct, runner = ranked[1]
        parts.append(
            f"Runner-up: {channel_label(runner_ct)} at "
            f"{runner['active_per_hour']:.1f}."
        )
    parts.append(
        f"Run more {best_name} experiments this week and "
        f"track activation.{demo_note}"
    )

    return {
        "recommendation": " ".join(parts),
        "reasoning": (
            f"Compared {len(by_type)} channel type(s) by active users "
            f"per hour."
        ),
        "confidence": confidence,
        "experiments": experiments,
    }
