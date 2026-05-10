"""
CensusFetcher: Loads Census 2011 demographic data and maps it to constituencies.

LIMITATION: Census 2011 publishes data at District/Sub-district/Village level.
Mapping Census tracts to ECI constituencies (ACs) is non-trivial because AC
boundaries don't align with administrative boundaries. There are two practical
sources for AC-level demographics:

1. SHRUG (Socio-economic High-resolution Rural-Urban Geographic) Platform
   from DevDataLab - https://www.devdatalab.org/shrug
   Provides PC-level (parliamentary constituency) Census aggregates.
   AC-level requires geocoded village-to-AC mapping.

2. Lokniti-CSDS / Election Commission's own tabulations occasionally publish
   constituency-level SC/ST/Muslim shares.

3. For Muslim/religious composition specifically, there's no official AC-level
   census release; researchers typically use the Mishra Commission tabulations
   or estimate from polling-station-level booth assignments.

This fetcher accepts a pre-prepared mapping CSV with columns:
    state, ac_no, ac_name, total_pop, sc_pct, st_pct, muslim_pct,
    literacy_pct, sex_ratio, urban_pct
"""
from __future__ import annotations

from pathlib import Path
import pandas as pd


class CensusFetcher:
    """Loads pre-merged constituency-level demographic data."""

    REQUIRED_COLS = {"state", "ac_no"}
    DEMOGRAPHIC_COLS = [
        "total_pop", "sc_pct", "st_pct", "muslim_pct",
        "literacy_pct", "sex_ratio", "urban_pct",
    ]

    def __init__(self, csv_path: str | Path):
        self.csv_path = Path(csv_path)
        if not self.csv_path.exists():
            raise FileNotFoundError(
                f"Census mapping CSV not found at {csv_path}. "
                f"You need a CSV with constituency-level demographics. "
                f"Sources: SHRUG platform (PC-level), or build your own from "
                f"village-level Census 2011 + AC shapefiles."
            )

    def load(self, state: str | None = None) -> pd.DataFrame:
        df = pd.read_csv(self.csv_path)
        missing = self.REQUIRED_COLS - set(df.columns)
        if missing:
            raise ValueError(f"Census CSV missing required columns: {missing}")
        if state:
            df = df[df["state"].str.upper() == state.upper()]
        return df.reset_index(drop=True)
