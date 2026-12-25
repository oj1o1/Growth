# GTM Copilot

An open-source Python + Streamlit tool that helps one growth operator find acquisition channels for a company, score them, draft outreach for each, track experiments, and recommend the next experiment from real data.

![Screenshot placeholder](screenshot.png)

## Quick start

```bash
pip install -r requirements.txt
streamlit run app.py
```

Or use the CLI:

```bash
python cli.py --config configs/dhruva.yaml run
python cli.py --config configs/dhruva.yaml run --csv my_channels.csv --live --top 10
python cli.py --config configs/dhruva.yaml due
```

## Add a company config

Create a YAML file in `configs/` with this shape:

```yaml
company:
  name: mycompany
  website: https://mycompany.com
  one_liner: What it does in one line
  offer: What you offer the channel
  audience: Who you're trying to reach
sender_role_default: Growth team
markets: [india]
channels:
  placement_cell:   {enabled: true, format: email}
  student_club:     {enabled: true, format: dm}
  online_community: {enabled: true, format: post}
  linkedin_content: {enabled: true, format: post}
  campus_ambassador: {enabled: true, format: dm}
score_weights: {reach: 0.35, access: 0.25, relevance: 0.25, effort: 0.15}
recommend:
  min_contacted: 20
  min_signups: 10
```

Put sample data in `data/mycompany/sample_channels.csv`. The app auto-loads it.

## Data labels

Every record and number carries a label:

- **verified** — found on an official source, with the URL saved
- **user_entered** — entered by a person
- **simulated** — demo only, shown with a red badge

Simulated data never feeds a real recommendation. The recommender ignores simulated rows unless demo mode is on, and then says so.

## Guardrails

- A person reads and approves every message. The tool only opens a draft in your email app or copies it.
- Only official, public addresses are kept; free-mail addresses are dropped.
- Live mode respects robots.txt and waits between pages.
- Every email and DM has an opt-out line; `opted_out` or `bounced` stops all follow-ups.
- Every fact in a draft is listed with its source.
- No paid API is required. Claude polishing is optional (`ANTHROPIC_API_KEY`).
- Personal details come from environment variables only: `GTMC_SENDER_NAME`, `GTMC_SENDER_ROLE`, `GTMC_SENDER_EMAIL`, `GTMC_CONTACT`.

## Deploy to Streamlit Community Cloud

1. Push the `growth` repo to GitHub (public).
2. Go to [share.streamlit.io](https://share.streamlit.io), choose **New app**, then pick the repo, the `main` branch, and `app.py`.
3. Under **Advanced settings**, add secrets:
   - `ANTHROPIC_API_KEY` (optional, for Claude polish)
   - `GTMC_SENDER_NAME`, `GTMC_SENDER_ROLE`, `GTMC_SENDER_EMAIL`, `GTMC_CONTACT`
4. Click **Deploy**.

## Tests

```bash
python -m pytest tests -v
```

15 tests covering config validation, scoring, outreach, follow-ups, the recommender, and config reusability.
