# ECI Election Analyzer Toolkit

A modular Python toolkit for fetching, analyzing, and reporting on Indian state assembly election data from the Election Commission of India, including post-poll surveys and SIR (Special Intensive Revision) electoral roll data. Generates static analytical websites, Excel reports, and Jupyter analyses from the same pipeline.

## What it does

Eight analysis modules:

1. **Seat-wise** — winners, victory margins, close contests, party tally, vote-share vs seat-share gap
2. **District-wise** — seats by district, vote share by district, district dominance
3. **Demographic correlation** — Pearson r between demographic features (SC%, ST%, Muslim%, literacy, urbanisation) and party vote share, with significance tests and quartile analysis
4. **Gender** — candidate gender breakdown, women's strike rate, gender-wise voter turnout per AC
5. **Swing** — vote-share & seat changes vs previous election, flipped seats, per-AC swing
6. **SIR impact** — per-AC deletion rates from the 2025-26 ECI Special Intensive Revision, gender skew in deletions, demographic correlation of deletions, "at-risk" seats where deletions exceed prior-election margin
7. **Survey cross-validation** — compares post-poll survey toplines (Lokniti-CSDS, etc.) against ECI ecological correlations and flags consistency or conflicts
8. **Narrative builder** — auto-generated plain-English findings combining all seven above

Four output formats:
- **Static HTML website** (`output/site/`) — multi-page analytical site with charts, maps, tables, fully self-contained, no server needed
- **Python scripts + Jupyter notebook** (`notebooks/walkthrough.ipynb`)
- **Interactive Streamlit dashboard** (`dashboard.py`)
- **Multi-sheet Excel + CSV reports** (`output/`)

## Quickstart

```bash
pip install -r requirements.txt

# Generate demo data for two states (Sampleland + WB-style)
python generate_sample_data.py     # creates sample_data/
python generate_wb_sample.py       # creates sample_data_wb/

# Build the multi-state website (state picker + per-state deep dives)
python build_site.py               # output/site/index.html

# Excel + CSV reports for one state
python run_pipeline.py             # output/election_analysis.xlsx + CSVs

# Streamlit dashboard (any data)
streamlit run dashboard.py
```

After `build_site.py`, open `output/site/index.html` in any browser.
The site is fully static — copy the `output/site/` directory to GitHub Pages,
Netlify, S3, or any web host. No server, no backend, no cold starts.

## Deploying to GitHub Pages

```bash
# In your repo, after building the site
git checkout --orphan gh-pages
git rm -rf .
cp -r output/site/* .
git add . && git commit -m "Deploy site"
git push origin gh-pages
# Then enable GitHub Pages in repo Settings → Pages → branch: gh-pages
```

The site will be live at `https://<user>.github.io/<repo>/`.

## Project structure

```
eci_toolkit/
├── eci_analyzer/
│   ├── fetchers/           # Data acquisition layer
│   │   ├── eci_fetcher.py      # Scrape results.eci.gov.in
│   │   ├── tcpd_fetcher.py     # Load LokDhaba clean CSVs (recommended)
│   │   ├── census_fetcher.py   # Load constituency demographics
│   │   ├── sir_fetcher.py      # Fetch SIR draft/final rolls (OpenCity)
│   │   └── postpoll_fetcher.py # Parse Lokniti-CSDS post-poll PDFs
│   ├── analysis/           # Eight analysis modules (see above)
│   ├── reporting/          # Excel report writer
│   └── site_builder/       # Static HTML site generator
├── notebooks/
│   └── walkthrough.ipynb   # Step-by-step demo
├── sample_data/
│   └── wb_demo/            # WB-flavored demo (real party names)
├── output/
│   └── site/               # Generated static website
├── dashboard.py            # Streamlit dashboard
├── build_site.py           # Build static website
├── generate_wb_demo_data.py # Generate WB-flavored demo CSVs
├── generate_sample_data.py # Generic synthetic demo
├── run_pipeline.py         # Full end-to-end Excel/CSV runner
└── requirements.txt
```

## The static website

`build_site.py` generates a self-contained 10-page analytical website:

| Page | Contents |
|---|---|
| Overview | Headline, party tally chart, vote-share chart, swing teaser |
| Seats | Searchable table of all constituencies with margins |
| Parties | Vote share vs seat share, strike rate, disproportionality |
| Districts | District cartogram (SVG, party-colored) + stacked bar chart |
| Demographics | Heatmap (party × feature), significance test, quartile analysis |
| Gender | Candidate gender, strike rate, turnout scatter plot |
| Swing | Pre/post comparison, swing bars, flipped seats |
| SIR Impact | State summary, deletion histogram, at-risk seats, demographic correlations |
| Survey | Cross-validation with consistency flags, vote-by-group charts |
| Findings | Auto-generated narrative with all caveats |

The site is fully static — drop the `output/site/` folder anywhere (S3, Netlify, GitHub Pages, or just open `index.html` locally). Charts use Chart.js loaded from CDN; SVG maps are server-rendered. Party colors follow Indian conventions (TMC green, BJP saffron, CPI(M) red, INC blue, etc.) and auto-extend for any party not in the built-in palette.

## Quickstart (with synthetic data)

```bash
pip install -r requirements.txt
python generate_sample_data.py    # creates sample CSVs
python run_pipeline.py            # runs all analyses, writes outputs
streamlit run dashboard.py        # interactive dashboard
jupyter notebook notebooks/walkthrough.ipynb
```

## Using your own (real) ECI data

The hard part of this project is **getting clean data**, not analyzing it. Here are the practical sources:

### 1. Election results (constituency-level)

**Recommended path: TCPD / LokDhaba** at https://lokdhaba.ashoka.edu.in/

The Trivedi Centre for Political Data at Ashoka University publishes cleaned ECI results for every state assembly and Lok Sabha election going back to 1962. Free registration. Download CSV.

```python
from eci_analyzer.fetchers import TCPDFetcher
fetcher = TCPDFetcher("path/to/lokdhaba_AE.csv")
results = fetcher.load(state="West Bengal", year=2021)
```

**Alternative: scrape ECI directly** — `ECIFetcher` attempts this but ECI's site is JavaScript-heavy and the URL pattern changes between elections. You may need to inspect Network requests in DevTools and update the URL pattern in `eci_fetcher.py`.

### 2. Demographics (the hard one)

ECI does **not** publish constituency-level demographics. Options:

- **SHRUG** (https://www.devdatalab.org/shrug) — Census 2011 aggregates at PC level (parliamentary, not assembly)
- **Manual GIS merge** — Census 2011 village-level data + AC shapefiles. Significant work.
- **State CEO publications** — sometimes include SC/ST seat reservations and rough demographic shares

The package's `CensusFetcher` accepts a CSV with columns: `state, ac_no, ac_name, total_pop, sc_pct, st_pct, muslim_pct, literacy_pct, sex_ratio, urban_pct`.

### 3. Gender turnout

ECI publishes this as part of their statistical reports (see "Statistical Report" PDFs on https://eci.gov.in/). State CEO websites also publish per-AC gender turnout. Format expected:

```
ac_no, total_electors_male, total_electors_female, voters_male, voters_female
```

### 4. Booth-level data (Form 20)

Each AC has a Form 20 PDF showing votes per polling station. Combined with polling-station demographic profiles (rare and informal), this is the closest you get to "demographic voting." Real researchers use this. Out of scope for this toolkit but the hooks are there if you want to add it.

### 5. SIR (Special Intensive Revision) electoral rolls

The 2025-26 SIR is ECI's nationwide electoral-roll cleanup that removed substantial numbers of electors before the 2026 state assembly elections (~91 lakh in WB, ~2 crore in UP). This affects any analysis comparing 2026 results to prior elections.

```python
from eci_analyzer.fetchers import SIRFetcher
from eci_analyzer.analysis import SIRImpactAnalysis

fetcher = SIRFetcher()
draft = fetcher.load_wb_draft_2026()      # Dec 16 2025 draft
final = fetcher.load_wb_final_2026()      # Feb 28 2026 final
impact = fetcher.deletion_impact(draft, final)

sir = SIRImpactAnalysis(impact, previous_results=results_2021,
                                    demographics=demographics)
sir.at_risk_seats()                       # deletions > 2021 margin
sir.deletion_demographic_correlation()    # which features predict deletions?
sir.gender_skew_summary()                 # were women deleted more than men?
```

**Where the SIR data lives:**
- **OpenCity** (https://data.opencity.in/dataset?organization=election-commission-of-india) publishes WB and Tamil Nadu rolls as clean CSVs — easiest source. The `SIRFetcher` URLs point here.
- **State CEO portals** (e.g. `ceowestbengal.wb.gov.in/SIR`) publish AC-level summary PDFs and press bulletins.
- **`voters.eci.gov.in/download-eroll`** has booth-level (Part-wise) rolls but is captcha-gated. For other states (Kerala, UP, Madhya Pradesh, Rajasthan, Gujarat etc.), you'll need to download the AC-level CSVs from the state CEO or wait for OpenCity to publish them. Use `SIRFetcher.load_local_csv()` once you have the file.

**What SIR rolls do NOT contain:** caste, religion, mother tongue. Indian voter rolls have never recorded these. SIR can't replace Census-based demographics for caste/religion analysis.

### 6. Post-poll surveys (Lokniti-CSDS, Axis My India, CVoter)

This is how you answer "what % of Muslims voted BJP" — questions ECI data fundamentally cannot answer.

```python
from eci_analyzer.fetchers import PostPollFetcher
from eci_analyzer.analysis import SurveyAnalysis

# Two paths:
# (a) Univariate tables from a Lokniti PDF
fetcher = PostPollFetcher()
path = fetcher.fetch(state="India", year=2024, kind="post")
text = fetcher.extract_text(path)
party_pref = fetcher.parse_party_preference(text)
demographics_pref = fetcher.parse_demographic_composition(text)

# (b) Crosstabs (group × party) from news articles
crosstab = fetcher.load_crosstab_csv("hand_curated_crosstab.csv")
analysis = SurveyAnalysis(crosstab, results, constituency_demographics)
analysis.cross_validate()  # consistent / inconsistent / weak_signal
```

**Where post-poll data lives:**
- **Lokniti-CSDS** publishes survey PDFs at `https://lokniti.org/media/PDF-upload/...` — these contain *univariate* tables (overall party preference, sample composition by religion/caste/gender). Verified working URLs are pre-loaded in `KNOWN_SURVEYS` in `postpoll_fetcher.py`.
- **The Hindu / Frontline** publishes the *crosstabs* (e.g., "65% of Muslims voted INC") as charts in articles. These are not machine-readable — you build a CSV by hand from the article text. Schema: `source, survey, election, state, group_type, group, party, vote_pct`.
- **Axis My India / CVoter** publish toplines via TV broadcasts. Rarely have machine-readable releases.
- **Microdata** (individual respondent records) is shared by CSDS only on written request to researchers.

The realistic workflow is: parse the PDF for sample composition + party preference, hand-curate a small crosstab CSV from The Hindu's published charts, and let `SurveyAnalysis.cross_validate()` flag any inconsistencies between the survey numbers and the ECI ecological data.

## Important methodological caveats

This is the section to internalize before publishing any findings.

### The ecological fallacy

When the toolkit reports "BJP got fewer votes in ACs with higher Muslim %," that is **constituency-level correlation**, not "Muslims didn't vote BJP." The two statements look similar but only the first is supported by the data. The second requires individual-level survey data.

The narrative module always flags this. Keep the flag when you share results.

### What ECI publishes vs what people commonly assume it publishes

| What people ask for | What ECI actually publishes |
|---|---|
| "How women voted for BJP" | Female *turnout* per AC. Vote choice by gender is unknown — secret ballot. |
| "Muslim vote share" | Nothing of the sort. Religious composition isn't on the ballot. |
| "Caste-wise vote shares" | Nothing of the sort. Comes from post-poll surveys (CSDS-Lokniti, Axis). |
| "Why BJP won" | Numbers, not causes. Causation needs surveys + qualitative work. |

### Why-it-happened analysis

The `NarrativeBuilder` produces *evidence-tagged hypotheses*, not causal claims. Real narrative analysis combines:

- ECI numbers (this toolkit)
- Post-poll surveys (CSDS-Lokniti, Axis My India, CVoter)
- Welfare-scheme rollout data (state DBT portals)
- Issue salience polls
- Qualitative campaign analysis

Use this toolkit's findings as *one input* to a richer narrative, not as the narrative itself.

## What's NOT included (yet)

- Form 20 booth-level PDF parsing (large undertaking; OCR + per-state format quirks)
- Candidate affidavit scraping (https://affidavit.eci.gov.in/) for assets/criminal cases
- Live-counting/results endpoint scraping (ECI publishes counts trend during counting day)
- Geospatial visualisation (folium/kepler.gl) — could be added if you have AC shapefiles

## License

Free to use. ECI data is public. TCPD/LokDhaba data has its own terms — check before redistributing.
