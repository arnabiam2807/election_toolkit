"""
Upload App — password-protected data ingestion for the Election Analyzer.

Run locally:
    streamlit run upload_app.py

Deploy to Streamlit Cloud (free):
    1. Push this repo to GitHub
    2. Go to share.streamlit.io, sign in with GitHub
    3. Click 'New app', pick this repo, file path: upload_app.py
    4. In 'Advanced settings' → 'Secrets', paste:
           [auth]
           password = "your-strong-password-here"
           [github]
           repo = "your-username/india-election-analyzer"
           token = "ghp_yourtoken"  # GitHub Personal Access Token (repo scope)
    5. Click 'Deploy'

The app:
    - Asks for a password (set in Streamlit secrets)
    - Lets the user upload CSVs or a Lokniti PDF for a chosen state
    - Commits files via the GitHub API to 'state_data/<slug>/'
    - On commit, GitHub Actions rebuilds the static site (see .github/workflows/build.yml)

If GitHub credentials aren't configured, the app falls back to local-save mode:
files are written to ./state_data/<slug>/ on the machine running Streamlit.
You'd then commit and push manually.
"""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import datetime
from pathlib import Path

import requests
import streamlit as st


# ----------------------------------------------------------------------
# Secrets / config
# ----------------------------------------------------------------------

def _get_secret(section: str, key: str, default=None):
    try:
        return st.secrets[section][key]
    except (KeyError, FileNotFoundError):
        return default

EXPECTED_PASSWORD = _get_secret("auth", "password")
GITHUB_REPO = _get_secret("github", "repo")
GITHUB_TOKEN = _get_secret("github", "token")
GITHUB_BRANCH = _get_secret("github", "branch", "main")
LOCAL_FALLBACK = Path("state_data")


# ----------------------------------------------------------------------
# Auth gate
# ----------------------------------------------------------------------

def check_password() -> bool:
    """Returns True if the user is authenticated."""
    if not EXPECTED_PASSWORD:
        st.error(
            "🔐 No password is set in Streamlit secrets. "
            "This app cannot be used until an admin sets one. "
            "See the upload_app.py docstring for setup."
        )
        st.stop()

    if st.session_state.get("authenticated"):
        return True

    st.markdown("## 🔐 Admin login")
    pw = st.text_input("Password", type="password", key="pw_input")
    if st.button("Sign in"):
        if pw == EXPECTED_PASSWORD:
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    st.info(
        "This upload page is restricted. The public site is read-only "
        "and stays available without sign-in."
    )
    return False


# ----------------------------------------------------------------------
# State slug + filename sanitization
# ----------------------------------------------------------------------

KNOWN_STATES = [
    "West Bengal", "Tamil Nadu", "Kerala", "Karnataka", "Andhra Pradesh",
    "Telangana", "Odisha", "Maharashtra", "Gujarat", "Rajasthan",
    "Madhya Pradesh", "Uttar Pradesh", "Bihar", "Punjab", "Haryana",
    "Delhi", "Jharkhand", "Chhattisgarh", "Assam", "Goa",
    "Himachal Pradesh", "Uttarakhand", "Tripura", "Meghalaya",
    "Manipur", "Nagaland", "Mizoram", "Arunachal Pradesh", "Sikkim",
    "Jammu and Kashmir", "Puducherry",
]

def slug(state: str, year: int) -> str:
    s = f"{state}-assembly-{year}".lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")

def sanitize_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


# ----------------------------------------------------------------------
# Storage backends
# ----------------------------------------------------------------------

def save_to_github(slug_path: str, filename: str, content: bytes,
                   commit_msg: str) -> dict:
    """Commit one file to the GitHub repo. Returns API response."""
    api_path = f"state_data/{slug_path}/{filename}"
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{api_path}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
    }
    # Check if file exists (to update vs create)
    sha = None
    r = requests.get(url, headers=headers, params={"ref": GITHUB_BRANCH})
    if r.status_code == 200:
        sha = r.json().get("sha")

    payload = {
        "message": commit_msg,
        "content": base64.b64encode(content).decode("ascii"),
        "branch": GITHUB_BRANCH,
    }
    if sha:
        payload["sha"] = sha

    r = requests.put(url, headers=headers, json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def save_local(slug_path: str, filename: str, content: bytes) -> Path:
    target = LOCAL_FALLBACK / slug_path
    target.mkdir(parents=True, exist_ok=True)
    path = target / filename
    path.write_bytes(content)
    return path


def save_file(slug_path: str, filename: str, content: bytes,
              commit_msg: str) -> tuple[str, str]:
    """Returns (storage_kind, location) tuple."""
    if GITHUB_REPO and GITHUB_TOKEN:
        try:
            resp = save_to_github(slug_path, filename, content, commit_msg)
            sha = resp.get("commit", {}).get("sha", "")[:7]
            return "github", f"committed to {GITHUB_REPO}@{sha}"
        except Exception as e:
            st.warning(f"GitHub upload failed ({e}), falling back to local.")
    path = save_local(slug_path, filename, content)
    return "local", str(path)


# ----------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------

st.set_page_config(
    page_title="Election Analyzer — Upload",
    page_icon="📊",
    layout="centered",
)

st.markdown("# 📊 Election Analyzer — Data Upload")
st.caption("Restricted admin interface for adding state data to the public site.")

if not check_password():
    st.stop()

# Sidebar logout
with st.sidebar:
    st.success("✓ Signed in")
    if st.button("Sign out"):
        st.session_state["authenticated"] = False
        st.rerun()

    st.markdown("---")
    st.markdown("### Storage")
    if GITHUB_REPO and GITHUB_TOKEN:
        st.success(f"GitHub: `{GITHUB_REPO}`")
    else:
        st.warning("Local fallback only")
        st.caption(
            "Set `[github] repo` and `token` in Streamlit secrets to enable "
            "auto-commit + auto-rebuild."
        )

# State / election picker
st.markdown("### Step 1 · Choose state and election")
col1, col2, col3 = st.columns([2, 1, 2])
with col1:
    state = st.selectbox("State", KNOWN_STATES, index=KNOWN_STATES.index("West Bengal"))
with col2:
    year = st.number_input("Year", min_value=2000, max_value=2030, value=2026, step=1)
with col3:
    election_kind = st.selectbox("Election", ["Assembly", "Lok Sabha"], index=0)

slug_path = slug(state, year)
st.code(f"state_data/{slug_path}/", language="text")
st.caption(f"Files will be stored under this path. You're updating: **{state} {election_kind} {year}**.")

st.markdown("---")
st.markdown("### Step 2 · Upload files")
st.caption(
    "Each upload is independent — you don't have to upload everything at once. "
    "Required: results CSV. Everything else enriches the analysis but is optional."
)

UPLOAD_TYPES = [
    ("results", "Election results CSV", "csv",
     "Required. One row per candidate. Columns: ac_no, ac_name, candidate, party, "
     "total_votes, vote_share, position. Optional: district, candidate_gender, alliance."),
    ("previous", "Previous election CSV", "csv",
     "For swing analysis. Same schema as results."),
    ("demographics", "Demographics CSV", "csv",
     "Per-AC demographics. Columns: ac_no, plus any of sc_pct, st_pct, muslim_pct, "
     "literacy_pct, sex_ratio, urban_pct."),
    ("turnout", "Gender turnout CSV", "csv",
     "Columns: ac_no, total_electors_male, total_electors_female, voters_male, voters_female."),
    ("sir_draft", "SIR draft roll CSV", "csv",
     "From OpenCity or state CEO. Columns include ac_no, male, female, total."),
    ("sir_final", "SIR final roll CSV", "csv",
     "Same schema as SIR draft."),
    ("survey_crosstab", "Survey crosstab CSV", "csv",
     "Hand-curated from news article tables. Columns: source, survey, election, state, "
     "group_type, group, party, vote_pct."),
]

uploaded_summary = []
for kind, label, ext, helptext in UPLOAD_TYPES:
    with st.expander(f"📤 {label}", expanded=(kind == "results")):
        st.caption(helptext)
        f = st.file_uploader(
            f"Drop {ext.upper()} here", type=[ext], key=f"upload_{kind}",
            label_visibility="collapsed",
        )
        if f is not None:
            content = f.getvalue()
            target_name = f"{kind}.{ext}"
            if st.button(f"Save {label}", key=f"btn_{kind}", type="primary"):
                with st.spinner(f"Saving {target_name}…"):
                    try:
                        commit_msg = (
                            f"data: upload {kind}.{ext} for {state} {year} "
                            f"({datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')})"
                        )
                        kind_, loc = save_file(slug_path, target_name, content, commit_msg)
                        if kind_ == "github":
                            st.success(f"✓ {loc}")
                            st.info(
                                "GitHub Actions will rebuild the public site in 2–5 minutes. "
                                "Check the Actions tab on GitHub for build status."
                            )
                        else:
                            st.success(f"✓ Saved locally to `{loc}`")
                            st.warning(
                                "Local-save mode: this won't auto-deploy. "
                                "Run `python build_site.py` and push to GitHub manually."
                            )
                        uploaded_summary.append((kind, len(content)))
                    except Exception as e:
                        st.error(f"Save failed: {e}")

# ----- Special: Multiple Lokniti PDFs (time-series) -----
with st.expander("📤 Lokniti CSDS post-poll PDF (one or more — for time series)", expanded=False):
    st.caption(
        "Upload one or more Lokniti CSDS post-poll PDFs. Each gets tagged with "
        "the survey year — multiple uploads enable side-by-side comparison "
        "on the Deep Survey tab. Find PDFs at lokniti.org."
    )
    col_a, col_b = st.columns([1, 2])
    with col_a:
        survey_year = st.number_input("Survey year",
            min_value=2000, max_value=2030, value=year, step=1,
            key="lokniti_year")
    with col_b:
        lk_file = st.file_uploader("Drop Lokniti PDF", type=["pdf"],
            key="upload_lokniti_multi",
            label_visibility="collapsed")
    if lk_file is not None and st.button("Save Lokniti PDF", key="btn_lokniti_multi",
                                          type="primary"):
        target_name = f"lokniti_{survey_year}.pdf"
        try:
            commit_msg = (f"data: upload {target_name} for {state} {year} "
                          f"({datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')})")
            kind_, loc = save_file(slug_path, target_name, lk_file.getvalue(), commit_msg)
            if kind_ == "github":
                st.success(f"✓ {loc}")
                st.info("GitHub Actions will rebuild the site in 2–5 min.")
            else:
                st.success(f"✓ Saved locally to `{loc}`")
        except Exception as e:
            st.error(f"Save failed: {e}")

# ----- Special: Form 20 booth-level (per-AC) -----
with st.expander("📤 Form 20 booth-level PDF (per constituency)", expanded=False):
    st.caption(
        "ECI publishes Form 20 PDFs per Assembly Constituency at the state CEO "
        "website. Each PDF has booth-by-booth vote totals. Upload one PDF "
        "per AC; the file is saved as `form20_<ac_no>.pdf` and parsed at "
        "build time. Note: scanned image PDFs need OCR first; modern text "
        "PDFs work directly."
    )
    col_x, col_y = st.columns([1, 2])
    with col_x:
        form20_ac_no = st.number_input("AC number", min_value=1, max_value=500,
            value=1, step=1, key="form20_ac")
    with col_y:
        f20_file = st.file_uploader("Drop Form 20 PDF", type=["pdf"],
            key="upload_form20", label_visibility="collapsed")
    if f20_file is not None and st.button("Save Form 20", key="btn_form20",
                                            type="primary"):
        target_name = f"form20_{int(form20_ac_no):03d}.pdf"
        try:
            commit_msg = (f"data: upload {target_name} for {state} {year} "
                          f"({datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')})")
            kind_, loc = save_file(slug_path, target_name, f20_file.getvalue(), commit_msg)
            if kind_ == "github":
                st.success(f"✓ AC {form20_ac_no} Form 20 — {loc}")
                st.info("Site will rebuild in 2–5 min.")
            else:
                st.success(f"✓ Saved locally to `{loc}`")
        except Exception as e:
            st.error(f"Save failed: {e}")

# Help / docs
st.markdown("---")
with st.expander("📖 Where to get the source files"):
    st.markdown("""
    | Data type | Source |
    |---|---|
    | Election results | [LokDhaba](https://lokdhaba.ashoka.edu.in/) (free login, cleanest CSVs) |
    | SIR rolls (WB, TN) | [OpenCity](https://data.opencity.in/dataset?organization=election-commission-of-india) |
    | SIR rolls (other states) | State CEO websites — usually as PDFs |
    | Gender turnout | ECI Statistical Reports / state CEO websites |
    | Demographics | [SHRUG](https://www.devdatalab.org/shrug) (PC-level) or build from Census 2011 |
    | Lokniti CSDS PDFs | [lokniti.org/state-election-studies](https://www.lokniti.org/state-election-studies) |
    | Crosstab CSV | Hand-curate from *The Hindu* / *Frontline* survey articles |

    The site rebuilds automatically once new files are committed — no further action needed.
    """)

with st.expander("🛠 Troubleshooting"):
    st.markdown("""
    **Upload says "GitHub upload failed":** check your token has `repo` scope and isn't expired.

    **Site doesn't rebuild after upload:** check the Actions tab in your GitHub repo for build errors.
    Common issues are CSV column names not matching the expected schema.

    **Want to delete or replace a file:** uploads with the same filename will overwrite. To fully remove,
    delete from the GitHub repo's `state_data/` directory.
    """)
