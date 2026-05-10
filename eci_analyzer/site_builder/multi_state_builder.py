"""
MultiStateSiteBuilder: orchestrates building a multi-state static site.

Layout:
    output/site/
        index.html              (state picker)
        states/
            west-bengal-2026/   (full per-state SiteBuilder output)
                index.html
                seats.html
                ...
            tamil-nadu-2026/
                ...
        style.css
        site.js
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Callable
import re
import shutil

import pandas as pd

from .builder import SiteBuilder
from ..analysis import (
    SeatAnalysis, DistrictAnalysis, DemographicAnalysis,
    GenderAnalysis, SwingAnalysis,
    SIRImpactAnalysis, SurveyAnalysis, NarrativeBuilder,
)
from ..fetchers import SIRFetcher
from ..party_registry import PartyRegistry


@dataclass
class StateConfig:
    """One state's data sources for site generation."""
    name: str                              # "West Bengal"
    election_label: str                    # "Assembly 2026"
    results_csv: str | Path
    previous_csv: Optional[str | Path] = None
    demographics_csv: Optional[str | Path] = None
    turnout_csv: Optional[str | Path] = None
    sir_draft_csv: Optional[str | Path] = None
    sir_final_csv: Optional[str | Path] = None
    survey_crosstab_csv: Optional[str | Path] = None
    lokniti_pdf: Optional[str | Path] = None  # CSDS post-poll PDF (single)
    # NEW: multiple Lokniti PDFs for time-series. Each entry is (label, path).
    # If both lokniti_pdf and lokniti_pdfs are set, lokniti_pdf is treated as
    # the most recent / primary; lokniti_pdfs is the historical comparison set.
    lokniti_pdfs: Optional[list[tuple[str, str | Path]]] = None
    form20_dir: Optional[str | Path] = None  # directory with form20_<acno>.pdf files
    news_enabled: bool = False             # pull news headlines for this state
    summary: str = ""                      # one-line description for landing page
    primary_color: str = "#1f3864"          # site accent
    is_demo: bool = False                  # marks fictional/example data

    @property
    def slug(self) -> str:
        """URL-safe directory name. e.g. 'west-bengal-2026'."""
        s = f"{self.name}-{self.election_label}".lower()
        s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
        return s


class MultiStateSiteBuilder:
    """Builds a multi-state static site with a landing-page state picker."""

    def __init__(
        self,
        output_dir: str | Path,
        site_title: str = "Indian Election Analyzer",
        site_subtitle: str = "ECI · TCPD · CSDS · SIR · public data",
        gate_password: str | None = None,
        admin_url: str | None = None,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.site_title = site_title
        self.site_subtitle = site_subtitle
        self.gate_password = gate_password
        self.admin_url = admin_url
        self.states_built: list[tuple[StateConfig, dict]] = []
        self.registry = PartyRegistry()

    # ------------------------------------------------------------------
    def add_state(self, config: StateConfig) -> dict:
        """Run all analyses for one state and build its sub-site."""
        # Load
        results = pd.read_csv(config.results_csv)
        previous = pd.read_csv(config.previous_csv) if config.previous_csv else None
        demographics = pd.read_csv(config.demographics_csv) if config.demographics_csv else None
        turnout = pd.read_csv(config.turnout_csv) if config.turnout_csv else None

        # Build analyses
        seat = SeatAnalysis(results)
        try:
            district = DistrictAnalysis(results)
        except ValueError:
            district = None  # results lack 'district' column

        demo_analysis = None
        if demographics is not None:
            try:
                demo_analysis = DemographicAnalysis(results, demographics)
            except (ValueError, KeyError):
                pass

        gender = GenderAnalysis(results, turnout) if turnout is not None else GenderAnalysis(results)
        swing = SwingAnalysis(results, previous) if previous is not None else None

        # SIR
        sir_analysis = None
        if config.sir_draft_csv and config.sir_final_csv:
            sir_draft = pd.read_csv(config.sir_draft_csv)
            sir_final = pd.read_csv(config.sir_final_csv)
            try:
                sir_impact_df = SIRFetcher().deletion_impact(sir_draft, sir_final)
                sir_analysis = SIRImpactAnalysis(
                    sir_impact_df, previous_results=previous, demographics=demographics,
                )
            except Exception as e:
                print(f"  SIR analysis skipped for {config.name}: {e}")

        # Survey
        survey = None
        if config.survey_crosstab_csv and demographics is not None:
            try:
                crosstab = pd.read_csv(config.survey_crosstab_csv)
                survey = SurveyAnalysis(crosstab, results, demographics)
            except Exception as e:
                print(f"  Survey analysis skipped for {config.name}: {e}")

        # Deep Survey (Lokniti PDF parsing) — single PDF
        deep_survey = None
        if config.lokniti_pdf:
            try:
                from ..fetchers.lokniti_deep_parser import parse_lokniti_pdf
                from ..analysis.survey_deep_analysis import SurveyDeepAnalysis
                lokniti = parse_lokniti_pdf(
                    config.lokniti_pdf,
                    state=config.name,
                    election=config.election_label,
                    survey_year=int(re.search(r"\d{4}", config.election_label).group()
                                    if re.search(r"\d{4}", config.election_label) else 0),
                )
                deep_survey = SurveyDeepAnalysis(lokniti)
                print(f"  Deep survey: {len(lokniti.questions)} questions parsed")
            except Exception as e:
                print(f"  Deep survey skipped for {config.name}: {e}")

        # Multiple Lokniti PDFs for time-series comparison
        deep_surveys = None
        if config.lokniti_pdfs:
            from ..fetchers.lokniti_deep_parser import parse_lokniti_pdf
            from ..analysis.survey_deep_analysis import SurveyDeepAnalysis
            deep_surveys = []
            for label, path in config.lokniti_pdfs:
                try:
                    yr_match = re.search(r"\d{4}", label)
                    yr = int(yr_match.group()) if yr_match else 0
                    lk = parse_lokniti_pdf(path, state=config.name,
                                           election=label, survey_year=yr)
                    deep_surveys.append((label, SurveyDeepAnalysis(lk)))
                    print(f"  Deep survey [{label}]: {len(lk.questions)} questions")
                except Exception as e:
                    print(f"  Deep survey [{label}] skipped: {e}")

        # News headlines (RSS aggregation, no sentiment)
        news_items = None
        if config.news_enabled and not config.is_demo:
            try:
                from ..fetchers.news_aggregator import NewsAggregator
                agg = NewsAggregator()
                news_items = agg.fetch_for_state(config.name, limit=40)
                print(f"  News: {len(news_items)} headlines for {config.name}")
            except Exception as e:
                print(f"  News skipped for {config.name}: {e}")

        # Form 20 booth-level data (per-AC PDFs)
        booth_data = {}
        if config.form20_dir:
            from ..fetchers.form20_parser import parse_form20
            form20_dir = Path(config.form20_dir)
            if form20_dir.exists():
                for pdf_path in sorted(form20_dir.glob("form20_*.pdf")):
                    m = re.search(r"form20_(\d+)", pdf_path.stem)
                    if not m:
                        continue
                    ac_no = int(m.group(1))
                    # Get candidate names in order from results
                    ac_results = results[results["ac_no"] == ac_no].sort_values("position")
                    candidate_names = ac_results["candidate"].tolist() if not ac_results.empty else None
                    try:
                        booth_df = parse_form20(pdf_path, ac_no=ac_no,
                                                 candidate_names=candidate_names)
                        booth_data[ac_no] = booth_df
                    except Exception as e:
                        print(f"  Form 20 AC {ac_no} skipped: {e}")
                if booth_data:
                    print(f"  Form 20: parsed {len(booth_data)} ACs")

        narrator = NarrativeBuilder(
            seat, swing=swing, demographic=demo_analysis,
            survey=survey, sir=sir_analysis,
        )

        # StrengthsWeaknesses (descriptive diagnostic; no advice)
        try:
            from ..analysis import StrengthsWeaknesses
            strengths = StrengthsWeaknesses(
                results=results,
                previous=previous,
                demographics=demographics,
            )
        except Exception as e:
            print(f"  Strengths analysis skipped for {config.name}: {e}")
            strengths = None

        # Build per-state site into subdirectory
        state_dir = self.output_dir / "states" / config.slug
        sb = SiteBuilder(
            state_dir,
            title=f"{config.name} — {config.election_label}",
            subtitle=config.summary or "Auto-generated election analysis",
            gate_password=self.gate_password,
            admin_url=self.admin_url,
        )
        # Inject a "back to state picker" link into nav by overriding _layout
        original_layout = sb._layout
        is_demo = config.is_demo
        def patched_layout(body_html, page_title, current_page, extra_scripts=""):
            html = original_layout(body_html, page_title, current_page, extra_scripts)
            back_link = (
                '<div class="back-bar"><div class="site-wrap"><a href="../../index.html">'
                "← All states</a></div></div>"
            )
            html = html.replace(
                '<header class="site-header">',
                back_link + '<header class="site-header">',
                1,
            )
            if is_demo:
                demo_banner = (
                    '<div class="demo-banner">⚠ FICTIONAL DEMO DATA · '
                    'Numbers on this site are SYNTHETIC and do not represent any real election. '
                    'Real data must be uploaded via the admin upload page.</div>'
                )
                html = html.replace(
                    '<main class="page">',
                    f'<main class="page">{demo_banner}',
                    1,
                )
            return html
        sb._layout = patched_layout

        sb.build(
            seat=seat, district=district, demographic=demo_analysis,
            gender=gender, swing=swing, sir=sir_analysis, survey=survey,
            deep_survey=deep_survey,
            deep_surveys=deep_surveys,
            strengths_weaknesses=strengths,
            news_items=news_items,
            booth_data=booth_data if booth_data else None,
            narrator=narrator, results=results, previous_results=previous,
        )

        # Headline stats for the landing page
        tally = seat.party_tally()
        headline = {
            "name": config.name,
            "election_label": config.election_label,
            "slug": config.slug,
            "summary": config.summary,
            "is_demo": config.is_demo,
            "winning_party": str(tally.iloc[0]["party"]),
            "winning_seats": int(tally.iloc[0]["seats_won"]),
            "total_seats": int(tally["seats_won"].sum()),
            "n_parties": int(len(tally)),
            "winner_color": self.registry.color(str(tally.iloc[0]["party"])),
        }
        if sir_analysis:
            try:
                s = sir_analysis.state_summary()
                headline["sir_deletion_pct"] = s.get("state_deletion_pct")
            except Exception:
                pass

        self.states_built.append((config, headline))
        return headline

    # ------------------------------------------------------------------
    def build_landing(self):
        """Build the top-level state-picker page."""
        # Copy site assets (CSS, JS) to root for the landing page to use
        static_src = Path(__file__).parent / "static"
        for asset in static_src.iterdir():
            shutil.copy2(asset, self.output_dir / asset.name)

        # Build state cards
        cards_html = []
        for config, h in self.states_built:
            sir_badge = ""
            if h.get("sir_deletion_pct") is not None:
                sir_badge = (
                    f'<span class="sir-badge">SIR −{h["sir_deletion_pct"]}% rolls</span>'
                )

            demo_badge = ""
            if h.get("is_demo"):
                demo_badge = '<span class="demo-badge">DEMO · FICTIONAL</span>'

            cards_html.append(f"""
            <a class="state-card{' demo-card' if h.get('is_demo') else ''}"
               href="states/{h['slug']}/index.html"
               style="--card-accent: {h['winner_color']};">
              {demo_badge}
              <div class="state-card-header">
                <div class="election-label">{h['election_label']}</div>
                <h3>{h['name']}</h3>
              </div>
              <div class="state-card-body">
                <div class="winner-row">
                  <span class="party-pill" style="background:{h['winner_color']};">
                    {h['winning_party']}
                  </span>
                  <span class="seat-count">
                    {h['winning_seats']} / {h['total_seats']} seats
                  </span>
                </div>
                <div class="party-count">
                  <span>{h['n_parties']} parties contested</span>
                  {sir_badge}
                </div>
                <p class="state-summary">{h['summary'] or '&nbsp;'}</p>
              </div>
              <div class="state-card-footer">
                <span>Open analysis</span>
                <span class="arrow">→</span>
              </div>
            </a>
            """)

        n_states = len(self.states_built)
        n_real = sum(1 for _, h in self.states_built if not h.get("is_demo"))
        n_demo = n_states - n_real

        if n_states == 0:
            grid_section = """
            <section class="state-grid-section">
              <div class="empty-state">
                <div class="icon">📊</div>
                <h3>No states uploaded yet</h3>
                <p>This site is set up but doesn't have any election data yet.
                   Sign in to the admin upload page to add a state — its analysis
                   will appear here within a few minutes of upload.</p>
                <p><em>The toolkit can render real data for any Indian state assembly
                   election. Just point it at clean CSVs from LokDhaba, ECI, OpenCity,
                   or your own files.</em></p>
              </div>
            </section>"""
        else:
            counts_label = []
            if n_real:
                counts_label.append(f"{n_real} real")
            if n_demo:
                counts_label.append(f"{n_demo} demo")
            label = " · ".join(counts_label) + (
                f" {'state' if n_states == 1 else 'states'}"
            )
            grid_section = f"""
            <section class="state-grid-section">
              <h3>{label}</h3>
              <div class="state-grid">
                {''.join(cards_html)}
              </div>
            </section>"""

        body = f"""
        <section class="hero">
          <span class="hero-badge">Live</span>
          <h2>India election data,<br><span class="highlight">decoded.</span></h2>
          <p class="lead">{self.site_subtitle}</p>
          <p class="hero-desc">
            Seat-, party-, district-, demographic-, gender-, swing-, SIR- and
            survey-aware analysis of Indian state assembly elections. Pick a
            state to explore the full breakdown.
          </p>
        </section>

        {grid_section}

        <section class="data-sources">
          <h3>Data sources</h3>
          <ul class="source-list">
            <li><strong>Election results:</strong> Election Commission of India and
                Trivedi Centre for Political Data (LokDhaba).</li>
            <li><strong>Demographics:</strong> Census 2011 + AC mapping.</li>
            <li><strong>SIR rolls:</strong> ECI Special Intensive Revision (2025-26),
                state CEO portals, OpenCity datasets.</li>
            <li><strong>Post-poll surveys:</strong> Lokniti-CSDS published toplines
                and crosstabs from <em>The Hindu</em> / <em>Frontline</em>.</li>
          </ul>
          <div class="caveat">
            <strong>Methodological note:</strong> all demographic and SIR findings
            are constituency-level <em>correlations</em>, not statements about
            individual voter behavior. Survey claims are individual-level but rely
            on weighted samples — cross-validation against ECI ecological data
            helps but doesn't establish causation.
          </div>
        </section>
        """

        html = self._landing_layout(body)
        (self.output_dir / "index.html").write_text(html, encoding="utf-8")
        return self.output_dir / "index.html"

    def _admin_link_html(self) -> str:
        """Render the admin/upload link if admin_url is set."""
        if not self.admin_url:
            return ""
        return (
            f'<a class="admin-link" href="{self.admin_url}" '
            f'target="_blank" rel="noopener" '
            f'title="Open admin upload page in new tab">'
            f'🔒 Admin</a>'
        )

    def _landing_layout(self, body: str) -> str:
        theme_preload = """<script>
(function(){try{var t=localStorage.getItem('eci_theme');if(!t){t=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}document.documentElement.setAttribute('data-theme',t);}catch(e){}})();
</script>"""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{self.site_title}</title>
  <link rel="stylesheet" href="style.css">
  {theme_preload}
</head>
<body class="landing">
  <header class="site-header">
    <div class="site-wrap">
      <h1>{self.site_title}</h1>
      <div class="site-header-right">
        <span class="meta">{self.site_subtitle}</span>
        {self._admin_link_html()}
        <button class="theme-toggle" aria-label="Toggle dark mode" title="Toggle dark mode">☾</button>
      </div>
    </div>
  </header>
  <div class="site-wrap">
    <main class="page">
      {body}
    </main>
  </div>
  <footer class="site-footer">
    <div class="site-wrap">
      Generated by ECI Election Analyzer. Data is public. All analysis methods,
      caveats and limitations are documented in the
      <a href="https://github.com/your-org/eci-analyzer">repository</a>.
    </div>
  </footer>
  <script src="site.js"></script>
</body>
</html>"""

    # ------------------------------------------------------------------
    def build(self, configs: list[StateConfig]):
        """Convenience: add all configs and build landing in one call."""
        for c in configs:
            print(f"Building {c.name} ({c.election_label})…")
            self.add_state(c)
        self.build_landing()
        print(f"\n✓ Site built at {self.output_dir}")
        print(f"  Open {self.output_dir}/index.html in a browser.")
        return self.output_dir
