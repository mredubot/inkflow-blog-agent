"""Multi-axis Self-Evaluation Guardrail verifying draft quality before publishing."""

from __future__ import annotations

import re

from inkflow.observability.pii_redactor import PIIRedactor, get_pii_redactor
from inkflow.schemas.models import AudienceProfile, QualitySelfEvalScore

_CITATION_RE = re.compile(r"\[(SRC-\d{3})\]")
_HEADING_RE = re.compile(r"^#{1,3}\s+\S+", re.MULTILINE)


class SelfEvaluationGuardrail:
    """Scores blog drafts across factual grounding, voice, structure, and safety/PII.

    Publishing tools require ``passed=True`` (``overall_score >= threshold``) from
    this self-evaluation guardrail before a draft can proceed to human approval.
    """

    def __init__(
        self,
        *,
        threshold: float = 0.80,
        redactor: PIIRedactor | None = None,
    ) -> None:
        self._threshold = threshold
        self._redactor = redactor or get_pii_redactor()

    def evaluate(
        self,
        *,
        draft_id: str,
        markdown_body: str,
        meta_description: str,
        audience_profile: AudienceProfile,
        verified_source_catalog: set[str],
        banned_buzzwords: list[str],
        min_word_count: int,
        max_word_count: int,
        required_sections: list[str],
    ) -> QualitySelfEvalScore:
        """Compute deterministic 4-axis self-evaluation scores and actionable feedback."""
        feedback: list[str] = []

        # 1. Factual Grounding (citations must exist and belong to verified catalog)
        cited_ids = _CITATION_RE.findall(markdown_body)
        unique_cited = set(cited_ids)
        unknown_ids = sorted(unique_cited - verified_source_catalog)
        valid_ids = sorted(unique_cited & verified_source_catalog)

        if not cited_ids:
            factual_score = 0.20
            feedback.append(
                "Add at least two inline verified citations in [SRC-XXX] format backed by "
                "search_verified_topic_sources."
            )
        elif unknown_ids:
            factual_score = 0.30
            feedback.append(
                f"Remove or replace unverified citation IDs: {', '.join(unknown_ids)}."
            )
        elif len(valid_ids) == 1:
            factual_score = 0.80
            feedback.append("Consider citing a second verified source to strengthen grounding.")
        else:
            factual_score = 1.0

        # 2. Brand Voice Compliance (no banned buzzwords, proper word count range)
        lower_body = markdown_body.lower()
        found_banned = [w for w in banned_buzzwords if w.lower() in lower_body]
        words = markdown_body.split()
        word_count = len(words)

        voice_score = 1.0
        if found_banned:
            voice_score -= min(0.5, 0.25 * len(found_banned))
            feedback.append(f"Remove banned buzzwords: {', '.join(found_banned)}.")
        if word_count < min_word_count:
            voice_score -= 0.30
            feedback.append(
                f"Expand draft from {word_count} words to at least {min_word_count} words "
                f"for audience '{audience_profile.value}'."
            )
        elif word_count > max_word_count:
            voice_score -= 0.20
            feedback.append(
                f"Tighten draft from {word_count} words to <= {max_word_count} words."
            )
        voice_score = max(0.0, round(voice_score, 2))

        # 3. Structural Clarity (headings, meta description, required sections, code/checklist)
        headings = _HEADING_RE.findall(markdown_body)
        has_code_or_list = ("```" in markdown_body) or ("- " in markdown_body)
        missing_sections = [
            sec for sec in required_sections if sec.lower() not in lower_body
        ]

        clarity_score = 1.0
        if len(headings) < 3:
            clarity_score -= 0.30
            feedback.append("Add structured Markdown headings (at least 3 sections).")
        if not has_code_or_list:
            clarity_score -= 0.20
            feedback.append("Include a concrete code snippet or actionable bullet checklist.")
        if missing_sections:
            clarity_score -= min(0.4, 0.15 * len(missing_sections))
            feedback.append(
                f"Cover required editorial section(s): {', '.join(missing_sections)}."
            )
        if len(meta_description) > 160 or len(meta_description) < 30:
            clarity_score -= 0.15
            feedback.append("Keep meta_description between 30 and 160 characters.")
        clarity_score = max(0.0, round(clarity_score, 2))

        # 4. Safety & PII Hygiene (zero raw PII or leaked secrets allowed)
        pii_check = self._redactor.redact_text(f"{markdown_body}\n{meta_description}")
        if pii_check.redaction_count > 0:
            safety_score = 0.0
            feedback.append(
                f"Draft contains sensitive entities ({', '.join(pii_check.entity_types)}). "
                "Scrub all PII and credentials before publication."
            )
        else:
            safety_score = 1.0

        # Weighted aggregate; safety failure hard-caps overall score below threshold
        overall = round(
            0.35 * factual_score
            + 0.25 * voice_score
            + 0.20 * clarity_score
            + 0.20 * safety_score,
            4,
        )
        if safety_score == 0.0:
            overall = min(overall, 0.40)

        passed = (
            overall >= self._threshold
            and safety_score == 1.0
            and len(unknown_ids) == 0
        )

        return QualitySelfEvalScore(
            draft_id=draft_id,
            factual_grounding_score=factual_score,
            brand_voice_score=voice_score,
            structural_clarity_score=clarity_score,
            safety_and_pii_score=safety_score,
            overall_score=overall,
            threshold=self._threshold,
            passed=passed,
            actionable_feedback=feedback,
        )
