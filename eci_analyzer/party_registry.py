"""
Party registry: metadata for political parties relevant to Indian elections.

Provides:
  - State-specific list of parties that have contested recent elections
  - Alliance tagging (NDA, INDIA, Third Front, etc.)
  - Conventional colors used in Indian electoral graphics
  - Aliases (e.g., "BJP", "Bharatiya Janata Party", "Bhartiya Janta Party"
    all map to the same canonical key)
  - Ideology tags (left, center-left, center, center-right, right, regional)

USAGE:
    from eci_analyzer.party_registry import PartyRegistry
    reg = PartyRegistry()
    parties = reg.parties_for_state("West Bengal")
    color = reg.color("TMC")
    canonical = reg.canonicalize("Trinamool")  # -> "TMC"
    alliance = reg.alliance("BJP", year=2024)  # -> "NDA"

This registry is intentionally NOT exhaustive — it covers parties that have
won at least one seat or polled >2% in recent state assemblies. Edit
party_registry.json to add more.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Party:
    short: str               # canonical short code, e.g. "TMC"
    full: str                # full name
    aliases: list[str] = field(default_factory=list)
    color: str = "#888888"   # hex color
    ideology: str = "regional"  # left|center-left|center|center-right|right|regional
    states: list[str] = field(default_factory=list)  # primary contesting states
    is_national: bool = False
    alliances: dict[int, str] = field(default_factory=dict)  # year -> alliance tag

    def matches(self, name: str) -> bool:
        """Case-insensitive matching against short, full, or any alias."""
        candidates = [self.short, self.full] + self.aliases
        norm = name.strip().lower()
        return any(c.strip().lower() == norm for c in candidates)


# ----------------------------------------------------------------------
# Master party list. Add to this as needed.
# Colors are conventional choices used in Indian electoral journalism (e.g.,
# saffron for BJP, grey-blue for INC, green for TMC, dark green for AIMIM).
# ----------------------------------------------------------------------
_PARTIES: list[Party] = [
    # === National parties ===
    Party("BJP", "Bharatiya Janata Party",
          aliases=["Bharatiya Janta Party", "Bhartiya Janta Party", "B.J.P."],
          color="#FF9933", ideology="right", is_national=True,
          states=["*"],
          alliances={2014: "NDA", 2019: "NDA", 2024: "NDA", 2026: "NDA"}),

    Party("INC", "Indian National Congress",
          aliases=["Congress", "Cong", "I.N.C."],
          color="#19AAED", ideology="center-left", is_national=True,
          states=["*"],
          alliances={2014: "UPA", 2019: "UPA", 2024: "INDIA", 2026: "INDIA"}),

    Party("BSP", "Bahujan Samaj Party",
          aliases=["B.S.P."],
          color="#22409A", ideology="left", is_national=True,
          states=["Uttar Pradesh", "Madhya Pradesh", "Punjab", "Haryana"]),

    Party("CPI(M)", "Communist Party of India (Marxist)",
          aliases=["CPM", "CPIM", "Communist Party of India-Marxist"],
          color="#CC0000", ideology="left", is_national=True,
          states=["Kerala", "West Bengal", "Tamil Nadu", "Tripura"],
          alliances={2024: "INDIA", 2026: "INDIA"}),

    Party("CPI", "Communist Party of India",
          color="#B30000", ideology="left", is_national=True,
          states=["Kerala", "Tamil Nadu", "Bihar"],
          alliances={2024: "INDIA", 2026: "INDIA"}),

    Party("AAP", "Aam Aadmi Party",
          aliases=["Aam Adami Party"],
          color="#019934", ideology="center", is_national=True,
          states=["Delhi", "Punjab", "Goa", "Gujarat"]),

    Party("NCP-SP", "Nationalist Congress Party (Sharadchandra Pawar)",
          aliases=["NCP (Sharad Pawar)", "NCP(SP)", "NCP - SP"],
          color="#0093DD", ideology="center", is_national=True,
          states=["Maharashtra"],
          alliances={2024: "INDIA"}),

    Party("NCP", "Nationalist Congress Party (Ajit Pawar)",
          aliases=["NCP (Ajit Pawar)", "NCP(AP)"],
          color="#00A0E2", ideology="center", is_national=True,
          states=["Maharashtra"],
          alliances={2024: "NDA"}),

    # === Regional - West Bengal ===
    Party("TMC", "All India Trinamool Congress",
          aliases=["AITC", "Trinamool", "Trinamool Congress"],
          color="#20C997", ideology="regional", is_national=False,
          states=["West Bengal", "Tripura", "Goa"],
          alliances={2024: "INDIA", 2026: "INDIA"}),

    Party("ISF", "Indian Secular Front",
          color="#005538", ideology="regional",
          states=["West Bengal"],
          alliances={2021: "Sanyukta Morcha"}),

    # === Regional - Tamil Nadu ===
    Party("DMK", "Dravida Munnetra Kazhagam",
          color="#E6191A", ideology="regional",
          states=["Tamil Nadu", "Puducherry"],
          alliances={2024: "INDIA", 2026: "INDIA"}),

    Party("AIADMK", "All India Anna Dravida Munnetra Kazhagam",
          aliases=["ADMK"],
          color="#0BB14B", ideology="regional",
          states=["Tamil Nadu", "Puducherry"]),

    Party("VCK", "Viduthalai Chiruthaigal Katchi",
          color="#0066CC", ideology="left",
          states=["Tamil Nadu"],
          alliances={2024: "INDIA"}),

    Party("MDMK", "Marumalarchi Dravida Munnetra Kazhagam",
          color="#FFCC00", ideology="regional",
          states=["Tamil Nadu"],
          alliances={2024: "INDIA"}),

    Party("PMK", "Pattali Makkal Katchi",
          color="#FFFF00", ideology="regional",
          states=["Tamil Nadu"]),

    Party("NTK", "Naam Tamilar Katchi",
          color="#FF0000", ideology="regional",
          states=["Tamil Nadu"]),

    Party("TVK", "Tamilaga Vettri Kazhagam",
          color="#A52A2A", ideology="regional",
          states=["Tamil Nadu"]),

    # === Regional - Uttar Pradesh ===
    Party("SP", "Samajwadi Party",
          color="#E60000", ideology="center-left",
          states=["Uttar Pradesh"],
          alliances={2024: "INDIA", 2026: "INDIA"}),

    Party("RLD", "Rashtriya Lok Dal",
          color="#118011", ideology="regional",
          states=["Uttar Pradesh", "Haryana"],
          alliances={2024: "NDA"}),

    Party("AD(S)", "Apna Dal (Sonelal)",
          aliases=["Apna Dal", "ADS"],
          color="#FF4500", ideology="regional",
          states=["Uttar Pradesh"],
          alliances={2024: "NDA", 2026: "NDA"}),

    Party("SBSP", "Suheldev Bharatiya Samaj Party",
          color="#5B9A2F", ideology="regional",
          states=["Uttar Pradesh"],
          alliances={2024: "NDA"}),

    # === Regional - Bihar ===
    Party("RJD", "Rashtriya Janata Dal",
          color="#01693E", ideology="center-left",
          states=["Bihar", "Jharkhand"],
          alliances={2024: "INDIA", 2026: "INDIA"}),

    Party("JD(U)", "Janata Dal (United)",
          aliases=["JDU"],
          color="#018749", ideology="center",
          states=["Bihar"],
          alliances={2024: "NDA", 2026: "NDA"}),

    Party("LJP(RV)", "Lok Janshakti Party (Ram Vilas)",
          aliases=["LJPRV", "LJP-RV", "Lok Janshakti Party (Ramvilas)",
                   "Lok Jan Shakti Party (Ram Vilas)"],
          color="#7E45BF", ideology="regional",
          states=["Bihar"],
          alliances={2024: "NDA"}),

    Party("HAM", "Hindustani Awam Morcha",
          color="#0066CC", ideology="regional",
          states=["Bihar"],
          alliances={2024: "NDA"}),

    Party("CPI(ML)", "Communist Party of India (Marxist-Leninist) Liberation",
          aliases=["CPIML", "CPI-ML"],
          color="#990000", ideology="left",
          states=["Bihar", "Jharkhand"],
          alliances={2024: "INDIA"}),

    # === Regional - Maharashtra ===
    Party("SHS", "Shiv Sena (Eknath Shinde)",
          aliases=["Shiv Sena (SHS)", "Shivsena (Eknath Shinde Group)",
                   "Shiv Sena", "Shivsena"],
          color="#FF6600", ideology="right",
          states=["Maharashtra"],
          alliances={2024: "NDA"}),

    Party("SHS-UBT", "Shiv Sena (Uddhav Balasaheb Thackeray)",
          aliases=["Shiv Sena (UBT)", "Shivsena (Uddhav Thackeray Group)",
                   "SHSUBT"],
          color="#FFAA00", ideology="right",
          states=["Maharashtra"],
          alliances={2024: "INDIA"}),

    Party("MNS", "Maharashtra Navnirman Sena",
          color="#1976D2", ideology="regional",
          states=["Maharashtra"]),

    Party("VBA", "Vanchit Bahujan Aghadi",
          color="#003366", ideology="left",
          states=["Maharashtra"]),

    # === Regional - Andhra Pradesh / Telangana ===
    Party("YSRCP", "YSR Congress Party",
          aliases=["YSRC", "Yuvajana Sramika Rythu Congress Party"],
          color="#3399FF", ideology="regional",
          states=["Andhra Pradesh"]),

    Party("TDP", "Telugu Desam Party",
          aliases=["Telegu Desam Party"],
          color="#FFCC00", ideology="regional",
          states=["Andhra Pradesh", "Telangana"],
          alliances={2024: "NDA"}),

    Party("JSP", "Jana Sena Party",
          color="#E50000", ideology="regional",
          states=["Andhra Pradesh"],
          alliances={2024: "NDA"}),

    Party("BRS", "Bharat Rashtra Samithi",
          aliases=["TRS"],
          color="#E80E0E", ideology="regional",
          states=["Telangana"]),

    Party("AIMIM", "All India Majlis-e-Ittehadul Muslimeen",
          aliases=["MIM", "All India Majlis -e- Ittehadul Muslimeen"],
          color="#005538", ideology="regional",
          states=["Telangana", "Maharashtra", "Bihar", "Uttar Pradesh"]),

    # === Regional - Odisha, Jharkhand ===
    Party("BJD", "Biju Janata Dal",
          color="#1E8449", ideology="regional",
          states=["Odisha"]),

    Party("JMM", "Jharkhand Mukti Morcha",
          color="#006400", ideology="regional",
          states=["Jharkhand"],
          alliances={2024: "INDIA"}),

    # === Regional - Karnataka ===
    Party("JD(S)", "Janata Dal (Secular)",
          aliases=["JDS"],
          color="#138808", ideology="center",
          states=["Karnataka"],
          alliances={2024: "NDA"}),

    # === Regional - Punjab ===
    Party("SAD", "Shiromani Akali Dal",
          color="#1B4D89", ideology="right",
          states=["Punjab"]),

    # === Regional - Assam, NE ===
    Party("AIUDF", "All India United Democratic Front",
          color="#1A5F7A", ideology="regional",
          states=["Assam"]),

    Party("AGP", "Asom Gana Parishad",
          color="#00529B", ideology="regional",
          states=["Assam"],
          alliances={2024: "NDA"}),

    Party("BPF", "Bodoland Peoples Front",
          aliases=["Bodoland Peoples"],
          color="#FFD700", ideology="regional",
          states=["Assam"]),

    Party("UPPL", "United People's Party Liberal",
          aliases=["United People's Party, Liberal"],
          color="#FF8C00", ideology="regional",
          states=["Assam"],
          alliances={2024: "NDA"}),

    # === J&K ===
    Party("JKNC", "Jammu & Kashmir National Conference",
          aliases=["NC", "Jammu and Kashmir National Conference"],
          color="#A52A2A", ideology="regional",
          states=["Jammu and Kashmir"],
          alliances={2024: "INDIA"}),

    Party("JKPDP", "Jammu and Kashmir Peoples Democratic Party",
          aliases=["PDP"],
          color="#0F6E2C", ideology="regional",
          states=["Jammu and Kashmir"]),

    # === Generic catch-alls ===
    Party("IND", "Independent",
          aliases=["Independents"],
          color="#888888", ideology="regional",
          states=["*"]),

    Party("NOTA", "None Of The Above",
          color="#444444", ideology="regional",
          states=["*"]),

    Party("OTH", "Others",
          aliases=["Other", "Any other"],
          color="#AAAAAA", ideology="regional",
          states=["*"]),
]


class PartyRegistry:
    """State-aware party metadata lookup."""

    def __init__(self, parties: Optional[list[Party]] = None):
        self._parties = parties or _PARTIES
        # Build alias index for fast lookup
        self._index: dict[str, Party] = {}
        for p in self._parties:
            for name in [p.short, p.full] + p.aliases:
                self._index[self._normalize(name)] = p

    @staticmethod
    def _normalize(name: str) -> str:
        # Lowercase, strip whitespace and punctuation
        return re.sub(r"[\s\.\(\)\-]+", "", name.strip().lower())

    def find(self, name: str) -> Optional[Party]:
        """Look up a party by any of its names. Returns None if unknown."""
        return self._index.get(self._normalize(name))

    def canonicalize(self, name: str) -> str:
        """Return canonical short code, or the input if unknown."""
        p = self.find(name)
        return p.short if p else name

    def color(self, name: str, default: str = "#888888") -> str:
        p = self.find(name)
        return p.color if p else default

    def alliance(self, name: str, year: int) -> Optional[str]:
        p = self.find(name)
        if not p:
            return None
        return p.alliances.get(year)

    def parties_for_state(self, state: str, include_national: bool = True) -> list[Party]:
        """Return parties that contest in this state."""
        out = []
        for p in self._parties:
            if "*" in p.states:
                if include_national or not p.is_national:
                    out.append(p)
            elif state in p.states:
                out.append(p)
        return out

    def all_aliases(self) -> dict[str, str]:
        """Return alias -> canonical short for all parties (handy for renaming)."""
        return {alias: p.short for p in self._parties
                for alias in [p.short, p.full] + p.aliases}

    def color_map(self, parties: list[str]) -> dict[str, str]:
        """Build {party_name: color} map for a list of parties (used by charts)."""
        return {p: self.color(p) for p in parties}

    def to_dataframe(self):
        """Export as a pandas DataFrame for inspection."""
        import pandas as pd
        rows = []
        for p in self._parties:
            rows.append({
                "short": p.short, "full": p.full,
                "aliases": "|".join(p.aliases),
                "color": p.color, "ideology": p.ideology,
                "states": "|".join(p.states),
                "is_national": p.is_national,
                "alliances": json.dumps(p.alliances),
            })
        return pd.DataFrame(rows)


# Global default instance
DEFAULT_REGISTRY = PartyRegistry()


def canonicalize_party_column(df, column: str = "party",
                                registry: Optional[PartyRegistry] = None):
    """Replace party names in a DataFrame column with canonical short codes."""
    reg = registry or DEFAULT_REGISTRY
    df = df.copy()
    df[column] = df[column].astype(str).map(lambda x: reg.canonicalize(x))
    return df


def annotate_alliance(df, year: int,
                       column: str = "party",
                       registry: Optional[PartyRegistry] = None):
    """Add an 'alliance' column to a results DataFrame for the given year."""
    reg = registry or DEFAULT_REGISTRY
    df = df.copy()
    df["alliance"] = df[column].apply(lambda x: reg.alliance(x, year) or x)
    return df
