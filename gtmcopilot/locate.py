"""Find the placement cell's official email on a website.

How it works:
1. Open the home page (checking robots.txt first).
2. Follow up to 6 links whose text or address mentions placement, training, career, etc.
3. Collect emails from those pages, including written-out ones like "tpo [at] college [dot] edu".
4. Rank them: same domain as the college, and a placement-style address (tpo@, placement@) first.

Only public, official addresses are kept. Personal free-mail addresses are dropped.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from urllib import robotparser

from bs4 import BeautifulSoup

MARKET_KEYWORDS = {
    "india": {
        "page_keywords": ["placement", "training", "tpo", "t&p", "career",
                          "recruit", "corporate"],
        "email_keywords": ["tpo", "placement", "placements", "tnp", "career",
                           "training", "recruit", "cdc"],
    },
    "uae": {
        "page_keywords": ["career", "employability", "internship", "alumni"],
        "email_keywords": ["career", "careers", "employability", "internship"],
    },
    "uk": {
        "page_keywords": ["careers", "employability", "graduate"],
        "email_keywords": ["careers", "employability", "graduate"],
    },
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
OBFUSCATED_RE = re.compile(
    r"([A-Za-z0-9._%+-]+)\s*[\[\(\{]\s*at\s*[\]\)\}]\s*"
    r"([A-Za-z0-9-]+(?:\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*[A-Za-z0-9-]+)+)",
    re.I,
)
FREE_MAIL = {
    "gmail.com", "yahoo.com", "yahoo.co.in", "hotmail.com",
    "outlook.com", "rediffmail.com",
}
USER_AGENT = (
    "gtm-copilot/0.1 (research; contact: "
    f"{os.environ.get('GTMC_CONTACT', 'not set')})"
)


@dataclass
class Contact:
    email: str = ""
    page: str = ""
    confidence: str = "none"
    note: str = ""


def http_fetch(url: str, timeout: int = 10) -> str:
    import requests
    r = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    return r.text


def robots_allows(url: str) -> bool:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https"):
        return True
    rp = robotparser.RobotFileParser()
    rp.set_url(f"{parts.scheme}://{parts.netloc}/robots.txt")
    try:
        rp.read()
    except Exception:
        return True
    return rp.can_fetch(USER_AGENT, url)


def extract_emails(html: str) -> set[str]:
    text = BeautifulSoup(html, "html.parser").get_text(" ")
    found = set(EMAIL_RE.findall(html)) | set(EMAIL_RE.findall(text))
    for user, domain in OBFUSCATED_RE.findall(text):
        domain = re.sub(
            r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", ".", domain, flags=re.I
        )
        found.add(f"{user}@{domain}")
    return {e.strip(".").lower() for e in found}


def candidate_links(
    html: str, base: str, keywords: list[str], limit: int = 6
) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        label = (a.get_text(" ") + " " + a["href"]).lower()
        if any(k in label for k in keywords):
            url = urljoin(base, a["href"])
            if url not in links and not url.startswith("mailto:"):
                links.append(url)
    return links[:limit]


def _domain(url_or_email: str) -> str:
    host = (
        url_or_email.split("@")[-1]
        if "@" in url_or_email
        else urlparse(url_or_email).netloc
    )
    host = host.lower().removeprefix("www.")
    keep = (
        3
        if host.endswith(
            (".ac.in", ".edu.in", ".org.in", ".co.in", ".ac.uk", ".ac.ae")
        )
        else 2
    )
    return ".".join(host.split(".")[-keep:])


def rank_emails(
    emails: set[str], site: str, email_keywords: list[str]
) -> list[tuple[str, int]]:
    site_domain = _domain(site) if site and urlparse(site).netloc else ""
    scored: list[tuple[str, int]] = []
    for e in emails:
        if e.split("@")[-1] in FREE_MAIL:
            continue
        points = 0
        if site_domain and _domain(e) == site_domain:
            points += 2
        if any(k in e.split("@")[0] for k in email_keywords):
            points += 2
        scored.append((e, points))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return scored


def find_contact(
    website: str,
    market: str = "india",
    page_keywords: list[str] | None = None,
    email_keywords: list[str] | None = None,
    fetch=http_fetch,
    check_robots: bool = True,
    delay: float = 1.0,
) -> Contact:
    if not website:
        return Contact(note="no website in the list")
    mk = MARKET_KEYWORDS.get(market, MARKET_KEYWORDS["india"])
    pk = page_keywords or mk["page_keywords"]
    ek = email_keywords or mk["email_keywords"]

    pages: dict[str, str] = {}
    try:
        if check_robots and not robots_allows(website):
            return Contact(note="robots.txt asks bots not to read this site")
        home = fetch(website)
        pages[website] = home
        for link in candidate_links(home, website, pk):
            if check_robots and not robots_allows(link):
                continue
            time.sleep(delay)
            try:
                pages[link] = fetch(link)
            except Exception:
                continue
    except Exception as exc:
        return Contact(note=f"could not open site ({type(exc).__name__})")

    best = None
    for url, html in pages.items():
        for email, points in rank_emails(extract_emails(html), website, ek):
            if best is None or points > best[1]:
                best = (email, points, url)
    if not best:
        return Contact(note=f"no official email found on {len(pages)} pages")
    conf = {4: "high", 2: "medium"}.get(best[1], "low")
    return Contact(
        email=best[0], page=best[2], confidence=conf,
        note=f"checked {len(pages)} pages",
    )
