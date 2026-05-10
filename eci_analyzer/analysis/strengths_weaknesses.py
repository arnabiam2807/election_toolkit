"""StrengthsWeaknesses: descriptive party-by-party diagnostic.

This module surfaces FACTS about each party's electoral position. It is
intentionally NOT prescriptive — no "should do X to win" advice. Just:

  - Where the party is strong (won big margins, high vote share)
  - Where the party is weak (lost narrowly, vote share low)
  - Demographic patterns where the party over- and under-performs
  - Trend vs prior election (gains and losses)
  - Close-loss seats — where small swings mattered

Readers can draw their own strategic conclusions. We just show the data.
"""
from __future__ import annotations

import pandas as pd


class StrengthsWeaknesses:
    """Per-party diagnostic combining seat, demographic, and swing data."""

    def __init__(
        self,
        results: pd.DataFrame,
        previous: pd.DataFrame | None = None,
        demographics: pd.DataFrame | None = None,
    ):
        self.results = results.copy()
        self.previous = previous.copy() if previous is not None else None
        self.demographics = demographics.copy() if demographics is not None else None

    # ------------------------------------------------------------------
    def parties(self) -> list[str]:
        """List of all parties that contested at least 5 seats."""
        counts = self.results["party"].value_counts()
        return counts[counts >= 5].index.tolist()

    # ------------------------------------------------------------------
    def per_party_diagnostic(self, party: str) -> dict:
        """Full diagnostic for one party. Returns nested dict of findings."""
        party_rows = self.results[self.results["party"] == party]
        winners = party_rows[party_rows["position"] == 1]
        runners = party_rows[party_rows["position"] == 2]

        seats_contested = len(party_rows)
        seats_won = len(winners)
        seats_runner_up = len(runners)
        total_votes = int(party_rows["total_votes"].sum())
        statewide_total = int(self.results["total_votes"].sum())
        vote_share_state = round(total_votes / statewide_total * 100, 2) if statewide_total else 0
        strike_rate = round(seats_won / seats_contested * 100, 1) if seats_contested else 0

        return {
            "party": party,
            "summary": {
                "seats_contested": seats_contested,
                "seats_won": seats_won,
                "seats_runner_up": seats_runner_up,
                "vote_share_state_pct": vote_share_state,
                "strike_rate_pct": strike_rate,
            },
            "strongholds": self._strongholds(party, winners),
            "weaknesses": self._weaknesses(party, party_rows),
            "near_wins": self._near_wins(party, runners),
            "near_losses": self._near_losses(party, winners),
            "demographic_pattern": self._demographic_pattern(party),
            "swing": self._swing(party),
        }

    # ------------------------------------------------------------------
    def _strongholds(self, party: str, winners: pd.DataFrame) -> list[dict]:
        """Top-5 winning ACs by margin %."""
        top2 = self.results[self.results["position"].isin([1, 2])]
        top1 = top2[top2["position"] == 1][["ac_no", "ac_name", "party", "vote_share"]] \
            .rename(columns={"vote_share": "winner_share"})
        top2_only = top2[top2["position"] == 2][["ac_no", "vote_share"]] \
            .rename(columns={"vote_share": "runner_share"})
        merged = top1.merge(top2_only, on="ac_no", how="left")
        merged["margin_pp"] = merged["winner_share"] - merged["runner_share"]
        ours = merged[merged["party"] == party].sort_values("margin_pp", ascending=False)
        return [{
            "ac_no": int(r["ac_no"]),
            "ac_name": str(r["ac_name"]),
            "vote_share": round(float(r["winner_share"]), 1),
            "margin_pp": round(float(r["margin_pp"]), 1),
        } for _, r in ours.head(5).iterrows()]

    # ------------------------------------------------------------------
    def _weaknesses(self, party: str, party_rows: pd.DataFrame) -> list[dict]:
        """ACs where the party finished 3rd+ or below 10% — clearly weak."""
        weak = party_rows[(party_rows["position"] >= 3) | (party_rows["vote_share"] < 10)] \
            .sort_values("vote_share")
        return [{
            "ac_no": int(r["ac_no"]),
            "ac_name": str(r["ac_name"]),
            "position": int(r["position"]),
            "vote_share": round(float(r.get("vote_share", 0)), 1),
        } for _, r in weak.head(10).iterrows()]

    # ------------------------------------------------------------------
    def _near_wins(self, party: str, runners: pd.DataFrame) -> list[dict]:
        """Seats where the party came 2nd by < 5 percentage points.
        These are seats they could plausibly win with a small swing —
        but we DON'T tell them how. Just surface the seats."""
        # Need to compute the margin from the winner
        ac_to_winner_share = self.results[self.results["position"] == 1] \
            .set_index("ac_no")["vote_share"]
        runners = runners.copy()
        runners["winner_share"] = runners["ac_no"].map(ac_to_winner_share)
        runners["gap_pp"] = runners["winner_share"] - runners["vote_share"]
        close = runners[runners["gap_pp"] < 5].sort_values("gap_pp")
        return [{
            "ac_no": int(r["ac_no"]),
            "ac_name": str(r["ac_name"]),
            "their_share": round(float(r["vote_share"]), 1),
            "winner_share": round(float(r["winner_share"]), 1),
            "gap_pp": round(float(r["gap_pp"]), 1),
        } for _, r in close.head(10).iterrows()]

    # ------------------------------------------------------------------
    def _near_losses(self, party: str, winners: pd.DataFrame) -> list[dict]:
        """Seats they won by < 5 pp — vulnerable to a small swing."""
        ac_to_runner_share = self.results[self.results["position"] == 2] \
            .set_index("ac_no")["vote_share"]
        winners = winners.copy()
        winners["runner_share"] = winners["ac_no"].map(ac_to_runner_share)
        winners["margin_pp"] = winners["vote_share"] - winners["runner_share"]
        close = winners[winners["margin_pp"] < 5].sort_values("margin_pp")
        return [{
            "ac_no": int(r["ac_no"]),
            "ac_name": str(r["ac_name"]),
            "their_share": round(float(r["vote_share"]), 1),
            "margin_pp": round(float(r["margin_pp"]), 1),
        } for _, r in close.head(10).iterrows()]

    # ------------------------------------------------------------------
    def _demographic_pattern(self, party: str) -> list[dict]:
        """Where (demographically) the party over/underperformed.
        Computes correlation between demographic feature and party vote share.
        Returns features with significant correlation, ranked by strength."""
        if self.demographics is None:
            return []
        from scipy import stats

        # Compute party share per AC
        ac_total = self.results.groupby("ac_no")["total_votes"].sum()
        party_total = self.results[self.results["party"] == party] \
            .groupby("ac_no")["total_votes"].sum()
        share = (party_total / ac_total * 100).fillna(0).rename("share")

        merged = self.demographics.set_index("ac_no").join(share, how="inner")

        demo_cols = [c for c in ("sc_pct", "st_pct", "muslim_pct",
                                 "literacy_pct", "sex_ratio", "urban_pct")
                     if c in merged.columns]

        rows = []
        for col in demo_cols:
            valid = merged[[col, "share"]].dropna()
            if len(valid) < 5:
                continue
            r, p = stats.pearsonr(valid[col], valid["share"])
            if p > 0.05:
                continue  # only show statistically significant
            rows.append({
                "feature": col,
                "correlation_r": round(float(r), 3),
                "p_value": round(float(p), 4),
                "direction": "more votes" if r > 0 else "fewer votes",
                "strength": "strong" if abs(r) > 0.5 else ("moderate" if abs(r) > 0.3 else "weak"),
            })
        rows.sort(key=lambda x: abs(x["correlation_r"]), reverse=True)
        return rows

    # ------------------------------------------------------------------
    def _swing(self, party: str) -> dict | None:
        """Vote-share change from previous election."""
        if self.previous is None:
            return None
        cur_total = self.results["total_votes"].sum()
        cur_party = self.results[self.results["party"] == party]["total_votes"].sum()
        cur_share = (cur_party / cur_total * 100) if cur_total else 0

        prev_total = self.previous["total_votes"].sum()
        prev_party = self.previous[self.previous["party"] == party]["total_votes"].sum()
        prev_share = (prev_party / prev_total * 100) if prev_total else 0

        cur_seats = int((self.results[(self.results["party"] == party) &
                                       (self.results["position"] == 1)]).shape[0])
        prev_seats = int((self.previous[(self.previous["party"] == party) &
                                         (self.previous["position"] == 1)]).shape[0])

        return {
            "vote_share_change_pp": round(cur_share - prev_share, 2),
            "seat_change": cur_seats - prev_seats,
            "current_seats": cur_seats,
            "previous_seats": prev_seats,
            "current_vote_share": round(cur_share, 2),
            "previous_vote_share": round(prev_share, 2),
        }
