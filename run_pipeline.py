"""
Runs the full pipeline against synthetic sample data:
    1. Loads results, previous-election results, demographics, turnout,
       SIR draft+final rolls, post-poll survey crosstab
    2. Runs all eight analyses
    3. Writes Excel report + CSV exports
    4. Prints narrative findings to stdout

Use this as the template for running on real ECI/TCPD data.
"""
from __future__ import annotations

from pathlib import Path
import pandas as pd

from eci_analyzer.fetchers import SIRFetcher
from eci_analyzer.analysis import (
    SeatAnalysis, DistrictAnalysis, DemographicAnalysis,
    GenderAnalysis, SwingAnalysis,
    SIRImpactAnalysis, SurveyAnalysis,
    NarrativeBuilder,
)
from eci_analyzer.reporting import ExcelReporter


SAMPLE_DIR = Path("sample_data")
OUTPUT_DIR = Path("output")


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    # ---------- Load ----------
    results = pd.read_csv(SAMPLE_DIR / "results_2024.csv")
    previous = pd.read_csv(SAMPLE_DIR / "results_2019.csv")
    demographics = pd.read_csv(SAMPLE_DIR / "demographics.csv")
    turnout = pd.read_csv(SAMPLE_DIR / "turnout.csv")
    sir_draft = pd.read_csv(SAMPLE_DIR / "sir_draft.csv")
    sir_final = pd.read_csv(SAMPLE_DIR / "sir_final.csv")
    survey_crosstab = pd.read_csv(SAMPLE_DIR / "survey_crosstab.csv")

    print(f"Loaded {len(results)} candidate-rows from 2024, {len(previous)} from 2019")
    print(f"Demographics: {len(demographics)} ACs.  Turnout: {len(turnout)} ACs.")
    print(f"SIR draft: {len(sir_draft)} ACs, SIR final: {len(sir_final)} ACs.")
    print(f"Survey crosstab: {len(survey_crosstab)} group×party rows.\n")

    # ---------- Analyze ----------
    seat = SeatAnalysis(results)
    district = DistrictAnalysis(results)
    demo = DemographicAnalysis(results, demographics)
    gender = GenderAnalysis(results, turnout)
    swing = SwingAnalysis(results, previous)

    # SIR impact requires the standardized impact DataFrame
    sir_fetcher = SIRFetcher(cache_dir="/tmp/sir_cache")
    sir_impact_df = sir_fetcher.deletion_impact(sir_draft, sir_final)
    sir_analysis = SIRImpactAnalysis(
        sir_impact_df, previous_results=previous, demographics=demographics,
    )

    survey = SurveyAnalysis(survey_crosstab, results, demographics)

    narrator = NarrativeBuilder(
        seat, swing=swing, demographic=demo,
        survey=survey, sir=sir_analysis,
    )

    # ---------- CSV exports ----------
    csv_outputs = {
        "01_party_tally.csv": seat.party_tally(),
        "02_winners.csv": seat.winners(),
        "03_margins.csv": seat.margins(),
        "04_close_contests.csv": seat.close_contests(5.0),
        "05_seats_by_district.csv": district.seats_by_district(),
        "06_district_dominance.csv": district.district_dominance(),
        "07_demographic_correlation.csv": demo.correlation_matrix(),
        "08_candidate_gender.csv": gender.candidate_gender_breakdown(),
        "09_women_winners.csv": gender.women_winners(),
        "10_state_swing.csv": swing.state_level_swing(),
        "11_seat_change.csv": swing.seat_change(),
        "12_flipped_seats.csv": swing.flipped_seats(),
        "13_sir_impact.csv": sir_impact_df,
        "14_sir_at_risk_seats.csv": sir_analysis.at_risk_seats(),
        "15_sir_demo_correlation.csv": sir_analysis.deletion_demographic_correlation(),
        "16_survey_cross_validation.csv": survey.cross_validate(),
    }
    for name, df in csv_outputs.items():
        path = OUTPUT_DIR / name
        df.to_csv(path, index=False)
        print(f"  ✓ {name} ({len(df)} rows)")

    # ---------- Excel report ----------
    excel_path = OUTPUT_DIR / "election_analysis.xlsx"
    reporter = ExcelReporter(excel_path)
    reporter.add_narrative_sheet(narrator.full_report())
    reporter.add_sheet("Party Tally", seat.party_tally(),
                       "Seats won, contested, total votes and strike rate.")
    reporter.add_sheet("Vote-Seat Gap", seat.vote_share_seat_share_gap(),
                       "Disproportionality: parties getting more (or fewer) seats than vote share suggests.")
    reporter.add_sheet("Winners", seat.winners(),
                       "Winning candidate per constituency.")
    reporter.add_sheet("Margins", seat.margins(),
                       "Victory margin (winner - runner-up) per AC. Sorted by closest first.")
    reporter.add_sheet("Close Contests", seat.close_contests(5.0),
                       "Seats decided by under 5 percentage points.")
    reporter.add_sheet("Seats by District", district.seats_by_district(),
                       "Seat counts: districts × parties.")
    reporter.add_sheet("District Dominance", district.district_dominance(),
                       "Most-dominant party in each district.")
    reporter.add_sheet("Demographic Correlation", demo.correlation_matrix(),
                       "Pearson r between party vote share and demographic features at AC level. "
                       "Correlation, not causation. Read the Caveat sheet.")
    reporter.add_sheet("Candidate Gender", gender.candidate_gender_breakdown(),
                       "Male/female candidate counts per party.")
    reporter.add_sheet("Women Winners", gender.women_winners(),
                       "Female winners across the state.")
    reporter.add_sheet("Gender Turnout", gender.turnout_by_gender(),
                       "Per-AC turnout split by gender. Voter side - choices per gender are NOT in ECI data.")
    reporter.add_sheet("State Swing", swing.state_level_swing(),
                       "State-wide vote-share change vs previous election.")
    reporter.add_sheet("Seat Change", swing.seat_change(),
                       "Seat-count delta per party.")
    reporter.add_sheet("Flipped Seats", swing.flipped_seats(),
                       "ACs where the winning party changed.")
    reporter.add_sheet("SIR Impact (per AC)", sir_impact_df,
                       "Per-AC deletion stats from SIR draft vs final rolls. "
                       "Includes gender skew (positive = women deleted at higher rate).")
    reporter.add_sheet("SIR At-Risk Seats", sir_analysis.at_risk_seats(),
                       "Seats where SIR deletions exceed the prior-election margin. "
                       "Sensitivity flag, not prediction.")
    reporter.add_sheet("SIR Demographic Corr", sir_analysis.deletion_demographic_correlation(),
                       "Pearson r between deletion_pct and demographic features. "
                       "Same ecological-fallacy caveat applies.")
    reporter.add_sheet("Survey Cross-Validation", survey.cross_validate(),
                       "Lokniti/post-poll toplines compared to ECI ecological correlations. "
                       "'consistent' = both signals agree. 'inconsistent' = red flag, investigate.")
    reporter.save()
    print(f"\n✓ Excel report: {excel_path}")

    # ---------- Markdown narrative ----------
    md_path = OUTPUT_DIR / "findings.md"
    md_path.write_text(narrator.to_markdown())
    print(f"✓ Markdown findings: {md_path}\n")

    print("=" * 60)
    print(narrator.to_markdown())


if __name__ == "__main__":
    main()
