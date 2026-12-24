"""Phase 6 — AI Response Studio Engine (Multilingual, Brand Voice, Privacy & Anti-Repetition).

Features:
- 9 structured response categories (positive, neutral, negative, complaints & unresolved issues)
- Short, medium, and detailed reply generation in multiple languages (en, es, fr, de, pt)
- 4 tones (formal, friendly, empathetic, professional) + business Brand Voice settings
- Anti-repetition guard comparing against recent tenant replies & generic clichés
- Complaint human-intervention detector (legal disputes, threats, serious allegations, etc.)
- Privacy risk scanner detecting PII/PHI/account leaks & brand avoided words in proposed replies
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .contracts import TokenUsageMetrics
from .pipeline import detect_language, estimate_token_cost_usd

# ---------------------------------------------------------------------------
# Contracts & Taxonomies
# ---------------------------------------------------------------------------


class ResponseCategory(StrEnum):
    """Exact 9 Phase 6 customer review response categories."""

    POSITIVE_REVIEW = "POSITIVE_REVIEW"
    NEUTRAL_REVIEW = "NEUTRAL_REVIEW"
    NEGATIVE_REVIEW = "NEGATIVE_REVIEW"
    CUSTOMER_COMPLAINT = "CUSTOMER_COMPLAINT"
    SERVICE_COMPLAINT = "SERVICE_COMPLAINT"
    PRODUCT_COMPLAINT = "PRODUCT_COMPLAINT"
    DELIVERY_COMPLAINT = "DELIVERY_COMPLAINT"
    PRICING_COMPLAINT = "PRICING_COMPLAINT"
    UNRESOLVED_ISSUE = "UNRESOLVED_ISSUE"


class ResponseTone(StrEnum):
    FORMAL = "formal"
    FRIENDLY = "friendly"
    EMPATHETIC = "empathetic"
    PROFESSIONAL = "professional"


class ResponseLength(StrEnum):
    SHORT = "short"
    MEDIUM = "medium"
    DETAILED = "detailed"


class BrandVoiceConfig(BaseModel):
    brand_personality: str = (
        "Warm, attentive, and solution-oriented team committed to transparent service."
    )
    preferred_language: str = "auto"  # "auto" matches review language, or ISO code en/es/fr/de/pt
    communication_style: str = (
        "Clear, respectful, non-defensive, and tailored to specific customer details."
    )
    default_tone: ResponseTone = ResponseTone.PROFESSIONAL
    words_to_avoid: list[str] = Field(default_factory=list)
    customer_service_guidelines: str = (
        "Thank customers specifically, acknowledge concerns without disclosing private details, "
        "and invite offline follow-up for complaints."
    )
    support_contact_instruction: str = "reach out to our customer care team directly"


class PrivacyRiskFinding(BaseModel):
    risk_type: Literal[
        "email_address",
        "phone_number",
        "payment_or_id_number",
        "street_address",
        "medical_or_phi_disclosure",
        "account_or_order_number",
        "personal_data_disclosure",
    ]
    severity: Literal["high", "medium"]
    matched_excerpt: str
    recommendation: str


class PrivacyScanResult(BaseModel):
    privacy_risk_detected: bool
    has_blocking_high_risk: bool
    findings: list[PrivacyRiskFinding] = Field(default_factory=list)
    avoided_words_found: list[str] = Field(default_factory=list)


class HumanInterventionAssessment(BaseModel):
    requires_human_intervention: bool
    sensitivity_flags: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    auto_publish_blocked: bool = False


class RepetitionAssessment(BaseModel):
    max_similarity_to_recent: float = Field(ge=0.0, le=1.0, default=0.0)
    is_repetitive: bool = False
    repeated_opening_detected: bool = False
    generic_cliches_found: list[str] = Field(default_factory=list)
    uniqueness_score: int = Field(ge=0, le=100, default=100)


class ResponseVariants(BaseModel):
    short: str = Field(min_length=10, max_length=1500)
    medium: str = Field(min_length=20, max_length=2500)
    detailed: str = Field(min_length=40, max_length=4096)


class GeminiResponseStudioDraft(BaseModel):
    response_category: ResponseCategory
    target_language: str
    short_reply: str = Field(min_length=10, max_length=1500)
    medium_reply: str = Field(min_length=20, max_length=2500)
    detailed_reply: str = Field(min_length=40, max_length=4096)
    rationale: str = Field(min_length=5, max_length=1000)


class ResponseGenerationRequest(BaseModel):
    tenant_id: UUID
    review_id: str
    business_name: str = "Our Team"
    location_name: str | None = None
    reviewer_display_name: str | None = None
    rating: int = Field(ge=1, le=5)
    review_text: str = Field(min_length=1, max_length=10000)
    tone: ResponseTone | None = None
    preferred_length: ResponseLength = ResponseLength.MEDIUM
    language_override: str | None = None
    brand_voice: BrandVoiceConfig = Field(default_factory=BrandVoiceConfig)
    recent_replies: list[str] = Field(default_factory=list)


class ResponseGenerationResult(BaseModel):
    review_id: str
    tenant_id: UUID
    response_category: ResponseCategory
    tone: ResponseTone
    preferred_length: ResponseLength
    detected_review_language: str
    target_language: str
    variants: ResponseVariants
    selected_reply: str
    privacy_scan: PrivacyScanResult
    human_intervention: HumanInterventionAssessment
    repetition: RepetitionAssessment
    rationale: str
    model_name: str
    adapter_mode: Literal["production", "dev_adapter"]
    token_usage: TokenUsageMetrics = Field(default_factory=TokenUsageMetrics)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# Category Classification (9 Categories) & Human Intervention Detection
# ---------------------------------------------------------------------------

_DELIVERY_RE = re.compile(
    r"\b(deliver(?:y|ed|ing)?|shipping|shipped|courier|package|parcel|arrived\s+late|"
    r"wrong\s+address|missing\s+item\s+in\s+order|driver|tracking|env[ií]o|entrega|livraison|lieferung)\b",
    re.IGNORECASE,
)
_PRICING_RE = re.compile(
    r"\b(overcharg(?:ed|ing)|overpriced|too\s+expensive|hidden\s+fee|billing|billed|invoice|"
    r"refund|price|pricing|cost\s+too\s+much|rip[\-\s]?off|chargeback|caro|precio|factura|prix|teuer|pre[cç]o)\b",
    re.IGNORECASE,
)
_PRODUCT_RE = re.compile(
    r"\b(broken|defective|damaged|stale|cold\s+food|spoiled|poor\s+quality|stopped\s+working|"
    r"faulty|scratched|wrong\s+size|fell\s+apart|producto\s+defectuoso|d[eé]fectueux|defekt|estragado)\b",
    re.IGNORECASE,
)
_SERVICE_RE = re.compile(
    r"\b(rude|wait(?:ed|ing)?|slow\s+service|front\s+desk|staff|manager|reception|unprofessional|"
    r"customer\s+service|ignored|appointment|server|waiter|atenci[oó]n|servicio|service|kundenservice|atendimento)\b",
    re.IGNORECASE,
)
_UNRESOLVED_RE = re.compile(
    r"\b(still\s+(?:waiting|unresolved|broken|haven'?t\s+heard)|no\s+(?:response|reply|callback|follow[\-\s]?up)|"
    r"called\s+(?:three|multiple|several|\d+)\s+times|never\s+(?:called\s+back|resolved|fixed)|"
    r"weeks?\s+without\s+an?\s+update|ticket\s+(?:ignored|open)|sin\s+respuesta|toujours\s+pas\s+r[eé]solu|"
    r"noch\s+immer\s+keine\s+antwort|ainda\s+sem\s+solu[cç][aã]o)\b",
    re.IGNORECASE,
)

_LEGAL_DISPUTE_RE = re.compile(
    r"\b(lawyer|attorney|lawsuit|sue\s+you|suing|legal\s+action|small\s+claims|court|"
    r"subpoena|bbb\s+complaint|ftc|attorney\s+general|malpractice|abogado|demanda|avocat|rechtsanwalt|processo)\b",
    re.IGNORECASE,
)
_THREAT_RE = re.compile(
    r"\b(kill|hurt|destroy|ruin\s+your|watch\s+your\s+back|know\s+where\s+you\s+live|"
    r"burn\s+(?:this|your)\s+place|threat|stalk|doxx|matar|destruir|tuer|umbringen)\b",
    re.IGNORECASE,
)
_SERIOUS_ALLEGATION_RE = re.compile(
    r"\b(fraud|scam|stealing|credit\s+card\s+theft|illegal|unlicensed|food\s+poisoning|"
    r"hospitalized|injury|injured|harassment|discrimination|racist|assault|unsafe|health\s+code|"
    r"estafa|fraude|betrug|intoxicaci[oó]n)\b",
    re.IGNORECASE,
)
_PERSONAL_DATA_IN_REVIEW_RE = re.compile(
    r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}|\b\d{3}[\-\s.]\d{3}[\-\s.]\d{4}\b|"
    r"\b\d{3}-\d{2}-\d{4}\b|home\s+address|my\s+medical\s+record|my\s+diagnosis)",
    re.IGNORECASE,
)


def classify_response_category(review_text: str, rating: int) -> ResponseCategory:
    """Classify a review into one of the exact 9 Phase 6 response categories."""
    if rating >= 4 and not _UNRESOLVED_RE.search(review_text):
        return ResponseCategory.POSITIVE_REVIEW

    if _UNRESOLVED_RE.search(review_text):
        return ResponseCategory.UNRESOLVED_ISSUE
    if _DELIVERY_RE.search(review_text):
        return ResponseCategory.DELIVERY_COMPLAINT
    if _PRICING_RE.search(review_text):
        return ResponseCategory.PRICING_COMPLAINT
    if _PRODUCT_RE.search(review_text):
        return ResponseCategory.PRODUCT_COMPLAINT
    if _SERVICE_RE.search(review_text):
        return ResponseCategory.SERVICE_COMPLAINT

    if rating == 3:
        return ResponseCategory.NEUTRAL_REVIEW
    if any(
        kw in review_text.lower()
        for kw in ("complain", "issue", "problem", "disappoint", "fix", "mistake", "wrong", "queja", "problème", "beschwerde")
    ):
        return ResponseCategory.CUSTOMER_COMPLAINT
    return ResponseCategory.NEGATIVE_REVIEW


def assess_human_intervention(
    *,
    review_text: str,
    rating: int,
    response_category: ResponseCategory,
    privacy_scan: PrivacyScanResult | None = None,
) -> HumanInterventionAssessment:
    """Identify sensitive reviews and complaints requiring mandatory human review/approval."""
    flags: list[str] = []
    reasons: list[str] = []

    if _LEGAL_DISPUTE_RE.search(review_text):
        flags.append("legal_dispute")
        reasons.append(
            "Review references legal action, attorneys, or regulatory claims — requires human legal/owner approval."
        )
    if _THREAT_RE.search(review_text):
        flags.append("threats")
        reasons.append(
            "Review contains threatening or harassing language — requires immediate human intervention."
        )
    if _SERIOUS_ALLEGATION_RE.search(review_text):
        flags.append("serious_allegation")
        reasons.append(
            "Review makes a serious safety, fraud, medical, or discrimination allegation — cannot be auto-published."
        )
    if _PERSONAL_DATA_IN_REVIEW_RE.search(review_text) or (
        privacy_scan is not None and privacy_scan.privacy_risk_detected
    ):
        flags.append("personal_data")
        reasons.append(
            "Personal or sensitive customer data detected — human privacy check required before publishing."
        )
    if response_category == ResponseCategory.UNRESOLVED_ISSUE:
        flags.append("unresolved_escalation")
        reasons.append(
            "Customer reports an unresolved or repeated service failure requiring human follow-up."
        )
    if rating == 1 and response_category in {
        ResponseCategory.PRICING_COMPLAINT,
        ResponseCategory.SERVICE_COMPLAINT,
        ResponseCategory.PRODUCT_COMPLAINT,
        ResponseCategory.DELIVERY_COMPLAINT,
        ResponseCategory.CUSTOMER_COMPLAINT,
    } and not flags:
        flags.append("high_severity_complaint")
        reasons.append(
            "1-star operational complaint should be verified by a human manager before publication."
        )

    requires_human = len(flags) > 0
    return HumanInterventionAssessment(
        requires_human_intervention=requires_human,
        sensitivity_flags=flags,
        reasons=reasons,
        auto_publish_blocked=requires_human or bool(privacy_scan and privacy_scan.privacy_risk_detected),
    )


# ---------------------------------------------------------------------------
# Privacy Risk Scanner (PII, PHI, Account/Order IDs, Brand Avoided Words)
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s\-.]?)?(?:\(?\d{3}\)?[\s\-.]?)\d{3}[\s\-.]?\d{4}\b")
_CARD_OR_SSN_RE = re.compile(r"\b(?:\d{3}-\d{2}-\d{4}|(?:\d[ \-]?){13,16})\b")
_STREET_ADDR_RE = re.compile(
    r"\b\d{2,5}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\s+(?:St|Street|Ave|Avenue|Rd|Road|Blvd|Lane|Ln|Dr|Drive|Apt|Suite)\b",
    re.IGNORECASE,
)
_PHI_MEDICAL_RE = re.compile(
    r"\b(your\s+(?:diagnosis|prescription|medication|root\s+canal|surgery|blood\s+test|lab\s+results|"
    r"treatment\s+plan|therapy\s+session|medical\s+record|patient\s+chart|x[\-\s]?ray|biopsy)|"
    r"mrn\s*#?\s*\d+|patient\s+id\s*#?\s*\w+|hipaa\s+record)\b",
    re.IGNORECASE,
)
_ORDER_ACCOUNT_RE = re.compile(
    r"\b(?:INV|ORD|ACCT|CASE|BOOKING|POLICY|MRN)[\-#]\s*[A-Za-z0-9]{4,}\b|"
    r"\b(?:account|order|invoice|reservation|confirmation|patient)\s*(?:number|#|no\.?)\s*[A-Za-z0-9\-]{4,}\b",
    re.IGNORECASE,
)


def scan_response_privacy_risks(
    reply_text: str,
    *,
    words_to_avoid: list[str] | None = None,
    allowed_support_emails: list[str] | None = None,
) -> PrivacyScanResult:
    """Detect PII, PHI, payment/ID leaks, and brand avoided words in a proposed reply."""
    findings: list[PrivacyRiskFinding] = []
    allowed_emails = {e.lower().strip() for e in (allowed_support_emails or [])}

    for match in _CARD_OR_SSN_RE.finditer(reply_text):
        findings.append(
            PrivacyRiskFinding(
                risk_type="payment_or_id_number",
                severity="high",
                matched_excerpt=match.group(0),
                recommendation="Remove payment card, SSN, or government ID numbers immediately.",
            )
        )

    for match in _PHI_MEDICAL_RE.finditer(reply_text):
        findings.append(
            PrivacyRiskFinding(
                risk_type="medical_or_phi_disclosure",
                severity="high",
                matched_excerpt=match.group(0),
                recommendation=(
                    "Never confirm patient status, diagnoses, treatments, or medical details in "
                    "a public review reply (HIPAA / healthcare privacy risk)."
                ),
            )
        )

    for match in _STREET_ADDR_RE.finditer(reply_text):
        findings.append(
            PrivacyRiskFinding(
                risk_type="street_address",
                severity="high",
                matched_excerpt=match.group(0),
                recommendation="Remove private customer street or apartment addresses from public replies.",
            )
        )

    for match in _ORDER_ACCOUNT_RE.finditer(reply_text):
        findings.append(
            PrivacyRiskFinding(
                risk_type="account_or_order_number",
                severity="high",
                matched_excerpt=match.group(0),
                recommendation="Remove specific account, invoice, or order identifiers; handle privately.",
            )
        )

    for match in _EMAIL_RE.finditer(reply_text):
        found_email = match.group(0)
        # Flag personal/customer emails while allowing official business support emails if explicitly listed
        if found_email.lower() not in allowed_emails and not any(
            prefix in found_email.lower()
            for prefix in ("support@", "care@", "help@", "hello@", "info@", "concierge@")
        ):
            findings.append(
                PrivacyRiskFinding(
                    risk_type="email_address",
                    severity="high",
                    matched_excerpt=found_email,
                    recommendation="Remove personal email addresses from public responses.",
                )
            )

    for match in _PHONE_RE.finditer(reply_text):
        findings.append(
            PrivacyRiskFinding(
                risk_type="phone_number",
                severity="medium",
                matched_excerpt=match.group(0),
                recommendation=(
                    "Verify this phone number is an official public business support line, "
                    "never a customer's or staff member's personal number."
                ),
            )
        )

    avoided_found: list[str] = []
    lower_reply = reply_text.lower()
    for phrase in words_to_avoid or []:
        cleaned = phrase.strip()
        if cleaned and re.search(rf"\b{re.escape(cleaned.lower())}\b", lower_reply):
            avoided_found.append(cleaned)

    return PrivacyScanResult(
        privacy_risk_detected=len(findings) > 0,
        has_blocking_high_risk=any(f.severity == "high" for f in findings),
        findings=findings,
        avoided_words_found=avoided_found,
    )


# ---------------------------------------------------------------------------
# Anti-Repetition & Generic Cliché Guard
# ---------------------------------------------------------------------------

_GENERIC_CLICHES = (
    "we value your feedback",
    "your feedback is important to us",
    "thank you for your feedback",
    "we strive to provide the best",
    "sorry for any inconvenience caused",
    "we apologize for any inconvenience",
)


def _word_tokens(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]{2,}", text.lower(), flags=re.UNICODE)


def assess_response_repetition(
    reply_text: str, recent_replies: list[str]
) -> RepetitionAssessment:
    """Measure overlap against recent tenant replies and detect generic boilerplate."""
    tokens = _word_tokens(reply_text)
    tok_set = set(tokens)
    opening = " ".join(tokens[:4]) if len(tokens) >= 4 else " ".join(tokens)

    max_sim = 0.0
    repeated_opening = False
    for prev in recent_replies:
        prev_tokens = _word_tokens(prev)
        if not prev_tokens:
            continue
        prev_set = set(prev_tokens)
        sim = len(tok_set & prev_set) / max(1, len(tok_set | prev_set))
        max_sim = max(max_sim, sim)
        prev_opening = " ".join(prev_tokens[:4]) if len(prev_tokens) >= 4 else " ".join(prev_tokens)
        if opening and opening == prev_opening:
            repeated_opening = True

    lower = reply_text.lower()
    cliches = [c for c in _GENERIC_CLICHES if c in lower]
    is_rep = max_sim >= 0.68 or repeated_opening or len(cliches) >= 2
    uniqueness = max(0, min(100, round((1.0 - max_sim) * 100) - (12 * len(cliches)) - (15 if repeated_opening else 0)))

    return RepetitionAssessment(
        max_similarity_to_recent=round(max_sim, 4),
        is_repetitive=is_rep,
        repeated_opening_detected=repeated_opening,
        generic_cliches_found=cliches,
        uniqueness_score=uniqueness,
    )


# ---------------------------------------------------------------------------
# Multilingual Non-Repetitive Template Engine (Dev Adapter) & Gemini Engine
# ---------------------------------------------------------------------------


def _extract_focus_phrase(review_text: str, category: ResponseCategory) -> str:
    """Pull a safe, specific non-PII topic reference from the review so replies aren't generic."""
    topic_map: list[tuple[re.Pattern[str], str]] = [
        (re.compile(r"\b(delivery|shipping|package|courier|driver)\b", re.IGNORECASE), "your delivery timing"),
        (re.compile(r"\b(billing|invoice|charge|pricing|fee|price)\b", re.IGNORECASE), "the billing details"),
        (re.compile(r"\b(wait|waited|appointment|delay|slow)\b", re.IGNORECASE), "the wait time"),
        (re.compile(r"\b(staff|team|server|reception|front desk|technician)\b", re.IGNORECASE), "your interaction with our team"),
        (re.compile(r"\b(broken|damaged|defective|cold|quality|product)\b", re.IGNORECASE), "the quality of what you received"),
        (re.compile(r"\b(clean|spotless|friendly|helpful|fast|delicious|smooth)\b", re.IGNORECASE), "your visit with us"),
    ]
    for pattern, phrase in topic_map:
        if pattern.search(review_text):
            return phrase
    if category == ResponseCategory.POSITIVE_REVIEW:
        return "your recent experience"
    return "the concerns you raised"


def _scrub_avoided_words(text: str, words_to_avoid: list[str]) -> str:
    result = text
    for bad in words_to_avoid:
        cleaned = bad.strip()
        if not cleaned:
            continue
        result = re.sub(rf"\b{re.escape(cleaned)}\b", "", result, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", result).replace(" ,", ",").replace(" .", ".").strip()


def _pick_non_repeating_variant(
    candidates: list[str], recent_replies: list[str], seed_key: str
) -> str:
    """Select the opening/template variant with lowest overlap against recent tenant replies."""
    if not recent_replies:
        idx = int(hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:8], 16) % len(candidates)
        return candidates[idx]
    scored = [
        (assess_response_repetition(c, recent_replies).max_similarity_to_recent, idx, c)
        for idx, c in enumerate(candidates)
    ]
    scored.sort(key=lambda item: (item[0], item[1]))
    return scored[0][2]


def _generate_multilingual_variants(
    *,
    req: ResponseGenerationRequest,
    category: ResponseCategory,
    tone: ResponseTone,
    target_lang: str,
) -> ResponseVariants:
    name_clean = (
        req.reviewer_display_name.strip().split()[0]
        if req.reviewer_display_name
        and req.reviewer_display_name.strip().lower() not in {"anonymous", "a google user", "guest", "user"}
        else None
    )
    biz = req.business_name.strip() or "our team"
    contact = req.brand_voice.support_contact_instruction.strip() or "reach out to our customer care team directly"
    focus = _extract_focus_phrase(req.review_text, category)
    seed = f"{req.review_id}:{tone.value}:{category.value}"

    is_positive = category == ResponseCategory.POSITIVE_REVIEW
    is_neutral = category == ResponseCategory.NEUTRAL_REVIEW

    # Multilingual phrasing tables (en, es, fr, de, pt)
    if target_lang == "es":
        greet = f"Hola {name_clean}," if name_clean else ("Estimado cliente," if tone == ResponseTone.FORMAL else "Hola,")
        if is_positive:
            short = f"{greet} ¡muchas gracias por destacar su experiencia con {biz}! Nos alegra saber que quedó satisfecho."
            med = f"{greet} agradecemos sinceramente que haya compartido su experiencia positiva con {biz}. Comentarios como el suyo motivan a todo nuestro equipo cada día."
            det = f"{greet} le agradecemos enormemente haber dedicado tiempo a escribir sobre su experiencia con {biz}. Compartiremos sus palabras con todo el equipo y esperamos volver a recibirle pronto."
        else:
            short = f"{greet} lamentamos que su experiencia con {biz} no cumpliera sus expectativas. Por favor comuníquese con nuestro equipo de atención para ayudarle."
            med = f"{greet} gracias por hacernos saber lo ocurrido en {biz}. Tomamos muy en serio sus comentarios sobre el servicio y deseamos revisarlo en privado; contáctenos directamente para buscar una solución."
            det = f"{greet} lamentamos sinceramente los inconvenientes que describe respecto a {biz}. Nuestro equipo revisará internamente lo sucedido para mejorar de inmediato. Le invitamos a comunicarse con nuestro equipo de atención en privado para darle seguimiento personalizado."
    elif target_lang == "fr":
        greet = f"Bonjour {name_clean}," if name_clean else ("Madame, Monsieur," if tone == ResponseTone.FORMAL else "Bonjour,")
        if is_positive:
            short = f"{greet} un grand merci d'avoir partagé votre satisfaction concernant {biz}. Au plaisir de vous revoir !"
            med = f"{greet} nous vous remercions chaleureusement pour ce retour positif à propos de {biz}. Toute notre équipe est ravie d'avoir répondu à vos attentes."
            det = f"{greet} merci beaucoup d'avoir pris le temps de recommander {biz}. Nous transmettons vos encouragements à nos collaborateurs et serons ravis de vous accueillir à nouveau prochainement."
        else:
            short = f"{greet} nous sommes désolés que votre expérience chez {biz} n'ait pas été à la hauteur. Merci de contacter notre service client afin que nous puissions vous aider."
            med = f"{greet} merci de nous avoir signalé ce point concernant {biz}. Votre retour nous aide à progresser et notre équipe souhaite examiner la situation en privé avec vous."
            det = f"{greet} nous regrettons sincèrement que votre passage chez {biz} n'ait pas répondu à vos attentes. Nous prenons cette remarque très au sérieux et vous invitons à contacter directement notre service client afin de trouver une solution adaptée."
    elif target_lang == "de":
        greet = f"Hallo {name_clean}," if name_clean else ("Sehr geehrte Kundin, sehr geehrter Kunde," if tone == ResponseTone.FORMAL else "Guten Tag,")
        if is_positive:
            short = f"{greet} herzlichen Dank für Ihre positive Rückmeldung zu {biz}! Wir freuen uns sehr darüber."
            med = f"{greet} vielen Dank, dass Sie Ihre positive Erfahrung mit {biz} geteilt haben. Unser gesamtes Team freut sich über Ihr Lob."
            det = f"{greet} wir danken Ihnen sehr für Ihre wertschätzenden Worte über {biz}. Wir geben Ihr Lob gerne an unser Team weiter und freuen uns darauf, Sie bald wieder begrüßen zu dürfen."
        else:
            short = f"{greet} es tut uns leid, dass Ihre Erfahrung mit {biz} nicht überzeugend war. Bitte wenden Sie sich direkt an unseren Kundenservice, damit wir helfen können."
            med = f"{greet} vielen Dank für Ihren offenen Hinweis zu {biz}. Wir nehmen Ihr Anliegen ernst und möchten den Vorgang direkt mit Ihnen klären — bitte kontaktieren Sie unser Serviceteam."
            det = f"{greet} wir bedauern sehr, dass wir Ihre Erwartungen bei {biz} diesmal nicht erfüllen konnten. Wir prüfen Ihre Rückmeldung intern und bitten Sie, direkt Kontakt mit unserem Kundenservice aufzunehmen, damit wir gemeinsam eine Lösung finden."
    elif target_lang == "pt":
        greet = f"Olá {name_clean}," if name_clean else ("Prezado cliente," if tone == ResponseTone.FORMAL else "Olá,")
        if is_positive:
            short = f"{greet} muito obrigado por compartilhar sua ótima experiência com a {biz}!"
            med = f"{greet} agradecemos de coração por destacar o atendimento da {biz}. Ficamos muito felizes em saber que tudo correu bem."
            det = f"{greet} muito obrigado por dedicar seu tempo para avaliar a {biz}. Compartilharemos seu elogio com toda a equipe e esperamos recebê-lo novamente em breve."
        else:
            short = f"{greet} lamentamos que sua experiência com a {biz} não tenha sido ideal. Entre em contato diretamente com nossa equipe para podermos ajudar."
            med = f"{greet} agradecemos por nos alertar sobre o ocorrido na {biz}. Levamos seu relato a sério e gostaríamos de conversar em privado para resolver a situação da melhor forma."
            det = f"{greet} sentimos muito pelo transtorno descrito em sua avaliação da {biz}. Nossa equipe já está revisando esse ponto internamente e convidamos você a falar diretamente com nosso suporte para acompanharmos o seu caso."
    else:
        # Rich English tone-aware, anti-repetitive variations
        if tone == ResponseTone.FORMAL:
            greet = f"Dear {name_clean}," if name_clean else "Dear Guest,"
            pos_openers = [
                f"{greet} we sincerely appreciate your kind remarks regarding {focus} at {biz}.",
                f"{greet} thank you for taking a moment to share your thoughtful note about {biz}.",
                f"{greet} it is a pleasure to hear that {focus} met your expectations at {biz}.",
            ]
            neg_openers = [
                f"{greet} we regret learning that {focus} fell short of the standard we uphold at {biz}.",
                f"{greet} thank you for bringing {focus} at {biz} to our leadership team's attention.",
                f"{greet} we take your comments regarding {focus} at {biz} seriously.",
            ]
        elif tone == ResponseTone.FRIENDLY:
            greet = f"Hi {name_clean}!" if name_clean else "Hi there!"
            pos_openers = [
                f"{greet} Hearing how much you enjoyed {focus} genuinely made our whole day at {biz}!",
                f"{greet} Thanks so much for shouting out {focus} — we loved having you at {biz}!",
                f"{greet} So glad {focus} hit the mark for you at {biz}!",
            ]
            neg_openers = [
                f"{greet} We're really sorry to hear {focus} wasn't the smooth experience we aim for at {biz}.",
                f"{greet} Thanks for being candid about {focus} — we want to make things right at {biz}.",
                f"{greet} We appreciate you letting us know about {focus} so we can fix it quickly.",
            ]
        elif tone == ResponseTone.EMPATHETIC:
            greet = f"Hi {name_clean}," if name_clean else "Hello,"
            pos_openers = [
                f"{greet} reading how warmly {focus} stood out truly means a lot to everyone at {biz}.",
                f"{greet} we're genuinely grateful you took time to mention {focus} at {biz}.",
                f"{greet} knowing {focus} left such a positive impression brightens our whole team at {biz}.",
            ]
            neg_openers = [
                f"{greet} I completely understand how frustrating {focus} must have felt, and I am truly sorry we let you down at {biz}.",
                f"{greet} hearing about your disappointment with {focus} is not what we ever want for anyone visiting {biz}.",
                f"{greet} we're genuinely sorry for the stress caused by {focus} and appreciate your honesty.",
            ]
        else:  # PROFESSIONAL
            greet = f"Hello {name_clean}," if name_clean else "Hello,"
            pos_openers = [
                f"{greet} we appreciate you highlighting {focus} in your note about {biz}.",
                f"{greet} thank you for recognizing our team's effort around {focus} at {biz}.",
                f"{greet} it is great to hear that {focus} delivered a strong experience at {biz}.",
            ]
            neg_openers = [
                f"{greet} thank you for flagging {focus} at {biz} — this falls below our service standards.",
                f"{greet} we are sorry to hear that {focus} did not meet expectations at {biz}.",
                f"{greet} we appreciate your directness regarding {focus} at {biz} and want to address it promptly.",
            ]

        if is_positive:
            opener = _pick_non_repeating_variant(pos_openers, req.recent_replies, seed)
            short = f"{opener} We look forward to welcoming you back soon."
            med = f"{opener} We will pass your kind words directly to the staff involved and look forward to serving you again."
            det = (
                f"{opener} Knowing that our focus on consistent quality came through during your visit "
                f"is the highest compliment our team can receive. We will share your comments with everyone "
                f"at {biz} and hope to welcome you again soon."
            )
        elif is_neutral:
            opener = _pick_non_repeating_variant(neg_openers, req.recent_replies, seed)
            short = f"{opener} Please {contact} if there is anything we can improve next time."
            med = (
                f"{opener} We're always refining how we serve guests at {biz} and would welcome any "
                f"additional suggestions — feel free to {contact}."
            )
            det = (
                f"{opener} Honest perspectives help our team spot practical ways to elevate every visit "
                f"at {biz}. If you'd like to share more details privately so we can make your next experience "
                f"a 5-star one, please {contact}."
            )
        else:
            category_action = {
                ResponseCategory.DELIVERY_COMPLAINT: "Our fulfillment team is reviewing our dispatch and handoff timing to prevent delays like this.",
                ResponseCategory.PRICING_COMPLAINT: "We are committed to transparent pricing and would like to review the charges privately with you.",
                ResponseCategory.PRODUCT_COMPLAINT: "Our quality team takes item condition seriously and would like to look into a replacement or resolution.",
                ResponseCategory.SERVICE_COMPLAINT: "We are coaching our team internally on responsiveness and guest care so every visit feels seamless.",
                ResponseCategory.UNRESOLVED_ISSUE: "It is clear our follow-up fell short, and a senior manager wants to take ownership of resolving this with you right away.",
            }.get(
                category,
                "Our management team is reviewing what happened internally so we can address the root cause.",
            )
            opener = _pick_non_repeating_variant(neg_openers, req.recent_replies, seed)
            short = f"{opener} Please {contact} so a manager can assist you privately."
            med = f"{opener} {category_action} Please {contact} so we can review the specifics offline and make this right."
            det = (
                f"{opener} {category_action} Because we respect your privacy and never discuss account or "
                f"visit specifics publicly, please {contact} with a convenient time to connect. "
                f"Our leadership team at {biz} is committed to following through promptly."
            )

    # Apply brand words_to_avoid scrubbing
    avoid = req.brand_voice.words_to_avoid
    return ResponseVariants(
        short=_scrub_avoided_words(short, avoid),
        medium=_scrub_avoided_words(med, avoid),
        detailed=_scrub_avoided_words(det, avoid),
    )


class AiResponseStudioEngine:
    """Generates brand-aligned, privacy-checked, non-repetitive responses across languages."""

    def __init__(
        self,
        *,
        mode: str = "dev_adapter",
        api_key: str | None = None,
        model_name: str = "gemini-2.5-flash",
        max_retries: int = 3,
        base_retry_delay_seconds: float = 0.25,
        gemini_caller: Callable[..., Any] | None = None,
    ) -> None:
        if (
            mode == "production"
            and gemini_caller is None
            and (not api_key or api_key.startswith("REPLACE_WITH"))
        ):
            raise ValueError(
                "Production AiResponseStudioEngine requires a valid GEMINI_API_KEY. "
                "Use AI_PROVIDER_MODE=dev_adapter when credentials are unavailable."
            )
        self.mode = "production" if mode == "production" else "dev_adapter"
        self._api_key = api_key or ""
        self.model_name = (
            model_name if self.mode == "production" else "reviewguard-response-dev-v1"
        )
        self._max_retries = max(1, max_retries)
        self._base_retry_delay = base_retry_delay_seconds
        self._gemini_caller = gemini_caller

    async def _invoke_gemini(
        self, *, system_instruction: str, user_prompt: str
    ) -> tuple[GeminiResponseStudioDraft, TokenUsageMetrics]:
        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                if self._gemini_caller is not None:
                    raw_text, p_tok, c_tok = await self._gemini_caller(
                        model=self.model_name,
                        system_instruction=system_instruction,
                        user_prompt=user_prompt,
                    )
                else:
                    from google import genai
                    from google.genai import types

                    client = genai.Client(api_key=self._api_key)
                    response = await client.aio.models.generate_content(
                        model=self.model_name,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            response_mime_type="application/json",
                            response_schema=GeminiResponseStudioDraft,
                            temperature=0.45,
                        ),
                    )
                    raw_text = response.text or "{}"
                    usage = getattr(response, "usage_metadata", None)
                    p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                    c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)

                draft = GeminiResponseStudioDraft.model_validate_json(raw_text)
                if p_tok == 0:
                    p_tok = max(120, len(user_prompt) // 4)
                if c_tok == 0:
                    c_tok = max(120, len(raw_text) // 4)
                return draft, TokenUsageMetrics(
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    total_tokens=p_tok + c_tok,
                    estimated_cost_usd=estimate_token_cost_usd(p_tok, c_tok),
                )
            except Exception as exc:  # noqa: BLE001 - retry transient errors
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(self._base_retry_delay * (2 ** (attempt - 1)))
        raise RuntimeError(
            f"Gemini response generation failed after {self._max_retries} attempt(s): {last_error}"
        ) from last_error

    async def generate(self, req: ResponseGenerationRequest) -> ResponseGenerationResult:
        detected_lang = detect_language(req.review_text)
        if req.language_override and req.language_override.strip().lower() != "auto":
            target_lang = req.language_override.strip().lower()
        elif req.brand_voice.preferred_language.strip().lower() != "auto":
            target_lang = req.brand_voice.preferred_language.strip().lower()
        else:
            target_lang = detected_lang if detected_lang != "unknown" else "en"

        tone = req.tone or req.brand_voice.default_tone
        category = classify_response_category(req.review_text, req.rating)

        if self.mode == "production":
            system_instruction = (
                "You are AI ReviewGuard's Customer Response Studio specialist (IMPACT Enterprise). "
                "Generate three distinct, natural, non-repetitive owner reply variants "
                "(short, medium, detailed) in strict JSON matching GeminiResponseStudioDraft.\n"
                "RULES:\n"
                "- Never disclose private personal data, emails, phone numbers, medical/HIPAA details, "
                "or specific order/account numbers in public replies.\n"
                "- Never argue defensively or admit legal liability.\n"
                "- Strictly avoid every word/phrase listed in words_to_avoid.\n"
                "- Vary opening phrases relative to recent_replies so replies never feel robotic."
            )
            user_prompt = json.dumps(
                {
                    "business_name": req.business_name,
                    "location_name": req.location_name,
                    "reviewer_display_name": req.reviewer_display_name,
                    "rating": req.rating,
                    "review_text": req.review_text,
                    "detected_category": category.value,
                    "tone": tone.value,
                    "target_language": target_lang,
                    "brand_voice": req.brand_voice.model_dump(mode="json"),
                    "recent_replies_to_avoid_repeating": req.recent_replies[:6],
                },
                ensure_ascii=False,
                indent=2,
            )
            gemini_draft, token_usage = await self._invoke_gemini(
                system_instruction=system_instruction,
                user_prompt=user_prompt,
            )
            category = gemini_draft.response_category
            target_lang = gemini_draft.target_language
            variants = ResponseVariants(
                short=_scrub_avoided_words(gemini_draft.short_reply, req.brand_voice.words_to_avoid),
                medium=_scrub_avoided_words(gemini_draft.medium_reply, req.brand_voice.words_to_avoid),
                detailed=_scrub_avoided_words(gemini_draft.detailed_reply, req.brand_voice.words_to_avoid),
            )
            rationale = gemini_draft.rationale
            adapter_mode: Literal["production", "dev_adapter"] = "production"
        else:
            variants = _generate_multilingual_variants(
                req=req,
                category=category,
                tone=tone,
                target_lang=target_lang,
            )
            est_p = max(140, (len(req.review_text) + 380) // 4)
            est_c = max(120, (len(variants.short) + len(variants.medium) + len(variants.detailed)) // 4)
            token_usage = TokenUsageMetrics(
                prompt_tokens=est_p,
                completion_tokens=est_c,
                total_tokens=est_p + est_c,
                estimated_cost_usd=estimate_token_cost_usd(est_p, est_c),
            )
            rationale = (
                f"Tailored {tone.value} {target_lang.upper()} reply variants for {category.value} "
                "aligned with brand voice guidelines and de-duplicated against recent replies."
            )
            adapter_mode = "dev_adapter"

        selected_reply = getattr(variants, req.preferred_length.value)
        privacy_scan = scan_response_privacy_risks(
            selected_reply, words_to_avoid=req.brand_voice.words_to_avoid
        )
        human_intervention = assess_human_intervention(
            review_text=req.review_text,
            rating=req.rating,
            response_category=category,
            privacy_scan=privacy_scan,
        )
        repetition = assess_response_repetition(selected_reply, req.recent_replies)

        return ResponseGenerationResult(
            review_id=req.review_id,
            tenant_id=req.tenant_id,
            response_category=category,
            tone=tone,
            preferred_length=req.preferred_length,
            detected_review_language=detected_lang,
            target_language=target_lang,
            variants=variants,
            selected_reply=selected_reply,
            privacy_scan=privacy_scan,
            human_intervention=human_intervention,
            repetition=repetition,
            rationale=rationale,
            model_name=self.model_name,
            adapter_mode=adapter_mode,
            token_usage=token_usage,
        )
