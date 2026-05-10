"""
LokniticPDFParser: full structural parser for CSDS-Lokniti post-poll PDFs.

These PDFs (e.g. https://lokniti.org/media/PDF-upload/...) follow a very
consistent structure that lets us extract dozens of questions automatically:

    Q<num>: <question text>?
    [or sometimes: Q<num>(<sub-letter>): <text>]
    [optional explanation paragraph]
    [column headers like "N (%)" or "N (%) Valid (%)"]
    [optional "Valid" prefix on first row]
    <code>: <label> <N> <pct> [<valid_pct>]
    <code>: <label> <N> <pct> [<valid_pct>]
    ...
    Total <N> [<pct>]
    [Missing <code>: <label> <N> <pct>]

Some questions have sub-questions like Q1a, Q1b, Q11a, Q11b... Each has its
own table that we treat as a separate "Item".

OUTPUT structure:

    [
      {
        "question_id": "Q1",
        "sub_id": null,                  # or "a", "b", ...
        "text": "Some people here told us...",
        "options": [
            {"code": 1, "label": "Yes, Voted", "n": 4100, "pct": 97.1, "valid_pct": None},
            {"code": 2, "label": "No, Could not vote", "n": 111, "pct": 2.6, "valid_pct": None},
        ],
        "total_n": 4223,
        "category": "voting_behavior",   # auto-tagged for UI grouping
      },
      ...
    ]

Auto-categorization:
    voting_behavior   - did you vote, who, why, when decided
    issue_salience    - most important issue
    party_choice      - which party voted, past votes
    leader_preference - preferred CM, modi vs mamata, leader liking
    govt_performance  - satisfaction, schemes-improved-or-deteriorated
    welfare_schemes   - benefited from scheme, who gets credit
    campaign_contact  - door-to-door, phone, rally attendance
    party_image       - which party is best for X
    attitudes         - minority protection, corruption perception
    demographics      - age, gender, religion, caste, education, locality
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional


# ----- Heuristic categorization based on question text keywords -----
CATEGORY_KEYWORDS = {
    "voting_behavior": [
        "could not vote", "were you able to vote", "voted for", "make up your mind",
        "wanted to vote", "ensure the defeat", "election officer", "mark on your finger",
    ],
    "issue_salience": [
        "most important issue", "important problem", "biggest issue",
        "main reason", "while voting in this",
    ],
    "campaign_contact": [
        "campaign", "rally", "procession", "donate", "canvassing", "door to door",
        "whatsapp", "phone", "voice message", "sms", "tv, phone or computer",
    ],
    "leader_preference": [
        "next chief minister", "prime minister", "next pm", "like more", "leader you like",
        "who do you want to see", "who is your favourite", "modi or", "rahul or",
    ],
    "govt_performance": [
        "satisfied or dissatisfied", "improved or deteriorated", "work done by",
        "performance of the", "evaluation of the", "rating", "approve or disapprove",
    ],
    "welfare_schemes": [
        "benefited from", "schemes and facilities", "household member benefited",
        "who do you give credit", "kanyashree", "ujjwala", "pmay", "ayushman",
        "mgnrega", "pension", "jan dhan",
    ],
    "party_image": [
        "best for", "which party will be best", "best suited", "trust most for",
    ],
    "attitudes": [
        "interest of the minority", "corrupt", "agree or disagree", "opinion on",
        "do you support", "do you favour", "in your opinion",
    ],
    "party_choice": [
        "which party did you vote", "vote for in the lok sabha", "vote for in 2019",
        "describe yourself", "have you voted",
    ],
    "demographics": [
        "your age", "your education", "your religion", "your caste",
        "household income", "occupation", "locality", "rural or urban",
        "your gender",
    ],
}


@dataclass
class SurveyOption:
    code: int
    label: str
    n: int
    pct: float
    valid_pct: Optional[float] = None

    def to_dict(self):
        return {"code": self.code, "label": self.label, "n": self.n,
                "pct": self.pct, "valid_pct": self.valid_pct}


@dataclass
class SurveyQuestion:
    question_id: str           # "Q1", "Q11", etc.
    sub_id: Optional[str]      # "a", "b", or None
    text: str
    options: list[SurveyOption] = field(default_factory=list)
    total_n: int = 0
    category: str = "other"

    @property
    def display_id(self) -> str:
        if self.sub_id:
            return f"{self.question_id}{self.sub_id}"
        return self.question_id

    @property
    def top_option(self) -> Optional[SurveyOption]:
        """Highest-pct option (used for headlines)."""
        if not self.options:
            return None
        return max(self.options, key=lambda o: o.pct)

    def to_dict(self):
        return {
            "question_id": self.question_id,
            "sub_id": self.sub_id,
            "display_id": self.display_id,
            "text": self.text,
            "options": [o.to_dict() for o in self.options],
            "total_n": self.total_n,
            "category": self.category,
        }


class LokniticPDFParser:
    """Full structural parser for Lokniti-CSDS post-poll PDFs.

    Usage:
        parser = LokniticPDFParser.from_pdf("survey.pdf")
        # or
        parser = LokniticPDFParser.from_text(text)

        questions = parser.parse()  # -> list[SurveyQuestion]
        by_category = parser.group_by_category()

    The parser is text-based; pass either a PDF path (it will use pdfplumber)
    or pre-extracted text. PDF formats vary slightly across CSDS releases —
    if a particular survey doesn't parse, dump the text and try from_text().
    """

    # Pattern: "Q1:", "Q11:", "Q1a:", "Q11(a):" — the question header
    QUESTION_HEADER = re.compile(
        r"^(?:Q(\d{1,2})(?:\s*\(?\s*([a-z])\s*\)?)?\s*:?)"
        r"\s+(.{5,500}?)$",
        re.MULTILINE | re.IGNORECASE,
    )

    # Pattern: sub-question on its own line — "a:", "b:", "a (If ...):"
    SUB_QUESTION = re.compile(
        r"^([a-z])\s*(?:\([^)]+\))?\s*:?\s+(.+)$",
        re.MULTILINE,
    )

    # Pattern: option row "01: Indian National Congress 161 3.8 3.9"
    # Code can be 1-3 digits, label can include parens/dashes/slashes/etc.,
    # then N, pct, optional valid_pct. Pct can have leading dot (".5" = 0.5).
    OPTION_ROW = re.compile(
        r"^\s*(?:Valid\s+)?"           # optional "Valid" prefix
        r"(\d{1,3})\s*:\s*"            # code
        r"(.+?)\s+"                     # label (non-greedy)
        r"(\d{1,5})\s+"                 # N
        r"(\d{1,3}\.\d|\.\d)"           # pct
        r"(?:\s+(\d{1,3}\.\d|\.\d))?"   # optional valid_pct
        r"\s*$",
        re.MULTILINE,
    )

    # Pattern: "Total 4223 100.0" — marks end of options block
    TOTAL_LINE = re.compile(
        r"^\s*Total\s+(\d{2,6})(?:\s+(\d{1,3}\.\d|\.\d))?\s*$",
        re.MULTILINE,
    )

    def __init__(self, text: str):
        # Normalize line endings & strip page headers
        lines = [
            l for l in text.split("\n")
            if not l.strip().startswith(("Lokniti-CSDS Page",))
            and "Post Poll" not in l
        ]
        self.text = "\n".join(lines)

    @classmethod
    def from_pdf(cls, pdf_path: str | Path) -> "LokniticPDFParser":
        try:
            import pdfplumber
        except ImportError as e:
            raise ImportError("pip install pdfplumber") from e
        text_parts = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                t = page.extract_text() or ""
                text_parts.append(t)
        return cls("\n".join(text_parts))

    @classmethod
    def from_text(cls, text: str) -> "LokniticPDFParser":
        return cls(text)

    # ------------------------------------------------------------------
    def parse(self) -> list[SurveyQuestion]:
        """Extract all questions into structured form."""
        # Strategy: find every "Q<n>:" header, treat following text up to the
        # next "Q<n>:" header as one block. Within each block, split into
        # sub-blocks if there are sub-question lines like "a:", "b:".
        questions: list[SurveyQuestion] = []

        # Find all top-level question starts
        q_matches = list(self.QUESTION_HEADER.finditer(self.text))
        for i, m in enumerate(q_matches):
            qnum = m.group(1)
            sub_letter_inline = m.group(2)  # for headers like "Q1a:"
            qtext = m.group(3).strip()
            start = m.end()
            end = q_matches[i + 1].start() if i + 1 < len(q_matches) else len(self.text)
            block = self.text[start:end]

            # Determine if this block has further sub-questions like "a:", "b:"
            sub_starts = self._find_sub_starts(block)

            if sub_letter_inline:
                # Header itself was "Q1a:"
                q = self._parse_one(
                    f"Q{qnum}", sub_letter_inline, qtext, block,
                )
                if q:
                    questions.append(q)
            elif sub_starts:
                # Question block with multiple sub-questions
                # The first chunk (before "a:") is the parent question prompt
                for j, (sub_letter, sub_pos) in enumerate(sub_starts):
                    sub_end = sub_starts[j + 1][1] if j + 1 < len(sub_starts) else len(block)
                    sub_block = block[sub_pos:sub_end]
                    sub_first_line = sub_block.split("\n", 1)[0]
                    sub_text = re.sub(r"^[a-z]\s*(?:\([^)]+\))?\s*:?\s*", "", sub_first_line).strip()
                    full_text = f"{qtext} — {sub_text}" if qtext else sub_text
                    q = self._parse_one(
                        f"Q{qnum}", sub_letter, full_text, sub_block,
                    )
                    if q:
                        questions.append(q)
            else:
                # No sub-questions; parse the block as-is
                q = self._parse_one(f"Q{qnum}", None, qtext, block)
                if q:
                    questions.append(q)

        return questions

    def _find_sub_starts(self, block: str) -> list[tuple[str, int]]:
        """Find positions of 'a:', 'b:' etc. that look like sub-question starts.

        We require the line to start with a single letter, optionally followed
        by '(...)', then ':' and at least 5 chars of text — to avoid matching
        random text like 'a few' or 'b just'.

        Lokniti sometimes skips letters (e.g. a, b, c, e — d was reserved for
        a question removed in editing). So we accept any new letter as long as
        it's later in the alphabet than what we've seen.
        """
        out = []
        seen_max = ord("a") - 1  # before 'a'
        for m in re.finditer(r"^([a-z])\s*(?:\([^)]+\))?\s*:\s+(.{5,})", block, re.MULTILINE):
            letter = m.group(1).lower()
            ord_l = ord(letter)
            if ord_l <= seen_max:
                continue
            seen_max = ord_l
            out.append((letter, m.start()))
        return out

    def _parse_one(
        self, qid: str, sub: Optional[str], text: str, block: str,
    ) -> Optional[SurveyQuestion]:
        """Parse a single question's options from its block of text."""
        options = []
        for m in self.OPTION_ROW.finditer(block):
            code, label, n, pct, valid = m.groups()
            options.append(SurveyOption(
                code=int(code),
                label=label.strip(),
                n=int(n),
                pct=float("0" + pct if pct.startswith(".") else pct),
                valid_pct=(float("0" + valid if valid.startswith(".") else valid)
                            if valid else None),
            ))

        if not options:
            return None

        total_n = 0
        tm = self.TOTAL_LINE.search(block)
        if tm:
            total_n = int(tm.group(1))

        return SurveyQuestion(
            question_id=qid,
            sub_id=sub,
            text=text,
            options=options,
            total_n=total_n,
            category=self._categorize(text),
        )

    @staticmethod
    def _categorize(text: str) -> str:
        t = text.lower()
        for cat, kws in CATEGORY_KEYWORDS.items():
            for kw in kws:
                if kw in t:
                    return cat
        return "other"

    # ------------------------------------------------------------------
    def group_by_category(self) -> dict[str, list[SurveyQuestion]]:
        out = {}
        for q in self.parse():
            out.setdefault(q.category, []).append(q)
        return out

    def to_json_dict(self) -> dict:
        """Serializable representation for caching/export."""
        return {
            "questions": [q.to_dict() for q in self.parse()],
        }
