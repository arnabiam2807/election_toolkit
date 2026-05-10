"""Gender turnout & voting patterns.

WHAT IS POSSIBLE WITH ECI DATA:
- Gender-wise turnout per AC (how many men vs women voted)
- Gender of candidates (winners / contestants)
- Correlation between female turnout share and party performance

WHAT IS NOT POSSIBLE:
- How women voted vs how men voted, for any specific party. This is a
  secret-ballot system; the only signal is post-poll survey data.

Required input columns (in turnout DataFrame):
    ac_no, total_electors_male, total_electors_female,
    voters_male, voters_female
"""
from __future__ import annotations

import pandas as pd


class GenderAnalysis:
    """Gender turnout and candidate gender analysis."""

    def __init__(self, results: pd.DataFrame, turnout: pd.DataFrame | None = None):
        self.results = results.copy()
        self.turnout = turnout.copy() if turnout is not None else None

    # ---------- Candidate-side analysis (always available) ----------

    def candidate_gender_breakdown(self) -> pd.DataFrame:
        """Number & % of male/female candidates per party."""
        if "candidate_gender" not in self.results.columns:
            raise ValueError(
                "Results lack 'candidate_gender'. LokDhaba provides this as 'Sex'."
            )
        df = self.results.copy()
        out = df.groupby(["party", "candidate_gender"]).size().unstack(fill_value=0)
        out["total"] = out.sum(axis=1)
        if "F" in out.columns:
            out["female_pct"] = (out["F"] / out["total"] * 100).round(1)
        return out.sort_values("total", ascending=False)

    def women_winners(self) -> pd.DataFrame:
        """Female winners per party."""
        winners = self.results[self.results["position"] == 1]
        if "candidate_gender" not in winners.columns:
            raise ValueError("Results lack 'candidate_gender'.")
        women = winners[winners["candidate_gender"] == "F"]
        return women[["ac_no", "ac_name", "candidate", "party", "vote_share"]] \
                   .reset_index(drop=True)

    def women_strike_rate(self) -> pd.DataFrame:
        """% of female candidates who won, by party."""
        if "candidate_gender" not in self.results.columns:
            raise ValueError("Results lack 'candidate_gender'.")
        df = self.results
        women = df[df["candidate_gender"] == "F"]
        contested = women.groupby("party").size().rename("women_contested")
        won = women[women["position"] == 1].groupby("party").size().rename("women_won")
        out = pd.concat([contested, won], axis=1).fillna(0).astype(int)
        out["strike_rate_pct"] = (out["women_won"] / out["women_contested"] * 100).round(1)
        return out.sort_values("women_won", ascending=False)

    # ---------- Voter-side analysis (needs turnout data) ----------

    def turnout_by_gender(self) -> pd.DataFrame:
        """Per-AC turnout split by gender + state aggregate."""
        if self.turnout is None:
            raise ValueError("Turnout DataFrame required for voter-side analysis.")
        t = self.turnout.copy()

        for col in ("total_electors_male", "total_electors_female",
                    "voters_male", "voters_female"):
            if col not in t.columns:
                raise ValueError(f"Turnout DataFrame missing column: {col}")

        t["male_turnout_pct"] = (t["voters_male"] / t["total_electors_male"] * 100).round(2)
        t["female_turnout_pct"] = (t["voters_female"] / t["total_electors_female"] * 100).round(2)
        t["female_minus_male"] = (t["female_turnout_pct"] - t["male_turnout_pct"]).round(2)
        return t

    def gender_turnout_summary(self) -> dict:
        """One-line summary: state-wide M/F turnout and gap."""
        t = self.turnout_by_gender()
        return {
            "state_male_turnout_pct": round(
                t["voters_male"].sum() / t["total_electors_male"].sum() * 100, 2
            ),
            "state_female_turnout_pct": round(
                t["voters_female"].sum() / t["total_electors_female"].sum() * 100, 2
            ),
            "n_acs_where_women_turnout_higher": int((t["female_minus_male"] > 0).sum()),
            "n_acs_where_men_turnout_higher": int((t["female_minus_male"] < 0).sum()),
        }

    def female_turnout_vs_party_share(self, party: str) -> pd.DataFrame:
        """Correlate female turnout % with party's vote share across ACs.

        ECOLOGICAL FALLACY WARNING: a positive correlation does NOT mean
        women voted for this party. It means the party did well in
        constituencies where women turned out more (which could be confounded
        by urbanisation, literacy, region, etc.).
        """
        from scipy import stats
        t = self.turnout_by_gender()[["ac_no", "female_turnout_pct"]]

        agg = self.results.groupby(["ac_no", "party"])["total_votes"].sum().reset_index()
        ac_totals = self.results.groupby("ac_no")["total_votes"].sum()
        agg["share"] = agg["total_votes"] / agg["ac_no"].map(ac_totals) * 100
        party_share = agg[agg["party"] == party][["ac_no", "share"]].rename(
            columns={"share": f"{party}_share"}
        )

        merged = t.merge(party_share, on="ac_no", how="inner").dropna()
        if len(merged) < 3:
            return pd.DataFrame()
        r, p = stats.pearsonr(merged["female_turnout_pct"], merged[f"{party}_share"])
        return pd.DataFrame([{
            "party": party,
            "n_constituencies": len(merged),
            "correlation_r": round(r, 3),
            "p_value": round(p, 4),
            "interpretation": (
                f"In ACs with higher female turnout, {party} got "
                f"{'higher' if r > 0 else 'lower'} vote share. "
                f"This is a CORRELATION, not a causal claim about how women voted."
            ),
        }])
