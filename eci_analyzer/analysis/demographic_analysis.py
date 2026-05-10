"""Demographic correlation analysis.

IMPORTANT CAVEAT: Correlation between a constituency's demographic composition
(e.g., % Muslim) and a party's vote share does NOT mean members of that group
voted that way. This is the ECOLOGICAL FALLACY. Use these correlations to
generate hypotheses, not conclusions. Individual-level voting behavior requires
post-poll surveys (CSDS-Lokniti, Axis My India, CVoter).
"""
from __future__ import annotations

import pandas as pd
import numpy as np
from scipy import stats


class DemographicAnalysis:
    """Correlates demographic features with party vote share at AC level."""

    def __init__(self, results: pd.DataFrame, demographics: pd.DataFrame):
        self.results = results.copy()
        self.demographics = demographics.copy()
        self.demographic_cols = [
            c for c in ("sc_pct", "st_pct", "muslim_pct", "literacy_pct",
                        "sex_ratio", "urban_pct")
            if c in demographics.columns
        ]
        if not self.demographic_cols:
            raise ValueError("No demographic columns found in demographics DataFrame.")

    def _ac_party_share(self) -> pd.DataFrame:
        """Wide table: rows = AC, columns = party, values = vote share."""
        agg = self.results.groupby(["ac_no", "party"])["total_votes"].sum().reset_index()
        ac_totals = self.results.groupby("ac_no")["total_votes"].sum()
        agg["ac_total"] = agg["ac_no"].map(ac_totals)
        agg["share"] = agg["total_votes"] / agg["ac_total"] * 100
        return agg.pivot(index="ac_no", columns="party", values="share").fillna(0)

    def correlation_matrix(self, parties: list[str] | None = None) -> pd.DataFrame:
        """Pearson correlation between demographic % and party vote share."""
        shares = self._ac_party_share()
        if parties:
            shares = shares[[p for p in parties if p in shares.columns]]
        merged = shares.merge(
            self.demographics.set_index("ac_no")[self.demographic_cols],
            left_index=True, right_index=True, how="inner",
        )
        # Just the cross-correlations: party × demographic
        corr = merged.corr()
        return corr.loc[shares.columns, self.demographic_cols].round(3)

    def correlation_with_significance(self, party: str) -> pd.DataFrame:
        """For one party, correlation r and p-value vs each demographic feature."""
        shares = self._ac_party_share()
        if party not in shares.columns:
            raise ValueError(f"Party '{party}' not found in results.")
        merged = shares[[party]].merge(
            self.demographics.set_index("ac_no")[self.demographic_cols],
            left_index=True, right_index=True, how="inner",
        ).dropna()

        rows = []
        for col in self.demographic_cols:
            r, p = stats.pearsonr(merged[col], merged[party])
            rows.append({
                "feature": col,
                "correlation_r": round(r, 3),
                "p_value": round(p, 4),
                "significant_at_5pct": p < 0.05,
                "n_constituencies": len(merged),
            })
        return pd.DataFrame(rows).sort_values("correlation_r", key=abs, ascending=False)

    def quartile_analysis(self, feature: str, party: str) -> pd.DataFrame:
        """Bin ACs into quartiles by a demographic feature, show party performance.

        E.g. "Did BJP do worse in high-Muslim quartile vs low-Muslim quartile?"
        """
        if feature not in self.demographic_cols:
            raise ValueError(f"Unknown feature '{feature}'. Available: {self.demographic_cols}")

        shares = self._ac_party_share()
        merged = shares[[party]].merge(
            self.demographics.set_index("ac_no")[[feature]],
            left_index=True, right_index=True, how="inner",
        ).dropna()

        merged["quartile"] = pd.qcut(merged[feature], q=4, labels=["Q1_low", "Q2", "Q3", "Q4_high"])
        out = merged.groupby("quartile", observed=True).agg(
            mean_party_share=(party, "mean"),
            median_party_share=(party, "median"),
            n_seats=(party, "count"),
            mean_feature=(feature, "mean"),
        ).round(2)
        return out

    def winning_party_by_demographic_quartile(self, feature: str) -> pd.DataFrame:
        """Which party won the most seats in each demographic quartile?"""
        winners = self.results[self.results["position"] == 1][["ac_no", "party"]]
        merged = winners.merge(
            self.demographics[["ac_no", feature]], on="ac_no", how="inner"
        ).dropna()
        merged["quartile"] = pd.qcut(
            merged[feature], q=4, labels=["Q1_low", "Q2", "Q3", "Q4_high"]
        )
        return merged.pivot_table(
            index="quartile", columns="party", values="ac_no",
            aggfunc="count", fill_value=0, observed=True,
        )
