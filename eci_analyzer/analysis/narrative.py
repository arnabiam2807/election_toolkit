"""NarrativeBuilder: synthesizes findings into hypotheses about 'why this happened'.

This is INTENTIONALLY conservative. It generates *hypotheses with evidence*,
not assertions. Real causal narrative needs:
  - Post-poll surveys (Lokniti-CSDS, Axis My India)
  - Qualitative campaign analysis
  - Welfare scheme rollout data
  - Incumbent vote analysis
  - Issue salience polling

What this module DOES:
  - Identifies statistically meaningful demographic correlations
  - Flags regional concentrations of swings
  - Identifies anti-incumbency vs pro-incumbency patterns
  - Surfaces close contests that decided outcomes
  - Writes plain-English bullets explaining the data
"""
from __future__ import annotations

from typing import Any
import pandas as pd

from .seat_analysis import SeatAnalysis
from .swing_analysis import SwingAnalysis
from .demographic_analysis import DemographicAnalysis
from .survey_analysis import SurveyAnalysis
from .sir_impact import SIRImpactAnalysis


class NarrativeBuilder:
    """Generates natural-language findings from analysis modules."""

    def __init__(
        self,
        seat: SeatAnalysis,
        swing: SwingAnalysis | None = None,
        demographic: DemographicAnalysis | None = None,
        survey: SurveyAnalysis | None = None,
        sir: SIRImpactAnalysis | None = None,
    ):
        self.seat = seat
        self.swing = swing
        self.demographic = demographic
        self.survey = survey
        self.sir = sir

    def headline(self) -> str:
        tally = self.seat.party_tally()
        winner_party = tally.iloc[0]["party"]
        seats = int(tally.iloc[0]["seats_won"])
        total = int(tally["seats_won"].sum())
        majority = total // 2 + 1
        result_type = (
            f"clear majority ({seats}/{total}, needed {majority})"
            if seats >= majority
            else f"largest party but short of majority ({seats}/{total})"
        )
        return f"**{winner_party}** emerged with {result_type}."

    def close_contest_findings(self, threshold_pct: float = 5.0) -> str:
        close = self.seat.close_contests(threshold_pct)
        if close.empty:
            return "No close contests detected within threshold."
        n = len(close)
        # Which party benefited most from close wins?
        winner_dist = close["party_winner"].value_counts()
        top = winner_dist.index[0]
        return (
            f"{n} seats were decided by margins under {threshold_pct} percentage points. "
            f"**{top}** won the most close contests ({int(winner_dist.iloc[0])}). "
            f"A small uniform swing could flip the outcome in these seats."
        )

    def swing_findings(self) -> list[str]:
        if not self.swing:
            return []
        state_swing = self.swing.state_level_swing()
        flipped = self.swing.flipped_seats()
        findings = []

        biggest_gainer = state_swing.iloc[0]
        biggest_loser = state_swing.iloc[-1]
        findings.append(
            f"**Biggest vote-share gainer:** {biggest_gainer.name} "
            f"(+{biggest_gainer['swing_pp']:.1f} pp vs prior election)."
        )
        findings.append(
            f"**Biggest vote-share loser:** {biggest_loser.name} "
            f"({biggest_loser['swing_pp']:.1f} pp vs prior election)."
        )

        if not flipped.empty:
            flips = flipped.groupby(["previous_winner", "current_winner"]).size() \
                           .sort_values(ascending=False).head(3)
            for (prev, curr), n in flips.items():
                findings.append(f"**{n} seats flipped {prev} → {curr}.**")

        return findings

    def demographic_findings(self, parties: list[str] | None = None) -> list[str]:
        if not self.demographic:
            return []
        findings = []
        # Run the significance test for each major party
        if parties is None:
            tally = self.seat.party_tally()
            parties = tally["party"].head(4).tolist()

        for party in parties:
            try:
                sig = self.demographic.correlation_with_significance(party)
            except (ValueError, KeyError):
                continue
            sig_rows = sig[sig["significant_at_5pct"]]
            for _, row in sig_rows.iterrows():
                direction = "more" if row["correlation_r"] > 0 else "fewer"
                findings.append(
                    f"**{party}** got {direction} votes in ACs with higher "
                    f"`{row['feature']}` (r={row['correlation_r']}, "
                    f"p={row['p_value']}). Note: correlation across constituencies, "
                    f"not individual voting behavior."
                )
        return findings

    def disproportionality_finding(self) -> str:
        d = self.seat.vote_share_seat_share_gap()
        most = d.iloc[0]
        least = d.iloc[-1]
        return (
            f"Most seat-efficient: **{most['party']}** "
            f"(seat share {most['seat_share_pct']:.1f}% vs vote share "
            f"{most['vote_share_pct']:.1f}%, +{most['disproportionality']:.1f} pp).  "
            f"Least efficient: **{least['party']}** "
            f"({least['disproportionality']:.1f} pp gap)."
        )

    def survey_findings(self) -> list[str]:
        """Bullets from cross-validated survey toplines."""
        if not self.survey:
            return []
        cv = self.survey.cross_validate()
        if cv.empty:
            return []
        findings = []
        # Lead with consistent strong claims
        consistent = cv[cv["consistency_flag"] == "consistent"].head(5)
        for _, row in consistent.iterrows():
            findings.append(
                f"**{row['group']} → {row['party']}:** survey says "
                f"{row['survey_pct']}% voted that way; ECI ecological "
                f"correlation r={row['ecological_r']} (p={row['p_value']}) — consistent."
            )
        # Then flag inconsistencies (these are the interesting outliers)
        inconsistent = cv[cv["consistency_flag"] == "inconsistent"].head(3)
        for _, row in inconsistent.iterrows():
            findings.append(
                f"⚠ **{row['group']} → {row['party']}:** survey reports "
                f"{row['survey_pct']}% but ECI shows r={row['ecological_r']}. "
                f"Conflicting signals — investigate."
            )
        return findings

    def sir_findings(self) -> list[str]:
        """Bullets summarizing SIR roll-revision impact."""
        if not self.sir:
            return []
        findings = []
        try:
            summary = self.sir.state_summary()
            if "state_deletion_pct" in summary:
                findings.append(
                    f"**SIR removed {summary['state_deletion_pct']}% of the rolls** "
                    f"({summary['total_deletions']:,} electors across "
                    f"{summary['total_acs']} ACs). Median AC deletion rate: "
                    f"{summary['median_ac_deletion_pct']}%."
                )
        except Exception:
            pass

        # Outlier ACs
        try:
            outliers = self.sir.deletion_outliers(z_threshold=2.0)
            if not outliers.empty:
                top = outliers.head(3)
                names = ", ".join(
                    f"{row['ac_name']} ({row['deletion_pct']}%)"
                    for _, row in top.iterrows()
                )
                findings.append(
                    f"**ACs with unusually high deletion rates:** {names}."
                )
        except Exception:
            pass

        # At-risk seats (deletions exceed prior margin)
        try:
            at_risk = self.sir.at_risk_seats()
            if not at_risk.empty:
                by_party = at_risk["party_winner"].value_counts()
                breakdown = ", ".join(
                    f"{party} ({n})" for party, n in by_party.head(3).items()
                )
                findings.append(
                    f"**{len(at_risk)} previously-won seats had deletions exceeding "
                    f"the 2021 margin.** By previous winner: {breakdown}. "
                    f"These are sensitivity flags, not predictions."
                )
        except (ValueError, KeyError):
            pass

        # Gender skew
        try:
            skew = self.sir.gender_skew_summary()
            if skew["n_acs_higher_female_deletion_rate"] > skew["n_acs_higher_male_deletion_rate"] * 1.5:
                findings.append(
                    f"**Gender skew:** women deleted at higher rate than men in "
                    f"{skew['n_acs_higher_female_deletion_rate']} ACs vs "
                    f"{skew['n_acs_higher_male_deletion_rate']} the other way. "
                    f"Median skew: {skew['median_gender_skew_pp']} pp."
                )
        except Exception:
            pass

        # Demographic correlation of deletions
        if self.sir.demo is not None:
            try:
                corr = self.sir.deletion_demographic_correlation()
                sig = corr[corr["significant_at_5pct"]]
                for _, row in sig.head(2).iterrows():
                    direction = "higher" if row["correlation_r"] > 0 else "lower"
                    findings.append(
                        f"**Deletion rate {direction} in ACs with higher "
                        f"`{row['feature']}`** (r={row['correlation_r']}, "
                        f"p={row['p_value']}). Same ecological-fallacy caveat applies."
                    )
            except Exception:
                pass

        return findings

    def full_report(self) -> dict[str, Any]:
        """Returns a structured dict suitable for rendering."""
        return {
            "headline": self.headline(),
            "disproportionality": self.disproportionality_finding(),
            "close_contests": self.close_contest_findings(),
            "swing_findings": self.swing_findings(),
            "demographic_findings": self.demographic_findings(),
            "survey_findings": self.survey_findings(),
            "sir_findings": self.sir_findings(),
            "caveat": (
                "Demographic and SIR findings are CONSTITUENCY-LEVEL CORRELATIONS, "
                "not statements about how individual voters behaved or why electors "
                "were deleted. Survey claims are individual-level but rely on "
                "weighted samples — cross-validation against ECI ecological "
                "correlations helps but doesn't establish causation."
            ),
        }

    def to_markdown(self) -> str:
        """Render full report as markdown."""
        r = self.full_report()
        lines = [
            "# Election Analysis Report",
            "",
            "## Headline",
            r["headline"],
            "",
            "## Seat Efficiency",
            r["disproportionality"],
            "",
            "## Close Contests",
            r["close_contests"],
            "",
        ]
        if r["swing_findings"]:
            lines.append("## Swing vs Previous Election")
            for f in r["swing_findings"]:
                lines.append(f"- {f}")
            lines.append("")
        if r["demographic_findings"]:
            lines.append("## Demographic Correlations")
            for f in r["demographic_findings"]:
                lines.append(f"- {f}")
            lines.append("")
        if r["survey_findings"]:
            lines.append("## Post-Poll Survey Cross-Validation")
            for f in r["survey_findings"]:
                lines.append(f"- {f}")
            lines.append("")
        if r["sir_findings"]:
            lines.append("## SIR (Electoral Roll Revision) Impact")
            for f in r["sir_findings"]:
                lines.append(f"- {f}")
            lines.append("")
        lines += ["## Important Caveat", r["caveat"]]
        return "\n".join(lines)
