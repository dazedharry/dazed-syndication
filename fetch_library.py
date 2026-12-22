#!/usr/bin/env python3
"""Build the Dazed syndication library.

Reads the Dazed feed, keeps only articles whose bylines are all on the approved
list in bylines.json, and adds them to a library that never expires.
The category is the first URL segment (/fashion/... = Fashion). Galleries are ignored.
Standard library only.
"""
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).parent
CONFIG = json.loads((ROOT / "bylines.json").read_text())
APPROVED = {n.lower() for n in CONFIG["approved"]}
DATA_DIR = ROOT / "docs" / "data"
USER_AGENT = "Mozilla/5.0 (compatible; DazedSyndication/1.0)"

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "dc": "http://purl.org/dc/elements/1.1/",
    "media": "http://search.yahoo.com/mrss/",
}


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def clean(text, limit=240):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[: limit - 1] + "…" if len(text) > limit else text


def parse_date(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        if re.match(r"\d{4}-\d{2}-\d{2}", raw):  # Atom / ISO
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        else:  # RSS, including the odd trailing " Z"
            dt = parsedate_to_datetime(re.sub(r"\s+Z$", " +0000", raw))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def label_for(slug, labels):
    if slug in labels:
        return labels[slug]
    return slug.replace("-", " ").replace("_", " ").title()


def build_story(title, link, published, author, keywords, summary, image, labels):
    parts = urlsplit((link or "").strip())
    if not parts.netloc or not title or not published:
        return None
    path = parts.path
    if "/gallery/" in path.lower():
        return None  # galleries are ignored
    segments = [p for p in path.split("/") if p]
    slug = segments[0].lower() if segments else "other"
    return {
        "link": f"{parts.scheme}://{parts.netloc}{path}",  # strips utm and other parameters
        "path": path,
        "title": clean(title, 300),
        "published": iso(published),
        "author": author or None,
        "category": slug,
        "category_label": label_for(slug, labels),
        "keywords": keywords,
        "summary": clean(summary),
        "image": image,
    }


def parse_atom(root, labels):
    out = []
    for e in root.findall("atom:entry", NS):
        link = None
        for l in e.findall("atom:link", NS):
            if l.get("rel", "alternate") == "alternate" and l.get("href"):
                link = l.get("href")
                break
        author_el = e.find("atom:author/atom:name", NS)
        author = (author_el.text or "").strip() if author_el is not None else ""
        if author.lower() in ("dazed digital", "dazed", "anOther".lower()):
            author = ""  # house byline, not a person
        content = e.findtext("atom:content", namespaces=NS) or ""
        img = re.search(r'<img[^>]+src="([^"]+)"', content)
        s = build_story(
            e.findtext("atom:title", namespaces=NS),
            link,
            parse_date(e.findtext("atom:published", namespaces=NS) or e.findtext("atom:updated", namespaces=NS)),
            author, [], e.findtext("atom:summary", namespaces=NS),
            img.group(1) if img else None, labels)
        if s:
            out.append(s)
    return out


def parse_rss(root, labels):
    out = []
    for item in root.iter("item"):
        creator = (item.findtext("dc:creator", namespaces=NS) or "").strip()
        kw_raw = item.findtext("media:keywords", namespaces=NS) or ""
        keywords = [k.strip() for k in kw_raw.split(",") if k.strip()]
        thumb = item.find("media:thumbnail", NS)
        s = build_story(
            item.findtext("title"),
            item.findtext("link"),
            parse_date(item.findtext("pubDate")),
            creator, keywords, item.findtext("description"),
            thumb.get("url") if thumb is not None else None, labels)
        if s:
            out.append(s)
    return out


def parse(xml_bytes, labels):
    root = ET.fromstring(xml_bytes)
    if root.tag.endswith("feed"):
        return parse_atom(root, labels)
    return parse_rss(root, labels)


LIBRARY = DATA_DIR / "library.json"


def approved(author):
    """True when every name in the byline is on the approved list."""
    if not author:
        return False
    names = [n.strip() for n in re.split(r",|&|\band\b", author) if n.strip()]
    return bool(names) and all(n.lower() in APPROVED for n in names)


def slim(s, first_seen):
    return {
        "link": s["link"],
        "title": s["title"],
        "standfirst": s["summary"],
        "section": s["category_label"],
        "byline": s["author"],
        "published": s["published"],
        "first_seen": first_seen,
    }


def load_library():
    lib = {}
    for p in (LIBRARY, DATA_DIR / "seed.json"):  # library first, so its first_seen wins
        if p.exists():
            for s in json.loads(p.read_text(encoding="utf-8")).get("articles", []):
                lib.setdefault(s["link"], s)
    return lib


def main():
    now = datetime.now(timezone.utc)
    lib = load_library()
    try:
        items = parse(fetch(CONFIG["feed"]), CONFIG.get("labels", {}))
    except Exception as exc:
        print(f"feed failed: {exc}", file=sys.stderr)
        sys.exit(1)
    new = 0
    for s in items:
        if not approved(s["author"]):
            continue
        old = lib.get(s["link"])
        if not old:
            new += 1
        lib[s["link"]] = slim(s, old["first_seen"] if old else iso(now))
    articles = sorted(lib.values(), key=lambda a: a["published"], reverse=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    body = ",\n".join(json.dumps(a, ensure_ascii=False, separators=(",", ":")) for a in articles)
    LIBRARY.write_text('{"generated_at":"%s","count":%d,"articles":[\n%s\n]}' % (iso(now), len(articles), body), encoding="utf-8")
    print(f"feed {len(items)} items, {new} new approved, {len(articles)} in library.")


if __name__ == "__main__":
    main()
