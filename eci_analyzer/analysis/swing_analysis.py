"""Swing analysis: vote share & seat shifts vs prior election."""
from __future__ import annotations

import pandas as pd


class SwingAnalysis:
    """Compares two elections to compute swings."""

    def __init__(self, current: pd.DataFrame, previous: pd.DataFrame):
        for df, name in [(current, "current"), (previous, "previous")]:
            if "party" not in df.columns or "total_votes" not in df.columns:
                raise ValueError(f"'{name}' DataFrame needs 'party' and 'total_votes'")
        self.current = current.copy()
        self.previous = previous.copy()

    @staticmethod
    def _party_share(df: pd.DataFrame) -> pd.Series:
        return df.groupby("party")["total_votes"].sum() / df["total_votes"].sum() * 100

    def state_level_swing(self) -> pd.DataFrame:
        """State-wide vote share change for each party."""
        cur = self._party_share(self.current).rename("current_share_pct")
        prev = self._party_share(self.previous).rename("previous_share_pct")
        out = pd.concat([prev, cur], axis=1).fillna(0)
        out["swing_pp"] = (out["current_share_pct"] - out["previous_share_pct"]).round(2)
        return out.sort_values("swing_pp", ascending=False).round(2)

    def seat_change(self) -> pd.DataFrame:
        """Seat count change per party."""
        cur_winners = self.current[self.current["position"] == 1]["party"].value_counts() \
                          .rename("current_seats")
        prev_winners = self.previous[self.previous["position"] == 1]["party"].value_counts() \
                            .rename("previous_seats")
        out = pd.concat([prev_winners, cur_winners], axis=1).fillna(0).astype(int)
        out["seat_change"] = out["current_seats"] - out["previous_seats"]
        return out.sort_values("seat_change", ascending=False)

    def constituency_level_swing(self, party: str) -> pd.DataFrame:
        """For each AC, the party's vote share change."""
        def per_ac_share(df, party):
            tot = df.groupby("ac_no")["total_votes"].sum()
            p = df[df["party"] == party].groupby("ac_no")["total_votes"].sum()
            return (p / tot * 100).rename(f"{party}_share")

        cur = per_ac_share(self.current, party)
        prev = per_ac_share(self.previous, party)
        out = pd.concat(
            [prev.rename("previous_share"), cur.rename("current_share")], axis=1
        ).fillna(0)
        out["swing_pp"] = (out["current_share"] - out["previous_share"]).round(2)
        return out.sort_values("swing_pp").round(2)

    def flipped_seats(self) -> pd.DataFrame:
        """ACs where the winning party changed between elections."""
        cur_w = self.current[self.current["position"] == 1][["ac_no", "ac_name", "party"]] \
                    .rename(columns={"party": "current_winner"})
        prev_w = self.previous[self.previous["position"] == 1][["ac_no", "party"]] \
                     .rename(columns={"party": "previous_winner"})
        merged = cur_w.merge(prev_w, on="ac_no", how="inner")
        flipped = merged[merged["current_winner"] != merged["previous_winner"]]
        return flipped.reset_index(drop=True)
