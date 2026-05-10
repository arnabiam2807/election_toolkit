"""SurveyDeepAnalysis: high-level helpers around a parsed Lokniti survey.

Used by the site_builder to render the Survey Deep-Dive tab. Provides:
  - issue_salience()      — what voters cared about most
  - leader_preferences()  — preferred CM by name
  - satisfaction()        — state and centre govt satisfaction
  - performance_scorecard() — Q11-style improved/deteriorated dimensions
  - leader_likeability()  — head-to-head leader comparison (Q17)
  - scheme_uptake()       — welfare scheme beneficiary breakdowns (Q18)
  - corruption_perception()
  - voter_engagement()    — campaign exposure
  - decision_timing()     — when voters made up their minds
  - vote_strategic()      — voted-for-want vs voted-to-defeat
"""
from __future__ import annotations

import pandas as pd

from ..fetchers.lokniti_deep_parser import LokniltSurvey, SurveyQuestion


class SurveyDeepAnalysis:
    """Convenience wrapper around a parsed Lokniti survey."""

    def __init__(self, survey: LokniltSurvey):
        self.survey = survey

    @property
    def sample_size(self) -> int:
        return self.survey.sample_size

    # ------------------------------------------------------------------
    # Issue salience (Q1e in WB 2021 format; sometimes Q2 in others)
    # ------------------------------------------------------------------
    def issue_salience(self, top_n: int = 10) -> pd.DataFrame | None:
        """Top issues voters cited as most important. Excludes 'No response'."""
        # Find by qtype primarily, fall back to text matching
        candidates = [q for q in self.survey.questions.values()
                      if q.qtype == "issue_salience"]
        if not candidates:
            candidates = self.survey.find(r"important issue")
        if not candidates:
            return None
        q = candidates[0]
        df = q.rows.copy()
        # Exclude administrative non-answers
        df = df[~df["label"].str.contains(
            r"can'?t say|no response|other issue|not mentioned",
            case=False, regex=True, na=False,
        )]
        col = "valid_pct" if df["valid_pct"].notna().any() else "pct"
        return df.nlargest(top_n, col)

    # ------------------------------------------------------------------
    # Leader preferences
    # ------------------------------------------------------------------
    def leader_preferences(self, top_n: int = 10) -> pd.DataFrame | None:
        candidates = [q for q in self.survey.questions.values()
                      if q.qtype == "leader_preference"]
        if not candidates:
            candidates = self.survey.find(r"chief minister|next.*minister")
        if not candidates:
            return None
        q = candidates[0]
        df = q.rows.copy()
        df = df[~df["label"].str.contains(
            r"no response|no particular|can'?t say|other leader",
            case=False, regex=True, na=False,
        )]
        return df.nlargest(top_n, "pct")

    # ------------------------------------------------------------------
    # Government satisfaction
    # ------------------------------------------------------------------
    def satisfaction(self) -> dict[str, pd.DataFrame]:
        """Returns {'state_govt': df, 'centre_govt': df} where available."""
        out: dict[str, pd.DataFrame] = {}
        sat_questions = [q for q in self.survey.questions.values()
                         if q.qtype == "satisfaction"]
        for q in sat_questions:
            t = q.title.lower()
            if "centre" in t or "central" in t or "bjp" in t and "nda" in t \
               or "nda-led" in t:
                out["centre_govt"] = q.rows
            elif "state" in t or any(p in t for p in ("trinamool", "dmk", "congress",
                                                       "bjp government", "led government")):
                out["state_govt"] = q.rows
            else:
                # First seen = state, second = centre is the usual order
                key = "state_govt" if "state_govt" not in out else "centre_govt"
                out[key] = q.rows
        return out

    @staticmethod
    def satisfaction_score(df: pd.DataFrame) -> float:
        """Net satisfaction: % satisfied - % dissatisfied. Excludes no-response."""
        col = "valid_pct" if df["valid_pct"].notna().any() else "pct"
        sat = df[df["label"].str.contains("satisfied", case=False, regex=False, na=False) &
                 ~df["label"].str.contains("dissat", case=False, regex=False, na=False)][col].sum()
        dissat = df[df["label"].str.contains("dissatisfied", case=False, regex=False, na=False)][col].sum()
        return round(sat - dissat, 1)

    # ------------------------------------------------------------------
    # Performance scorecard (Q11-style)
    # ------------------------------------------------------------------
    def performance_scorecard(self) -> pd.DataFrame | None:
        """Combines all Q11x sub-questions into one scorecard.

        Returns one row per dimension (e.g. 'Condition of roads') with
        improved%, deteriorated%, same%, net_score (improved - deteriorated).
        """
        rows = []
        for qid, q in self.survey.questions.items():
            if q.qtype != "performance_rating":
                continue
            df = q.rows
            improved = df[df["label"].str.contains("improved", case=False, na=False)]["pct"].sum()
            deteriorated = df[df["label"].str.contains("deteriorated", case=False, na=False)]["pct"].sum()
            same = df[df["label"].str.contains("remained same|^same", case=False, regex=True, na=False)]["pct"].sum()
            rows.append({
                "qid": qid,
                "dimension": q.title,
                "improved_pct": round(improved, 1),
                "deteriorated_pct": round(deteriorated, 1),
                "same_pct": round(same, 1),
                "net_score": round(improved - deteriorated, 1),
            })
        if not rows:
            return None
        return pd.DataFrame(rows).sort_values("net_score", ascending=False)

    # ------------------------------------------------------------------
    # Leader likeability (Q17 head-to-head)
    # ------------------------------------------------------------------
    def leader_likeability(self) -> pd.DataFrame | None:
        candidates = self.survey.find(r"leaders do you like more|like more")
        if not candidates:
            return None
        return candidates[0].rows

    # ------------------------------------------------------------------
    # Scheme uptake (Q18 series)
    # ------------------------------------------------------------------
    def scheme_uptake(self) -> pd.DataFrame | None:
        rows = []
        for qid, q in self.survey.questions.items():
            if q.qtype != "scheme_uptake":
                continue
            df = q.rows
            benefited = df[df["label"].str.contains("benefited", case=False, regex=False, na=False) &
                           ~df["label"].str.contains("not benefited", case=False, regex=False, na=False)]["pct"].sum()
            not_benefited = df[df["label"].str.contains("not benefited", case=False, regex=False, na=False)]["pct"].sum()
            not_eligible = df[df["label"].str.contains("not eligible", case=False, regex=False, na=False)]["pct"].sum()
            rows.append({
                "qid": qid,
                "scheme": q.title,
                "benefited_pct": round(benefited, 1),
                "not_benefited_pct": round(not_benefited, 1),
                "not_eligible_pct": round(not_eligible, 1),
            })
        if not rows:
            return None
        return pd.DataFrame(rows).sort_values("benefited_pct", ascending=False)

    # ------------------------------------------------------------------
    # Corruption perception
    # ------------------------------------------------------------------
    def corruption_perception(self) -> pd.DataFrame | None:
        candidates = self.survey.find(r"corrupt")
        if not candidates:
            return None
        return candidates[0].rows

    # ------------------------------------------------------------------
    # Voter engagement (Q2 series)
    # ------------------------------------------------------------------
    def voter_engagement(self) -> pd.DataFrame | None:
        """How many voters did each campaign-related activity?"""
        rows = []
        # Q2 typically has lettered sub-questions for each activity
        engagement_qids = [qid for qid, q in self.survey.questions.items()
                           if qid.startswith("Q2") and len(qid) > 2]
        for qid in engagement_qids:
            q = self.survey.questions[qid]
            df = q.rows
            yes = df[df["label"].str.match(r"^Yes", case=False, na=False)]["pct"].sum()
            rows.append({
                "qid": qid,
                "activity": q.title,
                "yes_pct": round(yes, 1),
            })
        if not rows:
            return None
        return pd.DataFrame(rows).sort_values("yes_pct", ascending=False)

    # ------------------------------------------------------------------
    # Decision timing
    # ------------------------------------------------------------------
    def decision_timing(self) -> pd.DataFrame | None:
        candidates = self.survey.find(r"finally make up|when did you|made up your mind")
        if not candidates:
            return None
        return candidates[0].rows

    # ------------------------------------------------------------------
    # Strategic voting
    # ------------------------------------------------------------------
    def strategic_voting(self) -> pd.DataFrame | None:
        candidates = self.survey.find(r"defeat of another|wanted to vote.*defeat")
        if not candidates:
            return None
        return candidates[0].rows
