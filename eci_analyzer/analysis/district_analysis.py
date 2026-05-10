"""District/region-wise aggregations."""
from __future__ import annotations
import pandas as pd


class DistrictAnalysis:
    """Aggregates seat results to district or region level.

    Requires the results DataFrame to have a 'district' column. If your raw
    data lacks this, you'll need a mapping CSV (ac_no -> district), which
    most state ECI publications provide as a delimitation table.
    """

    def __init__(self, results: pd.DataFrame, district_map: pd.DataFrame | None = None):
        self.results = results.copy()
        if "district" not in self.results.columns:
            if district_map is None:
                raise ValueError(
                    "Results lack 'district' column. Provide a district_map "
                    "DataFrame with columns ['ac_no', 'district']."
                )
            self.results = self.results.merge(district_map, on="ac_no", how="left")

    def seats_by_district(self, party_col: str = "party") -> pd.DataFrame:
        """Cross-tab: districts as rows, parties as columns, seat counts as values."""
        winners = self.results[self.results["position"] == 1]
        return winners.pivot_table(
            index="district",
            columns=party_col,
            values="ac_no",
            aggfunc="count",
            fill_value=0,
        )

    def vote_share_by_district(self, party_col: str = "party") -> pd.DataFrame:
        """Vote share % per party per district."""
        agg = self.results.groupby(["district", party_col])["total_votes"].sum().reset_index()
        district_totals = self.results.groupby("district")["total_votes"].sum()
        agg["district_total"] = agg["district"].map(district_totals)
        agg["vote_share_pct"] = (agg["total_votes"] / agg["district_total"] * 100).round(2)
        return agg.pivot(index="district", columns=party_col, values="vote_share_pct").fillna(0)

    def district_dominance(self, party_col: str = "party") -> pd.DataFrame:
        """For each district, identify the dominant party (most seats)."""
        seats = self.seats_by_district(party_col)
        # Compute aggregates on numeric DataFrame BEFORE adding string columns
        dominant_party = seats.idxmax(axis=1)
        dominant_seats = seats.max(axis=1)
        total_seats = seats.sum(axis=1)
        out = pd.DataFrame({
            "dominant_party": dominant_party,
            "dominant_seats": dominant_seats,
            "total_seats": total_seats,
            "dominance_pct": (dominant_seats / total_seats * 100).round(1),
        })
        return out.sort_values("dominance_pct", ascending=False)
