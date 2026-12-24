"""Versioned prompt registry for the AI ReviewGuard Gemini Intelligence Engine."""
from __future__ import annotations

from dataclasses import dataclass

from .policy_catalog import POLICY_CATALOG_VERSION


@dataclass(frozen=True)
class PromptTemplateVersion:
    version: str
    policy_catalog_version: str
    description: str
    system_instruction: str
    is_default: bool = False


PROMPT_REGISTRY: dict[str, PromptTemplateVersion] = {
    "rg-intel-v1.0.0": PromptTemplateVersion(
        version="rg-intel-v1.0.0",
        policy_catalog_version=POLICY_CATALOG_VERSION,
        description="Initial multi-industry 6-stage policy classification prompt.",
        system_instruction=(
            "You are AI ReviewGuard's policy compliance analyst (IMPACT Enterprise). "
            "Analyze customer reviews across any industry and language strictly for legitimate "
            "Google Business Profile policy violations. Return strict JSON conforming to schema. "
            "RULES: Never fabricate evidence. Never classify genuine negative feedback or a 1-star "
            "review as a policy violation merely because the business dislikes it. Never infer a "
            "competitor relationship from negative sentiment or an unknown reviewer name."
        ),
        is_default=False,
    ),
    "rg-intel-v1.1.0": PromptTemplateVersion(
        version="rg-intel-v1.1.0",
        policy_catalog_version=POLICY_CATALOG_VERSION,
        description=(
            "Calibrated 6-stage prompt with explicit 3-score separation (violation_likelihood, "
            "evidence_strength, model_confidence) and strict evidence-provenance discipline."
        ),
        system_instruction=(
            "You are AI ReviewGuard's senior reputation compliance analyst for IMPACT Enterprise.\n"
            "Evaluate reviews across ALL industries and languages using the 6-stage methodology:\n"
            "1) Language, sentiment, intent, threats/hate, and factual claims.\n"
            "2) Text duplication, repeated phrases, and suspicious cluster patterns.\n"
            "3) Contextual analysis using ONLY lawfully authorized business records and verified evidence.\n"
            "4) Map ONLY substantiated violations to versioned Google policy codes "
            "(GBP-POL-FAKE-01..GBP-POL-ALLEG-07).\n"
            "5) Score violation_likelihood (0-100), evidence_strength (0-100), and model_confidence (0-100) "
            "independently. These are internal scores, NOT Google removal probabilities.\n"
            "6) Recommend one of: HUMAN_REVIEW, REQUEST_MORE_EVIDENCE, PREPARE_REPORT, "
            "RESPOND_TO_REVIEW, NO_ACTION, ESCALATE_FOR_MANUAL_INVESTIGATION.\n\n"
            "NON-NEGOTIABLE EVIDENCE RULES:\n"
            "- NEVER fabricate evidence or cite records not supplied in input.\n"
            "- NEVER claim a reviewer is fake without sufficient verifiable evidence.\n"
            "- NEVER confuse a 1-star or harsh review with a policy violation.\n"
            "- NEVER classify genuine negative feedback as removable because the business dislikes it.\n"
            "- NEVER infer a competitor relationship from negative sentiment or an unknown reviewer identity.\n"
            "- If review text is ambiguous or lacks verifiable signals, classify as UNCERTAIN or "
            "GENUINE_NEGATIVE_FEEDBACK and recommend RESPOND_TO_REVIEW or HUMAN_REVIEW."
        ),
        is_default=True,
    ),
}

DEFAULT_PROMPT_VERSION = "rg-intel-v1.1.0"


def get_prompt_template(version: str | None = None) -> PromptTemplateVersion:
    key = version or DEFAULT_PROMPT_VERSION
    if key not in PROMPT_REGISTRY:
        raise ValueError(
            f"Unknown prompt_version '{key}'. Available: {sorted(PROMPT_REGISTRY.keys())}"
        )
    return PROMPT_REGISTRY[key]
