r"""
LokniltDeepParser: extracts the rich question types from Lokniti-CSDS post-poll PDFs.

The standard CSDS post-poll PDF format covers many more question types than
just party preference. This module parses:

  - Vote choice (Q1a) — actual party vote shares from the survey sample
  - Strategic voting (Q1b) — voted for who they wanted vs to defeat someone
  - When decided (Q1c) — timing of vote decision
  - Most important issue (Q1e) — issue salience with 30+ categories
  - Whose advice mattered (Q1g) — household decision dynamics
  - Campaign engagement (Q2) — rallies, donations, WhatsApp groups
  - Door-to-door contact (Q3) — which parties canvassed
  - Phone/SMS contact (Q4)
  - Preferred CM (Q5) — leader-by-name
  - Party vs candidate priority (Q6)
  - State govt satisfaction (Q7)
  - Past vote recall (Q8) — 2019 LS in WB 2021's case
  - Party loyalty (Q9)
  - Centre govt satisfaction (Q10)
  - Performance scorecards (Q11) — improved/deteriorated on multiple dimensions
  - Minority protection attitude (Q12)
  - Party-best-for (Q13) — multi-dimensional party reputation
  - Mamata-vs-Modi influence (Q14)
  - Corruption perception (Q15)
  - National issue awareness (Q16) — farm laws etc.
  - Leader likeability (Q17)
  - Welfare scheme uptake (Q18) — beneficiary breakdowns

Format conventions across all CSDS post-poll PDFs:
  - Each block starts with "Q<num>" or "<num>:" line
  - Rows: "<2-3 digit code>: <label>  N  pct[ valid_pct]"
  - Or: "<single digit>: <label>  N  pct"
  - Block ends at "Total <N> 100.0" or next "Q<num>"
  - Subscript markers like "a:" "b:" denote sub-questions of the same Q

The schema is INTENTIONALLY identical across all CSDS state surveys, which is
why this parser is reusable for any post-poll PDF in their library.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd


@dataclass
class SurveyQuestion:
    """One parsed question from a Lokniti PDF."""
    qid: str                      # "Q1a", "Q5", "Q11b", etc.
    title: str                    # the question text
    rows: pd.DataFrame            # code, label, n, pct[, valid_pct]
    qtype: str = "single_select"  # single_select | rating | scheme_credit | matrix
    parent: Optional[str] = None  # for sub-questions, the parent qid

    def top_options(self, n: int = 5, by: str = "pct") -> pd.DataFrame:
        """Top-n responses sorted by percentage."""
        col = "valid_pct" if "valid_pct" in self.rows.columns and self.rows["valid_pct"].notna().any() else "pct"
        return self.rows.nlargest(n, col)


@dataclass
class LokniltSurvey:
    """All parsed questions from one Lokniti PDF."""
    state: str
    election: str
    survey_year: int
    sample_size: int
    questions: dict[str, SurveyQuestion] = field(default_factory=dict)

    def get(self, qid: str) -> Optional[SurveyQuestion]:
        return self.questions.get(qid)

    def find(self, pattern: str) -> list[SurveyQuestion]:
        """Find questions whose title matches a regex."""
        return [q for q in self.questions.values()
                if re.search(pattern, q.title, re.IGNORECASE)]


# ----------------------------------------------------------------------
# Core parsing primitives
# ----------------------------------------------------------------------

# A "row line" looks like one of these:
#   "Valid 01: Indian National Congress (INC) 161 3.8 3.9"
#   "1: Yes, Voted 4100 97.1"
#   "01: Mamata Banerjee 1783 42.2"
ROW_RE = re.compile(
    r"^\s*(?:Valid\s+)?"
    r"(\d{1,3})\s*:\s*"          # code
    r"(.+?)\s+"                   # label (non-greedy)
    r"(\d{1,5}(?:,\d{3})*)\s+"    # N (handles 1,234 format too)
    r"(\d{1,3}\.\d|\.\d)"         # pct
    r"(?:\s+(\d{1,3}\.\d|\.\d))?" # optional valid_pct
    r"\s*$",
    re.MULTILINE,
)


def _parse_pct(s: str) -> float:
    return float("0" + s if s.startswith(".") else s)


def _parse_int(s: str) -> int:
    return int(s.replace(",", ""))


def _parse_block(text: str) -> pd.DataFrame:
    """Extract row data from a question block."""
    rows = []
    for m in ROW_RE.finditer(text):
        code, label, n, pct, valid = m.groups()
        rows.append({
            "code": int(code),
            "label": label.strip(),
            "n": _parse_int(n),
            "pct": _parse_pct(pct),
            "valid_pct": _parse_pct(valid) if valid else None,
        })
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------
# Question detector: finds Q<num> blocks and their sub-letters
# ----------------------------------------------------------------------

# Match either:
#   "Q1: Some people..."
#   "Q1a: ..."
#   "a: (If answer is 1) ..."  (sub-question of preceding Q)
#   "Q11" then later "a: Condition of roads"
QUESTION_HEADER_RE = re.compile(
    r"^(?:(Q\d+)([a-z]?))?:?\s*(.+?)$",
    re.MULTILINE,
)


def _split_into_question_blocks(text: str) -> list[tuple[str, str, str]]:
    """
    Split the PDF text into (qid, title, body) tuples.

    The CSDS format mixes top-level and lettered sub-questions. We use a
    state machine: track current Q-number, detect "Q<n>" and "<letter>:" lines.
    """
    lines = text.split("\n")
    blocks: list[tuple[str, str, str]] = []
    cur_q = None         # e.g. "11"
    cur_letter = ""
    cur_title = ""
    cur_body: list[str] = []

    def flush():
        if cur_q is not None and cur_body:
            qid = f"Q{cur_q}{cur_letter}"
            blocks.append((qid, cur_title, "\n".join(cur_body)))

    for line in lines:
        s = line.strip()
        # Skip page headers/footers
        if "Lokniti-CSDS Page" in s or "Post Poll" in s and "Survey Findings" in s:
            continue

        # Top-level question: "Q1:" or "Q1." or "Q1 "
        m_top = re.match(r"^Q(\d+)\s*[a-z]?\s*[:\.]\s*(.+?)$", s)
        if m_top:
            flush()
            cur_q = m_top.group(1)
            cur_letter = ""
            cur_title = m_top.group(2)
            cur_body = []
            continue

        # Sub-question: "a:" "b:" "c:" only one letter then colon
        m_sub = re.match(r"^([a-z])\s*[:\.]\s*\(?(.+?)$", s)
        if m_sub and cur_q is not None and len(s) < 200 and "?" not in cur_title[:2]:
            # Heuristic: this is a sub-q if what follows looks like a question
            # (contains a colon-question or is short)
            new_letter = m_sub.group(1)
            new_text = m_sub.group(2)
            # Only treat as sub-q if the line doesn't look like a row-label
            # (data rows like "1: Yes" are 1-2 char codes followed by a label
            # that's usually short; sub-q labels are descriptive)
            if not re.match(r"^\d", new_text) and len(new_text) > 5:
                flush()
                cur_letter = new_letter
                cur_title = new_text.lstrip("(").strip()
                cur_body = []
                continue

        if cur_q is not None:
            cur_body.append(line)

    flush()
    return blocks


# ----------------------------------------------------------------------
# Main entry point
# ----------------------------------------------------------------------

def parse_lokniti_pdf(
    pdf_path: str | Path,
    state: str = "Unknown",
    election: str = "Unknown",
    survey_year: int = 0,
) -> LokniltSurvey:
    """Parse a Lokniti post-poll PDF into structured data.

    If pdf_path ends in .txt, treats it as already-extracted text (useful for
    tests or when pdfplumber isn't available).
    """
    pdf_path = Path(pdf_path)

    if pdf_path.suffix == ".txt":
        text = pdf_path.read_text()
    else:
        try:
            import pdfplumber
        except ImportError:
            raise ImportError(
                "pdfplumber required for PDF parsing. Run: pip install pdfplumber"
            )
        with pdfplumber.open(pdf_path) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)

    # Detect sample size from "About the Survey" preamble
    sample_size = 0
    m = re.search(r"(\d{3,5})\s+voters", text)
    if m:
        sample_size = int(m.group(1))

    blocks = _split_into_question_blocks(text)
    questions: dict[str, SurveyQuestion] = {}

    for qid, title, body in blocks:
        df = _parse_block(body)
        if df.empty:
            continue
        # Drop rows that look like junk (very short labels, all-numeric labels)
        df = df[df["label"].str.len() >= 2]
        df = df[~df["label"].str.match(r"^[\d\s.,()]+$")]
        if df.empty:
            continue
        # Heuristic: classify question type
        qtype = _classify_qtype(title, df)
        questions[qid] = SurveyQuestion(qid=qid, title=title, rows=df, qtype=qtype)

    return LokniltSurvey(
        state=state, election=election,
        survey_year=survey_year, sample_size=sample_size,
        questions=questions,
    )


def _classify_qtype(title: str, df: pd.DataFrame) -> str:
    """Classify a question by its title and rows."""
    t = title.lower()
    labels = " ".join(df["label"].tolist()).lower()
    if "improved" in labels and "deteriorated" in labels:
        return "performance_rating"
    if "satisfied" in labels and "dissatisfied" in labels:
        return "satisfaction"
    if "fully agree" in labels or "somewhat agree" in labels:
        return "agreement"
    if "benefited" in labels or "not eligible" in labels:
        return "scheme_uptake"
    if any(p in t for p in ("which party did you vote", "vote for", "party did you vote")):
        return "vote_choice"
    if "issue" in t or "important" in t:
        return "issue_salience"
    if "next chief minister" in t or "preferred" in t and "leader" in t:
        return "leader_preference"
    return "single_select"
