"""
Generate synthetic 'West Bengal-like' state data with realistic parties:
TMC, BJP, INC, CPI(M), ISF, IND.

Mirrors the structure of generate_sample_data.py but with parties relevant
to West Bengal so the multi-state demo shows the toolkit handles different
party landscapes.

Outputs to sample_data_wb/.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

RNG = np.random.default_rng(2026)

DISTRICTS = ["Kolkata North", "Kolkata South", "Howrah", "Hooghly",
             "North 24 Parganas", "South 24 Parganas", "Nadia",
             "Murshidabad", "Malda", "Birbhum", "Bardhaman",
             "Bankura", "Purulia", "Paschim Medinipur",
             "Purba Medinipur", "Jalpaiguri", "Darjeeling", "Cooch Behar"]
N_AC = 90  # smaller than real WB (294) for synthetic demo

PARTIES = ["TMC", "BJP", "INC", "CPI(M)", "ISF", "IND"]


def _generate_demographics() -> pd.DataFrame:
    rows = []
    for ac in range(1, N_AC + 1):
        district = DISTRICTS[(ac - 1) // (N_AC // len(DISTRICTS) + 1)]
        # Districts vary in muslim/sc/urban composition
        if district in ("Murshidabad", "Malda"):
            muslim_pct = RNG.uniform(45, 70)
            sc_pct = RNG.uniform(8, 16)
            urban_pct = RNG.uniform(15, 35)
        elif district in ("Kolkata North", "Kolkata South", "Howrah"):
            muslim_pct = RNG.uniform(15, 30)
            sc_pct = RNG.uniform(10, 18)
            urban_pct = RNG.uniform(75, 95)
        elif district in ("Darjeeling", "Jalpaiguri"):
            muslim_pct = RNG.uniform(5, 18)
            sc_pct = RNG.uniform(12, 22)
            st_pct = RNG.uniform(15, 30)
            urban_pct = RNG.uniform(20, 45)
        else:
            muslim_pct = RNG.uniform(15, 32)
            sc_pct = RNG.uniform(20, 32)
            urban_pct = RNG.uniform(15, 40)

        rows.append({
            "state": "West Bengal",
            "ac_no": ac,
            "ac_name": f"WB-AC-{ac:03d}",
            "district": district,
            "total_pop": int(RNG.integers(220_000, 360_000)),
            "sc_pct": round(sc_pct, 2),
            "st_pct": round(RNG.uniform(2, 8), 2) if district not in ("Darjeeling", "Jalpaiguri") else round(RNG.uniform(15, 30), 2),
            "muslim_pct": round(muslim_pct, 2),
            "literacy_pct": round(RNG.uniform(68, 88), 2),
            "sex_ratio": int(RNG.integers(940, 1010)),
            "urban_pct": round(urban_pct, 2),
        })
    return pd.DataFrame(rows)


def _generate_election(demo: pd.DataFrame, year: int) -> pd.DataFrame:
    """
    2026 leans (post-Mamata era hypothetical):
        TMC strong overall but slightly weaker than 2021
        BJP strong in non-Muslim, urban
        INC weak, slight Muslim+ in some districts
        CPI(M) weak comeback in urban
        ISF only in Muslim-heavy districts (Furfura)
    2021 leans (TMC's actual landslide):
        TMC dominant, BJP strong second, INC/CPI(M) wiped out, ISF emerging
    """
    if year == 2026:
        leans = {
            "TMC":    {"sc_pct":  0.0, "st_pct": -0.2, "muslim_pct":  0.5, "urban_pct": -0.1, "base": 38},
            "BJP":    {"sc_pct": -0.1, "st_pct":  0.3, "muslim_pct": -0.7, "urban_pct":  0.2, "base": 36},
            "INC":    {"sc_pct":  0.1, "st_pct":  0.0, "muslim_pct":  0.2, "urban_pct":  0.0, "base": 7},
            "CPI(M)": {"sc_pct":  0.1, "st_pct":  0.1, "muslim_pct":  0.1, "urban_pct":  0.3, "base": 9},
            "ISF":    {"sc_pct":  0.0, "st_pct":  0.0, "muslim_pct":  0.4, "urban_pct": -0.2, "base": 4},
            "IND":    {"sc_pct":  0.0, "st_pct":  0.1, "muslim_pct":  0.0, "urban_pct":  0.0, "base": 6},
        }
    else:  # 2021
        leans = {
            "TMC":    {"sc_pct":  0.1, "st_pct": -0.1, "muslim_pct":  0.6, "urban_pct":  0.0, "base": 48},
            "BJP":    {"sc_pct": -0.1, "st_pct":  0.3, "muslim_pct": -0.7, "urban_pct":  0.2, "base": 38},
            "INC":    {"sc_pct":  0.1, "st_pct":  0.0, "muslim_pct":  0.2, "urban_pct":  0.0, "base": 3},
            "CPI(M)": {"sc_pct":  0.1, "st_pct":  0.1, "muslim_pct":  0.1, "urban_pct":  0.2, "base": 5},
            "ISF":    {"sc_pct":  0.0, "st_pct":  0.0, "muslim_pct":  0.3, "urban_pct": -0.1, "base": 2},
            "IND":    {"sc_pct":  0.0, "st_pct":  0.1, "muslim_pct":  0.0, "urban_pct":  0.0, "base": 4},
        }

    rows = []
    for _, ac in demo.iterrows():
        electors = int(RNG.integers(180_000, 290_000))
        turnout_pct = RNG.uniform(72, 86)  # WB has high turnout
        votes_cast = int(electors * turnout_pct / 100)

        shares = {}
        for party, params in leans.items():
            score = params["base"]
            score += params["sc_pct"] * (ac["sc_pct"] - 22)
            score += params["st_pct"] * (ac["st_pct"] - 6)
            score += params["muslim_pct"] * (ac["muslim_pct"] - 25)
            score += params["urban_pct"] * (ac["urban_pct"] - 35)
            score += RNG.normal(0, 4)
            shares[party] = max(score, 0.5)

        total = sum(shares.values())
        shares = {p: s / total * 100 for p, s in shares.items()}

        ranked = sorted(shares.items(), key=lambda x: x[1], reverse=True)
        for pos, (party, share) in enumerate(ranked, start=1):
            votes = int(votes_cast * share / 100)
            rows.append({
                "state": "West Bengal",
                "year": year,
                "ac_no": ac["ac_no"],
                "ac_name": ac["ac_name"],
                "district": ac["district"],
                "constituency_type": "GEN" if ac["sc_pct"] < 30 else "SC",
                "candidate": f"WB-{ac['ac_no']}-{party}",
                "candidate_gender": RNG.choice(["M", "F"], p=[0.85, 0.15]),
                "party": party,
                "alliance": party,
                "total_votes": votes,
                "vote_share": round(share, 2),
                "position": pos,
                "turnout_pct": round(turnout_pct, 2),
            })
    return pd.DataFrame(rows)


def _generate_turnout(results: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for ac_no in results["ac_no"].unique():
        male_e = int(RNG.integers(95_000, 155_000))
        female_e = int(RNG.integers(90_000, 150_000))
        m_t = RNG.uniform(72, 84)
        f_t = RNG.uniform(74, 88)  # WB women turn out at higher rates than men
        rows.append({
            "ac_no": ac_no,
            "total_electors_male": male_e,
            "total_electors_female": female_e,
            "voters_male": int(male_e * m_t / 100),
            "voters_female": int(female_e * f_t / 100),
        })
    return pd.DataFrame(rows)


def _generate_sir_rolls(demo, results):
    draft, final = [], []
    for _, ac in demo.iterrows():
        male = int(RNG.integers(95_000, 155_000))
        female = int(RNG.integers(90_000, 150_000))
        third = int(RNG.integers(40, 200))
        total_d = male + female + third

        # Bengal SIR pattern: heavier deletions in Muslim-heavy + urban
        base = 0.06
        adjust = base + max(0, ac["muslim_pct"] - 25) * 0.0018 \
                       + max(0, ac["urban_pct"] - 50) * 0.0008
        adjust += RNG.normal(0, 0.012)
        adjust = max(0.01, min(0.18, adjust))

        m_rate = adjust * RNG.uniform(0.85, 1.0)
        f_rate = adjust * RNG.uniform(1.0, 1.18)

        m_f = int(male * (1 - m_rate))
        f_f = int(female * (1 - f_rate))
        t_f = int(third * (1 - adjust))
        total_f = m_f + f_f + t_f

        draft.append({"ac_no": ac["ac_no"], "ac_name": ac["ac_name"],
                      "district": ac["district"],
                      "polling_stations": int(RNG.integers(300, 450)),
                      "male": male, "female": female, "third_gender": third,
                      "total": total_d, "roll_type": "draft"})
        final.append({"ac_no": ac["ac_no"], "ac_name": ac["ac_name"],
                      "district": ac["district"],
                      "phase": 1 if ac["ac_no"] <= 45 else 2,
                      "male": m_f, "female": f_f, "third_gender": t_f,
                      "total": total_f, "roll_type": "final"})

    df_d = pd.DataFrame(draft)
    df_f = pd.DataFrame(final)
    for df in (df_d, df_f):
        df["female_share_pct"] = (df["female"] / df["total"] * 100).round(2)
        df["sex_ratio"] = (df["female"] / df["male"] * 1000).round(0)
        df["constituency_type"] = "GEN"
    return df_d, df_f


def _generate_survey_crosstab() -> pd.DataFrame:
    """Hypothetical post-poll survey toplines for WB 2026."""
    rows = [
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "religion", "group": "Hindu", "party": "BJP", "vote_pct": 47},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "religion", "group": "Hindu", "party": "TMC", "vote_pct": 32},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "religion", "group": "Muslim", "party": "BJP", "vote_pct": 5},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "religion", "group": "Muslim", "party": "TMC", "vote_pct": 65},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "religion", "group": "Muslim", "party": "ISF", "vote_pct": 18},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "caste", "group": "SC", "party": "TMC", "vote_pct": 42},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "caste", "group": "SC", "party": "BJP", "vote_pct": 38},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "locality", "group": "Urban", "party": "BJP", "vote_pct": 44},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "locality", "group": "Urban", "party": "TMC", "vote_pct": 33},
        {"source": "Lokniti-fake", "survey": "WB Post-poll 2026",
         "election": "WB Assembly 2026", "state": "West Bengal",
         "group_type": "locality", "group": "Urban", "party": "CPI(M)", "vote_pct": 14},
    ]
    return pd.DataFrame(rows)


def main():
    out = Path("sample_data_wb")
    out.mkdir(exist_ok=True)

    demo = _generate_demographics()
    demo.to_csv(out / "demographics.csv", index=False)

    r2026 = _generate_election(demo, 2026)
    r2026.to_csv(out / "results_2026.csv", index=False)

    r2021 = _generate_election(demo, 2021)
    r2021.to_csv(out / "results_2021.csv", index=False)

    turnout = _generate_turnout(r2026)
    turnout.to_csv(out / "turnout.csv", index=False)

    sd, sf = _generate_sir_rolls(demo, r2026)
    sd.to_csv(out / "sir_draft.csv", index=False)
    sf.to_csv(out / "sir_final.csv", index=False)

    crosstab = _generate_survey_crosstab()
    crosstab.to_csv(out / "survey_crosstab.csv", index=False)

    print(f"✓ {out}/ — {len(demo)} ACs, parties: {sorted(r2026['party'].unique())}")


if __name__ == "__main__":
    main()
