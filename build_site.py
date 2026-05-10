"""
Build the multi-state static website.

By default this builds with explicit DEMO/FICTIONAL data only, clearly labelled.

For real data, use:
    python build_site_from_state_data.py
which reads from state_data/ (uploads from the Streamlit upload app, or
manual file drops).

PASSWORD-PROTECTED DETAIL PAGES:
  Public pages (no password): Overview, Seats, Parties, Findings, News.
  Protected pages: Demographics, Gender, Swing, SIR Impact, Survey,
    Deep Survey, Strengths, district drill-downs, seat drill-downs.

  Default password is "demo2026". Override:
    SITE_PASSWORD="my-strong-pass" python3 build_site.py

ADMIN LINK (top-right of header):
  Set ADMIN_URL to your Streamlit upload app URL. The site will show a
  "🔒 Admin" link in the top-right that opens that URL in a new tab.
    ADMIN_URL="https://your-app.streamlit.app" python3 build_site.py

  You can combine both:
    SITE_PASSWORD="..." ADMIN_URL="..." python3 build_site.py
"""
from __future__ import annotations

import os
from pathlib import Path

from eci_analyzer.site_builder import MultiStateSiteBuilder, StateConfig


def main():
    output = Path("output/site")
    password = os.environ.get("SITE_PASSWORD", "demo2026")
    admin_url = os.environ.get("ADMIN_URL", "")  # empty => link not shown

    builder = MultiStateSiteBuilder(
        output_dir=output,
        site_title="Indian Election Analyzer",
        site_subtitle="ECI · TCPD · CSDS · SIR · public data",
        gate_password=password,
        admin_url=admin_url or None,
    )

    # Only one fictional demo state. Name is obviously made-up.
    states = [
        StateConfig(
            name="Sampleland",
            election_label="Assembly 2024",
            results_csv="sample_data/results_2024.csv",
            previous_csv="sample_data/results_2019.csv",
            demographics_csv="sample_data/demographics.csv",
            turnout_csv="sample_data/turnout.csv",
            sir_draft_csv="sample_data/sir_draft.csv",
            sir_final_csv="sample_data/sir_final.csv",
            survey_crosstab_csv="sample_data/survey_crosstab.csv",
            summary="⚠ FICTIONAL DEMO — synthetic 60-AC state with made-up "
                    "districts and parties. Used to demonstrate every page. "
                    "Numbers here are NOT real and cannot be compared to any "
                    "actual Indian state.",
            is_demo=True,
        ),
    ]

    builder.build(states)
    print(f"\n  Detail pages locked. Password: {password}")
    if admin_url:
        print(f"  Admin link: {admin_url}")
    else:
        print("  No admin link configured.")
        print("  Tip: ADMIN_URL=\"https://your-app.streamlit.app\" python3 build_site.py")


if __name__ == "__main__":
    main()
