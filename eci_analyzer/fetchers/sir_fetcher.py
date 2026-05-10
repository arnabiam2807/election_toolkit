"""
SIRFetcher: Loads Special Intensive Revision (SIR) electoral roll data.

The SIR is ECI's 2025-26 nationwide voter-roll cleanup exercise. Phase II
covered 12 states/UTs with final rolls published Feb 7, 2026. In West Bengal
specifically, ~91 lakh electors were removed (~9% of the roll). This makes
SIR-aware analysis essential for any 2026 election interpretation.

DATA SOURCES (in order of preference):
  1. OpenCity (data.opencity.in) — has WB SIR draft AND final as clean CSVs.
     This is by far the easiest route. Schema documented below.
  2. State CEO portals — publish the same data as PDFs. Need pdfplumber
     to extract.
  3. voters.eci.gov.in — booth-level (Part-wise) PDFs. Hundreds of thousands
     of files. Use only if you need polling-station-level granularity.
     This fetcher does NOT do booth-level (out of scope; aggregating 44k
     PDFs is its own project).

WHAT SIR DATA CONTAINS:
  - Per-AC totals: male / female / third-gender / total electors
  - Per-AC: number of polling stations
  - Phase information (when AC goes to poll)

WHAT SIR DATA DOES NOT CONTAIN:
  - Caste, religion, mother tongue (NEVER on Indian voter rolls)
  - Address-level deletions (you'd need booth-level data)
  - Reasons for deletion (need to read CEO press bulletins)

USAGE:
    fetcher = SIRFetcher()
    final = fetcher.load_wb_final_2026()
    draft = fetcher.load_wb_draft_2026()
    impact = fetcher.deletion_impact(draft, final)
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional
import urllib.request

import pandas as pd

logger = logging.getLogger(__name__)


# OpenCity dataset URLs for WB SIR 2026. Schema verified May 2026.
WB_SIR_DRAFT_2026_URL = (
    "https://data.opencity.in/dataset/f534b035-5e5f-4b2d-bd48-b0549a7d222b/"
    "resource/c7cb58ef-4267-4386-8ab5-5a014078999c/download/wb-sir-draft-rolls-2026.csv"
)
WB_SIR_FINAL_2026_URL = (
    "https://data.opencity.in/dataset/f534b035-5e5f-4b2d-bd48-b0549a7d222b/"
    "resource/f7c67499-5830-4991-b724-3e796b634ef9/download/wb_acwise_elector_2026.csv"
)


# Standard schema we coerce both DRAFT and FINAL to:
#   ac_no, ac_name, district, polling_stations, male, female, third_gender, total
DRAFT_RENAME = {
    "Name of District": "district",
    "AC NO": "ac_no",
    "AC name": "ac_name",
    "No of polling station": "polling_stations",
    "Male electors": "male",
    "Female electors": "female",
    "Other gender electors": "third_gender",
    "Total electors": "total",
}
FINAL_RENAME = {
    "Phase": "phase",
    "District Name": "district",
    "AC No.": "ac_no",
    "AC Name": "ac_name",
    "Male": "male",
    "Female": "female",
    "Third Gender": "third_gender",
    "Total": "total",
}


class SIRFetcher:
    """Loads SIR draft/final electoral roll data."""

    def __init__(self, cache_dir: str | Path = "sir_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---------- Download/cache ----------
    def _download(self, url: str, filename: str) -> Path:
        """Download a CSV to cache, return path. Idempotent."""
        path = self.cache_dir / filename
        if path.exists():
            logger.info(f"Using cached {path}")
            return path
        logger.info(f"Downloading {url} ...")
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "eci-toolkit/0.1 (research)"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                path.write_bytes(resp.read())
            return path
        except Exception as e:
            raise RuntimeError(
                f"Failed to download {url}. If your network blocks data.opencity.in, "
                f"download the CSV manually and place it at {path}. Error: {e}"
            )

    # ---------- Loaders ----------
    def load_wb_draft_2026(self) -> pd.DataFrame:
        """Load WB SIR draft electoral roll (pre-objection, ~Dec 16 2025)."""
        path = self._download(WB_SIR_DRAFT_2026_URL, "wb_sir_draft_2026.csv")
        df = pd.read_csv(path, encoding="utf-8-sig")  # has BOM
        return self._standardize(df, DRAFT_RENAME, roll_type="draft")

    def load_wb_final_2026(self) -> pd.DataFrame:
        """Load WB SIR final electoral roll (post-objection, ~Feb 28 2026)."""
        path = self._download(WB_SIR_FINAL_2026_URL, "wb_sir_final_2026.csv")
        df = pd.read_csv(path)
        return self._standardize(df, FINAL_RENAME, roll_type="final")

    def load_local_csv(self, path: str | Path, schema: str = "draft") -> pd.DataFrame:
        """Load a previously downloaded SIR CSV (for offline/firewalled use)."""
        rename = DRAFT_RENAME if schema == "draft" else FINAL_RENAME
        df = pd.read_csv(path, encoding="utf-8-sig" if schema == "draft" else "utf-8")
        return self._standardize(df, rename, roll_type=schema)

    @staticmethod
    def _standardize(df: pd.DataFrame, rename: dict, roll_type: str) -> pd.DataFrame:
        """Coerce a raw SIR CSV into the standard schema."""
        df = df.rename(columns={k: v for k, v in rename.items() if k in df.columns})

        for col in ("ac_no", "male", "female", "third_gender", "total", "polling_stations"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        # Normalize district names (case is inconsistent: "COOCHBEHAR" vs "Kalimpong")
        if "district" in df.columns:
            df["district"] = df["district"].str.strip().str.title()

        # Normalize AC names — strip the "(SC)/(ST)" tag into a separate column
        if "ac_name" in df.columns:
            df["ac_name"] = df["ac_name"].str.strip()
            df["constituency_type"] = "GEN"
            sc_mask = df["ac_name"].str.contains(r"\(SC\)", case=False, na=False)
            st_mask = df["ac_name"].str.contains(r"\(ST\)", case=False, na=False)
            df.loc[sc_mask, "constituency_type"] = "SC"
            df.loc[st_mask, "constituency_type"] = "ST"
            df["ac_name"] = df["ac_name"].str.replace(
                r"\s*\((SC|ST)\)\s*", "", regex=True, case=False
            ).str.strip().str.upper()

        # Tag rows with which roll they came from (useful for diffs)
        df["roll_type"] = roll_type

        # Compute derived columns
        if {"male", "female", "total"}.issubset(df.columns):
            df["female_share_pct"] = (df["female"] / df["total"] * 100).round(2)
            df["sex_ratio"] = (df["female"] / df["male"] * 1000).round(0)

        return df.reset_index(drop=True)

    # ---------- Deletion impact ----------
    @staticmethod
    def deletion_impact(draft: pd.DataFrame, final: pd.DataFrame) -> pd.DataFrame:
        """Compare draft and final rolls to compute deletion impact per AC.

        Returns: ac_no, ac_name, draft_total, final_total, deletions,
                 deletion_pct, male_deletions, female_deletions, gender_skew
        """
        d = draft.set_index("ac_no")[["ac_name", "district", "male", "female", "total"]] \
                 .add_prefix("draft_")
        f = final.set_index("ac_no")[["male", "female", "total"]].add_prefix("final_")
        merged = d.join(f, how="inner").reset_index()

        merged["deletions"] = merged["draft_total"] - merged["final_total"]
        merged["deletion_pct"] = (
            merged["deletions"] / merged["draft_total"] * 100
        ).round(2)
        merged["male_deletions"] = merged["draft_male"] - merged["final_male"]
        merged["female_deletions"] = merged["draft_female"] - merged["final_female"]
        # Gender skew: positive = women deleted at higher rate than men
        merged["gender_skew_pp"] = (
            merged["female_deletions"] / merged["draft_female"] * 100
            - merged["male_deletions"] / merged["draft_male"] * 100
        ).round(2)

        merged = merged.rename(columns={"draft_ac_name": "ac_name",
                                          "draft_district": "district"})
        return merged[[
            "ac_no", "ac_name", "district",
            "draft_total", "final_total", "deletions", "deletion_pct",
            "male_deletions", "female_deletions", "gender_skew_pp",
        ]].sort_values("deletion_pct", ascending=False).reset_index(drop=True)
