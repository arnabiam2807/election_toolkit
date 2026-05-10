"""
TCPDFetcher: Pulls cleaned election data from Trivedi Centre for Political Data
(LokDhaba), which is the standard cleaned ECI data used by political scientists.

LokDhaba: https://lokdhaba.ashoka.edu.in/
TCPD provides AC-level and PC-level results going back to 1962, with consistent
constituency naming, alliance tagging, and incumbency markers.

ACCESS: LokDhaba requires (free) registration to download CSVs. This fetcher
assumes you have downloaded the relevant CSVs locally. It standardizes the
column names so downstream analysis works regardless of source.

Typical LokDhaba columns:
    State_Name, Year, Constituency_No, Constituency_Name, Candidate, Sex,
    Party, Votes, Vote_Share_Percentage, Position, Alliance, Last_Poll,
    MyNeta_education, MyNeta_age, ...
"""
from __future__ import annotations

from pathlib import Path
import pandas as pd

# Map LokDhaba column names to our standard schema
LOKDHABA_RENAME = {
    "State_Name": "state",
    "Year": "year",
    "Constituency_No": "ac_no",
    "Constituency_Name": "ac_name",
    "Candidate": "candidate",
    "Sex": "candidate_gender",
    "Party": "party",
    "Votes": "total_votes",
    "Vote_Share_Percentage": "vote_share",
    "Position": "position",
    "Alliance": "alliance",
    "MyNeta_education": "education",
    "MyNeta_age": "age",
    "Constituency_Type": "constituency_type",  # GEN/SC/ST
    "Turnout_Percentage": "turnout_pct",
}


class TCPDFetcher:
    """Loads pre-downloaded LokDhaba/TCPD CSV files."""

    def __init__(self, csv_path: str | Path):
        self.csv_path = Path(csv_path)
        if not self.csv_path.exists():
            raise FileNotFoundError(
                f"LokDhaba CSV not found at {csv_path}. "
                f"Download from https://lokdhaba.ashoka.edu.in/ "
                f"(free registration) and place the CSV here."
            )

    def load(self, state: str | None = None, year: int | None = None) -> pd.DataFrame:
        """Load and standardize the data, optionally filtering by state/year."""
        df = pd.read_csv(self.csv_path)
        df = df.rename(columns={k: v for k, v in LOKDHABA_RENAME.items() if k in df.columns})

        if state and "state" in df.columns:
            df = df[df["state"].str.upper() == state.upper()]
        if year and "year" in df.columns:
            df = df[df["year"] == year]

        # Coerce numerics
        for col in ("total_votes", "vote_share", "position", "ac_no", "year", "turnout_pct"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        return df.reset_index(drop=True)

    @staticmethod
    def winners_only(df: pd.DataFrame) -> pd.DataFrame:
        """Filter to just the winning candidate per AC."""
        return df[df["position"] == 1].copy()

    @staticmethod
    def top_two(df: pd.DataFrame) -> pd.DataFrame:
        """Filter to top 2 candidates per AC (for margin calculations)."""
        return df[df["position"].isin([1, 2])].copy()
