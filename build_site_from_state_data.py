"""
Build the site from whatever is in state_data/.

Each subfolder of state_data/ is one state-election. Folder names follow
the pattern <state>-assembly-<year> or <state>-lok-sabha-<year>.

Inside each folder, file names follow this convention:
    results.csv            (required)
    previous.csv           (optional, for swing)
    demographics.csv       (optional)
    turnout.csv            (optional)
    sir_draft.csv          (optional)
    sir_final.csv          (optional)
    survey_crosstab.csv    (optional)
    lokniti.pdf            (optional, single Lokniti PDF)
    lokniti_<year>.pdf     (optional, multiple — for time-series comparison)
                           e.g. lokniti_2016.pdf, lokniti_2021.pdf
    meta.json              (optional, summary text + custom labels)

The upload_app.py writes files in this exact format, so this script can
build directly from uploaded data without manual config.

Real state pages automatically pull news headlines from public RSS feeds.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from eci_analyzer.site_builder import MultiStateSiteBuilder, StateConfig


STATE_DATA = Path("state_data")
OUTPUT = Path("output/site")


def parse_slug(slug: str) -> tuple[str, str]:
    """Convert 'west-bengal-assembly-2026' -> ('West Bengal', 'Assembly 2026')."""
    parts = slug.split("-")
    for i, p in enumerate(parts):
        if p in ("assembly", "lok", "loksabha"):
            state_part = " ".join(parts[:i]).title()
            kind = "Lok Sabha" if p in ("lok", "loksabha") else "Assembly"
            year_part = parts[-1]
            return state_part, f"{kind} {year_part}"
    # Fallback: treat whole slug as one
    return slug.replace("-", " ").title(), ""


def discover_states() -> list[StateConfig]:
    """Walk state_data/ and build a StateConfig for each non-empty subfolder."""
    if not STATE_DATA.exists():
        return []

    configs = []
    for sub in sorted(STATE_DATA.iterdir()):
        if not sub.is_dir():
            continue
        results = sub / "results.csv"
        if not results.exists():
            print(f"  Skipping {sub.name}: no results.csv")
            continue

        state_name, election_label = parse_slug(sub.name)

        # Optional meta.json overrides
        summary = ""
        meta_path = sub / "meta.json"
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text())
                state_name = meta.get("name", state_name)
                election_label = meta.get("election_label", election_label)
                summary = meta.get("summary", "")
            except Exception as e:
                print(f"  Bad meta.json in {sub.name}: {e}")

        def maybe(name: str) -> str | None:
            p = sub / name
            return str(p) if p.exists() else None

        # Look for multiple Lokniti PDFs by year. Convention:
        #   lokniti_2016.pdf, lokniti_2021.pdf, lokniti_2024.pdf
        lokniti_pdfs = []
        for f in sorted(sub.glob("lokniti_*.pdf")):
            year = re.search(r"(\d{4})", f.stem)
            label = f"Lokniti {year.group(1)}" if year else f.stem
            lokniti_pdfs.append((label, str(f)))
        for f in sorted(sub.glob("lokniti_*.txt")):
            year = re.search(r"(\d{4})", f.stem)
            label = f"Lokniti {year.group(1)}" if year else f.stem
            lokniti_pdfs.append((label, str(f)))

        # The "primary" survey for the deep view is the most recent one.
        primary_lokniti = None
        if lokniti_pdfs:
            # Sort by year (descending) to put most recent first
            lokniti_pdfs.sort(
                key=lambda x: int(re.search(r"\d{4}", x[0]).group())
                if re.search(r"\d{4}", x[0]) else 0,
                reverse=True,
            )
            primary_lokniti = lokniti_pdfs[0][1]
        else:
            # Fallback to single-file convention
            primary_lokniti = maybe("lokniti.pdf") or maybe("lokniti.txt")

        configs.append(StateConfig(
            name=state_name,
            election_label=election_label,
            results_csv=str(results),
            previous_csv=maybe("previous.csv"),
            demographics_csv=maybe("demographics.csv"),
            turnout_csv=maybe("turnout.csv"),
            sir_draft_csv=maybe("sir_draft.csv"),
            sir_final_csv=maybe("sir_final.csv"),
            survey_crosstab_csv=maybe("survey_crosstab.csv"),
            lokniti_pdf=primary_lokniti,
            lokniti_pdfs=lokniti_pdfs if len(lokniti_pdfs) >= 2 else None,
            # If any form20_*.pdf is in this state's folder, point at the folder
            form20_dir=str(sub) if list(sub.glob("form20_*.pdf")) else None,
            news_enabled=True,  # real states get news; demos don't
            summary=summary or f"Election analysis for {state_name} {election_label}.",
        ))
    return configs


def main():
    configs = discover_states()
    if not configs:
        print("No state data found. Run generate_sample_data.py first or upload via the Streamlit app.")
        return

    print(f"Found {len(configs)} states with data:")
    for c in configs:
        print(f"  • {c.name} {c.election_label}")

    password = os.environ.get("SITE_PASSWORD", "demo2026")
    admin_url = os.environ.get("ADMIN_URL", "")

    builder = MultiStateSiteBuilder(
        output_dir=OUTPUT,
        site_title="Indian Election Analyzer",
        site_subtitle="ECI · TCPD · CSDS · SIR · public data",
        gate_password=password,
        admin_url=admin_url or None,
    )
    builder.build(configs)
    print(f"\n  Detail pages locked. Password: {password}")
    if admin_url:
        print(f"  Admin link: {admin_url}")


if __name__ == "__main__":
    main()
