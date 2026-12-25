"""Per-channel outreach templates with source tracking and optional Claude polish."""
from __future__ import annotations

import os
from .channels import ChannelRecord

OUTREACH_STATUSES = [
    "new", "drafted", "approved", "sent_manually",
    "replied", "bounced", "opted_out", "declined",
]

EMAIL_TEMPLATE = """Subject: {offer_short} for {short_name}'s students

Dear {greeting},

I'm reaching out from {company} ({website}), {one_liner_lower}.

We'd like to offer {short_name}:

{offer}

It takes one session, online or on campus{city_line}. Would a short call next week work to see if this fits?

Warm regards,
{sender_name}
{sender_role}
{sender_email}

If you'd prefer not to hear from us again, just reply "no thanks" and we won't write again."""

DM_TEMPLATE = """Hi{greeting}! I'm {sender_name} from {company} ({website}) \u2014 {one_liner_lower}. We'd love to partner with {short_name}{city_line}. {offer_short} Interested in a quick chat? Reply "stop" if you'd prefer not to hear from us."""

POST_TEMPLATE = """Figuring out your next move? Here are three things that actually help.

1. Know where you stand \u2014 compare your profile to the roles you want, not just the ones everyone applies for.
2. Look for fit, not fame \u2014 the right opportunity is often not the most obvious one.
3. Get real input \u2014 one conversation with someone in your target role beats a hundred job posts.

{company} ({website}) helps {audience_lower} do exactly this \u2014 {one_liner_lower}. Right now we are offering {offer_lower}, no cost, no strings.

Worth a look: {website}

---
Hi{admin_greeting}! I'm {sender_name} from {company}. Would it be okay to share this with the community? Happy to remove it if it doesn't fit."""


def _short(name: str) -> str:
    return name.split(",")[0].strip()


def _sender(config: dict) -> dict[str, str]:
    return {
        "name": os.environ.get("GTMC_SENDER_NAME", "[your name]"),
        "role": os.environ.get(
            "GTMC_SENDER_ROLE",
            config.get("sender_role_default", "Growth team"),
        ),
        "email": os.environ.get("GTMC_SENDER_EMAIL", "[your email]"),
    }


def _build_sources(record: ChannelRecord, config: dict) -> list[str]:
    cfg_name = config["company"]["name"]
    sources = [
        f"company name, website, offer, audience: configs/{cfg_name}.yaml",
    ]
    label_tag = f" ({record.data_label})" if record.data_label else ""
    sources.append(f"record name, city: data source{label_tag}")
    if record.contact and record.source_url:
        sources.append(
            f"contact {record.contact}: {record.source_url} ({record.data_label})"
        )
    elif record.contact:
        sources.append(f"contact {record.contact}: {record.data_label}")
    return sources


def generate_draft(
    record: ChannelRecord, config: dict, use_llm: bool = False,
) -> tuple[str, list[str]]:
    channel_cfg = config["channels"].get(record.channel_type, {})
    fmt = channel_cfg.get("format", "email")
    sender = _sender(config)
    company = config["company"]
    short_name = _short(record.name)
    city_line = f" in {record.city}" if record.city else ""

    fields = dict(
        company=company["name"],
        website=company["website"],
        one_liner=company["one_liner"],
        one_liner_lower=company["one_liner"][0].lower() + company["one_liner"][1:],
        offer=company["offer"],
        offer_short=company["offer"].split(".")[0],
        short_name=short_name,
        city_line=city_line,
        sender_name=sender["name"],
        sender_role=sender["role"],
        sender_email=sender["email"],
    )

    if fmt == "email":
        greeting = record.contact_name or "Training and Placement Officer"
        draft = EMAIL_TEMPLATE.format(greeting=greeting, **fields)
    elif fmt == "dm":
        greeting = f" {record.contact_name}" if record.contact_name else ""
        draft = DM_TEMPLATE.format(greeting=greeting, **fields)
    else:
        audience_raw = company["audience"]
        admin_greeting = f" {record.contact_name}" if record.contact_name else ""
        draft = POST_TEMPLATE.format(
            audience_lower=audience_raw[0].lower() + audience_raw[1:],
            offer_lower=company["offer"][0].lower() + company["offer"][1:],
            admin_greeting=admin_greeting,
            **fields,
        )

    sources = _build_sources(record, config)

    if use_llm and os.environ.get("ANTHROPIC_API_KEY"):
        try:
            draft = _llm_polish(draft)
        except Exception:
            pass

    return draft, sources


def _llm_polish(draft: str, model: str = "claude-haiku-4-5") -> str:
    import anthropic

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=model,
        max_tokens=900,
        messages=[
            {
                "role": "user",
                "content": (
                    "Rewrite this outreach message so it reads warm, respectful "
                    "and concise. Keep every fact, any privacy sentence and the "
                    "opt-out line. Do not add any claim, number or promise that "
                    "is not already there. Return only the message.\n\n" + draft
                ),
            }
        ],
    )
    return msg.content[0].text.strip()
