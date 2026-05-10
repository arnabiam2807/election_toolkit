"""Seat-wise winners, margins, and party tally."""
from __future__ import annotations
import pandas as pd


class SeatAnalysis:
    """Computes seat-level summaries: winners, margins, close contests."""

    def __init__(self, results: pd.DataFrame):
        required = {"ac_no", "ac_name", "candidate", "party", "total_votes", "position"}
        missing = required - set(results.columns)
        if missing:
            raise ValueError(f"Results DataFrame missing columns: {missing}")
        self.results = results.copy()

    def winners(self) -> pd.DataFrame:
        """One row per AC with winner details."""
        w = self.results[self.results["position"] == 1].copy()
        return w[["ac_no", "ac_name", "candidate", "party", "total_votes", "vote_share"]] \
                 .sort_values("ac_no").reset_index(drop=True)

    def margins(self) -> pd.DataFrame:
        """Victory margin (winner votes - runner-up votes) per AC."""
        top2 = self.results[self.results["position"].isin([1, 2])]
        pivot = top2.pivot_table(
            index=["ac_no", "ac_name"],
            columns="position",
            values=["total_votes", "candidate", "party", "vote_share"],
            aggfunc="first",
        )
        # Flatten: ('total_votes', 1) -> 'votes_winner'
        pivot.columns = [
            f"{col[0]}_{'winner' if col[1] == 1 else 'runnerup'}"
            for col in pivot.columns
        ]
        pivot = pivot.reset_index()
        pivot["margin_votes"] = pivot["total_votes_winner"] - pivot["total_votes_runnerup"]
        if "vote_share_winner" in pivot.columns:
            pivot["margin_pct"] = pivot["vote_share_winner"] - pivot["vote_share_runnerup"]
        return pivot.sort_values("margin_votes").reset_index(drop=True)

    def close_contests(self, threshold_pct: float = 5.0) -> pd.DataFrame:
        """ACs decided by less than `threshold_pct` percentage points."""
        m = self.margins()
        if "margin_pct" not in m.columns:
            return m.head(0)
        return m[m["margin_pct"] < threshold_pct].reset_index(drop=True)

    def party_tally(self, by: str = "party") -> pd.DataFrame:
        """Seats won + total vote share by party (or alliance, if column exists)."""
        if by not in self.results.columns:
            raise ValueError(f"Column '{by}' not in results")

        winners = self.winners()
        seats = winners[by].value_counts().rename("seats_won")

        # Vote share = total party votes / total all votes
        total = self.results.groupby(by)["total_votes"].sum()
        grand_total = self.results["total_votes"].sum()
        vote_pct = (total / grand_total * 100).rename("vote_share_pct")

        candidates_run = self.results[by].value_counts().rename("seats_contested")

        out = pd.concat([seats, candidates_run, total.rename("total_votes"), vote_pct], axis=1)
        out["seats_won"] = out["seats_won"].fillna(0).astype(int)
        out["strike_rate_pct"] = (out["seats_won"] / out["seats_contested"] * 100).round(2)
        return out.sort_values("seats_won", ascending=False).reset_index()

    def vote_share_seat_share_gap(self) -> pd.DataFrame:
        """Detect disproportionality: parties getting many seats per vote vs few."""
        tally = self.party_tally()
        total_seats = self.winners().shape[0]
        tally["seat_share_pct"] = (tally["seats_won"] / total_seats * 100).round(2)
        tally["disproportionality"] = (tally["seat_share_pct"] - tally["vote_share_pct"]).round(2)
        return tally[["party", "vote_share_pct", "seat_share_pct", "disproportionality"]] \
                  .sort_values("disproportionality", ascending=False)
