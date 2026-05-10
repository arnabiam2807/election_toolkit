r"""
PostPollFetcher: Loads Lokniti-CSDS post-poll survey data.

WHAT THIS PROVIDES:
  - Lokniti-CSDS publishes detailed survey-findings PDFs after every major
    election (national + state). The PDFs contain *weighted topline* tables:
    party preference, issue salience, demographic breakdowns of the sample,
    and (often) cross-tabs by religion / caste / gender.
  - Anchors are reliable: each table starts with "Q\d:" or a section heading,
    and follows a consistent "Code: Label N (%) Valid(%)" layout.
  - The Hindu publishes the *crosstabs* (e.g. "% of Muslims who voted TMC")
    as charts. Those numbers usually appear in news article tables.

WHAT THIS DOES NOT PROVIDE:
  - Microdata. Lokniti shares the SPSS files with researchers on request,
    not via public download. We work with toplines only.
  - Causal inference. Surveys describe *what* groups did, not *why*.

DATA HANDLING:
  - The fetcher downloads PDFs (cached) and uses pdfplumber to extract text.
  - It parses *party-preference* and *demographic-composition* tables, the
    two most-cited blocks. Other tables can be added as needed.
  - Cross-tab data (religion × party) typically lives later in the doc as
    a separate appendix, formatting varies more — for now we ship a manual
    CSV-loader for crosstabs and a parser stub.

KNOWN PDF URLS (verified May 2026):
  WB Post-Poll 2021:
    https://lokniti.org/media/PDF-upload/1622695848_3736100_download_report.pdf
  Lok Sabha Post-Poll 2024:
    https://lokniti.org/media/PDF-upload/1718435207_67606300_download_report.pdf
  Lok Sabha Pre-Poll 2024:
    https://lokniti.org/media/PDF-upload/1718270418_74355000_download_report.pdf

  Lokniti's site lists more under https://www.lokniti.org/state-election-studies
  and https://www.lokniti.org/national-election-studies
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
import urllib.request

import pandas as pd

logger = logging.getLogger(__name__)


# Known-good PDF URLs by election. Add more as needed.
KNOWN_SURVEYS = {
    ("West Bengal", 2021, "post"): (
        "https://lokniti.org/media/PDF-upload/"
        "1622695848_3736100_download_report.pdf"
    ),
    ("India", 2024, "post"): (
        "https://lokniti.org/media/PDF-upload/"
        "1718435207_67606300_download_report.pdf"
    ),
    ("India", 2024, "pre"): (
        "https://lokniti.org/media/PDF-upload/"
        "1718270418_74355000_download_report.pdf"
    ),
}


class PostPollFetcher:
    """Downloads and parses Lokniti-CSDS post-poll survey PDFs."""

    def __init__(self, cache_dir: str | Path = "survey_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---------- Download ----------
    def fetch(self, state: str, year: int, kind: str = "post") -> Path:
        """Download a known Lokniti PDF; return local path."""
        key = (state, year, kind)
        if key not in KNOWN_SURVEYS:
            raise KeyError(
                f"No known Lokniti URL for {key}. Available: {list(KNOWN_SURVEYS)}. "
                f"Browse https://www.lokniti.org/state-election-studies and "
                f"add the URL to KNOWN_SURVEYS, or use load_local_pdf()."
            )
        url = KNOWN_SURVEYS[key]
        path = self.cache_dir / f"lokniti_{state.replace(' ', '_')}_{year}_{kind}.pdf"
        if path.exists():
            return path
        logger.info(f"Downloading {url} ...")
        req = urllib.request.Request(
            url, headers={"User-Agent": "eci-toolkit/0.1 (research)"}
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            path.write_bytes(resp.read())
        return path

    # ---------- Extract ----------
    @staticmethod
    def extract_text(pdf_path: Path) -> str:
        """Extract full text from PDF. Requires pdfplumber."""
        try:
            import pdfplumber
        except ImportError as e:
            raise RuntimeError(
                "pdfplumber required for PDF parsing. Install: "
                "pip install pdfplumber"
            ) from e
        text = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                t = page.extract_text() or ""
                text.append(t)
        return "\n".join(text)

    # ---------- Parse ----------
    @staticmethod
    def parse_party_preference(text: str) -> pd.DataFrame:
        r"""
        Extract the party-preference question from a Lokniti post-poll PDF.
        Returns rows: code, party, n, pct, valid_pct.

        The block is anchored by a question like "Which party did you vote for?"
        and contains rows of the form:
            001: Indian National Congress  3897  19.8  21.2
            002: Bharatiya Janta Party     6724  34.2  36.6
            995: NOTA                       211  1.1  1.1

        Codes can be 2 or 3 digits. Percentages can have a leading dot
        (e.g., ".5" instead of "0.5") for values under 1%. The first row
        in the block sometimes has a "Valid" prefix word from the column header.
        """
        # Anchor on the question text
        match = re.search(
            r"(?:Which party did you vote for|"
            r"which party or candidate did you vote for|"
            r"So which party.*?did you vote for)"
            r"(.*?)(?:Total\s+\d{4,}|Missing\s+99)",
            text, re.DOTALL | re.IGNORECASE,
        )
        if not match:
            return pd.DataFrame()

        block = match.group(1)
        # Row regex: optional "Valid" word, 2-3 digit code, label, N, pct, optional valid_pct
        row_re = re.compile(
            r"^\s*(?:Valid\s+)?"               # optional 'Valid' header word
            r"(\d{2,3})\s*:\s*"                # code (2 or 3 digits)
            r"(.+?)\s+"                         # label (non-greedy)
            r"(\d{1,5})\s+"                     # N
            r"(\d{1,3}\.\d|\.\d)"               # pct (e.g. "19.8" or ".5")
            r"(?:\s+(\d{1,3}\.\d|\.\d))?\s*$",  # valid_pct (optional)
            re.MULTILINE,
        )
        rows = []
        for m in row_re.finditer(block):
            code, label, n, pct, valid = m.groups()
            rows.append({
                "code": int(code),
                "party": label.strip(),
                "n": int(n),
                "pct": float("0" + pct if pct.startswith(".") else pct),
                "valid_pct": float("0" + valid if valid and valid.startswith(".") else valid)
                              if valid else None,
            })
        return pd.DataFrame(rows)

    @staticmethod
    def parse_demographic_composition(text: str) -> dict[str, pd.DataFrame]:
        """
        Extract the sample demographics: religion (Z9), caste group (Z8),
        and gender (Z2 in Lokniti's standard 2024 schema).

        Returns dict: {'religion': df, 'caste': df, 'gender': df}
        """
        out = {}

        # Gender: Z2 block (typically just 3 rows: Male/Female/Others)
        gender = re.search(
            r"Z2:?\s*Gender(.*?)(?=Z\d+:|Q\d+:|$)",
            text, re.DOTALL | re.IGNORECASE,
        )
        if gender:
            df = PostPollFetcher._parse_coded_table(gender.group(1))
            if not df.empty:
                out["gender"] = df

        # Religion: Z9 / "religion do you belong to"
        relig = re.search(
            r"(?:Z9.*?religion|Which religion do you belong to)"
            r"(.*?)(?=Z\d+:|Q\d+:|$)",
            text, re.DOTALL | re.IGNORECASE,
        )
        if relig:
            df = PostPollFetcher._parse_coded_table(relig.group(1))
            if not df.empty:
                out["religion"] = df

        # Caste: Z8 / "caste group"
        caste = re.search(
            r"(?:Z8.*?caste|caste group do you belong to)"
            r"(.*?)(?=Z\d+:|Q\d+:|$)",
            text, re.DOTALL | re.IGNORECASE,
        )
        if caste:
            df = PostPollFetcher._parse_coded_table(caste.group(1))
            if not df.empty:
                out["caste"] = df

        return out

    @staticmethod
    def _parse_coded_table(block: str) -> pd.DataFrame:
        """Parse a Lokniti-style coded table from a text block.

        Handles 1-3 digit codes (gender uses 1/2/3, religion uses 01/02,
        caste codes go up to 3 digits).
        """
        # Format: "01: Hindu  15737  80.0" or "1: Male 10011 50.9"
        row_re = re.compile(
            r"^\s*(\d{1,3})\s*:\s*"
            r"(.+?)\s+"
            r"(\d{1,6})\s+"
            r"(\d{1,3}\.\d|\.\d)\s*$",
            re.MULTILINE,
        )
        rows = []
        for m in row_re.finditer(block):
            code, label, n, pct = m.groups()
            pct_val = float("0" + pct if pct.startswith(".") else pct)
            rows.append({
                "code": int(code),
                "category": label.strip(),
                "n": int(n),
                "pct": pct_val,
            })
        return pd.DataFrame(rows)

    # ---------- Cross-tab loader ----------
    @staticmethod
    def load_crosstab_csv(path: str | Path) -> pd.DataFrame:
        """
        Load a manually-prepared crosstab CSV (e.g., from a Hindu article).

        Expected schema:
            group_type, group, party, vote_pct
        Example rows:
            religion, Hindu, BJP, 50.0
            religion, Muslim, TMC, 75.0
            caste, SC, BJP, 35.0
        """
        df = pd.read_csv(path)
        required = {"group_type", "group", "party", "vote_pct"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Crosstab CSV missing columns: {missing}")
        return df

    # ---------- Convenience pipeline ----------
    def fetch_and_parse(self, state: str, year: int, kind: str = "post") -> dict:
        """One-shot: download, extract, parse, return everything."""
        path = self.fetch(state, year, kind)
        text = self.extract_text(path)
        return {
            "state": state, "year": year, "kind": kind,
            "pdf_path": str(path),
            "party_preference": self.parse_party_preference(text),
            "demographics": self.parse_demographic_composition(text),
            "raw_text_chars": len(text),
        }
