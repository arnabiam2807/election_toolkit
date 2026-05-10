"""SurveyAnalysis: cross-validates post-poll survey toplines against ECI results.

The core insight: ecological correlation from ECI (constituency-level) and
individual-level survey toplines (Lokniti) answer different questions but
should be CONSISTENT.

Example:
  - Lokniti says: "65% of Muslims voted INC in WB 2021"
  - ECI shows: INC vote share has Pearson r=+0.7 with muslim_pct across ACs
  These are consistent. If they conflicted (high Muslim share but low INC
  correlation), one of them is wrong or there's a confounder.

This module:
  1. Loads a crosstab CSV (group_type, group, party, vote_pct)
  2. Computes the ECI ecological correlation for the same group×party pair
  3. Tags each finding as:
     - "consistent" — both point the same way at >5%/r>0.2 thresholds
     - "inconsistent" — opposite signs (red flag, investigate)
     - "weak" — one or both signals are noisy
  4. Generates plain-English statements suitable for the narrative report
"""
from __future__ import annotations

import pandas as pd
from scipy import stats


# Map demographic group labels in surveys to demographic columns in our
# constituency demographics CSV. Customize per state.
DEFAULT_GROUP_TO_DEMOGRAPHIC_COL = {
    # Religion
    "Hindu": None,  # majority — implicit baseline; no direct demographic %
    "Muslim": "muslim_pct",
    "Christian": "christian_pct",
    "Sikh": "sikh_pct",
    # Caste-broad
    "SC": "sc_pct",
    "ST": "st_pct",
    "Scheduled Caste": "sc_pct",
    "Scheduled Tribe": "st_pct",
    # Locality
    "Urban": "urban_pct",
    "Rural": None,  # implicit complement of urban_pct
    # Gender — handled separately because ECI doesn't have per-AC vote choice
    # by gender, only turnout
}


class SurveyAnalysis:
    """Cross-validates post-poll survey toplines with ECI ecological data."""

    def __init__(
        self,
        crosstab: pd.DataFrame,
        results: pd.DataFrame,
        demographics: pd.DataFrame,
        group_to_col: dict[str, str | None] | None = None,
    ):
        """
        Args:
            crosstab: from PostPollFetcher.load_crosstab_csv() — has columns
                group_type, group, party, vote_pct
            results: ECI results (the standard schema)
            demographics: constituency demographics
            group_to_col: optional override mapping survey group labels to
                demographic column names
        """
        required = {"group_type", "group", "party", "vote_pct"}
        if not required.issubset(crosstab.columns):
            raise ValueError(
                f"crosstab missing columns {required - set(crosstab.columns)}"
            )
        self.crosstab = crosstab.copy()
        self.results = results.copy()
        self.demographics = demographics.copy()
        self.group_to_col = {**DEFAULT_GROUP_TO_DEMOGRAPHIC_COL,
                             **(group_to_col or {})}

    def _ac_party_share(self) -> pd.DataFrame:
        """Wide table: rows=ac_no, columns=party, values=vote share."""
        agg = self.results.groupby(["ac_no", "party"])["total_votes"].sum().reset_index()
        ac_totals = self.results.groupby("ac_no")["total_votes"].sum()
        agg["share"] = agg["total_votes"] / agg["ac_no"].map(ac_totals) * 100
        return agg.pivot(index="ac_no", columns="party", values="share").fillna(0)

    def cross_validate(self) -> pd.DataFrame:
        """For each (group, party) survey claim, compute the ECI correlation
        and flag consistency.

        Returns columns:
            group_type, group, party, survey_pct,
            ecological_r, p_value, n_acs, consistency_flag,
            interpretation
        """
        shares = self._ac_party_share()
        rows = []

        for _, ct in self.crosstab.iterrows():
            group, party = ct["group"], ct["party"]
            survey_pct = ct["vote_pct"]
            demo_col = self.group_to_col.get(group)

            # Skip groups we can't validate ecologically
            if not demo_col or demo_col not in self.demographics.columns:
                rows.append({
                    "group_type": ct["group_type"],
                    "group": group,
                    "party": party,
                    "survey_pct": survey_pct,
                    "ecological_r": None,
                    "p_value": None,
                    "n_acs": 0,
                    "consistency_flag": "unverifiable",
                    "interpretation": (
                        f"Survey reports {survey_pct}% of {group} voted {party}. "
                        f"No demographic column available to ecological-validate."
                    ),
                })
                continue

            # Skip parties not in ECI results
            if party not in shares.columns:
                rows.append({
                    "group_type": ct["group_type"],
                    "group": group,
                    "party": party,
                    "survey_pct": survey_pct,
                    "ecological_r": None,
                    "p_value": None,
                    "n_acs": 0,
                    "consistency_flag": "party_not_in_eci",
                    "interpretation": (
                        f"Survey reports {party} but it doesn't appear in ECI "
                        f"results. May be an alliance label or post-poll merger."
                    ),
                })
                continue

            merged = shares[[party]].merge(
                self.demographics.set_index("ac_no")[[demo_col]],
                left_index=True, right_index=True, how="inner",
            ).dropna()
            if len(merged) < 5:
                continue

            r, p = stats.pearsonr(merged[demo_col], merged[party])
            flag, interp = self._interpret(survey_pct, r, p, group, party)
            rows.append({
                "group_type": ct["group_type"],
                "group": group,
                "party": party,
                "survey_pct": round(survey_pct, 1),
                "ecological_r": round(r, 3),
                "p_value": round(p, 4),
                "n_acs": len(merged),
                "consistency_flag": flag,
                "interpretation": interp,
            })
        return pd.DataFrame(rows)

    @staticmethod
    def _interpret(survey_pct: float, r: float, p: float,
                   group: str, party: str) -> tuple[str, str]:
        """Classify consistency between survey claim and ecological correlation."""
        # Heuristic thresholds:
        #   - Survey "high" if >=35%, "low" if <=15%
        #   - Ecological "meaningful" if |r|>=0.3 and p<0.05
        #   - Anything weaker is a weak signal
        survey_high = survey_pct >= 35
        survey_low = survey_pct <= 15
        eco_pos = r >= 0.3 and p < 0.05
        eco_neg = r <= -0.3 and p < 0.05
        eco_weak = abs(r) < 0.2 or p > 0.1

        if survey_high and eco_pos:
            return "consistent", (
                f"Survey: {survey_pct}% of {group} voted {party}. "
                f"ECI: {party} vote share correlates positively with {group}-share "
                f"(r={r:.2f}, p={p:.3f}). Both signals agree — "
                f"{party} did well in {group}-heavy areas."
            )
        if survey_low and eco_neg:
            return "consistent", (
                f"Survey: only {survey_pct}% of {group} voted {party}. "
                f"ECI: {party} vote share correlates negatively with {group}-share "
                f"(r={r:.2f}, p={p:.3f}). Both signals agree — "
                f"{party} did poorly in {group}-heavy areas."
            )
        if survey_high and eco_neg:
            return "inconsistent", (
                f"⚠ {survey_pct}% of {group} reportedly voted {party} per survey, "
                f"but ECI shows {party} did WORSE in {group}-heavy ACs "
                f"(r={r:.2f}). Possible explanations: heavy turnout disparity, "
                f"non-random survey sampling, or this group is geographically "
                f"concentrated where {party} faced strong opposition. Investigate."
            )
        if survey_low and eco_pos:
            return "inconsistent", (
                f"⚠ Only {survey_pct}% of {group} voted {party} per survey, "
                f"but ECI shows {party} did BETTER in {group}-heavy ACs "
                f"(r={r:.2f}). Likely confounder — investigate."
            )
        if eco_weak:
            return "weak_signal", (
                f"Survey: {survey_pct}% of {group} voted {party}. "
                f"ECI ecological correlation weak (r={r:.2f}, p={p:.3f}) — "
                f"can't corroborate."
            )
        return "partial", (
            f"Survey: {survey_pct}% of {group} voted {party}. "
            f"ECI r={r:.2f}, p={p:.3f}. Partial agreement — "
            f"signals point the same way but aren't strong enough to be conclusive."
        )

    def summary_by_group(self) -> pd.DataFrame:
        """One-line summary per (group, group_type) showing the dominant party."""
        cv = self.cross_validate()
        if cv.empty:
            return cv
        idx = cv.groupby(["group_type", "group"])["survey_pct"].idxmax()
        return cv.loc[idx, ["group_type", "group", "party",
                              "survey_pct", "ecological_r",
                              "consistency_flag"]].reset_index(drop=True)
