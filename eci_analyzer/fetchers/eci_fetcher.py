"""
ECIFetcher: Scrapes constituency-level results from results.eci.gov.in.

IMPORTANT NOTES on ECI's site:
- The site is JavaScript-rendered (Angular). Plain `requests` will get an empty shell.
- ECI changes URL structures between elections. The patterns below worked as of
  the 2023 state assemblies and 2024 LS. You may need to inspect Network tab
  in DevTools to find the current AJAX endpoints for any new election.
- ECI publishes per-constituency JSON via internal endpoints like:
    /AcResultGenJune2024/ConstituencywiseS01<NN>.htm
  where S01 = state code, NN = AC number.
- For robust use, prefer TCPDFetcher (cleaned data) and only use this for
  the *latest* election before TCPD has cleaned it.

Usage:
    fetcher = ECIFetcher(state_code="S25", election_year=2023)
    results = fetcher.fetch_constituency_results()
    results.to_csv("wb_2023.csv", index=False)
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# ECI uses these state codes internally (S01..S29 + U-codes for UTs)
STATE_CODES = {
    "Andhra Pradesh": "S01", "Arunachal Pradesh": "S02", "Assam": "S03",
    "Bihar": "S04", "Goa": "S05", "Gujarat": "S06", "Haryana": "S07",
    "Himachal Pradesh": "S08", "Jammu and Kashmir": "S09", "Karnataka": "S10",
    "Kerala": "S11", "Madhya Pradesh": "S12", "Maharashtra": "S13",
    "Manipur": "S14", "Meghalaya": "S15", "Mizoram": "S16", "Nagaland": "S17",
    "Odisha": "S18", "Punjab": "S19", "Rajasthan": "S20", "Sikkim": "S21",
    "Tamil Nadu": "S22", "Tripura": "S23", "Uttar Pradesh": "S24",
    "West Bengal": "S25", "Chhattisgarh": "S26", "Jharkhand": "S27",
    "Uttarakhand": "S28", "Telangana": "S29",
    "Delhi": "U05", "Puducherry": "U06",
}


class ECIFetcher:
    """Scrapes ECI's results portal. Falls back gracefully when structure changes."""

    BASE_URL = "https://results.eci.gov.in"

    def __init__(self, state: str, election_year: int, election_type: str = "AC"):
        if state not in STATE_CODES:
            raise ValueError(f"Unknown state '{state}'. Valid: {list(STATE_CODES)}")
        self.state = state
        self.state_code = STATE_CODES[state]
        self.election_year = election_year
        self.election_type = election_type  # "AC" for assembly, "PC" for parliamentary
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (research-tool; ECI public results)",
            "Accept": "text/html,application/xhtml+xml",
        })

    def _build_constituency_url(self, ac_no: int) -> str:
        """ECI URL pattern as of 2023-2024. May need updating."""
        path = f"AcResult{self.election_year}/Constituencywise{self.state_code}{ac_no:02d}.htm"
        return f"{self.BASE_URL}/{path}"

    def fetch_constituency_results(
        self,
        ac_range: Optional[range] = None,
        delay_seconds: float = 1.0,
    ) -> pd.DataFrame:
        """
        Fetch results for all constituencies.

        Args:
            ac_range: Range of AC numbers (default tries 1..300, stops at first miss).
            delay_seconds: Politeness delay between requests.

        Returns:
            DataFrame with columns: ac_no, ac_name, candidate, party, votes,
            postal_votes, total_votes, vote_share, position
        """
        rows = []
        ac_iter = ac_range or range(1, 301)
        consecutive_misses = 0

        for ac_no in ac_iter:
            try:
                ac_rows = self._fetch_one_constituency(ac_no)
                if not ac_rows:
                    consecutive_misses += 1
                    if consecutive_misses >= 5 and ac_range is None:
                        logger.info(f"5 consecutive misses, assuming end at AC {ac_no}")
                        break
                    continue
                consecutive_misses = 0
                rows.extend(ac_rows)
                logger.info(f"AC {ac_no}: fetched {len(ac_rows)} candidates")
            except Exception as e:
                logger.warning(f"AC {ac_no} failed: {e}")
            time.sleep(delay_seconds)

        if not rows:
            raise RuntimeError(
                "No data fetched. ECI's URL structure likely changed. "
                "Inspect results.eci.gov.in in browser, find the actual constituency "
                "URL pattern, and update _build_constituency_url(). "
                "OR fall back to TCPDFetcher which uses pre-cleaned data."
            )
        return pd.DataFrame(rows)

    def _fetch_one_constituency(self, ac_no: int) -> list[dict]:
        url = self._build_constituency_url(ac_no)
        resp = self.session.get(url, timeout=15)
        if resp.status_code != 200:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        # ECI renders results in a table; structure varies by election year.
        # This is a defensive parser that looks for the standard candidate table.
        ac_name = self._extract_ac_name(soup)
        table = soup.find("table", class_=lambda c: c and "constituency" in c.lower()) \
                or soup.find("table")
        if table is None:
            return []

        rows = []
        for tr in table.find_all("tr")[1:]:  # skip header
            cells = [td.get_text(strip=True) for td in tr.find_all("td")]
            if len(cells) < 4:
                continue
            try:
                rows.append({
                    "state": self.state,
                    "ac_no": ac_no,
                    "ac_name": ac_name,
                    "candidate": cells[0],
                    "party": cells[1],
                    "evm_votes": self._parse_int(cells[2]),
                    "postal_votes": self._parse_int(cells[3]) if len(cells) > 3 else 0,
                    "total_votes": self._parse_int(cells[4]) if len(cells) > 4 else 0,
                    "vote_share": self._parse_float(cells[5]) if len(cells) > 5 else None,
                })
            except (ValueError, IndexError):
                continue
        return rows

    @staticmethod
    def _extract_ac_name(soup: BeautifulSoup) -> str:
        h = soup.find(["h1", "h2", "h3"])
        return h.get_text(strip=True) if h else ""

    @staticmethod
    def _parse_int(s: str) -> int:
        try:
            return int(s.replace(",", "").strip())
        except (ValueError, AttributeError):
            return 0

    @staticmethod
    def _parse_float(s: str) -> float:
        try:
            return float(s.replace("%", "").strip())
        except (ValueError, AttributeError):
            return 0.0

    def fetch_turnout(self) -> pd.DataFrame:
        """Fetch overall turnout per constituency. Stub - implement based on ECI's turnout page."""
        raise NotImplementedError(
            "Turnout endpoint varies by election. Inspect ECI's turnout page "
            "and implement the parser. TCPD typically has this data cleaned."
        )

    def save(self, df: pd.DataFrame, output_dir: Path) -> Path:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / f"{self.state}_{self.election_year}_results.csv"
        df.to_csv(path, index=False)
        return path
