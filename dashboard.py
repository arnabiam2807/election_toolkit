"""
Streamlit dashboard for ECI election analysis.

Run with:
    streamlit run dashboard.py

Loads cleaned constituency-level results from a CSV and renders interactive
seat, district, demographic, gender and swing analyses.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from eci_analyzer.fetchers import SIRFetcher
from eci_analyzer.analysis import (
    SeatAnalysis, DistrictAnalysis, DemographicAnalysis,
    GenderAnalysis, SwingAnalysis,
    SIRImpactAnalysis, SurveyAnalysis,
    NarrativeBuilder,
)


st.set_page_config(page_title="ECI Election Analyzer", page_icon="🗳️", layout="wide")

st.title("🗳️ ECI Election Result Analyzer")
st.caption("Seat-, district-, demographic-, gender-, SIR- and survey-aware analysis.")

# ---------- Data loading ----------
with st.sidebar:
    st.header("Data")
    results_file = st.file_uploader("Current election results (CSV)", type="csv")
    previous_file = st.file_uploader("Previous election (for swing & SIR sensitivity)", type="csv")
    demographics_file = st.file_uploader("Constituency demographics", type="csv")
    turnout_file = st.file_uploader("Gender-wise turnout", type="csv")
    st.markdown("---")
    st.caption("**SIR** (electoral roll revision)")
    sir_draft_file = st.file_uploader("SIR draft roll", type="csv")
    sir_final_file = st.file_uploader("SIR final roll", type="csv")
    st.markdown("---")
    st.caption("**Post-poll survey**")
    survey_file = st.file_uploader("Survey crosstab CSV", type="csv")

if not results_file:
    st.info("⬅️ Upload a results CSV in the sidebar to begin.")
    st.markdown(
        """
        ### Expected schema
        Required columns: `ac_no`, `ac_name`, `candidate`, `party`, `total_votes`, `position`, `vote_share`

        Optional: `district`, `candidate_gender`, `alliance`, `constituency_type`

        ### Where to get the data
        - **TCPD/LokDhaba** (https://lokdhaba.ashoka.edu.in/) — clean ECI data, free registration
        - **ECI** (https://results.eci.gov.in/) — original source, JS-rendered
        - Use `ECIFetcher` or `TCPDFetcher` from this package to pull and clean
        """
    )
    st.stop()

results = pd.read_csv(results_file)
st.success(f"Loaded {len(results)} candidate-rows across {results['ac_no'].nunique()} constituencies.")

seat = SeatAnalysis(results)

# ---------- Tabs ----------
tabs = st.tabs([
    "📊 Findings", "🏆 Seats & Margins", "🗺️ District",
    "👥 Demographics", "⚧ Gender", "🔄 Swing",
    "📋 SIR Impact", "📞 Survey",
])

# ===== Findings tab =====
with tabs[0]:
    st.subheader("Auto-generated findings")

    swing = None
    if previous_file:
        prev = pd.read_csv(previous_file)
        swing = SwingAnalysis(results, prev)

    demo = None
    demographics = None
    if demographics_file:
        demographics = pd.read_csv(demographics_file)
        try:
            demo = DemographicAnalysis(results, demographics)
        except ValueError as e:
            st.warning(f"Could not initialize demographic analysis: {e}")

    sir_analysis = None
    if sir_draft_file and sir_final_file:
        sir_draft = pd.read_csv(sir_draft_file)
        sir_final = pd.read_csv(sir_final_file)
        try:
            fetcher = SIRFetcher(cache_dir="/tmp/sir_cache")
            sir_impact_df = fetcher.deletion_impact(sir_draft, sir_final)
            prev_for_sir = pd.read_csv(previous_file) if previous_file else None
            sir_analysis = SIRImpactAnalysis(
                sir_impact_df,
                previous_results=prev_for_sir,
                demographics=demographics,
            )
        except Exception as e:
            st.warning(f"SIR analysis init failed: {e}")

    survey = None
    if survey_file and demographics is not None:
        try:
            crosstab = pd.read_csv(survey_file)
            survey = SurveyAnalysis(crosstab, results, demographics)
        except Exception as e:
            st.warning(f"Survey analysis init failed: {e}")

    narrator = NarrativeBuilder(
        seat, swing=swing, demographic=demo,
        survey=survey, sir=sir_analysis,
    )
    st.markdown(narrator.to_markdown())

# ===== Seats tab =====
with tabs[1]:
    st.subheader("Party tally")
    st.dataframe(seat.party_tally(), use_container_width=True)

    st.subheader("Vote-share vs seat-share gap")
    st.dataframe(seat.vote_share_seat_share_gap(), use_container_width=True)

    st.subheader("Closest contests")
    threshold = st.slider("Margin threshold (% pts)", 1.0, 10.0, 5.0, 0.5)
    st.dataframe(seat.close_contests(threshold), use_container_width=True)

    st.subheader("All margins (most close first)")
    st.dataframe(seat.margins(), use_container_width=True)

# ===== District tab =====
with tabs[2]:
    if "district" not in results.columns:
        st.warning(
            "Results lack a `district` column. Upload an AC-to-district mapping "
            "as part of your CSV."
        )
    else:
        district = DistrictAnalysis(results)
        st.subheader("Seats by district")
        st.dataframe(district.seats_by_district(), use_container_width=True)
        st.subheader("Vote share by district")
        st.dataframe(district.vote_share_by_district(), use_container_width=True)
        st.subheader("District dominance")
        st.dataframe(district.district_dominance(), use_container_width=True)

# ===== Demographics tab =====
with tabs[3]:
    if not demographics_file:
        st.info("Upload a demographics CSV (sidebar) for this analysis.")
    else:
        try:
            demo = DemographicAnalysis(results, pd.read_csv(demographics_file))
            st.subheader("Correlation matrix: party vote share × demographics")
            st.dataframe(demo.correlation_matrix(), use_container_width=True)

            party_pick = st.selectbox(
                "Inspect a single party",
                sorted(results["party"].unique()),
            )
            st.subheader(f"Significance test for {party_pick}")
            st.dataframe(
                demo.correlation_with_significance(party_pick),
                use_container_width=True,
            )

            feature_pick = st.selectbox(
                "Quartile analysis feature",
                demo.demographic_cols,
            )
            st.subheader(f"{party_pick} performance by {feature_pick} quartile")
            st.dataframe(demo.quartile_analysis(feature_pick, party_pick))

            st.warning(
                "⚠️ All findings are constituency-level correlations, not "
                "individual-voter behavior. Causal claims need post-poll surveys."
            )
        except Exception as e:
            st.error(f"Demographic analysis failed: {e}")

# ===== Gender tab =====
with tabs[4]:
    turnout = None
    if turnout_file:
        turnout = pd.read_csv(turnout_file)
    gender = GenderAnalysis(results, turnout)

    if "candidate_gender" in results.columns:
        st.subheader("Candidate gender breakdown by party")
        st.dataframe(gender.candidate_gender_breakdown())
        st.subheader("Women winners")
        st.dataframe(gender.women_winners())
        st.subheader("Women's strike rate by party")
        st.dataframe(gender.women_strike_rate())
    else:
        st.info("Add `candidate_gender` column to results for candidate analysis.")

    if turnout is not None:
        st.subheader("Gender turnout summary")
        st.json(gender.gender_turnout_summary())
        st.subheader("Per-AC turnout split")
        st.dataframe(gender.turnout_by_gender(), use_container_width=True)
    else:
        st.info("Upload turnout CSV for voter-side gender analysis.")

# ===== Swing tab =====
with tabs[5]:
    if not previous_file:
        st.info("Upload a previous-election CSV (sidebar) for swing analysis.")
    else:
        prev = pd.read_csv(previous_file)
        swing = SwingAnalysis(results, prev)
        st.subheader("State-level swing")
        st.dataframe(swing.state_level_swing(), use_container_width=True)
        st.subheader("Seat change")
        st.dataframe(swing.seat_change(), use_container_width=True)
        st.subheader("Flipped seats")
        st.dataframe(swing.flipped_seats(), use_container_width=True)

        party_for_swing = st.selectbox(
            "Per-AC swing for which party?",
            sorted(set(results["party"]) | set(prev["party"])),
        )
        st.dataframe(swing.constituency_level_swing(party_for_swing))

# ===== SIR tab =====
with tabs[6]:
    if not (sir_draft_file and sir_final_file):
        st.info(
            "Upload SIR draft + final roll CSVs (sidebar) to see this analysis. "
            "These come from the ECI's 2025-26 Special Intensive Revision; OpenCity "
            "publishes WB & Tamil Nadu rolls as CSVs at data.opencity.in."
        )
    else:
        try:
            sir_draft = pd.read_csv(sir_draft_file)
            sir_final = pd.read_csv(sir_final_file)
            fetcher = SIRFetcher(cache_dir="/tmp/sir_cache")
            sir_impact_df = fetcher.deletion_impact(sir_draft, sir_final)

            prev_for_sir = pd.read_csv(previous_file) if previous_file else None
            demo_for_sir = pd.read_csv(demographics_file) if demographics_file else None
            sir_analysis = SIRImpactAnalysis(
                sir_impact_df,
                previous_results=prev_for_sir,
                demographics=demo_for_sir,
            )

            st.subheader("State-wide SIR summary")
            st.json(sir_analysis.state_summary())

            st.subheader("Per-AC deletion impact (sorted by deletion %)")
            st.dataframe(sir_impact_df, use_container_width=True)

            if "district" in sir_impact_df.columns:
                st.subheader("By district")
                st.dataframe(sir_analysis.by_district(), use_container_width=True)

            if "gender_skew_pp" in sir_impact_df.columns:
                st.subheader("Gender skew summary")
                st.json(sir_analysis.gender_skew_summary())

            if previous_file:
                st.subheader("At-risk seats: deletions exceed 2021 margin")
                st.caption(
                    "**Sensitivity flag, not prediction.** Even where deletions "
                    "exceed margin, real impact depends on whether deleted voters "
                    "would have voted (and for whom)."
                )
                st.dataframe(sir_analysis.at_risk_seats(), use_container_width=True)

            if demographics_file:
                st.subheader("Demographic correlation with deletion rate")
                st.caption(
                    "Same ecological-fallacy caveat as the Demographics tab. "
                    "Correlation between AC-level deletion rate and demographic features."
                )
                st.dataframe(sir_analysis.deletion_demographic_correlation())
        except Exception as e:
            st.error(f"SIR analysis failed: {e}")

# ===== Survey tab =====
with tabs[7]:
    if not survey_file:
        st.info(
            "Upload a post-poll survey crosstab CSV (sidebar) to see this. "
            "Schema: `source, survey, election, state, group_type, group, party, vote_pct`. "
            "Build it from Lokniti / The Hindu / Axis My India published toplines."
        )
    elif demographics_file is None:
        st.info("Upload demographics CSV too — survey cross-validation needs it.")
    else:
        try:
            crosstab = pd.read_csv(survey_file)
            survey = SurveyAnalysis(crosstab, results, pd.read_csv(demographics_file))

            st.subheader("Cross-validation: survey toplines vs ECI ecological correlations")
            st.caption(
                "**'consistent'** — survey and ECI agree.  "
                "**'inconsistent'** — they disagree (red flag, investigate).  "
                "**'weak_signal'** — ECI correlation isn't strong enough to corroborate.  "
                "**'unverifiable'** — no demographic column to test against."
            )
            st.dataframe(survey.cross_validate(), use_container_width=True)

            st.subheader("Dominant party per group (per survey)")
            st.dataframe(survey.summary_by_group())
        except Exception as e:
            st.error(f"Survey analysis failed: {e}")
