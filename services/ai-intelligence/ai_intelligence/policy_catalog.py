"""Versioned Google Business Profile Prohibited & Restricted Content policy catalog."""
from __future__ import annotations

from dataclasses import dataclass

from .contracts import ClassificationCategory

POLICY_CATALOG_VERSION = "google-gbp-policy-2026.1"


@dataclass(frozen=True)
class PolicyRuleDefinition:
    policy_code: str
    policy_version: str
    policy_name: str
    policy_explanation: str
    categories: tuple[ClassificationCategory, ...]
    required_evidence_guidance: tuple[str, ...]


GOOGLE_POLICY_CATALOG: dict[str, PolicyRuleDefinition] = {
    "GBP-POL-FAKE-01": PolicyRuleDefinition(
        policy_code="GBP-POL-FAKE-01",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Fake Engagement & Coordinated Manipulation",
        policy_explanation=(
            "Contributions must reflect genuine customer experiences. Coordinated review bursts, "
            "duplicated copy across accounts, or incentivized/fake engagement violate Google policy."
        ),
        categories=(ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT,),
        required_evidence_guidance=(
            "Timestamped comparison of duplicated or clustered reviews across accounts or locations",
            "Authorized operational record check verifying lack of matching service activity",
        ),
    ),
    "GBP-POL-SPAM-02": PolicyRuleDefinition(
        policy_code="GBP-POL-SPAM-02",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Spam, Promotional Links & Commercial Solicitation",
        policy_explanation=(
            "Reviews must not contain promotional URLs, coupon codes, commercial advertisements, "
            "phishing links, or repetitive nonsensical content."
        ),
        categories=(ClassificationCategory.POTENTIAL_SPAM,),
        required_evidence_guidance=(
            "Archived review text highlighting the promotional URL, phone/handle solicitation, or ad copy",
        ),
    ),
    "GBP-POL-COMP-03": PolicyRuleDefinition(
        policy_code="GBP-POL-COMP-03",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Conflict of Interest — Competitor Manipulation",
        policy_explanation=(
            "Posting negative content about a competitor to manipulate ratings or redirect customers "
            "to a competing business violates Google's Conflict of Interest policy. Must be supported "
            "by explicit evidence rather than speculation."
        ),
        categories=(ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT,),
        required_evidence_guidance=(
            "Explicit competitor promotion in the review text OR verified evidence demonstrating competitor affiliation",
        ),
    ),
    "GBP-POL-COI-04": PolicyRuleDefinition(
        policy_code="GBP-POL-COI-04",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Conflict of Interest — Current or Former Employment Dispute",
        policy_explanation=(
            "Reviews posted by current or former employees or contractors to settle employment or "
            "vendor disputes are prohibited under Google's Conflict of Interest guidelines."
        ),
        categories=(ClassificationCategory.POTENTIAL_CONFLICT_OF_INTEREST,),
        required_evidence_guidance=(
            "Self-disclosure of employment/contractor relationship in review text or redacted HR confirmation",
        ),
    ),
    "GBP-POL-HARASS-05": PolicyRuleDefinition(
        policy_code="GBP-POL-HARASS-05",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Harassment, Threats & Personal Safety",
        policy_explanation=(
            "Content containing threats of violence, targeted harassment, intimidation, or doxxing "
            "of staff or individuals is strictly prohibited."
        ),
        categories=(ClassificationCategory.HARASSMENT_OR_THREATS,),
        required_evidence_guidance=(
            "Exact quoted threat or targeted harassment excerpt preserved with timestamp",
        ),
    ),
    "GBP-POL-HATE-06": PolicyRuleDefinition(
        policy_code="GBP-POL-HATE-06",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Hate Speech & Discriminatory Content",
        policy_explanation=(
            "Content promoting hatred, slurs, dehumanization, or discrimination against protected "
            "groups based on race, religion, nationality, gender, disability, or sexual orientation "
            "violates Google's Hate Speech policy."
        ),
        categories=(ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT,),
        required_evidence_guidance=(
            "Verbatim excerpt capturing the discriminatory or hate-speech statement",
        ),
    ),
    "GBP-POL-ALLEG-07": PolicyRuleDefinition(
        policy_code="GBP-POL-ALLEG-07",
        policy_version=POLICY_CATALOG_VERSION,
        policy_name="Defamation, Misrepresentation & Unverified Factual Claims",
        policy_explanation=(
            "Severe factual accusations (such as criminal fraud, illegal conduct, or fabricated "
            "safety/health violations) require careful factual verification and legal/manual review "
            "rather than automated takedown claims."
        ),
        categories=(ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION,),
        required_evidence_guidance=(
            "Authoritative inspection, compliance, or transaction records directly refuting the factual claim",
        ),
    ),
}

CATEGORY_TO_POLICY_CODE: dict[ClassificationCategory, str] = {
    cat: rule.policy_code
    for rule in GOOGLE_POLICY_CATALOG.values()
    for cat in rule.categories
}
