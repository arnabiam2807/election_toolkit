"""
Form20Parser: parses Form 20 booth-level vote PDFs from state CEO websites.

WHAT THIS PROVIDES:
    - Booth-by-booth vote totals per candidate for one Assembly Constituency.
    - Standard ECI Form 20 has rows = polling stations (booths), columns =
      candidates. Total per candidate, total per booth, plus rejected/postal.

WHAT THIS DOES NOT PROVIDE:
    - Polling station -> location mapping. Form 20 lists "PS No. 1" etc, not
      the GPS / address. To map booths to localities you need a separate
      polling-station list from the state CEO.
    - Form 20 across all ACs in one file. Each AC publishes its own PDF.

FORMAT VARIATION:
    State CEOs publish Form 20 in different layouts. Common variations:
    - West Bengal: scanned image PDFs (need OCR) for older years; text-PDF
      from 2021 onwards.
    - Tamil Nadu: text-PDF, 4-column layout per page.
    - Kerala: text-PDF, single page per AC sometimes.

    This parser handles the "modern text-PDF" form. For OCR'd image PDFs
    you would first run them through tesseract before this parser.

USAGE:
    from eci_analyzer.fetchers.form20_parser import parse_form20

    booth_df = parse_form20("WB-AC-150-Form20.pdf")
    # booth_df columns: ac_no, ps_no, ps_name, candidate, votes
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


# Form 20 row regex — match a polling station row.
# Format example (post-2019 standard):
#   1     POLLING STATION NAME    234   12   45   67   ...   358
#   ^psno ^name                   ^vote tallies per candidate    ^total
PS_ROW_RE = re.compile(
    r"^\s*(\d{1,4})\s+"          # PS no
    r"(.{2,80}?)\s+"              # PS name (non-greedy)
    r"((?:\d+\s+){2,30})"         # 2-30 candidate vote columns
    r"\s*$",
    re.MULTILINE,
)

CANDIDATE_HEADER_RE = re.compile(
    r"^\s*(?:NAME OF CANDIDATES?|CANDIDATES?)[\s:]*\n"
    r"((?:.+\n){1,30}?)\s*\n",
    re.IGNORECASE | re.MULTILINE,
)


def parse_form20(
    pdf_path: str | Path,
    ac_no: int | None = None,
    candidate_names: list[str] | None = None,
) -> pd.DataFrame:
    """Parse one Form 20 PDF into a long-format booth × candidate DataFrame.

    Args:
        pdf_path: Path to Form 20 PDF (must be text-extractable, not scanned).
        ac_no: Optional AC number override. If None, parser tries to detect from
               text (e.g. "AC No. 150" header).
        candidate_names: Optional list of candidate names IN ORDER (matching
               column positions in Form 20). If None, columns will be named
               "candidate_1", "candidate_2", etc. — you'd need to map these
               manually using the AC's results.csv.

    Returns:
        DataFrame with columns: ac_no, ps_no, ps_name, candidate, votes
        (one row per booth × candidate combination).

    Raises:
        FileNotFoundError if pdf_path doesn't exist.
        ImportError if pdfplumber not installed.
        ValueError if no booth rows could be parsed.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(pdf_path)

    if pdf_path.suffix == ".txt":
        # Pre-extracted text (for testing)
        text = pdf_path.read_text()
    else:
        try:
            import pdfplumber
        except ImportError:
            raise ImportError("pdfplumber required: pip install pdfplumber")
        with pdfplumber.open(pdf_path) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)

    # Detect AC number if not given
    if ac_no is None:
        m = re.search(r"(?:A\.?C\.?|Assembly Constituency).*?No\.?\s*(\d+)",
                      text, re.IGNORECASE)
        if m:
            ac_no = int(m.group(1))
        else:
            ac_no = 0  # fallback

    rows = []
    for m in PS_ROW_RE.finditer(text):
        ps_no = int(m.group(1))
        ps_name = m.group(2).strip()
        vote_str = m.group(3)
        votes = [int(v) for v in vote_str.split()]
        # Skip rows that look like totals
        if "TOTAL" in ps_name.upper() or "GRAND" in ps_name.upper():
            continue
        # Skip rows where the name is mostly digits (probably a header)
        if re.fullmatch(r"[\d\s.,()]+", ps_name):
            continue
        # Skip rows with only 1 candidate (probably parsing artifact)
        if len(votes) < 2:
            continue

        for cand_idx, v in enumerate(votes):
            if candidate_names and cand_idx < len(candidate_names):
                cand = candidate_names[cand_idx]
            else:
                cand = f"candidate_{cand_idx + 1}"
            rows.append({
                "ac_no": ac_no,
                "ps_no": ps_no,
                "ps_name": ps_name,
                "candidate": cand,
                "votes": v,
            })

    if not rows:
        raise ValueError(
            f"No polling-station rows parsed from {pdf_path}. "
            "PDF may be scanned (needs OCR) or use a non-standard layout."
        )

    return pd.DataFrame(rows)


def aggregate_booth_to_seat(booth_df: pd.DataFrame) -> pd.DataFrame:
    """Sum booth-level votes back to AC-level totals per candidate.

    Useful as a sanity check — aggregated booth totals should match the
    candidate's total in results.csv.
    """
    return (
        booth_df.groupby(["ac_no", "candidate"])["votes"]
        .sum()
        .reset_index()
        .sort_values(["ac_no", "votes"], ascending=[True, False])
    )


def winning_party_per_booth(booth_df: pd.DataFrame,
                              candidate_to_party: dict[str, str]) -> pd.DataFrame:
    """Per booth, find the winning candidate and their party.

    Returns DataFrame with columns: ac_no, ps_no, ps_name, winning_candidate,
    winning_party, winning_votes, total_votes, margin, margin_pct.
    """
    rows = []
    for (ac_no, ps_no), group in booth_df.groupby(["ac_no", "ps_no"]):
        ps_name = group["ps_name"].iloc[0]
        sorted_g = group.sort_values("votes", ascending=False)
        if len(sorted_g) < 2:
            continue
        winner = sorted_g.iloc[0]
        runner = sorted_g.iloc[1]
        total = group["votes"].sum()
        margin = int(winner["votes"] - runner["votes"])
        rows.append({
            "ac_no": ac_no,
            "ps_no": ps_no,
            "ps_name": ps_name,
            "winning_candidate": winner["candidate"],
            "winning_party": candidate_to_party.get(winner["candidate"], "—"),
            "winning_votes": int(winner["votes"]),
            "total_votes": int(total),
            "margin": margin,
            "margin_pct": round(margin / total * 100, 2) if total else 0,
        })
    return pd.DataFrame(rows)
