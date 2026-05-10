"""
SiteBuilder: emits a static HTML website from the analysis outputs.

The site is fully self-contained — copy the output folder anywhere (S3, GitHub
Pages, Netlify, just open in a browser) and it works. No server needed.

Pages:
    index.html              — landing + headline findings
    seats.html              — seats & margins, with searchable table
    parties.html            — vote share / seat share by party
    districts.html          — district-wise breakdown with map
    demographics.html       — demographic correlations + quartile analysis
    gender.html             — gender turnout & candidate gender
    swing.html              — swing analysis vs previous election
    sir.html                — SIR roll-revision impact
    survey.html             — post-poll survey cross-validation
    findings.html           — full narrative report

All charts use Chart.js (CDN). Maps use SVG generated server-side.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any
import math

import pandas as pd

# Pages in nav order
PAGES = [
    ("index.html", "Overview"),
    ("seats.html", "Seats"),
    ("parties.html", "Parties"),
    ("districts.html", "Districts"),
    ("demographics.html", "Demographics"),
    ("gender.html", "Gender"),
    ("swing.html", "Swing"),
    ("sir.html", "SIR Impact"),
    ("survey.html", "Survey"),
    ("survey_deep.html", "Deep Survey"),
    ("strengths.html", "Strengths & Weaknesses"),
    ("news.html", "News"),
    ("findings.html", "Findings"),
]


class SiteBuilder:
    """Generates a static multi-page HTML site from analysis outputs."""

    def __init__(
        self,
        output_dir: str | Path,
        title: str = "Election Analysis",
        subtitle: str = "",
        gate_password: str | None = None,
        admin_url: str | None = None,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.title = title
        self.subtitle = subtitle
        self.admin_url = admin_url
        # Copy static assets (CSS, JS) into the output dir.
        # If gate.js, inject the SHA-256 hash of the configured password.
        import hashlib
        static_src = Path(__file__).parent / "static"
        for f in static_src.iterdir():
            target = self.output_dir / f.name
            if f.name == "gate.js" and gate_password:
                content = f.read_text()
                pw_hash = hashlib.sha256(gate_password.encode("utf-8")).hexdigest()
                content = content.replace(
                    "PLACEHOLDER_HASH_REPLACE_AT_BUILD_TIME", pw_hash
                )
                target.write_text(content)
            else:
                shutil.copy2(f, target)

    # ------------------------------------------------------------------
    # Public API: build the whole site
    # ------------------------------------------------------------------
    def build(
        self,
        seat,                       # SeatAnalysis
        district=None,              # DistrictAnalysis
        demographic=None,           # DemographicAnalysis
        gender=None,                # GenderAnalysis
        swing=None,                 # SwingAnalysis
        sir=None,                   # SIRImpactAnalysis
        survey=None,                # SurveyAnalysis
        deep_survey=None,           # SurveyDeepAnalysis
        deep_surveys=None,          # list of (label, SurveyDeepAnalysis) for time-series
        strengths_weaknesses=None,  # StrengthsWeaknesses
        narrator=None,              # NarrativeBuilder
        news_items=None,            # list of dicts from NewsAggregator
        booth_data=None,            # dict {ac_no: pd.DataFrame} from Form 20
        results: pd.DataFrame = None,
        previous_results: pd.DataFrame = None,
    ):
        """Build all pages. Modules that are None will produce a placeholder."""
        self.results = results
        self.previous = previous_results
        self.booth_data = booth_data or {}

        self._build_index(seat, narrator, swing)
        self._build_seats_page(seat)
        self._build_parties_page(seat, results)
        self._build_districts_page(district, results)
        self._build_demographics_page(demographic, results)
        self._build_gender_page(gender, results)
        self._build_swing_page(swing)
        self._build_sir_page(sir)
        self._build_survey_page(survey)
        self._build_deep_survey_page(deep_survey, deep_surveys)
        self._build_strengths_weaknesses_page(strengths_weaknesses)
        self._build_news_page(news_items)
        self._build_findings_page(narrator)

        return self.output_dir

    # ------------------------------------------------------------------
    # Layout primitives
    # ------------------------------------------------------------------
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

    def _layout(self, body_html: str, page_title: str, current_page: str,
                extra_scripts: str = "") -> str:
        """Wrap body content in the standard site layout."""
        nav_html = "<ul>" + "".join(
            f'<li><a href="{href}">{label}</a></li>'
            for href, label in PAGES
        ) + "</ul>"
        # Pre-paint theme script avoids flash of light-mode on dark devices
        theme_preload = """<script>
(function(){try{var t=localStorage.getItem('eci_theme');if(!t){t=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';}document.documentElement.setAttribute('data-theme',t);}catch(e){}})();
</script>"""
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{page_title} — {self.title}</title>
  <link rel="stylesheet" href="style.css">
  {theme_preload}
  <script src="chart.umd.min.js"></script>
</head>
<body>
  <header class="site-header">
    <div class="site-wrap">
      <h1>{self.title}</h1>
      <div class="site-header-right">
        <span class="meta">{self.subtitle}</span>
        {self._admin_link_html()}
        <button class="theme-toggle" aria-label="Toggle dark mode" title="Toggle dark mode">☾</button>
      </div>
    </div>
  </header>
  <nav class="site-nav">
    <div class="site-wrap">
      {nav_html}
    </div>
  </nav>
  <div class="site-wrap">
    <main class="page">
      {body_html}
    </main>
  </div>
  <footer class="site-footer">
    <div class="site-wrap">
      Generated by ECI Election Analyzer toolkit. All findings are constituency-level
      correlations unless explicitly cross-validated against survey microdata. Read
      the <a href="findings.html">full caveats</a>.
    </div>
  </footer>
  <script src="gate.js"></script>
  <script src="site.js"></script>
  {extra_scripts}
</body>
</html>"""

    def _write_page(self, filename: str, body: str, title: str, scripts: str = ""):
        html = self._layout(body, title, filename, scripts)
        (self.output_dir / filename).write_text(html, encoding="utf-8")

    # ------------------------------------------------------------------
    # Page 1: Index / overview
    # ------------------------------------------------------------------
    def _build_index(self, seat, narrator, swing):
        tally = seat.party_tally()
        winner = tally.iloc[0]
        total_seats = int(tally["seats_won"].sum())
        majority = total_seats // 2 + 1
        n_parties = len(tally)
        leading_party = winner["party"]

        # Top stats tiles
        tiles_html = f"""
        <div class="stats-grid">
          <div class="stat-tile">
            <div class="label">Largest party</div>
            <div class="value">{leading_party}</div>
            <div class="sub">{int(winner['seats_won'])} of {total_seats} seats</div>
          </div>
          <div class="stat-tile">
            <div class="label">Vote share (largest)</div>
            <div class="value">{winner['vote_share_pct']:.1f}%</div>
            <div class="sub">across {int(winner['seats_contested'])} contests</div>
          </div>
          <div class="stat-tile">
            <div class="label">Majority threshold</div>
            <div class="value">{majority}</div>
            <div class="sub">of {total_seats} total seats</div>
          </div>
          <div class="stat-tile">
            <div class="label">Parties contesting</div>
            <div class="value">{n_parties}</div>
            <div class="sub">with at least one candidate</div>
          </div>
        </div>"""

        # Seat tally chart data
        tally_data = json.dumps([
            {"party": r["party"], "seats": int(r["seats_won"]),
             "vote_pct": float(r["vote_share_pct"])}
            for _, r in tally.iterrows()
        ])

        # Headline findings (top 3 from narrator)
        findings_html = ""
        if narrator:
            r = narrator.full_report()
            # Minimal markdown→HTML for narrator output
            import re
            def md_to_html(s: str) -> str:
                s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
                s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
                return s
            findings_html = f"""
            <div class="card">
              <h3>Headline</h3>
              <p>{md_to_html(r['headline'])}</p>
              <p>{md_to_html(r['disproportionality'])}</p>
              <p>{md_to_html(r['close_contests'])}</p>
            </div>"""

        # Swing teaser
        swing_html = ""
        if swing is not None:
            try:
                ss = swing.state_level_swing()
                gainers = ss[ss["swing_pp"] > 0].head(3)
                losers = ss[ss["swing_pp"] < 0].tail(3)
                swing_items = []
                for p, row in gainers.iterrows():
                    swing_items.append(
                        f'<li><strong>{p}</strong> gained <strong style="color:var(--success)">+{row["swing_pp"]:.1f}pp</strong></li>'
                    )
                for p, row in losers.iterrows():
                    swing_items.append(
                        f'<li><strong>{p}</strong> lost <strong style="color:var(--warning)">{row["swing_pp"]:.1f}pp</strong></li>'
                    )
                swing_html = f"""
                <div class="card">
                  <h3>Swing vs previous election</h3>
                  <ul>{"".join(swing_items)}</ul>
                  <p><a href="swing.html">→ Full swing analysis</a></p>
                </div>"""
            except Exception:
                pass

        body = f"""
        <h2>Overview</h2>
        <p class="lead">Auto-generated analysis of the election results, broken down by seat, party,
        district, demographics, gender, swing, electoral roll changes (SIR), and post-poll surveys.</p>

        {tiles_html}

        <div class="two-col">
          <div class="card">
            <h3>Seats won by party</h3>
            <div class="chart-wrap">
              <canvas id="seatsChart"></canvas>
            </div>
          </div>
          <div class="card">
            <h3>Vote share by party</h3>
            <div class="chart-wrap">
              <canvas id="voteChart"></canvas>
            </div>
          </div>
        </div>

        {findings_html}
        {swing_html}

        <div class="card">
          <h3>About this report</h3>
          <p class="subtle">Static, self-contained website. Open <code>index.html</code> directly
          in any browser, or host on GitHub Pages, Netlify, S3 — no server required.</p>
          <p>Generated from constituency-level results, optionally combined with prior-election
          results (for swing), Census-derived demographics, gender turnout, SIR electoral-roll
          revisions, and published post-poll survey toplines. To rebuild this for a different
          election, drop your own CSVs into <code>sample_data/</code> and run
          <code>python build_site.py</code>.</p>
          <p>For real data sources see the toolkit's <a href="https://lokdhaba.ashoka.edu.in"
          target="_blank">LokDhaba</a> integration (election results),
          <a href="https://data.opencity.in" target="_blank">OpenCity</a> (SIR rolls), and
          <a href="https://www.lokniti.org" target="_blank">Lokniti-CSDS</a> (surveys).</p>
        </div>

        <p style="margin-top:32px"><a href="findings.html">→ Full narrative report</a></p>
        """

        scripts = f"""
        <script>
          const tally = {tally_data};
          const labels = tally.map(t => t.party);
          const colors = labels.map(p => partyColor(p));

          new Chart(document.getElementById("seatsChart"), {{
            type: "doughnut",
            data: {{
              labels,
              datasets: [{{
                data: tally.map(t => t.seats),
                backgroundColor: colors,
                borderColor: "#fff", borderWidth: 2,
              }}],
            }},
            options: {{ ...chartDefaults(), scales: {{}} }},
          }});

          new Chart(document.getElementById("voteChart"), {{
            type: "bar",
            data: {{
              labels,
              datasets: [{{
                label: "Vote share %",
                data: tally.map(t => t.vote_pct),
                backgroundColor: colors,
              }}],
            }},
            options: {{ ...chartDefaults(),
              plugins: {{ legend: {{ display: false }} }},
              scales: {{
                x: {{ grid: {{ display: false }} }},
                y: {{ ticks: {{ callback: v => v + "%" }}, grid: {{ color: "#eeeae0" }} }},
              }},
            }},
          }});
        </script>"""
        self._write_page("index.html", body, "Overview", scripts)

    # ------------------------------------------------------------------
    # Page 2: Seats — searchable list of all constituencies
    # ------------------------------------------------------------------
    def _build_seats_page(self, seat):
        margins = seat.margins()
        rows_data = []
        margin_pct_values = []
        n_close_5 = 0
        n_close_10 = 0
        n_decisive = 0

        for _, m in margins.iterrows():
            mp = float(m.get("margin_pct", 0)) if pd.notna(m.get("margin_pct")) else 0
            margin_pct_values.append(mp)
            if mp < 5:
                n_close_5 += 1
            elif mp < 10:
                n_close_10 += 1
            else:
                n_decisive += 1
            rows_data.append({
                "ac_no": int(m["ac_no"]),
                "ac_name": str(m["ac_name"]),
                "winner": str(m.get("party_winner", "")),
                "winner_votes": int(m.get("total_votes_winner", 0)),
                "runner_up": str(m.get("party_runnerup", "")),
                "runner_up_votes": int(m.get("total_votes_runnerup", 0)),
                "margin_votes": int(m.get("margin_votes", 0)),
                "margin_pct": mp,
            })
        rows_json = json.dumps(rows_data)

        # Build histogram bins (0-2, 2-5, 5-10, 10-20, 20-40, 40+)
        bin_edges = [0, 2, 5, 10, 20, 40, 100]
        bin_labels = ["<2%", "2-5%", "5-10%", "10-20%", "20-40%", ">40%"]
        bin_counts = [0] * len(bin_labels)
        for v in margin_pct_values:
            for i in range(len(bin_edges) - 1):
                if bin_edges[i] <= v < bin_edges[i + 1]:
                    bin_counts[i] += 1
                    break

        body = f"""
        <h2>Seats &amp; margins</h2>
        <p class="lead">All {len(rows_data)} constituencies, sorted by closeness of contest.
        Search by name or filter by winner.</p>

        <div class="grid-2col">
          <div class="card">
            <h3>Margin distribution</h3>
            <p class="muted">How decisive were the contests?</p>
            <div class="chart-wrap">
              <canvas id="marginHist"></canvas>
            </div>
          </div>
          <div class="card">
            <h3>Close vs decisive</h3>
            <div class="stats-grid" style="grid-template-columns: 1fr 1fr;">
              <div class="stat-tile">
                <div class="label">Margin &lt; 5%</div>
                <div class="value">{n_close_5}</div>
                <div class="sub">very close</div>
              </div>
              <div class="stat-tile">
                <div class="label">5–10%</div>
                <div class="value">{n_close_10}</div>
                <div class="sub">close</div>
              </div>
              <div class="stat-tile" style="grid-column: 1 / -1;">
                <div class="label">&gt; 10%</div>
                <div class="value">{n_decisive}</div>
                <div class="sub">decisive</div>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <h3>All constituencies</h3>
          <input type="text" id="searchBox" class="search-bar"
                 placeholder="Search constituency or winner...">
          <table class="data-table" id="seatsTable">
            <thead>
              <tr>
                <th>#</th>
                <th>Constituency</th>
                <th>Winner</th>
                <th class="num">Winner votes</th>
                <th>Runner-up</th>
                <th class="num">Runner-up votes</th>
                <th class="num">Margin</th>
                <th class="num">Margin %</th>
              </tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>"""

        scripts = f"""
        <script>
          // Margin distribution histogram
          new Chart(document.getElementById("marginHist"), {{
            type: "bar",
            data: {{
              labels: {json.dumps(bin_labels)},
              datasets: [{{
                label: "Constituencies",
                data: {json.dumps(bin_counts)},
                backgroundColor: ["#dc2626", "#ea580c", "#ca8a04",
                                  "#65a30d", "#16a34a", "#15803d"],
              }}]
            }},
            options: {{
              responsive: true, maintainAspectRatio: false,
              plugins: {{ legend: {{ display: false }} }},
              scales: {{
                y: {{ beginAtZero: true, ticks: {{ precision: 0 }} }}
              }}
            }}
          }});

          const rows = {rows_json};
          const tbody = document.querySelector("#seatsTable tbody");
          function render(filter) {{
            const f = (filter || "").toLowerCase();
            const filtered = rows.filter(r =>
              r.ac_name.toLowerCase().includes(f) ||
              (r.winner || "").toLowerCase().includes(f) ||
              (r.runner_up || "").toLowerCase().includes(f)
            );
            tbody.innerHTML = filtered.map(r => `
              <tr>
                <td class="num">${{r.ac_no}}</td>
                <td><a href="seat_${{r.ac_no}}.html">${{r.ac_name}}</a></td>
                <td>${{partyPill(r.winner)}}</td>
                <td class="num">${{fmtNum(r.winner_votes)}}</td>
                <td>${{partyPill(r.runner_up)}}</td>
                <td class="num">${{fmtNum(r.runner_up_votes)}}</td>
                <td class="num">${{fmtNum(r.margin_votes)}}</td>
                <td class="num">${{fmtPct(r.margin_pct)}}</td>
              </tr>`).join("");
          }}
          render("");
          document.getElementById("searchBox").addEventListener("input", (e) => {{
            render(e.target.value);
          }});
        </script>"""
        self._write_page("seats.html", body, "Seats", scripts)

        # Drill-down: per-seat detail pages
        self._build_per_seat_pages()

    # ------------------------------------------------------------------
    # Per-seat detail pages
    # ------------------------------------------------------------------
    def _build_per_seat_pages(self):
        """Render one detail page per AC. Requires self.results to be set."""
        if self.results is None:
            return
        for ac_no in sorted(self.results["ac_no"].unique()):
            self._build_one_seat_page(int(ac_no))

    def _build_one_seat_page(self, ac_no: int):
        rows = self.results[self.results["ac_no"] == ac_no].sort_values("position")
        if rows.empty:
            return

        ac_name = str(rows.iloc[0]["ac_name"])
        district = str(rows.iloc[0].get("district", "")) if "district" in rows.columns else ""
        constituency_type = str(rows.iloc[0].get("constituency_type", "GEN")) \
            if "constituency_type" in rows.columns else "GEN"

        winner = rows.iloc[0]
        runner_up = rows.iloc[1] if len(rows) > 1 else None
        total_votes = rows["total_votes"].sum()

        margin_votes = 0
        margin_pct = 0
        if runner_up is not None:
            margin_votes = int(winner["total_votes"]) - int(runner_up["total_votes"])
            margin_pct = (
                float(winner.get("vote_share", 0)) - float(runner_up.get("vote_share", 0))
            )

        # Candidates table
        candidate_rows = []
        for _, c in rows.iterrows():
            gender = str(c.get("candidate_gender", "")) if "candidate_gender" in rows.columns else ""
            gender_html = (f'<span class="gender-tag {"f" if gender == "F" else "m"}">{gender}</span>'
                           if gender in ("M", "F") else "")
            candidate_rows.append(f"""
                <tr>
                  <td class="num">{int(c['position'])}</td>
                  <td>{c['candidate']} {gender_html}</td>
                  <td>{partyPill_py(str(c['party']))}</td>
                  <td class="num">{int(c['total_votes']):,}</td>
                  <td class="num">{float(c.get('vote_share', 0)):.2f}%</td>
                </tr>""")

        # Previous-election context for this AC, if available
        prev_html = ""
        if self.previous is not None:
            prev_rows = self.previous[self.previous["ac_no"] == ac_no].sort_values("position")
            if not prev_rows.empty:
                prev_winner = prev_rows.iloc[0]
                same_winner = str(prev_winner["party"]) == str(winner["party"])
                prev_status = (
                    f'<span style="color: var(--success);">Held by same party</span>'
                    if same_winner else
                    f'<span style="color: var(--accent); font-weight: 700;">Flipped from {prev_winner["party"]}</span>'
                )
                prev_html = f"""
                <div class="card">
                  <h3>Previous election context</h3>
                  <div class="stats-grid">
                    <div class="stat-tile">
                      <div class="label">Previous winner</div>
                      <div class="value" style="font-size: 22px;">{prev_winner['party']}</div>
                      <div class="sub">{prev_winner['candidate']}</div>
                    </div>
                    <div class="stat-tile">
                      <div class="label">Status</div>
                      <div class="value" style="font-size: 18px;">{prev_status}</div>
                    </div>
                  </div>
                </div>"""

        district_link = (
            f'<a href="district_{re.sub(r"[^a-z0-9]+", "_", district.lower()).strip("_")}.html">'
            f'{district}</a>'
            if district else "—"
        )

        # Booth-level (Form 20) data
        booth_html = self._render_booth_section(ac_no, rows)

        body = f"""
        <h2>{ac_name}</h2>
        <p class="lead">AC #{ac_no} · {district_link} · {constituency_type}</p>

        <div class="back-nav">
          <a href="seats.html">← All constituencies</a>
          {f' &nbsp;·&nbsp; <a href="district_{re.sub(r"[^a-z0-9]+", "_", district.lower()).strip("_")}.html">{district} district</a>' if district else ''}
        </div>

        <div class="stats-grid">
          <div class="stat-tile">
            <div class="label">Winner</div>
            <div class="value" style="font-size: 22px;">{partyPill_py(str(winner['party']))}</div>
            <div class="sub">{winner['candidate']}</div>
          </div>
          <div class="stat-tile">
            <div class="label">Winning votes</div>
            <div class="value">{int(winner['total_votes']):,}</div>
            <div class="sub">{float(winner.get('vote_share', 0)):.1f}% vote share</div>
          </div>
          <div class="stat-tile">
            <div class="label">Margin</div>
            <div class="value">{margin_votes:,}</div>
            <div class="sub">{margin_pct:.1f} percentage points</div>
          </div>
          <div class="stat-tile">
            <div class="label">Total candidates</div>
            <div class="value">{len(rows)}</div>
            <div class="sub">{int(total_votes):,} votes cast</div>
          </div>
        </div>

        <div class="card">
          <h3>All candidates</h3>
          <table class="data-table">
            <thead>
              <tr>
                <th class="num">Pos</th>
                <th>Candidate</th>
                <th>Party</th>
                <th class="num">Votes</th>
                <th class="num">Vote share</th>
              </tr>
            </thead>
            <tbody>{''.join(candidate_rows)}</tbody>
          </table>
        </div>

        {prev_html}

        {booth_html}"""
        self._write_page(f"seat_{ac_no}.html", body, ac_name)

    def _render_booth_section(self, ac_no: int, candidate_rows: pd.DataFrame) -> str:
        """Render booth-level breakdown if Form 20 data is available, else placeholder."""
        booth_df = self.booth_data.get(ac_no) if hasattr(self, "booth_data") else None
        if booth_df is None or booth_df.empty:
            return """
            <div class="card">
              <h3>Booth-level data</h3>
              <p class="muted">
                Booth-level (Form 20) data is not currently uploaded for this constituency.
                ECI publishes Form 20 PDFs per AC at the state CEO website. When available,
                this section will show booth-by-booth vote breakdowns.
              </p>
            </div>"""

        try:
            from ..fetchers.form20_parser import winning_party_per_booth
            cand_to_party = dict(zip(candidate_rows["candidate"], candidate_rows["party"]))
            winners = winning_party_per_booth(booth_df, cand_to_party)
            if winners.empty:
                raise ValueError("No booth winners derived")

            party_booth_counts = winners["winning_party"].value_counts().to_dict()
            pb_rows = "".join([
                f"<tr><td>{partyPill_py(str(p))}</td><td class=\"num\">{n}</td></tr>"
                for p, n in sorted(party_booth_counts.items(), key=lambda x: -x[1])
            ])
            close_booths = winners.nsmallest(min(10, len(winners)), "margin_pct")
            cb_rows = "".join([
                f"""<tr>
                  <td class="num">{r['ps_no']}</td>
                  <td>{str(r['ps_name'])[:60]}</td>
                  <td>{partyPill_py(str(r['winning_party']))}</td>
                  <td class="num">{int(r['winning_votes']):,}</td>
                  <td class="num">{int(r['total_votes']):,}</td>
                  <td class="num">{r['margin_pct']:.1f}%</td>
                </tr>""" for _, r in close_booths.iterrows()
            ])
            return f"""
            <div class="card">
              <h3>Booth-level breakdown</h3>
              <p class="muted">From Form 20 PDF — {len(winners)} polling stations.</p>

              <h4 style="margin-top: 16px;">Booths won per party</h4>
              <table class="data-table">
                <thead><tr><th>Party</th><th class="num">Booths won</th></tr></thead>
                <tbody>{pb_rows}</tbody>
              </table>

              <h4 style="margin-top: 24px;">Top {len(close_booths)} closest booths</h4>
              <p class="muted">Polling stations where the margin was tightest —
              targets for ground-game effort and signals of locality-level swing.</p>
              <table class="data-table">
                <thead><tr>
                  <th class="num">PS#</th><th>Polling station</th>
                  <th>Winner</th><th class="num">Winner votes</th>
                  <th class="num">Total</th><th class="num">Margin %</th>
                </tr></thead>
                <tbody>{cb_rows}</tbody>
              </table>
            </div>"""
        except Exception as e:
            return f"""
            <div class="card">
              <h3>Booth-level data</h3>
              <p class="muted">Booth data uploaded but could not be analyzed: {e}</p>
            </div>"""

    # ------------------------------------------------------------------
    # Page 3: Parties — vote share, seat share, disproportionality
    # ------------------------------------------------------------------
    def _build_parties_page(self, seat, results):
        tally = seat.party_tally()
        gap = seat.vote_share_seat_share_gap()

        tally_data = json.dumps([
            {"party": r["party"],
             "seats_won": int(r["seats_won"]),
             "seats_contested": int(r["seats_contested"]),
             "vote_pct": float(r["vote_share_pct"]),
             "strike_rate": float(r["strike_rate_pct"]) if pd.notna(r["strike_rate_pct"]) else 0}
            for _, r in tally.iterrows()
        ])
        gap_data = json.dumps([
            {"party": r["party"],
             "vote_pct": float(r["vote_share_pct"]),
             "seat_pct": float(r["seat_share_pct"]),
             "gap": float(r["disproportionality"])}
            for _, r in gap.iterrows()
        ])

        # Tally table
        tally_rows = "".join(
            f'<tr><td>{partyPill_py(r["party"])}</td>'
            f'<td class="num">{int(r["seats_won"])}</td>'
            f'<td class="num">{int(r["seats_contested"])}</td>'
            f'<td class="num">{r["vote_share_pct"]:.2f}%</td>'
            f'<td class="num">{r["strike_rate_pct"]:.1f}%</td>'
            f'</tr>'
            for _, r in tally.iterrows()
        )
        body = f"""
        <h2>Parties</h2>
        <p class="lead">Vote share, seat share, and how efficiently each party
        converted votes into seats.</p>

        <div class="card">
          <h3>Full tally</h3>
          <table class="data-table">
            <thead>
              <tr>
                <th>Party</th>
                <th class="num">Seats won</th>
                <th class="num">Seats contested</th>
                <th class="num">Vote share</th>
                <th class="num">Strike rate</th>
              </tr>
            </thead>
            <tbody>{tally_rows}</tbody>
          </table>
        </div>

        <div class="card">
          <h3>Vote share vs Seat share</h3>
          <p class="subtle">Disproportionality: parties above the diagonal got more seats than
          their vote share would suggest under proportional representation. India uses FPTP, so
          this gap is normal — but extreme cases reveal where vote consolidation paid off.</p>
          <div class="chart-wrap">
            <canvas id="gapChart"></canvas>
          </div>
        </div>

        <div class="card">
          <h3>Strike rate (seats won / contested)</h3>
          <div class="chart-wrap">
            <canvas id="strikeChart"></canvas>
          </div>
        </div>"""

        scripts = f"""
        <script>
          const tally = {tally_data};
          const gap = {gap_data};

          new Chart(document.getElementById("gapChart"), {{
            type: "bar",
            data: {{
              labels: gap.map(g => g.party),
              datasets: [
                {{ label: "Vote share %", data: gap.map(g => g.vote_pct),
                   backgroundColor: gap.map(g => partyColor(g.party)),
                   borderColor: gap.map(g => partyColor(g.party)),
                   borderWidth: 1 }},
                {{ label: "Seat share %", data: gap.map(g => g.seat_pct),
                   backgroundColor: gap.map(g => partyColor(g.party) + "55"),
                   borderColor: gap.map(g => partyColor(g.party)),
                   borderWidth: 2 }},
              ],
            }},
            options: {{ ...chartDefaults(),
              scales: {{
                x: {{ grid: {{ display: false }} }},
                y: {{ ticks: {{ callback: v => v + "%" }} }},
              }},
            }},
          }});

          new Chart(document.getElementById("strikeChart"), {{
            type: "bar",
            data: {{
              labels: tally.map(t => t.party),
              datasets: [{{ label: "Strike rate %",
                data: tally.map(t => t.strike_rate),
                backgroundColor: tally.map(t => partyColor(t.party)),
              }}],
            }},
            options: {{ ...chartDefaults(),
              plugins: {{ legend: {{ display: false }} }},
              scales: {{
                x: {{ grid: {{ display: false }} }},
                y: {{ ticks: {{ callback: v => v + "%" }} }},
              }},
            }},
          }});
        </script>"""
        self._write_page("parties.html", body, "Parties", scripts)

    # ------------------------------------------------------------------
    # Page 4: Districts — with simple SVG map
    # ------------------------------------------------------------------
    def _build_districts_page(self, district, results):
        if district is None or "district" not in (results.columns if results is not None else []):
            self._write_page("districts.html",
                "<h2>Districts</h2><p>No district data was provided for this run.</p>",
                "Districts")
            return

        seats_by_dist = district.seats_by_district()
        dominance = district.district_dominance().reset_index()

        # Build a treemap-ish SVG of districts colored by dominant party.
        # For real geo maps you'd need shapefiles; this is a clean rectangular
        # cartogram that scales by total_seats.
        svg_map = self._build_district_cartogram(dominance)

        # Stacked bar chart data: districts × parties
        dist_chart = []
        for district_name, row in seats_by_dist.iterrows():
            entry = {"district": str(district_name)}
            for party, n in row.items():
                if n > 0:
                    entry[str(party)] = int(n)
            dist_chart.append(entry)
        all_parties = sorted(seats_by_dist.columns.tolist())

        # Dominance table — district names link to district_<slug>.html
        def _dist_slug(name: str) -> str:
            return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
        dom_rows = "".join(
            f'<tr><td><a href="district_{_dist_slug(r["district"])}.html">{r["district"]}</a></td>'
            f'<td>{partyPill_py(r["dominant_party"])}</td>'
            f'<td class="num">{int(r["dominant_seats"])} of {int(r["total_seats"])}</td>'
            f'<td class="num">{r["dominance_pct"]:.0f}%</td></tr>'
            for _, r in dominance.iterrows()
        )

        body = f"""
        <h2>Districts</h2>
        <p class="lead">Seat-share and dominance by district. The rectangles below are
        sized by total seats and colored by the dominant party in each district.</p>

        <div class="card">
          <h3>District map (cartogram)</h3>
          <p class="subtle">Each rectangle is one district. Size ∝ total seats.
          Color = dominant party. Hover for details.</p>
          <div class="map-wrap">{svg_map}</div>
        </div>

        <div class="card">
          <h3>Seats per district by party</h3>
          <div class="chart-wrap tall">
            <canvas id="distChart"></canvas>
          </div>
        </div>

        <div class="card">
          <h3>District dominance</h3>
          <table class="data-table">
            <thead><tr>
              <th>District</th><th>Dominant party</th>
              <th class="num">Seats</th><th class="num">Dominance</th>
            </tr></thead>
            <tbody>{dom_rows}</tbody>
          </table>
        </div>"""

        chart_data = json.dumps(dist_chart)
        parties_json = json.dumps(all_parties)
        scripts = f"""
        <script>
          const distData = {chart_data};
          const allParties = {parties_json};

          new Chart(document.getElementById("distChart"), {{
            type: "bar",
            data: {{
              labels: distData.map(d => d.district),
              datasets: allParties.map(p => ({{
                label: p,
                data: distData.map(d => d[p] || 0),
                backgroundColor: partyColor(p),
              }})),
            }},
            options: {{ ...chartDefaults(),
              scales: {{
                x: {{ stacked: true, grid: {{ display: false }} }},
                y: {{ stacked: true, beginAtZero: true,
                      title: {{ display: true, text: "Seats" }} }},
              }},
            }},
          }});
        </script>"""
        self._write_page("districts.html", body, "Districts", scripts)

        # Drill-down: per-district pages
        self._build_per_district_pages(district, results)

    # ------------------------------------------------------------------
    # Per-district detail pages
    # ------------------------------------------------------------------
    def _build_per_district_pages(self, district, results):
        if results is None or "district" not in results.columns:
            return

        for district_name in results["district"].unique():
            if pd.isna(district_name):
                continue
            slug = re.sub(r"[^a-z0-9]+", "_", str(district_name).lower()).strip("_")
            self._build_one_district_page(str(district_name), slug, results)

    def _build_one_district_page(self, district_name, slug, results):
        """Render one district's detail page: list of seats, party tally,
        winner per AC, vote share within district, demographics if available.
        """
        rows = results[results["district"] == district_name]
        winners = rows[rows["position"] == 1]
        runners = rows[rows["position"] == 2][["ac_no", "party", "total_votes"]] \
            .rename(columns={"party": "runner_up_party",
                             "total_votes": "runner_up_votes"})
        seats_df = winners.merge(runners, on="ac_no", how="left").sort_values("ac_no")

        # Party tally for this district
        district_party_votes = rows.groupby("party")["total_votes"].sum().sort_values(ascending=False)
        district_total = district_party_votes.sum()
        tally_data = [
            {"party": str(p),
             "vote_share": round(v / district_total * 100, 2),
             "seats": int((winners["party"] == p).sum())}
            for p, v in district_party_votes.items()
        ]

        seats_rows_html = []
        for _, r in seats_df.iterrows():
            ac_no = int(r["ac_no"])
            margin = ""
            if pd.notna(r.get("runner_up_votes")):
                margin = int(r["total_votes"] - r["runner_up_votes"])
                margin_str = f"{margin:,}"
            else:
                margin_str = "—"
            seats_rows_html.append(f"""
                <tr>
                  <td class="num">{ac_no}</td>
                  <td><a href="seat_{ac_no}.html">{r['ac_name']}</a></td>
                  <td>{partyPill_py(str(r['party']))}</td>
                  <td>{r['candidate']}</td>
                  <td class="num">{int(r['total_votes']):,}</td>
                  <td>{partyPill_py(str(r.get('runner_up_party', '—')))}</td>
                  <td class="num">{margin_str}</td>
                </tr>""")

        tally_rows_html = []
        for t in tally_data:
            tally_rows_html.append(f"""
                <tr>
                  <td>{partyPill_py(t['party'])}</td>
                  <td class="num">{t['seats']}</td>
                  <td class="num">{t['vote_share']:.1f}%</td>
                </tr>""")

        body = f"""
        <h2>{district_name}</h2>
        <p class="lead">{len(seats_df)} constituencies in this district. Click any
        constituency to see the full candidate breakdown.</p>

        <div class="back-nav">
          <a href="districts.html">← Back to all districts</a>
        </div>

        <div class="grid-2col">
          <div class="card">
            <h3>Party tally in {district_name}</h3>
            <table class="data-table">
              <thead>
                <tr><th>Party</th><th class="num">Seats</th><th class="num">Vote share</th></tr>
              </thead>
              <tbody>{''.join(tally_rows_html)}</tbody>
            </table>
          </div>
          <div class="card">
            <h3>District summary</h3>
            <div class="stats-grid" style="grid-template-columns: 1fr 1fr;">
              <div class="stat-tile">
                <div class="label">Constituencies</div>
                <div class="value">{len(seats_df)}</div>
              </div>
              <div class="stat-tile">
                <div class="label">Dominant party</div>
                <div class="value" style="font-size: 22px;">{tally_data[0]['party'] if tally_data else '—'}</div>
                <div class="sub">{tally_data[0]['seats'] if tally_data else 0} of {len(seats_df)} seats</div>
              </div>
            </div>
          </div>
        </div>

        <div class="card">
          <h3>Constituencies in this district</h3>
          <p class="muted">Click a constituency name for the full candidate breakdown.</p>
          <table class="data-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Constituency</th>
                <th>Winner</th>
                <th>Candidate</th>
                <th class="num">Votes</th>
                <th>Runner-up</th>
                <th class="num">Margin</th>
              </tr>
            </thead>
            <tbody>{''.join(seats_rows_html)}</tbody>
          </table>
        </div>"""
        self._write_page(f"district_{slug}.html", body, f"District: {district_name}")

    # ------------------------------------------------------------------
    # Page 5: Demographics
    # ------------------------------------------------------------------
    def _build_demographics_page(self, demo, results):
        if demo is None:
            self._write_page("demographics.html",
                "<h2>Demographics</h2><p>No demographic data was provided.</p>",
                "Demographics")
            return

        corr = demo.correlation_matrix().reset_index()
        # corr cols: party, sc_pct, st_pct, muslim_pct, literacy_pct, sex_ratio, urban_pct
        feature_cols = [c for c in corr.columns if c != "party"]

        # Heatmap-ish data
        heat_data = []
        for _, row in corr.iterrows():
            for f in feature_cols:
                if pd.notna(row[f]):
                    heat_data.append({
                        "party": row["party"], "feature": f,
                        "r": float(row[f]),
                    })

        # Per-party significance table for the largest party
        tally = results.groupby("party")["total_votes"].sum().sort_values(ascending=False)
        primary_party = tally.index[0]
        sig = demo.correlation_with_significance(primary_party)
        sig_rows = "".join(
            f'<tr><td>{r["feature"]}</td>'
            f'<td class="num">{r["correlation_r"]:.3f}</td>'
            f'<td class="num">{r["p_value"]:.4f}</td>'
            f'<td>{"✓" if r["significant_at_5pct"] else ""}</td></tr>'
            for _, r in sig.iterrows()
        )

        # Quartile analysis chart for largest party × highest-correlated feature
        top_feature = sig.iloc[0]["feature"]
        quart = demo.quartile_analysis(top_feature, primary_party).reset_index()
        quart_data = json.dumps([
            {"quartile": str(r["quartile"]),
             "mean_share": float(r["mean_party_share"]),
             "mean_feature": float(r["mean_feature"])}
            for _, r in quart.iterrows()
        ])

        # Heatmap rendered as a table with colored cells
        heat_html = self._render_correlation_heatmap(corr, feature_cols)

        body = f"""
        <h2>Demographics</h2>
        <p class="lead">Pearson correlation between each party's vote share and demographic
        features at constituency level.</p>

        <div class="caveat">
        These are <strong>constituency-level correlations, not individual voting behavior.</strong>
        A negative r between BJP and muslim_pct does NOT mean Muslims didn't vote BJP — it
        means BJP got fewer votes in seats with more Muslims. The two look the same; only the
        first is supported by this data. Cross-validate against survey toplines on the
        <a href="survey.html">Survey</a> page.
        </div>

        <div class="card">
          <h3>Correlation matrix: party × demographic feature</h3>
          {heat_html}
        </div>

        <div class="card">
          <h3>{primary_party}: significance test</h3>
          <p class="subtle">For the largest party, which demographics most strongly predict
          its vote share? Rows where p &lt; 0.05 are flagged ✓.</p>
          <table class="data-table">
            <thead><tr>
              <th>Feature</th>
              <th class="num">r</th>
              <th class="num">p-value</th>
              <th>Significant?</th>
            </tr></thead>
            <tbody>{sig_rows}</tbody>
          </table>
        </div>

        <div class="card">
          <h3>{primary_party} performance by {top_feature} quartile</h3>
          <p class="subtle">Constituencies binned into quartiles by {top_feature}.
          Y-axis = mean {primary_party} vote share within each bin.</p>
          <div class="chart-wrap">
            <canvas id="quartChart"></canvas>
          </div>
        </div>"""

        scripts = f"""
        <script>
          const quart = {quart_data};
          new Chart(document.getElementById("quartChart"), {{
            type: "bar",
            data: {{
              labels: quart.map(q => q.quartile),
              datasets: [{{
                label: "Mean {primary_party} vote share",
                data: quart.map(q => q.mean_share),
                backgroundColor: partyColor("{primary_party}"),
              }}],
            }},
            options: {{ ...chartDefaults(),
              plugins: {{ legend: {{ display: false }} }},
              scales: {{
                x: {{ grid: {{ display: false }},
                      title: {{ display: true, text: "{top_feature} quartile" }} }},
                y: {{ ticks: {{ callback: v => v + "%" }} }},
              }},
            }},
          }});
        </script>"""
        self._write_page("demographics.html", body, "Demographics", scripts)

    # ------------------------------------------------------------------
    # Page 6: Gender
    # ------------------------------------------------------------------
    def _build_gender_page(self, gender, results):
        body_parts = ["<h2>Gender analysis</h2>"]
        body_parts.append("""<p class="lead">Two distinct things: who voted (turnout)
        and who contested/won (candidates). ECI publishes both. ECI does NOT publish
        which gender voted for which party — that's a secret-ballot system, only knowable
        through post-poll surveys.</p>""")

        if gender is None:
            body_parts.append("<p>No gender data was provided.</p>")
            self._write_page("gender.html", "".join(body_parts), "Gender")
            return

        # Candidate-side analysis
        if "candidate_gender" in (results.columns if results is not None else []):
            try:
                breakdown = gender.candidate_gender_breakdown().reset_index()
                strike = gender.women_strike_rate().reset_index()

                rows = "".join(
                    f'<tr><td>{partyPill_py(r["party"])}</td>'
                    f'<td class="num">{int(r.get("M", 0))}</td>'
                    f'<td class="num">{int(r.get("F", 0))}</td>'
                    f'<td class="num">{r.get("female_pct", 0):.1f}%</td></tr>'
                    for _, r in breakdown.iterrows()
                )
                body_parts.append(f"""
                <div class="card">
                  <h3>Candidate gender breakdown</h3>
                  <table class="data-table">
                    <thead><tr><th>Party</th><th class="num">Male</th>
                      <th class="num">Female</th><th class="num">Female %</th></tr></thead>
                    <tbody>{rows}</tbody>
                  </table>
                </div>""")

                strike_rows = "".join(
                    f'<tr><td>{partyPill_py(r["party"])}</td>'
                    f'<td class="num">{int(r["women_contested"])}</td>'
                    f'<td class="num">{int(r["women_won"])}</td>'
                    f'<td class="num">{r["strike_rate_pct"]:.1f}%</td></tr>'
                    for _, r in strike.iterrows()
                )
                body_parts.append(f"""
                <div class="card">
                  <h3>Women candidate strike rate</h3>
                  <p class="subtle">Of all women fielded by each party, what % won.</p>
                  <table class="data-table">
                    <thead><tr><th>Party</th><th class="num">Contested</th>
                      <th class="num">Won</th><th class="num">Strike rate</th></tr></thead>
                    <tbody>{strike_rows}</tbody>
                  </table>
                </div>""")
            except Exception:
                pass

        # Voter-side turnout analysis
        if gender.turnout is not None:
            try:
                summary = gender.gender_turnout_summary()
                tiles = f"""
                <div class="stats-grid">
                  <div class="stat-tile">
                    <div class="label">Male turnout</div>
                    <div class="value">{summary['state_male_turnout_pct']:.1f}%</div>
                  </div>
                  <div class="stat-tile">
                    <div class="label">Female turnout</div>
                    <div class="value">{summary['state_female_turnout_pct']:.1f}%</div>
                  </div>
                  <div class="stat-tile">
                    <div class="label">ACs with higher female turnout</div>
                    <div class="value">{summary['n_acs_where_women_turnout_higher']}</div>
                  </div>
                  <div class="stat-tile">
                    <div class="label">ACs with higher male turnout</div>
                    <div class="value">{summary['n_acs_where_men_turnout_higher']}</div>
                  </div>
                </div>"""

                tdf = gender.turnout_by_gender()
                turnout_data = json.dumps([
                    {"ac": int(r["ac_no"]),
                     "male": float(r["male_turnout_pct"]),
                     "female": float(r["female_turnout_pct"])}
                    for _, r in tdf.iterrows()
                ])
                body_parts.append(f"""
                <div class="card">
                  <h3>Gender turnout summary</h3>
                  {tiles}
                </div>
                <div class="card">
                  <h3>Per-AC turnout: male vs female</h3>
                  <p class="subtle">Each dot = one constituency. Above the line means women turned out at higher rate.</p>
                  <div class="chart-wrap">
                    <canvas id="turnoutChart"></canvas>
                  </div>
                </div>""")

                scripts = f"""
                <script>
                  const td = {turnout_data};
                  new Chart(document.getElementById("turnoutChart"), {{
                    type: "scatter",
                    data: {{
                      datasets: [{{
                        label: "Constituencies",
                        data: td.map(d => ({{ x: d.male, y: d.female }})),
                        backgroundColor: "rgba(31,56,100,0.4)",
                        pointRadius: 4,
                      }}],
                    }},
                    options: {{ ...chartDefaults(),
                      plugins: {{
                        legend: {{ display: false }},
                        tooltip: {{ callbacks: {{
                          label: ctx => `M: ${{ctx.parsed.x.toFixed(1)}}%, F: ${{ctx.parsed.y.toFixed(1)}}%`,
                        }} }},
                      }},
                      scales: {{
                        x: {{ title: {{ display: true, text: "Male turnout %" }},
                              ticks: {{ callback: v => v + "%" }} }},
                        y: {{ title: {{ display: true, text: "Female turnout %" }},
                              ticks: {{ callback: v => v + "%" }} }},
                      }},
                    }},
                  }});
                </script>"""
                self._write_page("gender.html", "".join(body_parts), "Gender", scripts)
                return
            except Exception:
                pass

        self._write_page("gender.html", "".join(body_parts), "Gender")

    # ------------------------------------------------------------------
    # Page 7: Swing
    # ------------------------------------------------------------------
    def _build_swing_page(self, swing):
        if swing is None:
            self._write_page("swing.html",
                "<h2>Swing</h2><p>No previous-election data was provided.</p>",
                "Swing")
            return

        ss = swing.state_level_swing().reset_index().rename(columns={"index": "party"})
        seats_change = swing.seat_change().reset_index().rename(columns={"index": "party"})
        flipped = swing.flipped_seats()

        # Swing data
        swing_data = json.dumps([
            {"party": str(r["party"]),
             "current": float(r["current_share_pct"]),
             "previous": float(r["previous_share_pct"]),
             "swing": float(r["swing_pp"])}
            for _, r in ss.iterrows()
        ])

        # Flipped breakdown
        flip_summary = flipped.groupby(
            ["previous_winner", "current_winner"]
        ).size().reset_index(name="count").sort_values("count", ascending=False)
        flip_rows = "".join(
            f'<tr><td>{partyPill_py(r["previous_winner"])} → '
            f'{partyPill_py(r["current_winner"])}</td>'
            f'<td class="num">{int(r["count"])}</td></tr>'
            for _, r in flip_summary.iterrows()
        )
        body = f"""
        <h2>Swing vs previous election</h2>
        <p class="lead">How vote share and seat counts changed compared to the prior
        election, and which constituencies flipped.</p>

        <div class="card">
          <h3>Vote share swing (percentage points)</h3>
          <p class="subtle">Positive = gained, negative = lost.</p>
          <div class="chart-wrap">
            <canvas id="swingChart"></canvas>
          </div>
        </div>

        <div class="card">
          <h3>Vote share: previous vs current</h3>
          <div class="chart-wrap">
            <canvas id="vsChart"></canvas>
          </div>
        </div>

        <div class="card">
          <h3>Flipped seats — {len(flipped)} total</h3>
          <table class="data-table">
            <thead><tr><th>Direction</th><th class="num">Seats</th></tr></thead>
            <tbody>{flip_rows}</tbody>
          </table>
        </div>"""

        scripts = f"""
        <script>
          const sd = {swing_data};
          const sorted = sd.slice().sort((a, b) => b.swing - a.swing);

          new Chart(document.getElementById("swingChart"), {{
            type: "bar",
            data: {{
              labels: sorted.map(s => s.party),
              datasets: [{{
                label: "Swing (pp)",
                data: sorted.map(s => s.swing),
                backgroundColor: sorted.map(s =>
                  s.swing > 0 ? "rgba(21,128,61,0.7)" : "rgba(194,65,12,0.7)"),
              }}],
            }},
            options: {{ ...chartDefaults(),
              indexAxis: "y",
              plugins: {{ legend: {{ display: false }} }},
              scales: {{
                x: {{ ticks: {{ callback: v => v + "pp" }} }},
                y: {{ grid: {{ display: false }} }},
              }},
            }},
          }});

          new Chart(document.getElementById("vsChart"), {{
            type: "bar",
            data: {{
              labels: sd.map(s => s.party),
              datasets: [
                {{ label: "Previous", data: sd.map(s => s.previous),
                   backgroundColor: sd.map(s => partyColor(s.party) + "55") }},
                {{ label: "Current",  data: sd.map(s => s.current),
                   backgroundColor: sd.map(s => partyColor(s.party)) }},
              ],
            }},
            options: {{ ...chartDefaults(),
              scales: {{
                x: {{ grid: {{ display: false }} }},
                y: {{ ticks: {{ callback: v => v + "%" }} }},
              }},
            }},
          }});
        </script>"""
        self._write_page("swing.html", body, "Swing", scripts)

    # ------------------------------------------------------------------
    # Page 8: SIR Impact
    # ------------------------------------------------------------------
    def _build_sir_page(self, sir):
        if sir is None:
            self._write_page("sir.html",
                "<h2>SIR Impact</h2><p>No SIR data was provided.</p>",
                "SIR Impact")
            return

        try:
            summary = sir.state_summary()
            sir_data = sir.sir
            corr = sir.deletion_demographic_correlation()
        except Exception as e:
            self._write_page("sir.html",
                f"<h2>SIR Impact</h2><p>Error computing SIR analysis: {e}</p>",
                "SIR Impact")
            return

        # State-wide tiles
        tiles_html = f"""
        <div class="stats-grid">
          <div class="stat-tile">
            <div class="label">Total electors deleted</div>
            <div class="value">{summary['total_deletions']:,}</div>
            <div class="sub">across {summary['total_acs']} constituencies</div>
          </div>
          <div class="stat-tile">
            <div class="label">State deletion rate</div>
            <div class="value">{summary['state_deletion_pct']:.1f}%</div>
            <div class="sub">of draft roll</div>
          </div>
          <div class="stat-tile">
            <div class="label">Worst-hit AC</div>
            <div class="value">{summary['max_ac_deletion_pct']:.1f}%</div>
            <div class="sub">peak deletion rate</div>
          </div>
          <div class="stat-tile">
            <div class="label">ACs above 10%</div>
            <div class="value">{summary['n_acs_above_10pct']}</div>
            <div class="sub">deletion rate</div>
          </div>
        </div>"""

        # Top-15 most-affected ACs
        top = sir_data.head(15)
        top_rows = "".join(
            f'<tr><td>{r["ac_name"]}</td>'
            f'<td>{r.get("district","")}</td>'
            f'<td class="num">{r["draft_total"]:,}</td>'
            f'<td class="num">{r["final_total"]:,}</td>'
            f'<td class="num">{r["deletions"]:,}</td>'
            f'<td class="num">{r["deletion_pct"]:.1f}%</td></tr>'
            for _, r in top.iterrows()
        )

        # Histogram of deletion rates
        bins = [0, 2, 4, 6, 8, 10, 15, 20]
        hist_data = []
        for i in range(len(bins) - 1):
            lo, hi = bins[i], bins[i+1]
            count = ((sir_data["deletion_pct"] >= lo) &
                     (sir_data["deletion_pct"] < hi)).sum()
            hist_data.append({"bin": f"{lo}-{hi}%", "count": int(count)})
        hist_json = json.dumps(hist_data)

        # Demographic correlation table
        corr_rows = "".join(
            f'<tr><td>{r["feature"]}</td>'
            f'<td class="num">{r["correlation_r"]:.3f}</td>'
            f'<td class="num">{r["p_value"]:.4f}</td>'
            f'<td>{"✓" if r["significant_at_5pct"] else ""}</td></tr>'
            for _, r in corr.iterrows()
        )

        # At-risk seats (if available)
        at_risk_html = ""
        at_risk_script = ""
        try:
            at_risk = sir.at_risk_seats()
            if not at_risk.empty:
                ar_summary = at_risk["party_winner"].value_counts()
                ar_chart_data = json.dumps([
                    {"party": str(p), "count": int(n)}
                    for p, n in ar_summary.items()
                ])
                at_risk_html = f"""
                <div class="card">
                  <h3>At-risk seats: deletions exceed prior-election margin</h3>
                  <div class="caveat">
                    Sensitivity flag, NOT a prediction. Deletions removing more electors than
                    the previous winning margin doesn't mean the seat will flip — it means the
                    margin alone can't absorb the change.
                  </div>
                  <p>{len(at_risk)} previously-won seats fall in this category.</p>
                  <div class="chart-wrap">
                    <canvas id="atRiskChart"></canvas>
                  </div>
                </div>"""
                at_risk_script = f"""
                <script>
                  (function() {{
                    const ar = {ar_chart_data};
                    new Chart(document.getElementById("atRiskChart"), {{
                      type: "bar",
                      data: {{
                        labels: ar.map(a => a.party),
                        datasets: [{{ label: "At-risk seats",
                          data: ar.map(a => a.count),
                          backgroundColor: ar.map(a => partyColor(a.party)) }}],
                      }},
                      options: {{ ...chartDefaults(),
                        plugins: {{ legend: {{ display: false }} }},
                        scales: {{ x: {{ grid: {{ display: false }} }} }},
                      }},
                    }});
                  }})();
                </script>"""
        except Exception:
            pass

        body = f"""
        <h2>SIR (Special Intensive Revision) impact</h2>
        <p class="lead">ECI's 2025–26 electoral roll cleanup. This page tracks how many
        electors were deleted, where, and what — if any — patterns those deletions show.</p>

        {tiles_html}

        <div class="card">
          <h3>Distribution of AC-level deletion rates</h3>
          <div class="chart-wrap">
            <canvas id="histChart"></canvas>
          </div>
        </div>

        <div class="card">
          <h3>15 worst-hit constituencies</h3>
          <table class="data-table">
            <thead><tr>
              <th>Constituency</th><th>District</th>
              <th class="num">Draft</th><th class="num">Final</th>
              <th class="num">Deletions</th><th class="num">% deleted</th>
            </tr></thead>
            <tbody>{top_rows}</tbody>
          </table>
        </div>

        {at_risk_html}

        <div class="card">
          <h3>Demographic correlation with deletion rate</h3>
          <p class="subtle">Pearson r between deletion_pct and each demographic feature
          across constituencies. Same ecological-fallacy caveat as elsewhere.</p>
          <table class="data-table">
            <thead><tr><th>Feature</th><th class="num">r</th>
              <th class="num">p</th><th>Significant</th></tr></thead>
            <tbody>{corr_rows}</tbody>
          </table>
        </div>"""

        scripts = f"""
        <script>
          const hist = {hist_json};
          new Chart(document.getElementById("histChart"), {{
            type: "bar",
            data: {{
              labels: hist.map(h => h.bin),
              datasets: [{{ label: "Constituencies",
                data: hist.map(h => h.count),
                backgroundColor: "rgba(31,56,100,0.7)" }}],
            }},
            options: {{ ...chartDefaults(),
              plugins: {{ legend: {{ display: false }} }},
              scales: {{
                x: {{ grid: {{ display: false }},
                      title: {{ display: true, text: "Deletion rate" }} }},
                y: {{ title: {{ display: true, text: "# constituencies" }} }},
              }},
            }},
          }});
        </script>
        {at_risk_script}"""
        self._write_page("sir.html", body, "SIR Impact", scripts)

    # ------------------------------------------------------------------
    # Page 9: Survey
    # ------------------------------------------------------------------
    def _build_survey_page(self, survey):
        if survey is None:
            body = """<h2>Survey cross-validation</h2>
            <p>No post-poll survey data was provided. To enable this page, supply a
            crosstab CSV with columns: <code>source, survey, election, state,
            group_type, group, party, vote_pct</code>. Build it from Lokniti-CSDS
            tables published in The Hindu / Frontline.</p>"""
            self._write_page("survey.html", body, "Survey")
            return

        try:
            cv = survey.cross_validate()
            crosstab = survey.crosstab
        except Exception as e:
            self._write_page("survey.html",
                f"<h2>Survey</h2><p>Survey analysis failed: {e}</p>",
                "Survey")
            return

        # Group cv by group_type for cleaner display
        flag_color = {
            "consistent": "var(--success)",
            "inconsistent": "var(--warning)",
            "weak_signal": "var(--text-muted)",
            "partial": "var(--accent)",
            "unverifiable": "var(--text-muted)",
            "party_not_in_eci": "var(--text-muted)",
        }

        sections_html = ""
        sections_scripts = ""
        for gt in crosstab["group_type"].unique():
            gt_rows = crosstab[crosstab["group_type"] == gt]
            # Build chart per group_type
            groups = gt_rows["group"].unique()
            chart_data = []
            for grp in groups:
                grp_rows = gt_rows[gt_rows["group"] == grp]
                entry = {"group": grp}
                for _, r in grp_rows.iterrows():
                    entry[r["party"]] = float(r["vote_pct"])
                chart_data.append(entry)

            all_parties = sorted(gt_rows["party"].unique())
            cd_json = json.dumps(chart_data)
            ap_json = json.dumps(all_parties)
            chart_id = f"survey_{gt}_chart"

            sections_html += f"""
            <div class="card">
              <h3>Vote by {gt}</h3>
              <div class="chart-wrap">
                <canvas id="{chart_id}"></canvas>
              </div>
            </div>"""
            sections_scripts += f"""
              <script>
                (function() {{
                  const cd = {cd_json};
                  const ap = {ap_json};
                  new Chart(document.getElementById("{chart_id}"), {{
                    type: "bar",
                    data: {{
                      labels: cd.map(c => c.group),
                      datasets: ap.map(p => ({{
                        label: p,
                        data: cd.map(c => c[p] || 0),
                        backgroundColor: partyColor(p),
                      }})),
                    }},
                    options: {{ ...chartDefaults(),
                      indexAxis: "y",
                      scales: {{
                        x: {{ stacked: true, max: 100,
                              ticks: {{ callback: v => v + "%" }} }},
                        y: {{ stacked: true, grid: {{ display: false }} }},
                      }},
                    }},
                  }});
                }})();
              </script>"""

        # Cross-validation table
        cv_rows = "".join(
            f'<tr>'
            f'<td>{r["group_type"]}</td>'
            f'<td>{r["group"]}</td>'
            f'<td>{partyPill_py(r["party"])}</td>'
            f'<td class="num">{r["survey_pct"]:.1f}%</td>'
            f'<td class="num">{r["ecological_r"] if pd.notna(r["ecological_r"]) else "—"}</td>'
            f'<td><span style="color:{flag_color.get(r["consistency_flag"], "inherit")}">'
            f'{r["consistency_flag"]}</span></td>'
            f'</tr>'
            for _, r in cv.iterrows()
        )

        body = f"""
        <h2>Post-poll survey cross-validation</h2>
        <p class="lead">ECI gives ecological data; surveys give individual-level data.
        They answer different questions but should be consistent. When they aren't,
        that's interesting — and worth investigating.</p>

        {sections_html}

        <div class="card">
          <h3>Cross-validation summary</h3>
          <p class="subtle">For each survey claim, the AC-level Pearson correlation against
          the relevant demographic feature, and a consistency flag.</p>
          <table class="data-table">
            <thead><tr>
              <th>Group type</th><th>Group</th><th>Party</th>
              <th class="num">Survey %</th><th class="num">ECI r</th><th>Flag</th>
            </tr></thead>
            <tbody>{cv_rows}</tbody>
          </table>
        </div>

        <div class="caveat">
          <strong>Source disclosure:</strong> Survey numbers in this view are illustrative.
          For real Lokniti-CSDS toplines, build this CSV from articles published in
          The Hindu / Frontline. Microdata is available on request from CSDS only.
        </div>"""

        self._write_page("survey.html", body, "Survey", sections_scripts)

    # ------------------------------------------------------------------
    # Page 9b: Deep Survey — rich Lokniti CSDS analysis
    # ------------------------------------------------------------------
    def _build_deep_survey_page(self, deep, deep_surveys=None):
        """Build the deep survey page.

        deep            - primary SurveyDeepAnalysis (the most recent / default view)
        deep_surveys    - optional list of (label, SurveyDeepAnalysis) tuples for
                          time-series comparison across multiple surveys.
        """
        if deep is None and not deep_surveys:
            self._write_page("survey_deep.html",
                """<h2>Deep Survey</h2>
                <p>No Lokniti-CSDS post-poll PDF was uploaded for this state.</p>
                <p>Upload a CSDS post-poll PDF to populate this view with:</p>
                <ul>
                  <li>Top issues voters cared about</li>
                  <li>Government performance scorecard</li>
                  <li>Leadership preferences and likeability</li>
                  <li>Welfare scheme uptake</li>
                  <li>Corruption perception</li>
                  <li>Decision timing and strategic voting</li>
                </ul>
                <p>Find PDFs at <a href="https://www.lokniti.org/state-election-studies"
                target="_blank">lokniti.org/state-election-studies</a>.</p>""",
                "Deep Survey")
            return

        # If we have multiple surveys, deep is just the most recent one for the
        # main charts; we'll prepend a time-series comparison section.
        sections_html = []
        sections_scripts = []

        # ---------- Time-series comparison (if multiple surveys) ----------
        if deep_surveys and len(deep_surveys) >= 2:
            ts_rows = []
            for label, dsa in deep_surveys:
                sat = dsa.satisfaction()
                state_score = (dsa.satisfaction_score(sat["state_govt"])
                               if "state_govt" in sat else None)
                ll = dsa.leader_likeability()
                top_leader = ll.iloc[0]["label"] if ll is not None and not ll.empty else "—"
                top_leader_pct = ll.iloc[0]["pct"] if ll is not None and not ll.empty else None
                issues = dsa.issue_salience(top_n=1)
                top_issue = (issues.iloc[0]["label"][:40]
                             if issues is not None and not issues.empty else "—")
                ts_rows.append({
                    "label": label,
                    "sample_size": dsa.sample_size,
                    "state_satisfaction": state_score,
                    "top_leader": top_leader,
                    "top_leader_pct": top_leader_pct,
                    "top_issue": top_issue,
                })

            ts_table_rows = "".join([
                f"""<tr>
                  <td><strong>{r['label']}</strong></td>
                  <td class="num">{r['sample_size']:,}</td>
                  <td class="num">{r['state_satisfaction']:+.1f}</td>
                  <td>{r['top_leader']}{f' ({r["top_leader_pct"]}%)' if r['top_leader_pct'] is not None else ''}</td>
                  <td>{r['top_issue']}</td>
                </tr>""" if r['state_satisfaction'] is not None else
                f"""<tr>
                  <td><strong>{r['label']}</strong></td>
                  <td class="num">{r['sample_size']:,}</td>
                  <td class="num">—</td>
                  <td>{r['top_leader']}</td>
                  <td>{r['top_issue']}</td>
                </tr>"""
                for r in ts_rows
            ])
            sections_html.append(f"""
            <div class="card">
              <h3>Survey-over-survey comparison</h3>
              <p class="muted">Headline indicators across multiple Lokniti surveys.
              Direct, raw numbers — interpret with the sampling caveat in mind
              (typically ±3pp at state level).</p>
              <table class="data-table">
                <thead>
                  <tr><th>Survey</th><th class="num">Sample (N)</th>
                      <th class="num">State govt. net sat.</th>
                      <th>Top leader pick</th><th>Top issue</th></tr>
                </thead>
                <tbody>{ts_table_rows}</tbody>
              </table>
              <p class="muted" style="font-size: 12px; margin-top: 8px;">
                The detailed sections below show data from the most recent survey only.
                For full breakdowns of older surveys, click any survey label to expand.
              </p>
            </div>""")

            # Use most recent survey (last in list) for detail charts
            if deep is None:
                deep = deep_surveys[-1][1]

        # ---------- Sample meta ----------
        sample_meta = ""
        if deep.sample_size:
            sample_meta = f"""
            <div class="caveat" style="background: var(--info-soft); border-color: var(--info);">
              <strong>About this survey:</strong> Lokniti-CSDS face-to-face survey of
              <strong>{deep.sample_size:,} respondents</strong>. Toplines weighted by
              gender, religion, locality and caste. All percentages are individual-level
              (what voters reported) — different from ECI ecological data on other tabs.
            </div>"""

        # ---------- Issue salience ----------
        issues = deep.issue_salience(top_n=10)
        if issues is not None and not issues.empty:
            issues_data = json.dumps([
                {"issue": str(r["label"])[:50], "pct": float(r.get("valid_pct") or r["pct"])}
                for _, r in issues.iterrows()
            ])
            sections_html.append(f"""
            <div class="card">
              <h3>What voters cared about most</h3>
              <p class="muted">Top 10 issues cited as the most important factor in voting.</p>
              <div class="chart-wrap">
                <canvas id="issuesChart"></canvas>
              </div>
            </div>""")
            sections_scripts.append(f"""
            <script>(function() {{
              const data = {issues_data};
              new Chart(document.getElementById('issuesChart'), {{
                type: 'bar',
                data: {{
                  labels: data.map(d => d.issue),
                  datasets: [{{
                    label: '% citing as most important',
                    data: data.map(d => d.pct),
                    backgroundColor: 'rgba(214, 40, 40, 0.85)',
                  }}],
                }},
                options: {{ ...chartDefaults(),
                  indexAxis: 'y',
                  plugins: {{ legend: {{ display: false }} }},
                  scales: {{ x: {{ ticks: {{ callback: v => v + '%' }} }} }},
                }},
              }});
            }})();</script>""")

        # ---------- Performance scorecard ----------
        scorecard = deep.performance_scorecard()
        if scorecard is not None and not scorecard.empty:
            sc_data = json.dumps([
                {"dim": str(r["dimension"])[:40],
                 "improved": float(r["improved_pct"]),
                 "deteriorated": float(r["deteriorated_pct"]),
                 "net": float(r["net_score"])}
                for _, r in scorecard.iterrows()
            ])
            # Net score table
            score_rows = "".join([
                f"""<tr>
                  <td>{row['dimension']}</td>
                  <td class="num">{row['improved_pct']:.1f}%</td>
                  <td class="num">{row['deteriorated_pct']:.1f}%</td>
                  <td class="num" style="color: {'var(--success)' if row['net_score'] > 0 else 'var(--accent)'}; font-weight: 700;">
                    {row['net_score']:+.1f} pp
                  </td>
                </tr>""" for _, row in scorecard.iterrows()
            ])
            sections_html.append(f"""
            <div class="card">
              <h3>Government performance scorecard</h3>
              <p class="muted">For each dimension: % saying it improved minus % saying it deteriorated.
              Positive = perceived progress, negative = perceived decline.</p>
              <div class="chart-wrap tall">
                <canvas id="scorecardChart"></canvas>
              </div>
              <table class="data-table">
                <thead>
                  <tr><th>Dimension</th><th class="num">Improved</th>
                      <th class="num">Deteriorated</th><th class="num">Net</th></tr>
                </thead>
                <tbody>{score_rows}</tbody>
              </table>
            </div>""")
            sections_scripts.append(f"""
            <script>(function() {{
              const data = {sc_data};
              new Chart(document.getElementById('scorecardChart'), {{
                type: 'bar',
                data: {{
                  labels: data.map(d => d.dim),
                  datasets: [
                    {{ label: 'Improved %', data: data.map(d => d.improved),
                       backgroundColor: 'rgba(22, 163, 74, 0.8)' }},
                    {{ label: 'Deteriorated %', data: data.map(d => -d.deteriorated),
                       backgroundColor: 'rgba(214, 40, 40, 0.8)' }},
                  ],
                }},
                options: {{ ...chartDefaults(),
                  indexAxis: 'y',
                  scales: {{
                    x: {{ stacked: false, ticks: {{ callback: v => Math.abs(v) + '%' }} }},
                    y: {{ stacked: false }},
                  }},
                }},
              }});
            }})();</script>""")

        # ---------- Leader preferences + likeability ----------
        leader_pref = deep.leader_preferences(top_n=8)
        leader_like = deep.leader_likeability()
        if leader_pref is not None or leader_like is not None:
            two_col = '<div class="grid-2col">'
            if leader_pref is not None and not leader_pref.empty:
                lp_data = json.dumps([
                    {"name": str(r["label"])[:30], "pct": float(r["pct"])}
                    for _, r in leader_pref.iterrows()
                ])
                two_col += f"""
                <div class="card">
                  <h3>Preferred Chief Minister</h3>
                  <p class="muted">Top picks (those naming a leader; "no response" excluded).</p>
                  <div class="chart-wrap"><canvas id="leaderPrefChart"></canvas></div>
                </div>"""
                sections_scripts.append(f"""
                <script>(function() {{
                  const data = {lp_data};
                  new Chart(document.getElementById('leaderPrefChart'), {{
                    type: 'bar',
                    data: {{ labels: data.map(d=>d.name),
                      datasets: [{{ label: '% preferring',
                        data: data.map(d=>d.pct),
                        backgroundColor: 'rgba(31, 56, 100, 0.85)' }}] }},
                    options: {{ ...chartDefaults(), indexAxis: 'y',
                      plugins: {{ legend: {{ display: false }} }},
                      scales: {{ x: {{ ticks: {{ callback: v => v + '%' }} }} }} }},
                  }});
                }})();</script>""")

            if leader_like is not None and not leader_like.empty:
                ll_data = json.dumps([
                    {"name": str(r["label"]), "pct": float(r["pct"])}
                    for _, r in leader_like.iterrows()
                ])
                two_col += f"""
                <div class="card">
                  <h3>Leader head-to-head</h3>
                  <p class="muted">"Who do you like more?" — direct comparison.</p>
                  <div class="chart-wrap"><canvas id="leaderLikeChart"></canvas></div>
                </div>"""
                sections_scripts.append(f"""
                <script>(function() {{
                  const data = {ll_data};
                  new Chart(document.getElementById('leaderLikeChart'), {{
                    type: 'doughnut',
                    data: {{ labels: data.map(d=>d.name),
                      datasets: [{{ data: data.map(d=>d.pct),
                        backgroundColor: ['#ff8c00','#0d7a3f','#7d7d7d','#9b51e0','#444'] }}] }},
                    options: {{ ...chartDefaults(),
                      plugins: {{ legend: {{ position: 'right' }} }} }},
                  }});
                }})();</script>""")
            two_col += "</div>"
            sections_html.append(two_col)

        # ---------- Government satisfaction ----------
        sat = deep.satisfaction()
        if sat:
            tiles = []
            for key, df in sat.items():
                score = deep.satisfaction_score(df)
                label = "State govt." if key == "state_govt" else "Centre govt."
                color = "var(--success)" if score > 0 else "var(--accent)"
                tiles.append(f"""
                <div class="stat-tile" style="--accent: {color};">
                  <div class="label">{label} satisfaction</div>
                  <div class="value" style="color: {color};">{score:+.1f}</div>
                  <div class="sub">net pp (satisfied − dissatisfied)</div>
                </div>""")
            if tiles:
                sections_html.append(f"""
                <div class="card">
                  <h3>Government satisfaction</h3>
                  <p class="muted">Net score: % satisfied − % dissatisfied.
                  Positive = approve, negative = disapprove.</p>
                  <div class="stats-grid">{''.join(tiles)}</div>
                </div>""")

        # ---------- Corruption perception ----------
        corr = deep.corruption_perception()
        if corr is not None and not corr.empty:
            corr_data = json.dumps([
                {"label": str(r["label"]), "pct": float(r["pct"])}
                for _, r in corr.iterrows()
                if "no response" not in str(r["label"]).lower()
            ])
            sections_html.append(f"""
            <div class="card">
              <h3>Corruption perception</h3>
              <p class="muted">How corrupt do voters think the state government is?</p>
              <div class="chart-wrap short"><canvas id="corruptionChart"></canvas></div>
            </div>""")
            sections_scripts.append(f"""
            <script>(function() {{
              const data = {corr_data};
              new Chart(document.getElementById('corruptionChart'), {{
                type: 'bar',
                data: {{ labels: data.map(d=>d.label),
                  datasets: [{{ data: data.map(d=>d.pct),
                    backgroundColor: ['#dc2626','#f59e0b','#16a34a','#9ca3af'] }}] }},
                options: {{ ...chartDefaults(),
                  plugins: {{ legend: {{ display: false }} }},
                  scales: {{ y: {{ ticks: {{ callback: v => v + '%' }} }} }} }},
              }});
            }})();</script>""")

        # ---------- Scheme uptake ----------
        schemes = deep.scheme_uptake()
        if schemes is not None and not schemes.empty:
            scheme_rows = "".join([
                f"""<tr>
                  <td>{row['scheme']}</td>
                  <td class="num">{row['benefited_pct']:.1f}%</td>
                  <td class="num">{row['not_benefited_pct']:.1f}%</td>
                  <td class="num">{row['not_eligible_pct']:.1f}%</td>
                </tr>"""
                for _, row in schemes.iterrows()
            ])
            sections_html.append(f"""
            <div class="card">
              <h3>Welfare scheme uptake</h3>
              <p class="muted">Reported % of households who benefited from each scheme.</p>
              <table class="data-table">
                <thead>
                  <tr><th>Scheme</th>
                      <th class="num">Benefited</th>
                      <th class="num">Not benefited</th>
                      <th class="num">Not eligible</th></tr>
                </thead>
                <tbody>{scheme_rows}</tbody>
              </table>
            </div>""")

        # ---------- Decision timing & strategic voting ----------
        dt = deep.decision_timing()
        sv = deep.strategic_voting()
        if dt is not None or sv is not None:
            two_col = '<div class="grid-2col">'
            if dt is not None and not dt.empty:
                dt_data = json.dumps([
                    {"label": str(r["label"])[:30], "pct": float(r.get("valid_pct") or r["pct"])}
                    for _, r in dt.iterrows()
                    if "no response" not in str(r["label"]).lower()
                ])
                two_col += f"""
                <div class="card">
                  <h3>When voters decided</h3>
                  <div class="chart-wrap"><canvas id="dtChart"></canvas></div>
                </div>"""
                sections_scripts.append(f"""
                <script>(function() {{
                  const data = {dt_data};
                  new Chart(document.getElementById('dtChart'), {{
                    type: 'bar',
                    data: {{ labels: data.map(d=>d.label),
                      datasets: [{{ data: data.map(d=>d.pct),
                        backgroundColor: 'rgba(214, 40, 40, 0.7)' }}] }},
                    options: {{ ...chartDefaults(), indexAxis: 'y',
                      plugins: {{ legend: {{ display: false }} }},
                      scales: {{ x: {{ ticks: {{ callback: v => v + '%' }} }} }} }},
                  }});
                }})();</script>""")
            if sv is not None and not sv.empty:
                sv_data = json.dumps([
                    {"label": str(r["label"])[:35], "pct": float(r.get("valid_pct") or r["pct"])}
                    for _, r in sv.iterrows()
                    if "no response" not in str(r["label"]).lower()
                ])
                two_col += f"""
                <div class="card">
                  <h3>Vote sincerity</h3>
                  <p class="muted">Voted for who they wanted vs. to defeat someone else.</p>
                  <div class="chart-wrap"><canvas id="svChart"></canvas></div>
                </div>"""
                sections_scripts.append(f"""
                <script>(function() {{
                  const data = {sv_data};
                  new Chart(document.getElementById('svChart'), {{
                    type: 'doughnut',
                    data: {{ labels: data.map(d=>d.label),
                      datasets: [{{ data: data.map(d=>d.pct),
                        backgroundColor: ['#16a34a','#dc2626','#f59e0b','#9ca3af','#444'] }}] }},
                    options: {{ ...chartDefaults(),
                      plugins: {{ legend: {{ position: 'right' }} }} }},
                  }});
                }})();</script>""")
            two_col += "</div>"
            sections_html.append(two_col)

        # ---------- Caveat ----------
        sections_html.append("""
        <div class="caveat">
          <strong>Methodology:</strong> All numbers on this page come from the
          published CSDS-Lokniti post-poll PDF. They reflect what survey respondents
          told interviewers, weighted to match Census proportions. Survey data
          carries sampling error (typically ±3 pp at the state level). Cross-reference
          with the Survey tab for ECI ecological cross-validation.
        </div>""")

        body = f"""
        <h2>Deep Survey Analysis</h2>
        <p class="lead">Rich post-poll survey breakdown — what voters cared about,
        whom they preferred, how they rated government performance.</p>
        {sample_meta}
        {''.join(sections_html)}"""

        self._write_page("survey_deep.html", body, "Deep Survey", "".join(sections_scripts))

    # ------------------------------------------------------------------
    # Page 10: Strengths & Weaknesses (descriptive, no advice)
    # ------------------------------------------------------------------
    def _build_strengths_weaknesses_page(self, sw):
        if sw is None:
            self._write_page("strengths.html",
                """<h2>Strengths &amp; Weaknesses</h2>
                <p>No data is available for this view yet. Upload election results
                to populate it.</p>""",
                "Strengths & Weaknesses")
            return

        parties = sw.parties()
        if not parties:
            self._write_page("strengths.html",
                """<h2>Strengths &amp; Weaknesses</h2>
                <p>No parties contested enough seats for a meaningful diagnostic.</p>""",
                "Strengths & Weaknesses")
            return

        # Build a section per party (defaulting first to expanded)
        diagnostics = [sw.per_party_diagnostic(p) for p in parties]
        diagnostics.sort(key=lambda d: d["summary"]["seats_won"], reverse=True)

        # Party selector dropdown
        options_html = "".join(
            f'<option value="party-{i}">{d["party"]} '
            f'({d["summary"]["seats_won"]} seats, '
            f'{d["summary"]["vote_share_state_pct"]:.1f}%)</option>'
            for i, d in enumerate(diagnostics)
        )

        sections = []
        for i, d in enumerate(diagnostics):
            party = d["party"]
            color = self._party_color_python(party)
            s = d["summary"]
            sw_data = d["swing"]

            swing_html = ""
            if sw_data:
                swing_change = sw_data["vote_share_change_pp"]
                seat_change = sw_data["seat_change"]
                vc_color = "var(--success)" if swing_change >= 0 else "var(--accent)"
                sc_color = "var(--success)" if seat_change >= 0 else "var(--accent)"
                swing_html = f"""
                <div class="card">
                  <h3>Trend vs previous election</h3>
                  <div class="stats-grid">
                    <div class="stat-tile">
                      <div class="label">Vote share change</div>
                      <div class="value" style="color: {vc_color};">{swing_change:+.1f} pp</div>
                      <div class="sub">was {sw_data['previous_vote_share']:.1f}%, now {sw_data['current_vote_share']:.1f}%</div>
                    </div>
                    <div class="stat-tile">
                      <div class="label">Seat change</div>
                      <div class="value" style="color: {sc_color};">{seat_change:+d}</div>
                      <div class="sub">was {sw_data['previous_seats']}, now {sw_data['current_seats']}</div>
                    </div>
                  </div>
                </div>"""

            # Strongholds
            strongholds_html = ""
            if d["strongholds"]:
                rows = "".join(
                    f'<tr><td><a href="seat_{x["ac_no"]}.html">{x["ac_name"]}</a></td>'
                    f'<td class="num">{x["vote_share"]:.1f}%</td>'
                    f'<td class="num" style="color: var(--success);">+{x["margin_pp"]:.1f} pp</td></tr>'
                    for x in d["strongholds"]
                )
                strongholds_html = f"""
                <div class="card">
                  <h3>Strongholds — top winning margins</h3>
                  <p class="muted">Seats this party won by the largest gap.</p>
                  <table class="data-table">
                    <thead><tr><th>Constituency</th><th class="num">Vote share</th><th class="num">Margin</th></tr></thead>
                    <tbody>{rows}</tbody>
                  </table>
                </div>"""

            # Near-wins (lost by < 5pp — facts only)
            nw_html = ""
            if d["near_wins"]:
                rows = "".join(
                    f'<tr><td><a href="seat_{x["ac_no"]}.html">{x["ac_name"]}</a></td>'
                    f'<td class="num">{x["their_share"]:.1f}%</td>'
                    f'<td class="num">{x["winner_share"]:.1f}%</td>'
                    f'<td class="num" style="color: var(--warning);">−{x["gap_pp"]:.1f} pp</td></tr>'
                    for x in d["near_wins"]
                )
                nw_html = f"""
                <div class="card">
                  <h3>Close losses — finished 2nd by under 5 pp</h3>
                  <p class="muted">Constituencies where this party finished second within
                  5 percentage points of the winner.</p>
                  <table class="data-table">
                    <thead><tr><th>Constituency</th><th class="num">Their share</th>
                      <th class="num">Winner share</th><th class="num">Gap</th></tr></thead>
                    <tbody>{rows}</tbody>
                  </table>
                </div>"""

            # Near-losses (won by < 5pp)
            nl_html = ""
            if d["near_losses"]:
                rows = "".join(
                    f'<tr><td><a href="seat_{x["ac_no"]}.html">{x["ac_name"]}</a></td>'
                    f'<td class="num">{x["their_share"]:.1f}%</td>'
                    f'<td class="num" style="color: var(--warning);">+{x["margin_pp"]:.1f} pp</td></tr>'
                    for x in d["near_losses"]
                )
                nl_html = f"""
                <div class="card">
                  <h3>Vulnerable holds — won by under 5 pp</h3>
                  <p class="muted">Constituencies this party won, but by a thin margin.</p>
                  <table class="data-table">
                    <thead><tr><th>Constituency</th><th class="num">Their share</th>
                      <th class="num">Margin</th></tr></thead>
                    <tbody>{rows}</tbody>
                  </table>
                </div>"""

            # Weaknesses
            weak_html = ""
            if d["weaknesses"]:
                rows = "".join(
                    f'<tr><td><a href="seat_{x["ac_no"]}.html">{x["ac_name"]}</a></td>'
                    f'<td class="num">#{x["position"]}</td>'
                    f'<td class="num">{x["vote_share"]:.1f}%</td></tr>'
                    for x in d["weaknesses"]
                )
                weak_html = f"""
                <div class="card">
                  <h3>Weak seats — finished 3rd or below 10%</h3>
                  <p class="muted">Constituencies where this party did not finish in the top
                  two AND/OR took less than 10% vote share.</p>
                  <table class="data-table">
                    <thead><tr><th>Constituency</th><th class="num">Position</th>
                      <th class="num">Vote share</th></tr></thead>
                    <tbody>{rows}</tbody>
                  </table>
                </div>"""

            # Demographic pattern
            demo_html = ""
            if d["demographic_pattern"]:
                rows = "".join(
                    f'<tr><td>{x["feature"]}</td>'
                    f'<td>{x["direction"]}</td>'
                    f'<td>{x["strength"]}</td>'
                    f'<td class="num">{x["correlation_r"]:+.2f}</td>'
                    f'<td class="num subtle">p={x["p_value"]:.3f}</td></tr>'
                    for x in d["demographic_pattern"]
                )
                demo_html = f"""
                <div class="card">
                  <h3>Demographic patterns</h3>
                  <p class="muted">Statistically significant correlations (p&lt;0.05) between
                  the party's vote share and demographic features at constituency level.
                  These are <strong>ecological correlations</strong>, not statements about
                  individual voter behavior.</p>
                  <table class="data-table">
                    <thead><tr><th>Feature</th><th>Direction</th><th>Strength</th>
                      <th class="num">Pearson r</th><th class="num">p-value</th></tr></thead>
                    <tbody>{rows}</tbody>
                  </table>
                </div>"""

            sections.append(f"""
            <section class="party-section" id="party-{i}" data-party="{party}"
                     style="--section-accent: {color};">
              <div class="party-section-header">
                <span class="party-pill" style="background: {color}; font-size: 14px; padding: 6px 14px;">{party}</span>
                <span class="muted">
                  {s['seats_won']} of {s['seats_contested']} contested ·
                  {s['vote_share_state_pct']:.1f}% vote share ·
                  {s['strike_rate_pct']:.1f}% strike rate
                </span>
              </div>
              {swing_html}
              <div class="grid-2col">
                {strongholds_html}
                {nl_html}
              </div>
              <div class="grid-2col">
                {nw_html}
                {weak_html}
              </div>
              {demo_html}
            </section>""")

        body = f"""
        <h2>Strengths &amp; Weaknesses</h2>
        <p class="lead">Descriptive party-by-party diagnostic. We surface
        <strong>facts</strong> — strongholds, vulnerabilities, demographic patterns,
        trends — and let readers draw their own conclusions. No prescriptive
        strategic advice.</p>

        <div class="caveat">
          <strong>What's here:</strong> for each party — strongholds (biggest
          margins), close losses (2nd by &lt;5 pp), vulnerable holds (won by &lt;5 pp),
          weak seats (finished 3rd+ or under 10%), demographic correlations, and
          swing vs previous election. <strong>What's NOT here:</strong> any
          recommendation about what a party "should" do. That's strategic
          consulting and we don't offer it.
        </div>

        <div class="party-selector">
          <label for="partySelect">Jump to party:</label>
          <select id="partySelect">{options_html}</select>
        </div>

        {''.join(sections)}"""

        scripts = """
        <script>
          (function() {
            const sel = document.getElementById('partySelect');
            if (!sel) return;
            sel.addEventListener('change', (e) => {
              const target = document.getElementById(e.target.value);
              if (target) target.scrollIntoView({behavior: 'smooth', block: 'start'});
            });
          })();
        </script>"""

        self._write_page("strengths.html", body, "Strengths & Weaknesses", scripts)

    # ------------------------------------------------------------------
    # Page: News headlines (simple aggregation, no sentiment)
    # ------------------------------------------------------------------
    def _build_news_page(self, news_items):
        if not news_items:
            body = """
            <h2>News headlines</h2>
            <p class="lead">Recent news headlines mentioning this state from major
            English-language Indian outlets.</p>

            <div class="caveat">
              <strong>No headlines available.</strong> Either the news feeds
              were unreachable when the site was built, or this state hasn't been
              configured for news pulling. Headlines are pulled from public RSS
              feeds (The Hindu, Indian Express, Scroll, The Wire, The Print,
              Frontline) at build time and filtered by state-name keywords.
            </div>

            <p class="muted">News headlines are <strong>not</strong> a measure of
            "public mood" or sentiment. They are a list of stories that have been
            published. Reading the headlines is for context only.</p>
            """
            self._write_page("news.html", body, "News")
            return

        # Group by date (most recent first)
        by_date: dict[str, list[dict]] = {}
        for item in news_items:
            by_date.setdefault(item["date"], []).append(item)

        sections = []
        for date in sorted(by_date.keys(), reverse=True)[:14]:  # last 14 days max
            day_items = by_date[date]
            rows = []
            for it in day_items:
                title = it["title"]
                src = it["source"]
                url = it["url"]
                summary = it.get("summary", "")
                rows.append(f"""
                <li class="news-item">
                  <a href="{url}" target="_blank" rel="noopener">{title}</a>
                  <span class="news-meta">{src}</span>
                  {f'<p class="news-summary">{summary}</p>' if summary else ''}
                </li>""")
            sections.append(f"""
            <div class="news-day">
              <h3>{date}</h3>
              <ul class="news-list">{''.join(rows)}</ul>
            </div>""")

        body = f"""
        <h2>News headlines</h2>
        <p class="lead">{len(news_items)} recent headlines from major
        English-language Indian outlets, filtered for mentions of this state.</p>

        <div class="caveat">
          <strong>No sentiment analysis.</strong> This page lists headlines and
          links; it does not score or summarise them. Headlines are pulled at
          build time from public RSS feeds, then filtered by state-name keywords
          (so an occasional unrelated story may slip through). For analysis,
          read the original articles.
        </div>

        {''.join(sections)}
        """
        self._write_page("news.html", body, "News")

    # ------------------------------------------------------------------
    # Page 10: Findings (full narrative)
    # ------------------------------------------------------------------
    def _build_findings_page(self, narrator):
        if narrator is None:
            self._write_page("findings.html",
                "<h2>Findings</h2><p>No narrative was generated.</p>", "Findings")
            return

        # Minimal markdown → HTML for narrator output (it uses **bold** and `code`)
        def md_to_html(s: str) -> str:
            import re
            s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
            s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
            return s

        r = narrator.full_report()
        sections = []
        sections.append(f"""
        <h2>Full findings</h2>
        <p class="lead">Auto-generated narrative combining all eight analyses. Every finding
        is tagged with the data signal it came from.</p>
        <div class="card">
          <h3>Headline</h3>
          <p>{md_to_html(r['headline'])}</p>
          <p>{md_to_html(r['disproportionality'])}</p>
          <p>{md_to_html(r['close_contests'])}</p>
        </div>""")

        if r.get("swing_findings"):
            items = "".join(f'<div class="finding">{md_to_html(f)}</div>' for f in r["swing_findings"])
            sections.append(f'<div class="card"><h3>Swing</h3>{items}</div>')
        if r.get("demographic_findings"):
            items = "".join(f'<div class="finding">{md_to_html(f)}</div>' for f in r["demographic_findings"])
            sections.append(f'<div class="card"><h3>Demographic correlations</h3>{items}</div>')
        if r.get("survey_findings"):
            items = "".join(f'<div class="finding success">{md_to_html(f)}</div>' for f in r["survey_findings"])
            sections.append(f'<div class="card"><h3>Survey cross-validation</h3>{items}</div>')
        if r.get("sir_findings"):
            items = "".join(f'<div class="finding warning">{md_to_html(f)}</div>' for f in r["sir_findings"])
            sections.append(f'<div class="card"><h3>SIR impact</h3>{items}</div>')

        sections.append(f'<div class="caveat">{r["caveat"]}</div>')
        body = "\n".join(sections)
        self._write_page("findings.html", body, "Findings")

    # ------------------------------------------------------------------
    # Helpers: SVG cartogram + correlation heatmap
    # ------------------------------------------------------------------
    def _build_district_cartogram(self, dominance: pd.DataFrame) -> str:
        """Render districts as a simple grid colored by dominant party.
        Each cell is sized in proportion to total_seats but rounded to a grid
        for readability. Pure-cartogram squarify gives ugly stripes when
        district sizes are similar; this is more legible.
        """
        items = dominance.sort_values("total_seats", ascending=False).to_dict("records")
        if not items:
            return "<p>No district data.</p>"

        n = len(items)
        cols = math.ceil(math.sqrt(n * 1.6))
        rows = math.ceil(n / cols)

        WIDTH, HEIGHT = 900, 480
        cell_w = WIDTH / cols
        cell_h = HEIGHT / rows
        max_seats = max(d["total_seats"] for d in items)

        svg_parts = [
            f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" xmlns="http://www.w3.org/2000/svg" '
            f'role="img" aria-label="District cartogram">',
        ]
        for i, item in enumerate(items):
            r = i // cols
            c = i % cols
            party = item["dominant_party"]
            color = self._party_color_python(party)
            scale = (item["total_seats"] / max_seats) ** 0.5
            inset_w = cell_w * (1 - scale) / 2
            inset_h = cell_h * (1 - scale) / 2
            x = c * cell_w + inset_w + 4
            y = r * cell_h + inset_h + 4
            w = cell_w * scale - 8
            h = cell_h * scale - 8
            cx = x + w / 2
            cy = y + h / 2
            slug = re.sub(r"[^a-z0-9]+", "_", str(item["district"]).lower()).strip("_")
            svg_parts.append(
                f'<a href="district_{slug}.html">'
                f'<g class="district-link"><rect class="district-rect" x="{x:.1f}" y="{y:.1f}" '
                f'width="{w:.1f}" height="{h:.1f}" rx="4" '
                f'fill="{color}" stroke="white" stroke-width="2" style="cursor:pointer;">'
                f'<title>{item["district"]}: {party} dominant '
                f'({int(item["dominant_seats"])} of {int(item["total_seats"])} seats, '
                f'{item["dominance_pct"]:.0f}%) — click to drill in</title>'
                f'</rect>'
                f'<text class="district-label" x="{cx:.1f}" y="{cy-4:.1f}" '
                f'text-anchor="middle" style="pointer-events:none;">{item["district"]}</text>'
                f'<text class="district-label" x="{cx:.1f}" y="{cy+11:.1f}" '
                f'text-anchor="middle" style="font-size:10px;font-weight:400;opacity:0.85;pointer-events:none;">'
                f'{party} · {int(item["dominant_seats"])}/{int(item["total_seats"])}</text>'
                f'</g></a>'
            )
        svg_parts.append("</svg>")
        return "".join(svg_parts)

    def _render_correlation_heatmap(self, corr: pd.DataFrame, feature_cols: list[str]) -> str:
        """Render a colored-cell HTML table of correlations."""
        rows_html = []
        for _, row in corr.iterrows():
            cells = [f"<td>{partyPill_py(row['party'])}</td>"]
            for c in feature_cols:
                v = row[c]
                if pd.isna(v):
                    cells.append('<td>—</td>')
                else:
                    # Color: red for negative, green for positive, intensity by |r|
                    intensity = min(abs(v) / 0.7, 1.0)  # cap at 0.7 for visual clarity
                    if v > 0:
                        bg = f"rgba(21,128,61,{intensity*0.6:.2f})"
                    else:
                        bg = f"rgba(194,65,12,{intensity*0.6:.2f})"
                    cells.append(f'<td class="num" style="background:{bg};font-weight:600">{v:.2f}</td>')
            rows_html.append("<tr>" + "".join(cells) + "</tr>")
        header = "<tr><th>Party</th>" + "".join(
            f"<th class='num'>{c}</th>" for c in feature_cols
        ) + "</tr>"
        return f'<table class="data-table"><thead>{header}</thead><tbody>{"".join(rows_html)}</tbody></table>'

    @staticmethod
    def _party_color_python(party: str) -> str:
        """Python-side mirror of PARTY_COLOR_MAP for SVG generation."""
        colors = {
            "TMC": "#0d7a3f", "BJP": "#ff8c00", "INC": "#19aaed",
            "CPI(M)": "#c01818", "CPM": "#c01818", "CPI": "#a01818",
            "LeftFront": "#c01818", "ISF": "#0c4f80", "GJM": "#7e3c14",
            "AIMIM": "#0c8e5e", "SP": "#cc0000", "BSP": "#1f4080",
            "AAP": "#019734", "AIADMK": "#199933", "DMK": "#cc1f00",
            "BJD": "#1c8043", "BRS": "#e91e63", "RJP": "#9b51e0",
            "IND": "#7d7d7d", "Independent": "#7d7d7d",
        }
        return colors.get(party, "#5d6d7e")


# Module-level helper for inlining colored party pills in HTML
def partyPill_py(party):
    color = SiteBuilder._party_color_python(party)
    return f'<span class="party-pill" style="background:{color}">{party}</span>'
