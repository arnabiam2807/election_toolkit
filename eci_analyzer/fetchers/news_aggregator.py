"""
NewsAggregator: pulls headlines from public RSS feeds.

What this does:
    - Fetches news headlines from public RSS feeds for major Indian outlets
      that cover state politics
    - Filters by state name keywords
    - Returns a chronologically-sorted list of (date, source, headline, url)
    - NO sentiment analysis, NO opinion summarization — just headline aggregation
      so you can quickly see what's been written about a state recently.

What this does NOT do:
    - "Public mood" measurement (impossible to do reliably from headlines)
    - Sentiment scoring (notoriously unreliable for political content,
      especially across English/Bengali/Hindi)
    - Opinion or editorial classification

Limitations:
    - RSS feeds change without notice. Some outlets block scrapers.
    - State filtering is keyword-based — a story about Bengal cricket might
      slip in. The headline list is for browsing, not measurement.

Usage:
    from eci_analyzer.fetchers.news_aggregator import NewsAggregator

    agg = NewsAggregator()
    items = agg.fetch_for_state("West Bengal", limit=30)
    for item in items:
        print(item["date"], item["source"], item["title"])
"""
from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


# Public RSS feeds for outlets that frequently cover Indian state politics.
# Add or remove as needed. Reliability varies — some go offline, some change format.
DEFAULT_FEEDS = [
    ("The Hindu — National",       "https://www.thehindu.com/news/national/feeder/default.rss"),
    ("Indian Express — Politics",  "https://indianexpress.com/section/political-pulse/feed/"),
    ("Scroll.in",                  "https://feeds.feedburner.com/ScrollinArticles.rss"),
    ("The Wire",                   "https://thewire.in/rss"),
    ("The Print",                  "https://theprint.in/feed/"),
    ("Frontline",                  "https://frontline.thehindu.com/feeder/default.rss"),
]


# State name -> additional keywords to match (covers abbreviations, district names)
STATE_KEYWORDS = {
    "West Bengal":     ["bengal", "kolkata", "mamata", "tmc", "trinamool", "wb"],
    "Tamil Nadu":      ["tamil nadu", "chennai", "dmk", "aiadmk", "stalin"],
    "Kerala":          ["kerala", "thiruvananthapuram", "ldf", "udf", "vijayan"],
    "Karnataka":       ["karnataka", "bengaluru", "bangalore", "siddaramaiah"],
    "Maharashtra":     ["maharashtra", "mumbai", "shiv sena", "fadnavis"],
    "Uttar Pradesh":   ["uttar pradesh", "lucknow", "yogi", "samajwadi", "bsp"],
    "Bihar":           ["bihar", "patna", "nitish", "rjd", "tejashwi"],
    "Punjab":          ["punjab", "chandigarh", "shiromani", "bhagwant mann"],
    "Gujarat":         ["gujarat", "ahmedabad", "modi", "bhupendra patel"],
    "Delhi":           ["delhi", "kejriwal", "aap"],
    "Andhra Pradesh":  ["andhra", "amaravati", "ysrcp", "chandrababu", "jagan"],
    "Telangana":       ["telangana", "hyderabad", "kcr", "brs", "revanth"],
    "Odisha":          ["odisha", "bhubaneswar", "naveen", "bjd"],
}


@dataclass
class NewsItem:
    date: datetime
    source: str
    title: str
    url: str
    summary: str = ""


def _parse_rss_date(s: str) -> datetime | None:
    """Best-effort date parse for RSS pubDate strings."""
    if not s:
        return None
    fmts = [
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S GMT",
        "%a, %d %b %Y %H:%M:%S +0000",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
    ]
    for fmt in fmts:
        try:
            return datetime.strptime(s.strip(), fmt)
        except ValueError:
            continue
    return None


def _strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


def _fetch_url(url: str, timeout: int = 15) -> bytes | None:
    """Fetch a URL with a desktop-browser user agent."""
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; eci-analyzer/1.0; news-aggregator)",
    })
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.read()
    except (URLError, TimeoutError, ConnectionError) as e:
        logger.warning(f"Could not fetch {url}: {e}")
        return None
    except Exception as e:
        logger.warning(f"Unexpected error fetching {url}: {e}")
        return None


def _parse_feed(xml_bytes: bytes, source: str) -> list[NewsItem]:
    """Parse an RSS or Atom feed into NewsItem rows."""
    items: list[NewsItem] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        logger.warning(f"Bad XML from {source}: {e}")
        return items

    # RSS 2.0: <channel><item><title/><link/><pubDate/>
    for item in root.iter("item"):
        title = _strip_html((item.findtext("title") or ""))
        link = (item.findtext("link") or "").strip()
        date_s = item.findtext("pubDate") or ""
        summary = _strip_html((item.findtext("description") or ""))[:240]
        date = _parse_rss_date(date_s) or datetime.now()
        if title and link:
            items.append(NewsItem(date=date, source=source,
                                   title=title, url=link, summary=summary))

    # Atom: <entry><title/><link href=.../><updated/>
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.iter("{http://www.w3.org/2005/Atom}entry"):
        title = _strip_html(entry.findtext("atom:title", default="", namespaces=ns))
        link_el = entry.find("atom:link", ns)
        link = link_el.get("href", "") if link_el is not None else ""
        date_s = entry.findtext("atom:updated", default="", namespaces=ns) \
              or entry.findtext("atom:published", default="", namespaces=ns)
        date = _parse_rss_date(date_s) or datetime.now()
        summary = _strip_html(entry.findtext("atom:summary", default="", namespaces=ns))[:240]
        if title and link:
            items.append(NewsItem(date=date, source=source,
                                   title=title, url=link, summary=summary))

    return items


class NewsAggregator:
    """Pulls and filters news headlines for a given state."""

    def __init__(self, feeds: list[tuple[str, str]] | None = None,
                 cache_dir: str | Path = "news_cache"):
        self.feeds = feeds or DEFAULT_FEEDS
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_all(self) -> list[NewsItem]:
        """Pull headlines from all configured feeds."""
        all_items: list[NewsItem] = []
        for source, url in self.feeds:
            data = _fetch_url(url)
            if data is None:
                continue
            items = _parse_feed(data, source)
            logger.info(f"  {source}: {len(items)} headlines")
            all_items.extend(items)
        return all_items

    def fetch_for_state(self, state: str, limit: int = 50) -> list[dict]:
        """Fetch and filter headlines mentioning the given state."""
        keywords = [state.lower()] + STATE_KEYWORDS.get(state, [])
        keyword_re = re.compile("|".join(re.escape(k) for k in keywords),
                                 re.IGNORECASE)

        all_items = self.fetch_all()
        matched = [
            i for i in all_items
            if keyword_re.search(i.title) or keyword_re.search(i.summary)
        ]
        matched.sort(key=lambda i: i.date, reverse=True)
        return [
            {
                "date": i.date.strftime("%Y-%m-%d"),
                "source": i.source,
                "title": i.title,
                "url": i.url,
                "summary": i.summary,
            }
            for i in matched[:limit]
        ]
