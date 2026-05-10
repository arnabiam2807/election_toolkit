"""
SIRImpactAnalysis: assesses the electoral impact of SIR-driven deletions.

Why this matters for 2026: in West Bengal, ~91 lakh electors were removed
(~9% of the rolls). Districts like Murshidabad, North 24 Parganas, and Malda
saw the heaviest cuts. If deletions concentrate in specific demographic or
political pockets, they can change outcomes — especially in seats won by
small margins in 2021.

WHAT THIS MODULE COMPUTES (factual):
  - Deletion rates per AC, per district
  - ACs where deletions exceed prior-election margin (potential outcome flips)
  - Gender skew in deletions (women deleted at higher/lower rate)
  - Demographic correlation: do deletions concentrate in high-Muslim ACs?

WHAT THIS MODULE DOES NOT CLAIM:
  - That deletions were intentional. ECI states the goal is roll cleanup.
  - That deletions are unfair to any specific group.
  - It only flags patterns that downstream analysts/journalists may want
    to investigate. All findings are descriptive, not accusatory.
"""
from __future__ import annotations

from typing import Optional
import pandas as pd
import numpy as np


class SIRImpactAnalysis:
    """Quantifies SIR roll-revision impact at AC level."""

    def __init__(
        self,
        sir_impact: pd.DataFrame,
        previous_results: Optional[pd.DataFrame] = None,
        demographics: Optional[pd.DataFrame] = None,
    ):
        """
        Args:
            sir_impact: Output of SIRFetcher.deletion_impact() -- per-AC
                draft vs final deletion stats.
            previous_results: Optional prior election results (e.g. 2021 WB
                Vidhan Sabha) for margin comparison.
            demographics: Optional Census/ demographics CSV.
        """
        required = {"ac_no", "deletions", "deletion_pct", "draft_total", "final_total"}
        missing = required - set(sir_impact.columns)
        if missing:
            raise ValueError(f"sir_impact missing columns: {missing}")
        self.sir = sir_impact.copy()
        self.previous = previous_results.copy() if previous_results is not None else None
        self.demo = demographics.copy() if demographics is not None else None

    # ---------- Headline summaries ----------
    def state_summary(self) -> dict:
        s = self.sir
        return {
            "total_acs": int(s.shape[0]),
            "total_draft_electors": int(s["draft_total"].sum()),
            "total_final_electors": int(s["final_total"].sum()),
            "total_deletions": int(s["deletions"].sum()),
            "state_deletion_pct": round(
                s["deletions"].sum() / s["draft_total"].sum() * 100, 2
            ),
            "median_ac_deletion_pct": round(s["deletion_pct"].median(), 2),
            "max_ac_deletion_pct": round(s["deletion_pct"].max(), 2),
            "min_ac_deletion_pct": round(s["deletion_pct"].min(), 2),
            "n_acs_above_10pct": int((s["deletion_pct"] > 10).sum()),
        }

    def by_district(self) -> pd.DataFrame:
        if "district" not in self.sir.columns:
            raise ValueError("SIR data lacks 'district' column.")
        agg = self.sir.groupby("district").agg(
            n_acs=("ac_no", "count"),
            draft_total=("draft_total", "sum"),
            final_total=("final_total", "sum"),
            deletions=("deletions", "sum"),
        ).reset_index()
        agg["deletion_pct"] = (agg["deletions"] / agg["draft_total"] * 100).round(2)
        return agg.sort_values("deletion_pct", ascending=False).reset_index(drop=True)

    def gender_skew_summary(self) -> dict:
        """How does the male-vs-female deletion rate compare across ACs?"""
        s = self.sir
        male_rate = s["male_deletions"].sum() / (s["draft_total"].sum() / 2) * 100
        return {
            "n_acs_higher_female_deletion_rate": int((s["gender_skew_pp"] > 0).sum()),
            "n_acs_higher_male_deletion_rate": int((s["gender_skew_pp"] < 0).sum()),
            "median_gender_skew_pp": round(s["gender_skew_pp"].median(), 2),
            "max_female_excess_pp": round(s["gender_skew_pp"].max(), 2),
            "max_male_excess_pp": round(s["gender_skew_pp"].min(), 2),
        }

    # ---------- Outcome-relevant analysis ----------
    def at_risk_seats(self, prev_winner_party: Optional[str] = None) -> pd.DataFrame:
        """
        ACs where deletions exceed the previous election's victory margin.

        These are the seats most plausibly affected: a 2021 win by 5,000 votes
        in a constituency that lost 12,000 voters in SIR is mechanically
        different from one where 500 voters were deleted.

        Note: This is a sensitivity analysis, not a prediction. Even where
        deletions exceed margin, the actual electoral effect depends on
        whether deleted voters would have voted (and for whom).
        """
        if self.previous is None:
            raise ValueError("Need previous_results to compute at-risk seats.")
        prev = self.previous
        if "position" not in prev.columns or "total_votes" not in prev.columns:
            raise ValueError("previous_results needs 'position' and 'total_votes'.")

        top2 = prev[prev["position"].isin([1, 2])]
        margins = top2.pivot_table(
            index="ac_no", columns="position",
            values=["total_votes", "party"], aggfunc="first",
        )
        margins.columns = [
            f"{c[0]}_{'winner' if c[1] == 1 else 'runnerup'}"
            for c in margins.columns
        ]
        margins["margin_votes"] = margins["total_votes_winner"] - margins["total_votes_runnerup"]
        margins = margins.reset_index()

        merged = self.sir.merge(
            margins[["ac_no", "party_winner", "margin_votes"]], on="ac_no", how="left"
        )
        merged["deletions_exceed_margin"] = merged["deletions"] > merged["margin_votes"]
        merged["deletion_to_margin_ratio"] = (
            merged["deletions"] / merged["margin_votes"]
        ).round(2)

        if prev_winner_party:
            merged = merged[merged["party_winner"] == prev_winner_party]

        out = merged[merged["deletions_exceed_margin"]].copy()
        return out.sort_values("deletion_to_margin_ratio", ascending=False) \
                  [["ac_no", "ac_name", "district", "party_winner", "margin_votes",
                    "deletions", "deletion_pct", "deletion_to_margin_ratio"]] \
                  .reset_index(drop=True)

    def deletion_demographic_correlation(self) -> pd.DataFrame:
        """
        Are deletions concentrated in ACs with specific demographic profiles?

        Returns Pearson r between deletion_pct and each demographic feature.
        Same ecological-fallacy caveat as DemographicAnalysis applies.
        """
        if self.demo is None:
            raise ValueError("Need demographics DataFrame for this analysis.")
        from scipy import stats

        demo_cols = [
            c for c in ("sc_pct", "st_pct", "muslim_pct", "literacy_pct",
                        "sex_ratio", "urban_pct")
            if c in self.demo.columns
        ]
        merged = self.sir[["ac_no", "deletion_pct"]].merge(
            self.demo[["ac_no"] + demo_cols], on="ac_no", how="inner"
        ).dropna()
        rows = []
        for col in demo_cols:
            r, p = stats.pearsonr(merged[col], merged["deletion_pct"])
            rows.append({
                "feature": col,
                "correlation_r": round(r, 3),
                "p_value": round(p, 4),
                "significant_at_5pct": p < 0.05,
                "n_acs": len(merged),
            })
        return pd.DataFrame(rows).sort_values("correlation_r", key=abs, ascending=False)
