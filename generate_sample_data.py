"""
Generates realistic synthetic election data for a fictional state, then runs
the full pipeline. Used both as a smoke test and as a demo when real ECI data
isn't available.

Produces:
    sample_data/results_2024.csv
    sample_data/results_2019.csv
    sample_data/demographics.csv
    sample_data/turnout.csv
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)

# Fictional state with 60 ACs across 8 districts
DISTRICTS = ["North", "South", "East", "West", "Central",
             "Hill", "Coast", "Border"]
N_AC = 60

PARTIES_2024 = ["BJP", "INC", "RJP", "LeftFront", "IND"]
PARTIES_2019 = ["BJP", "INC", "RJP", "LeftFront", "IND"]


def _generate_demographics() -> pd.DataFrame:
    rows = []
    for ac in range(1, N_AC + 1):
        district = DISTRICTS[min((ac - 1) // (N_AC // len(DISTRICTS)), len(DISTRICTS) - 1)]
        # Demographic profile varies by district to create real correlations
        if district in ("Hill", "Border"):
            st_pct = RNG.uniform(15, 45)
            sc_pct = RNG.uniform(8, 18)
            muslim_pct = RNG.uniform(2, 10)
            urban_pct = RNG.uniform(10, 25)
        elif district in ("Coast", "South"):
            st_pct = RNG.uniform(2, 8)
            sc_pct = RNG.uniform(10, 20)
            muslim_pct = RNG.uniform(15, 35)
            urban_pct = RNG.uniform(35, 70)
        else:
            st_pct = RNG.uniform(3, 12)
            sc_pct = RNG.uniform(15, 28)
            muslim_pct = RNG.uniform(8, 22)
            urban_pct = RNG.uniform(20, 55)
        rows.append({
            "state": "Sampleland",
            "ac_no": ac,
            "ac_name": f"AC-{ac:02d}",
            "district": district,
            "total_pop": int(RNG.integers(180_000, 350_000)),
            "sc_pct": round(sc_pct, 2),
            "st_pct": round(st_pct, 2),
            "muslim_pct": round(muslim_pct, 2),
            "literacy_pct": round(RNG.uniform(60, 88), 2),
            "sex_ratio": int(RNG.integers(900, 1020)),
            "urban_pct": round(urban_pct, 2),
        })
    return pd.DataFrame(rows)


def _generate_election(demo: pd.DataFrame, year: int) -> pd.DataFrame:
    """Generate plausible election results with demographic correlations baked in."""
    rows = []

    # Party "leans" by demographic feature
    # Positive coefficient = party does better as feature rises
    if year == 2024:
        leans = {
            "BJP":       {"sc_pct": -0.2, "st_pct": 0.1, "muslim_pct": -0.6, "urban_pct": 0.3, "base": 38},
            "INC":       {"sc_pct": 0.1, "st_pct": 0.0, "muslim_pct": 0.3, "urban_pct": -0.1, "base": 28},
            "RJP":       {"sc_pct": 0.4, "st_pct": -0.1, "muslim_pct": 0.4, "urban_pct": -0.3, "base": 18},
            "LeftFront": {"sc_pct": 0.2, "st_pct": 0.3, "muslim_pct": 0.1, "urban_pct": 0.2, "base": 10},
            "IND":       {"sc_pct": 0.0, "st_pct": 0.1, "muslim_pct": 0.0, "urban_pct": 0.0, "base": 6},
        }
    else:  # 2019: BJP weaker, INC stronger
        leans = {
            "BJP":       {"sc_pct": -0.2, "st_pct": 0.1, "muslim_pct": -0.5, "urban_pct": 0.2, "base": 30},
            "INC":       {"sc_pct": 0.1, "st_pct": 0.0, "muslim_pct": 0.4, "urban_pct": 0.0, "base": 35},
            "RJP":       {"sc_pct": 0.3, "st_pct": -0.1, "muslim_pct": 0.3, "urban_pct": -0.3, "base": 17},
            "LeftFront": {"sc_pct": 0.2, "st_pct": 0.3, "muslim_pct": 0.1, "urban_pct": 0.2, "base": 12},
            "IND":       {"sc_pct": 0.0, "st_pct": 0.1, "muslim_pct": 0.0, "urban_pct": 0.0, "base": 6},
        }

    for _, ac in demo.iterrows():
        electors = int(RNG.integers(150_000, 280_000))
        turnout_pct = RNG.uniform(65, 82)
        votes_cast = int(electors * turnout_pct / 100)

        # Compute vote share for each party using lean structure + noise
        shares = {}
        for party, params in leans.items():
            score = params["base"]
            score += params["sc_pct"] * (ac["sc_pct"] - 18)
            score += params["st_pct"] * (ac["st_pct"] - 12)
            score += params["muslim_pct"] * (ac["muslim_pct"] - 14)
            score += params["urban_pct"] * (ac["urban_pct"] - 35)
            score += RNG.normal(0, 5)  # noise
            shares[party] = max(score, 1)

        # Normalize to 100%
        total = sum(shares.values())
        shares = {p: s / total * 100 for p, s in shares.items()}

        # Convert shares to votes
        ranked = sorted(shares.items(), key=lambda x: x[1], reverse=True)
        for pos, (party, share) in enumerate(ranked, start=1):
            votes = int(votes_cast * share / 100)
            rows.append({
                "state": "Sampleland",
                "year": year,
                "ac_no": ac["ac_no"],
                "ac_name": ac["ac_name"],
                "district": ac["district"],
                "constituency_type": "GEN",
                "candidate": f"Candidate-{ac['ac_no']}-{party}",
                "candidate_gender": RNG.choice(["M", "F"], p=[0.88, 0.12]),
                "party": party,
                "alliance": party,  # simplified
                "total_votes": votes,
                "vote_share": round(share, 2),
                "position": pos,
                "turnout_pct": round(turnout_pct, 2),
            })

    return pd.DataFrame(rows)


def _generate_turnout(results: pd.DataFrame) -> pd.DataFrame:
    """Per-AC gender turnout. Female turnout slightly higher than male in some districts."""
    rows = []
    for ac_no in results["ac_no"].unique():
        ac_rows = results[results["ac_no"] == ac_no]
        district = ac_rows.iloc[0]["district"]
        total_voters = ac_rows["total_votes"].sum()

        male_electors = int(RNG.integers(85_000, 145_000))
        female_electors = int(RNG.integers(80_000, 140_000))

        # Female turnout slightly higher in coast/south, lower in border/hill
        f_turnout = RNG.uniform(72, 85) if district in ("Coast", "South") else RNG.uniform(55, 72)
        m_turnout = RNG.uniform(68, 80)

        rows.append({
            "ac_no": ac_no,
            "total_electors_male": male_electors,
            "total_electors_female": female_electors,
            "voters_male": int(male_electors * m_turnout / 100),
            "voters_female": int(female_electors * f_turnout / 100),
        })
    return pd.DataFrame(rows)


def _generate_sir_rolls(demo: pd.DataFrame, results: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate plausible SIR draft and final rolls.

    Draft has more electors than Final (deletions remove voters between them).
    Deletions are biased toward higher-muslim_pct ACs to mimic the WB pattern.
    """
    draft_rows = []
    final_rows = []
    for _, ac in demo.iterrows():
        male_electors = int(RNG.integers(85_000, 145_000))
        female_electors = int(RNG.integers(80_000, 140_000))
        third = int(RNG.integers(20, 200))
        total_draft = male_electors + female_electors + third

        # Deletion rate: baseline 5%, +0.15% per pp of muslim_pct above 14
        # (mimics the WB pattern where Muslim-heavy districts saw heavier cuts)
        base_rate = 0.05
        adjusted = base_rate + max(0, ac["muslim_pct"] - 14) * 0.0015
        adjusted += RNG.normal(0, 0.01)
        adjusted = max(0.01, min(0.18, adjusted))

        # Slight gender skew: women deleted at marginally higher rate
        m_rate = adjusted * RNG.uniform(0.85, 1.0)
        f_rate = adjusted * RNG.uniform(1.0, 1.18)

        m_final = int(male_electors * (1 - m_rate))
        f_final = int(female_electors * (1 - f_rate))
        third_final = int(third * (1 - adjusted))
        total_final = m_final + f_final + third_final

        draft_rows.append({
            "ac_no": ac["ac_no"], "ac_name": ac["ac_name"],
            "district": ac["district"], "polling_stations": int(RNG.integers(280, 420)),
            "male": male_electors, "female": female_electors,
            "third_gender": third, "total": total_draft, "roll_type": "draft",
        })
        final_rows.append({
            "ac_no": ac["ac_no"], "ac_name": ac["ac_name"],
            "district": ac["district"], "phase": 1 if ac["ac_no"] <= 30 else 2,
            "male": m_final, "female": f_final,
            "third_gender": third_final, "total": total_final, "roll_type": "final",
        })

    draft_df = pd.DataFrame(draft_rows)
    final_df = pd.DataFrame(final_rows)

    # Add the derived columns SIRFetcher would compute
    for df in (draft_df, final_df):
        df["female_share_pct"] = (df["female"] / df["total"] * 100).round(2)
        df["sex_ratio"] = (df["female"] / df["male"] * 1000).round(0)
        df["constituency_type"] = "GEN"

    return draft_df, final_df


def _generate_survey_crosstab() -> pd.DataFrame:
    """Generate a plausible post-poll crosstab CSV (toplines from a fictional
    survey published in The Hindu)."""
    rows = [
        # religion × party (mimics Lokniti format)
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "religion", "group": "Hindu",
         "party": "BJP", "vote_pct": 48},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "religion", "group": "Hindu",
         "party": "INC", "vote_pct": 24},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "religion", "group": "Muslim",
         "party": "BJP", "vote_pct": 8},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "religion", "group": "Muslim",
         "party": "INC", "vote_pct": 42},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "religion", "group": "Muslim",
         "party": "RJP", "vote_pct": 35},
        # caste × party
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "caste", "group": "SC",
         "party": "RJP", "vote_pct": 38},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "caste", "group": "SC",
         "party": "BJP", "vote_pct": 32},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "caste", "group": "ST",
         "party": "BJP", "vote_pct": 41},
        # locality
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "locality", "group": "Urban",
         "party": "BJP", "vote_pct": 52},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2024",
         "election": "Sampleland 2024", "state": "Sampleland",
         "group_type": "locality", "group": "Urban",
         "party": "LeftFront", "vote_pct": 18},
    ]
    return pd.DataFrame(rows)


def main():
    out = Path("sample_data")
    out.mkdir(exist_ok=True)

    demo = _generate_demographics()
    demo.to_csv(out / "demographics.csv", index=False)
    print(f"✓ demographics.csv ({len(demo)} ACs)")

    r2024 = _generate_election(demo, 2024)
    r2024.to_csv(out / "results_2024.csv", index=False)
    print(f"✓ results_2024.csv ({len(r2024)} candidate-rows)")

    r2019 = _generate_election(demo, 2019)
    r2019.to_csv(out / "results_2019.csv", index=False)
    print(f"✓ results_2019.csv ({len(r2019)} candidate-rows)")

    turnout = _generate_turnout(r2024)
    turnout.to_csv(out / "turnout.csv", index=False)
    print(f"✓ turnout.csv ({len(turnout)} ACs)")

    # SIR rolls
    sir_draft, sir_final = _generate_sir_rolls(demo, r2024)
    sir_draft.to_csv(out / "sir_draft.csv", index=False)
    sir_final.to_csv(out / "sir_final.csv", index=False)
    print(f"✓ sir_draft.csv + sir_final.csv ({len(sir_draft)} ACs)")

    # Post-poll survey crosstab
    survey = _generate_survey_crosstab()
    survey.to_csv(out / "survey_crosstab.csv", index=False)
    print(f"✓ survey_crosstab.csv ({len(survey)} group×party rows)")


if __name__ == "__main__":
    main()
