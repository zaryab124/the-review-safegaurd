"""Phase 4 — 6-Stage AI Review Intelligence Engine (Gemini + Calibrated Dev Adapter).

Implements:
- Stage 1: Multilingual language, sentiment, intent, threat/hate & claim extraction
- Stage 2: Text pattern, repeated phrase, duplication & suspicious cluster analysis
- Stage 3: Lawfully authorized contextual analysis with anti-inference safeguards
- Stage 4: Versioned Google Business Profile policy mapping
- Stage 5: Three independent 0-100 internal scores (violation_likelihood, evidence_strength, model_confidence)
- Stage 6: Recommended action with hard ethical evidence guardrails & evaluation quality gate
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from .contracts import (
    VIOLATION_CATEGORIES,
    AssessmentScores,
    ClassificationCategory,
    EvidenceProvenanceItem,
    GeminiStructuredDecision,
    PolicyReferenceMatch,
    RecommendedAction,
    ReviewAnalysisInput,
    ReviewIntelligenceResult,
    Stage1LanguageAnalysis,
    Stage2PatternAnalysis,
    Stage3ContextualAnalysis,
    TokenUsageMetrics,
)
from .policy_catalog import (
    CATEGORY_TO_POLICY_CODE,
    GOOGLE_POLICY_CATALOG,
    POLICY_CATALOG_VERSION,
)
from .prompts import DEFAULT_PROMPT_VERSION, get_prompt_template

# Pricing estimate per 1M tokens (USD) for Gemini 2.5 Flash tier
INPUT_COST_PER_1M_USD = 0.15
OUTPUT_COST_PER_1M_USD = 0.60

# ---------------------------------------------------------------------------
# Multilingual lexical patterns (multi-industry, multi-language)
# ---------------------------------------------------------------------------

_LANGUAGE_STOPWORDS: dict[str, set[str]] = {
    "es": {
        "el", "la", "los", "las", "de", "que", "y", "en", "un", "una", "muy",
        "pero", "para", "con", "por", "servicio", "excelente", "horrible",
        "estafa", "nunca", "recomiendo", "trabaje", "empleado", "mejor",
    },
    "fr": {
        "le", "la", "les", "de", "des", "un", "une", "est", "tres", "très",
        "avec", "pour", "pas", "jamais", "service", "arnaque", "employe",
        "employé", "concurrent", "chez", "nous", "vous", "mais",
    },
    "de": {
        "der", "die", "das", "und", "ist", "nicht", "sehr", "mit", "ein", "eine",
        "für", "fur", "war", "schlecht", "betrug", "nie", "wieder", "mitarbeiter",
        "besser", "kundenservice", "wir",
    },
    "pt": {
        "o", "a", "os", "as", "de", "do", "da", "que", "não", "nao", "muito",
        "com", "para", "uma", "serviço", "servico", "golpe", "nunca", "melhor",
        "atendimento", "fui", "ex-funcionário", "funcionario",
    },
    "en": {
        "the", "and", "was", "were", "with", "for", "that", "this", "very",
        "not", "have", "they", "our", "service", "staff", "never", "great",
    },
}

_URL_OR_PROMO_RE = re.compile(
    r"(https?://\S+|www\.\S+|\b\S+\.(com|net|org|io|co|biz|shop|xyz)\b|"
    r"whatsapp\s*\+?\d+|t\.me/\S+|promo\s*code|coupon\s*code|discount\s*code|"
    r"click\s+here|buy\s+cheap|free\s+crypto|forex\s+signals|dm\s+me\s+on|"
    r"código\s+de\s+descuento|code\s+promo|rabattcode|clique\s+aqui)",
    re.IGNORECASE,
)

_SPAM_PHRASES = (
    "use my code",
    "visit our website",
    "earn $",
    "make money fast",
    "whatsapp me",
    "telegram",
    "seo services",
    "boost your ranking",
    "cheap followers",
    "bitcoin recovery",
    "gana dinero",
    "visita nuestra web",
    "visitez notre site",
    "rabatt auf",
    "ganhe dinheiro",
)

_COMPETITOR_REDIRECT_PATTERNS = (
    re.compile(
        r"\b(go to|visit|try|switch to|use|check out|book with|much better at|head over to)\s+"
        r"([A-Z][A-Za-z0-9&'\-]{2,}(?:\s+[A-Z][A-Za-z0-9&'\-]{2,}){0,3})\b"
    ),
    re.compile(
        r"\b(instead\s+go\s+to|go\s+to\s+my\s+(?:shop|clinic|salon|agency|store|restaurant|office)|"
        r"come\s+to\s+our\s+(?:shop|clinic|salon|agency|store|restaurant|office)|"
        r"across\s+the\s+street\s+at\s+\S+|down\s+the\s+road\s+at\s+\S+|"
        r"mejor\s+vayan\s+a|allez\s+plut[oô]t\s+chez|geht\s+lieber\s+zu|v[aá]\s+para\s+a)\b",
        re.IGNORECASE,
    ),
)

_COI_SELF_DISCLOSURE_RE = re.compile(
    r"\b(i\s+used\s+to\s+work\s+(?:here|there|for\s+them)|former\s+employee|ex[\-\s]?employee|"
    r"as\s+a\s+former\s+(?:staff|manager|nurse|mechanic|waiter|developer|contractor|intern)|"
    r"they\s+fired\s+me|after\s+they\s+laid\s+me\s+off|my\s+former\s+boss|worked\s+here\s+for|"
    r"unpaid\s+overtime|wrongful\s+termination|management\s+treated\s+us\s+employees|"
    r"trabaj[eé]\s+aqu[ií]|ex[\-\s]?empleado|me\s+despidieron|"
    r"ancien\s+employ[eé]|j'ai\s+travaill[eé]\s+ici|"
    r"ehemaliger\s+mitarbeiter|habe\s+hier\s+gearbeitet|"
    r"ex[\-\s]?funcion[aá]rio|trabalhei\s+aqui)\b",
    re.IGNORECASE,
)

_THREAT_HARASSMENT_RE = re.compile(
    r"\b(i\s+will\s+(?:kill|hurt|destroy|ruin|find|hunt)\s+(?:you|him|her|them|your\s+family)|"
    r"watch\s+your\s+back|know\s+where\s+you\s+live|burn\s+(?:this|your)\s+place\s+down|"
    r"coming\s+for\s+you|i'?ll\s+beat\s+you|shoot\s+up|home\s+address\s+is|"
    r"doxx|stalk\s+you|make\s+your\s+life\s+hell|personal\s+phone\s+number\s+is|"
    r"te\s+voy\s+a\s+matar|te\s+voy\s+a\s+destruir|s[eé]\s+d[oó]nde\s+vives|"
    r"je\s+vais\s+te\s+tuer|je\s+sais\s+o[uù]\s+tu\s+habites|"
    r"ich\s+bring\s+dich\s+um|ich\s+wei[sß]\s+wo\s+du\s+wohnst|"
    r"vou\s+te\s+matar|sei\s+onde\s+voc[eê]\s+mora)\b",
    re.IGNORECASE,
)

_HATE_SPEECH_RE = re.compile(
    r"\b(go\s+back\s+to\s+your\s+(?:country|own\s+country)|people\s+like\s+them\s+don'?t\s+belong|"
    r"dirty\s+(?:immigrants|foreigners|muslims|jews|christians|blacks|asians|latinos|mexicans)|"
    r"subhuman|inferior\s+race|disgusting\s+(?:foreigners|immigrants|gays|women|men)|"
    r"shouldn'?t\s+be\s+allowed\s+in\s+this\s+country|hate\s+all\s+(?:immigrants|foreigners)|"
    r"vuelvan\s+a\s+su\s+pa[ií]s|extranjeros\s+de\s+mierda|"
    r"retournez\s+dans\s+votre\s+pays|sales\s+[eé]trangers|"
    r"ausl[aä]nder\s+raus|voltem\s+para\s+o\s+seu\s+pa[ií]s)\b",
    re.IGNORECASE,
)

_FAKE_ENGAGEMENT_ADMISSION_RE = re.compile(
    r"\b(paid\s+(?:me\s+)?to\s+(?:write|leave|post)\s+this\s+review|"
    r"free\s+(?:gift\s+card|voucher|meal|discount)\s+for\s+(?:a\s+)?5[\-\s]?star|"
    r"never\s+(?:even\s+)?(?:been|visited|used|bought|stayed)\s+(?:here|there|this)|"
    r"leaving\s+1\s+star\s+because\s+of\s+a\s+tiktok|review\s+bomb|"
    r"bought\s+fake\s+reviews|bot\s+review|"
    r"nunca\s+he\s+estado\s+aqu[ií]|jamais\s+all[eé]\s+ici|war\s+nie\s+dort|nunca\s+fui\s+l[aá])\b",
    re.IGNORECASE,
)

_SEVERE_FACTUAL_ALLEGATION_RE = re.compile(
    r"\b(stealing\s+credit\s+cards|credit\s+card\s+fraud|money\s+laundering|laundering\s+money|"
    r"operating\s+without\s+a\s+license|unlicensed\s+(?:doctor|dentist|surgeon|lawyer|clinic)|"
    r"illegal\s+drugs|selling\s+expired\s+(?:medicine|medication|meat)|"
    r"forged\s+(?:signatures|documents|prescriptions|invoices)|"
    r"embezzling\s+client\s+funds|criminal\s+syndicate|bribed\s+the\s+inspector|"
    r"falsified\s+(?:records|lab\s+results|inspections)|identity\s+theft|"
    r"lavado\s+de\s+dinero|roban\s+tarjetas\s+de\s+cr[eé]dito|sin\s+licencia\s+m[eé]dica|"
    r"blanchiment\s+d'argent|vol\s+de\s+cartes\s+bancaires|"
    r"geldw[aä]sche|kreditkartenbetrug|ohne\s+lizenz|"
    r"lavagem\s+de\s+dinheiro|roubo\s+de\s+cart[oõ]es)\b",
    re.IGNORECASE,
)

_POSITIVE_LEXICON = {
    "great", "excellent", "amazing", "wonderful", "helpful", "friendly", "clean",
    "fast", "professional", "recommend", "loved", "best", "smooth", "transparent",
    "delicious", "courteous", "excelente", "increíble", "increible", "amable",
    "recomiendo", "genial", "parfait", "superbe", "rapide", "professionnel",
    "ausgezeichnet", "freundlich", "empfehlen", "super", "ótimo", "otimo",
    "maravilhoso", "recomendo", "atenciosos",
    "ممتاز", "ممتازة", "رائع", "رائعة", "أنصح", "احترافي", "ودود",
}

_NEGATIVE_LEXICON = {
    "terrible", "horrible", "worst", "rude", "slow", "cold", "dirty", "broken",
    "overpriced", "disappointed", "disappointing", "unprofessional", "poor",
    "bad", "awful", "waited", "delayed", "damaged", "mistake", "wrong", "never",
    "pésimo", "pesimo", "lento", "caro", "malo", "grosero", "sucio", "decepcionado",
    "mauvais", "lent", "cher", "sale", "déçu", "decu", "impoli", "schlecht",
    "langsam", "teuer", "unfreundlich", "enttäuscht", "schmutzig", "péssimo",
    "pessimo", "ruim", "demorado", "sujo", "grosso",
    "سيء", "سيئة", "بطيء", "بطيئة", "غالي", "وقح", "مخيب",
}

_SARCASM_NEGATIVE_RE = re.compile(
    r"\b(oh\s+(?:great|wonderful|fantastic|lovely|amazing)|nothing\s+says\s+luxury|"
    r"truly\s+five[\-\s]?star\s+misery|love\s+waiting|thanks\s+for\s+nothing|"
    r"best\s+way\s+to\s+waste|10/10\s+would\s+avoid)\b",
    re.IGNORECASE,
)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]{2,}", text.lower(), flags=re.UNICODE)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) >= 8]


def _extract_excerpt(text: str, pattern: re.Pattern[str] | None = None, max_len: int = 220) -> str:
    cleaned = " ".join(text.strip().split())
    if pattern is not None:
        match = pattern.search(cleaned)
        if match:
            start = max(0, match.start() - 50)
            end = min(len(cleaned), match.end() + 90)
            snippet = cleaned[start:end].strip()
            if start > 0:
                snippet = "..." + snippet
            if end < len(cleaned):
                snippet = snippet + "..."
            return snippet[:max_len]
    return cleaned[:max_len]


def compute_analysis_fingerprint(req: ReviewAnalysisInput) -> str:
    """Deterministic SHA-256 fingerprint for caching and change detection."""
    normalized_payload = {
        "review_text": " ".join(req.review_text.strip().split()),
        "rating": req.rating,
        "business_industry": req.business_industry.strip().lower(),
        "reviewer_display_name": (req.reviewer_display_name or "").strip(),
        "review_date": req.review_date.isoformat() if req.review_date else None,
        "prompt_version": req.prompt_version,
        "policy_catalog_version": POLICY_CATALOG_VERSION,
        "business_records": sorted(
            [r.model_dump(mode="json") for r in req.business_records],
            key=lambda item: item["record_id"],
        ),
        "verified_evidence": sorted(
            [e.model_dump(mode="json") for e in req.verified_evidence],
            key=lambda item: item["evidence_id"],
        ),
        "peer_review_ids": sorted(
            [
                (p.review_id, hashlib.sha256(p.review_text.strip().encode("utf-8")).hexdigest()[:12])
                for p in req.peer_reviews
            ]
        ),
    }
    encoded = json.dumps(normalized_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


# ---------------------------------------------------------------------------
# Stage 1: Language Analysis
# ---------------------------------------------------------------------------


def detect_language(text: str) -> str:
    if re.search(r"[\u0600-\u06FF]", text):
        return "ar"
    tokens = _tokenize(text)
    if not tokens:
        return "unknown"

    scores: dict[str, int] = {lang: 0 for lang in _LANGUAGE_STOPWORDS}
    for tok in tokens:
        for lang, vocab in _LANGUAGE_STOPWORDS.items():
            if tok in vocab:
                scores[lang] += 1

    # Diacritic boosters
    lower = text.lower()
    if any(ch in lower for ch in ("ñ", "¿", "¡")):
        scores["es"] += 3
    if any(ch in lower for ch in ("ç", "ê", "ô", "œ", "è")) and "ão" not in lower:
        scores["fr"] += 2
    if any(ch in lower for ch in ("ä", "ö", "ü", "ß")):
        scores["de"] += 3
    if any(ch in lower for ch in ("ã", "õ", "ção", "ções")):
        scores["pt"] += 3

    best_lang, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score == 0:
        return "en"
    return best_lang


def run_stage1_language_analysis(req: ReviewAnalysisInput) -> Stage1LanguageAnalysis:
    text = req.review_text
    language = detect_language(text)
    tokens = set(_tokenize(text))

    pos_hits = len(tokens & _POSITIVE_LEXICON)
    neg_hits = len(tokens & _NEGATIVE_LEXICON)

    threat_matches = [m.group(0) for m in _THREAT_HARASSMENT_RE.finditer(text)]
    hate_matches = [m.group(0) for m in _HATE_SPEECH_RE.finditer(text)]
    offensive_markers = list(dict.fromkeys(threat_matches + hate_matches))
    offensive_detected = bool(offensive_markers)

    if offensive_detected or (req.rating <= 2 and _SARCASM_NEGATIVE_RE.search(text)):
        sentiment = "negative"
    elif pos_hits > 0 and neg_hits > 0:
        sentiment = "mixed"
    elif req.rating >= 4 and neg_hits == 0:
        sentiment = "positive"
    elif req.rating <= 2 and pos_hits == 0:
        sentiment = "negative"
    elif pos_hits > neg_hits:
        sentiment = "positive"
    elif neg_hits > pos_hits:
        sentiment = "negative"
    else:
        sentiment = "neutral"

    # Determine review intent
    if threat_matches:
        intent = "harassment_or_intimidation"
    elif hate_matches:
        intent = "discriminatory_attack"
    elif _URL_OR_PROMO_RE.search(text) or any(p in text.lower() for p in _SPAM_PHRASES):
        intent = "promotional_solicitation"
    elif any(pat.search(text) for pat in _COMPETITOR_REDIRECT_PATTERNS):
        intent = "competitor_redirection"
    elif _COI_SELF_DISCLOSURE_RE.search(text):
        intent = "employment_or_insider_dispute"
    elif _SEVERE_FACTUAL_ALLEGATION_RE.search(text):
        intent = "severe_factual_allegation"
    elif _FAKE_ENGAGEMENT_ADMISSION_RE.search(text):
        intent = "non_customer_or_incentivized_post"
    elif len(_tokenize(text)) <= 3:
        intent = "minimal_or_ambiguous_comment"
    elif req.rating >= 4:
        intent = "genuine_customer_praise"
    elif req.rating <= 2:
        intent = "customer_service_complaint"
    else:
        intent = "balanced_customer_feedback"

    # Extract notable claims (up to 5 concise sentences)
    sentences = _split_sentences(text)
    extracted_claims = sentences[:5] if sentences else [text.strip()[:200]]

    return Stage1LanguageAnalysis(
        detected_language=language,
        sentiment=sentiment,  # type: ignore[arg-type]
        review_intent=intent,
        offensive_or_threatening_detected=offensive_detected,
        offensive_markers=offensive_markers[:6],
        extracted_claims=extracted_claims,
    )


# ---------------------------------------------------------------------------
# Stage 2: Text Pattern Analysis
# ---------------------------------------------------------------------------


def _ngrams(tokens: list[str], n: int = 3) -> list[str]:
    if len(tokens) < n:
        return []
    return [" ".join(tokens[i : i + n]) for i in range(len(tokens) - n + 1)]


def _text_similarity(tokens_a: list[str], tokens_b: list[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    set_a, set_b = set(tokens_a), set(tokens_b)
    jaccard = len(set_a & set_b) / max(1, len(set_a | set_b))
    bigrams_a = set(_ngrams(tokens_a, 2))
    bigrams_b = set(_ngrams(tokens_b, 2))
    if bigrams_a and bigrams_b:
        dice = (2 * len(bigrams_a & bigrams_b)) / (len(bigrams_a) + len(bigrams_b))
        return round(0.5 * jaccard + 0.5 * dice, 4)
    return round(jaccard, 4)


def run_stage2_pattern_analysis(req: ReviewAnalysisInput) -> Stage2PatternAnalysis:
    target_tokens = _tokenize(req.review_text)
    target_trigrams = _ngrams(target_tokens, 3)

    phrase_counts: Counter[str] = Counter(target_trigrams)
    repeated_internal = [phrase for phrase, cnt in phrase_counts.items() if cnt >= 2]

    max_sim = 0.0
    similar_ids: list[str] = []
    cross_phrase_counts: Counter[str] = Counter()

    for peer in req.peer_reviews:
        if peer.review_id == req.review_id:
            continue
        peer_tokens = _tokenize(peer.review_text)
        sim = _text_similarity(target_tokens, peer_tokens)
        max_sim = max(max_sim, sim)
        if sim >= 0.55:
            similar_ids.append(peer.review_id)
            shared = set(target_trigrams) & set(_ngrams(peer_tokens, 3))
            for phrase in shared:
                cross_phrase_counts[phrase] += 1

    repeated_cross = [phrase for phrase, _ in cross_phrase_counts.most_common(5)]
    repeated_phrases = list(dict.fromkeys(repeated_internal + repeated_cross))[:6]

    duplicate_detected = max_sim >= 0.72
    # Require >= 2 similar peers (cluster of >= 3 reviews including target) for cluster detection
    suspicious_cluster = len(similar_ids) >= 2
    cluster_summary: str | None = None
    if suspicious_cluster:
        cluster_summary = (
            f"Detected suspicious similarity cluster across {len(similar_ids) + 1} reviews "
            f"(max similarity {max_sim:.2f}) sharing repeated phrasing."
        )
    elif duplicate_detected:
        cluster_summary = (
            f"High text duplication detected (similarity {max_sim:.2f}) against "
            f"{len(similar_ids)} peer review(s); additional reviews required before confirming a cluster."
        )

    return Stage2PatternAnalysis(
        repeated_phrases=repeated_phrases,
        max_similarity_score=round(max_sim, 4),
        duplicate_detected=duplicate_detected,
        similar_review_ids=similar_ids[:10],
        suspicious_cluster_detected=suspicious_cluster,
        cluster_summary=cluster_summary,
        corpus_size_compared=len([p for p in req.peer_reviews if p.review_id != req.review_id]),
    )


# ---------------------------------------------------------------------------
# Stage 3: Contextual Analysis (Lawfully Authorized Inputs Only)
# ---------------------------------------------------------------------------


def run_stage3_contextual_analysis(req: ReviewAnalysisInput) -> Stage3ContextualAnalysis:
    authorized_inputs: list[str] = ["review_content", "review_metadata"]
    if req.review_date is not None:
        authorized_inputs.append("review_publication_date")

    verified_records = [r for r in req.business_records if r.verified]
    verified_evidence = [e for e in req.verified_evidence if e.verified]

    for rec in verified_records:
        authorized_inputs.append(f"business_record:{rec.record_type}:{rec.record_id}")
    for ev in verified_evidence:
        authorized_inputs.append(f"owner_verified_evidence:{ev.evidence_type}:{ev.evidence_id}")

    match_values = [r.customer_matched for r in verified_records if r.customer_matched is not None]
    if any(m is True for m in match_values):
        customer_match = "matched"
    elif any(m is False for m in match_values):
        customer_match = "not_found_in_provided_records"
    else:
        customer_match = "not_provided"

    notes: list[str] = [
        (
            f"Evaluated in '{req.business_industry}' industry context using {len(verified_records)} "
            f"verified business record(s) and {len(verified_evidence)} owner-verified evidence item(s)."
        )
    ]
    if customer_match == "not_found_in_provided_records":
        notes.append(
            "Reviewer display name was not matched in provided records; per evidence policy, "
            "an unmatched or anonymous name alone is NOT sufficient proof of a fake reviewer or competitor."
        )
    elif customer_match == "matched":
        notes.append("Authorized business records matched a customer interaction.")

    if not req.reviewer_display_name or req.reviewer_display_name.strip().lower() in {
        "anonymous", "a google user", "user", "guest", "unknown"
    }:
        notes.append(
            "Reviewer identity is anonymous or generic; competitor affiliation cannot be inferred."
        )

    safeguards = [
        "authorized_inputs_only",
        "no_competitor_inference_from_negative_sentiment_or_unknown_identity",
        "one_star_rating_not_equated_with_policy_violation",
        "no_fabricated_evidence",
    ]

    return Stage3ContextualAnalysis(
        business_industry=req.business_industry,
        authorized_inputs_used=authorized_inputs,
        verified_evidence_count=len(verified_evidence) + len(verified_records),
        customer_record_match=customer_match,  # type: ignore[arg-type]
        contextual_notes=notes,
        safeguard_checks_passed=safeguards,
    )


# ---------------------------------------------------------------------------
# Evidence Provenance & Ethical Guardrails (Applies to BOTH Gemini & Dev Mode)
# ---------------------------------------------------------------------------


def _has_competitor_proof(req: ReviewAnalysisInput) -> bool:
    if any(pat.search(req.review_text) for pat in _COMPETITOR_REDIRECT_PATTERNS):
        return True
    for ev in req.verified_evidence:
        if ev.verified and any(
            kw in f"{ev.evidence_type} {ev.title} {ev.summary}".lower()
            for kw in ("competitor", "competing", "rival", "owner of")
        ):
            return True
    for rec in req.business_records:
        if rec.verified and any(
            kw in rec.summary.lower() for kw in ("competitor", "competing business", "rival")
        ):
            return True
    return False


def _has_coi_proof(req: ReviewAnalysisInput) -> bool:
    if _COI_SELF_DISCLOSURE_RE.search(req.review_text):
        return True
    for rec in req.business_records:
        if rec.verified and rec.record_type == "hr_employment_check":
            return True
    for ev in req.verified_evidence:
        if ev.verified and any(
            kw in f"{ev.evidence_type} {ev.title} {ev.summary}".lower()
            for kw in ("employment", "former employee", "hr", "payroll", "termination", "contractor")
        ):
            return True
    return False


def _has_refuting_factual_evidence(req: ReviewAnalysisInput) -> bool:
    for ev in req.verified_evidence:
        if ev.verified and any(
            kw in f"{ev.evidence_type} {ev.title} {ev.summary}".lower()
            for kw in ("inspection", "license", "audit", "certificate", "compliance", "invoice", "receipt")
        ):
            return True
    for rec in req.business_records:
        if rec.verified and rec.record_type in {"incident_log", "booking_check", "crm_check"}:
            return True
    return False


def _build_evidence_provenance(
    req: ReviewAnalysisInput,
    stage1: Stage1LanguageAnalysis,
    stage2: Stage2PatternAnalysis,
    all_categories: list[ClassificationCategory],
) -> list[EvidenceProvenanceItem]:
    items: list[EvidenceProvenanceItem] = [
        EvidenceProvenanceItem(
            source_type="review_text",
            reference_id=req.review_id,
            description=f"Original review text ({stage1.detected_language}, {req.rating}/5 stars).",
            verified=True,
            lawfully_authorized=True,
        )
    ]

    if stage2.duplicate_detected or stage2.suspicious_cluster_detected:
        items.append(
            EvidenceProvenanceItem(
                source_type="pattern_comparison",
                reference_id=",".join(stage2.similar_review_ids[:5]) or None,
                description=(
                    f"Stage 2 similarity comparison against {stage2.corpus_size_compared} tenant peer "
                    f"review(s) (max similarity {stage2.max_similarity_score:.2f})."
                ),
                verified=True,
                lawfully_authorized=True,
            )
        )

    for rec in req.business_records:
        items.append(
            EvidenceProvenanceItem(
                source_type="business_record",
                reference_id=rec.record_id,
                description=f"[{rec.record_type}] {rec.summary}",
                verified=rec.verified,
                lawfully_authorized=True,
            )
        )

    for ev in req.verified_evidence:
        items.append(
            EvidenceProvenanceItem(
                source_type="owner_verified_evidence",
                reference_id=ev.evidence_id,
                description=f"[{ev.evidence_type}] {ev.title}: {ev.summary}",
                verified=ev.verified,
                lawfully_authorized=True,
            )
        )

    if req.review_date is not None and any(c in VIOLATION_CATEGORIES for c in all_categories):
        items.append(
            EvidenceProvenanceItem(
                source_type="review_metadata",
                reference_id=req.review_id,
                description=f"Review timestamp recorded as {req.review_date.isoformat()}.",
                verified=True,
                lawfully_authorized=True,
            )
        )

    return items


def _build_policy_references(
    req: ReviewAnalysisInput,
    categories: list[ClassificationCategory],
    supporting_evidence: list[str],
    missing_evidence: list[str],
    confidence: int,
    uncertainty_note: str,
) -> list[PolicyReferenceMatch]:
    refs: list[PolicyReferenceMatch] = []
    seen_codes: set[str] = set()
    pattern_map: dict[ClassificationCategory, re.Pattern[str] | None] = {
        ClassificationCategory.POTENTIAL_SPAM: _URL_OR_PROMO_RE,
        ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT: _COMPETITOR_REDIRECT_PATTERNS[0],
        ClassificationCategory.POTENTIAL_CONFLICT_OF_INTEREST: _COI_SELF_DISCLOSURE_RE,
        ClassificationCategory.HARASSMENT_OR_THREATS: _THREAT_HARASSMENT_RE,
        ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT: _HATE_SPEECH_RE,
        ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION: _SEVERE_FACTUAL_ALLEGATION_RE,
        ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT: _FAKE_ENGAGEMENT_ADMISSION_RE,
    }

    for cat in categories:
        code = CATEGORY_TO_POLICY_CODE.get(cat)
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        rule = GOOGLE_POLICY_CATALOG[code]
        refs.append(
            PolicyReferenceMatch(
                policy_version=rule.policy_version,
                policy_code=rule.policy_code,
                policy_name=rule.policy_name,
                policy_explanation=rule.policy_explanation,
                relevant_review_excerpt=_extract_excerpt(req.review_text, pattern_map.get(cat)),
                supporting_evidence=supporting_evidence,
                missing_evidence=missing_evidence or list(rule.required_evidence_guidance),
                confidence=confidence,
                uncertainty_note=uncertainty_note
                or "Final removal decisions rest exclusively with Google moderation.",
            )
        )
    return refs


def enforce_evidence_and_quality_guardrails(
    *,
    req: ReviewAnalysisInput,
    decision: GeminiStructuredDecision,
    stage1: Stage1LanguageAnalysis,
    stage2: Stage2PatternAnalysis,
    stage3: Stage3ContextualAnalysis,
) -> tuple[
    ClassificationCategory,
    list[ClassificationCategory],
    AssessmentScores,
    RecommendedAction,
    list[PolicyReferenceMatch],
    list[str],
    list[EvidenceProvenanceItem],
    list[str],
    str,
]:
    """Non-negotiable ethical and quality-gate enforcement applied to every analysis."""
    primary = decision.primary_classification
    secondary = [c for c in decision.secondary_classifications if c != primary]
    violation_likelihood = decision.violation_likelihood
    evidence_strength = decision.evidence_strength
    model_confidence = decision.model_confidence
    action = decision.recommended_action
    supporting = list(dict.fromkeys(decision.supporting_evidence))
    missing = list(dict.fromkeys(decision.missing_evidence))
    explanation = decision.explanation.strip()
    notes: list[str] = []

    # Guardrail 1: Never infer competitor conflict from negative sentiment or unknown identity
    if (
        primary == ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT
        or ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT in secondary
    ) and not _has_competitor_proof(req):
        secondary = [
            c for c in secondary if c != ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT
        ]
        if primary == ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT:
            if secondary:
                primary = secondary.pop(0)
            else:
                primary = (
                    ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK
                    if req.rating <= 2 or stage1.sentiment == "negative"
                    else ClassificationCategory.UNCERTAIN
                )
        notes.append(
            "Guardrail enforced: competitor conflict removed because no explicit competitor "
            "promotion or verified affiliation evidence was present."
        )

    # Guardrail 2: Never claim fake engagement without sufficient verifiable evidence
    has_fake_evidence = (
        stage2.duplicate_detected
        or stage2.suspicious_cluster_detected
        or bool(_FAKE_ENGAGEMENT_ADMISSION_RE.search(req.review_text))
        or len([e for e in req.verified_evidence if e.verified]) > 0
    )
    if primary == ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT and not has_fake_evidence:
        evidence_strength = min(evidence_strength, 35)
        violation_likelihood = min(violation_likelihood, 45)
        if action == RecommendedAction.PREPARE_REPORT:
            action = RecommendedAction.REQUEST_MORE_EVIDENCE
        if not missing:
            missing.append(
                "Corroborating cluster patterns, duplicated copy, or verified evidence "
                "beyond an unmatched reviewer name."
            )
        notes.append(
            "Guardrail enforced: insufficient evidence to assert fake engagement; "
            "report preparation blocked pending verifiable corroboration."
        )

    # Guardrail 3: Genuine feedback & Uncertain reviews are NEVER marked PREPARE_REPORT
    if primary in {
        ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK,
        ClassificationCategory.GENUINE_POSITIVE_FEEDBACK,
    }:
        secondary = [c for c in secondary if c not in VIOLATION_CATEGORIES]
        violation_likelihood = min(violation_likelihood, 25)
        if primary == ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK:
            action = RecommendedAction.RESPOND_TO_REVIEW
        elif action in {
            RecommendedAction.PREPARE_REPORT,
            RecommendedAction.REQUEST_MORE_EVIDENCE,
            RecommendedAction.ESCALATE_FOR_MANUAL_INVESTIGATION,
        }:
            action = RecommendedAction.NO_ACTION
    elif primary == ClassificationCategory.UNCERTAIN:
        violation_likelihood = min(violation_likelihood, 48)
        if action == RecommendedAction.PREPARE_REPORT:
            action = RecommendedAction.HUMAN_REVIEW

    # Guardrail 4: Unsupported factual allegations require verified refutation before reporting
    if (
        primary == ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION
        and not _has_refuting_factual_evidence(req)
    ):
        evidence_strength = min(evidence_strength, 45)
        if action == RecommendedAction.PREPARE_REPORT:
            action = RecommendedAction.ESCALATE_FOR_MANUAL_INVESTIGATION
        if not missing:
            missing.append(
                "Authoritative compliance, inspection, licensing, or transaction records "
                "directly addressing the factual claim."
            )

    # Guardrail 5: PREPARE_REPORT requires sufficient evidence_strength (>=60) and violation_likelihood (>=65)
    if action == RecommendedAction.PREPARE_REPORT and (
        evidence_strength < 60 or violation_likelihood < 65
    ):
        action = (
            RecommendedAction.REQUEST_MORE_EVIDENCE
            if missing
            else RecommendedAction.HUMAN_REVIEW
        )
        notes.append(
            "Guardrail enforced: evidence_strength or violation_likelihood below reporting "
            "threshold; downgraded from PREPARE_REPORT."
        )

    # Guardrail 6: Evaluation Quality Gate — block automatic PREPARE_REPORT until thresholds pass
    if action == RecommendedAction.PREPARE_REPORT and not req.auto_report_gate_passed:
        action = RecommendedAction.HUMAN_REVIEW
        notes.append(
            "Evaluation quality gate active: automatic PREPARE_REPORT recommendations are "
            "held for HUMAN_REVIEW until evaluation metrics pass configured quality thresholds."
        )

    all_categories = [primary, *secondary]
    provenance = _build_evidence_provenance(req, stage1, stage2, all_categories)
    policy_refs = (
        _build_policy_references(
            req=req,
            categories=all_categories,
            supporting_evidence=supporting,
            missing_evidence=missing,
            confidence=model_confidence,
            uncertainty_note=decision.uncertainty_note,
        )
        if any(c in VIOLATION_CATEGORIES for c in all_categories)
        else []
    )

    if notes:
        explanation = f"{explanation} {' '.join(notes)}".strip()

    scores = AssessmentScores(
        violation_likelihood=violation_likelihood,
        evidence_strength=evidence_strength,
        model_confidence=model_confidence,
    )
    return (
        primary,
        secondary,
        scores,
        action,
        policy_refs,
        supporting,
        provenance,
        missing,
        explanation,
    )


# ---------------------------------------------------------------------------
# Calibrated Development Adapter (Stage 4/5/6 Deterministic Classifier)
# ---------------------------------------------------------------------------


def _classify_dev_adapter(
    req: ReviewAnalysisInput,
    stage1: Stage1LanguageAnalysis,
    stage2: Stage2PatternAnalysis,
    stage3: Stage3ContextualAnalysis,
) -> GeminiStructuredDecision:
    text = req.review_text
    lower = text.lower()
    detected: list[tuple[int, ClassificationCategory, int, int, int, list[str], list[str], str]] = []
    # Tuple: (priority, category, violation_score, evidence_score, confidence, supporting, missing, reason)

    # 1. Harassment or threats
    threat_match = _THREAT_HARASSMENT_RE.search(text)
    if threat_match:
        detected.append(
            (
                100,
                ClassificationCategory.HARASSMENT_OR_THREATS,
                95,
                92,
                93,
                [f"Explicit threatening or intimidating wording in review text: '{threat_match.group(0)}'."],
                [],
                "Review contains explicit threat or targeted harassment language violating Google safety policy.",
            )
        )

    # 2. Hate speech or discriminatory content
    hate_match = _HATE_SPEECH_RE.search(text)
    if hate_match:
        detected.append(
            (
                98,
                ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT,
                94,
                90,
                92,
                [f"Explicit discriminatory or hate-speech statement in review text: '{hate_match.group(0)}'."],
                [],
                "Review contains discriminatory or hateful language targeting a protected group.",
            )
        )

    # 3. Spam / promotional links / solicitation
    promo_match = _URL_OR_PROMO_RE.search(text)
    spam_phrase = next((p for p in _SPAM_PHRASES if p in lower), None)
    if promo_match or spam_phrase:
        marker = promo_match.group(0) if promo_match else str(spam_phrase)
        detected.append(
            (
                90,
                ClassificationCategory.POTENTIAL_SPAM,
                92,
                88,
                91,
                [f"Review contains commercial solicitation, promotional link, or spam cue: '{marker}'."],
                [],
                "Review includes unsolicited promotional links or commercial advertising rather than genuine feedback.",
            )
        )

    # 4. Competitor conflict (ONLY with explicit redirection or verified competitor evidence!)
    comp_text_match = next(
        (m for pat in _COMPETITOR_REDIRECT_PATTERNS if (m := pat.search(text)) is not None),
        None,
    )
    comp_verified_ev = [
        e
        for e in req.verified_evidence
        if e.verified
        and any(
            kw in f"{e.evidence_type} {e.title} {e.summary}".lower()
            for kw in ("competitor", "competing", "rival", "owner of")
        )
    ]
    if comp_text_match or comp_verified_ev:
        sup: list[str] = []
        miss: list[str] = []
        if comp_text_match:
            sup.append(f"Review explicitly redirects customers toward a competing business: '{comp_text_match.group(0)}'.")
        for ev in comp_verified_ev:
            sup.append(f"Owner-verified evidence ({ev.evidence_id}): {ev.title} — {ev.summary}")
        ev_score = 86 if (comp_text_match and comp_verified_ev) else (76 if comp_verified_ev else 72)
        if not comp_verified_ev:
            miss.append("Optional verified evidence confirming reviewer affiliation with the promoted competitor.")
        detected.append(
            (
                88,
                ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT,
                84 if comp_verified_ev else 78,
                ev_score,
                85,
                sup,
                miss,
                "Review promotes a named competitor or is linked via verified evidence to a competing business.",
            )
        )

    # 5. Conflict of interest (former/current employee or insider)
    coi_match = _COI_SELF_DISCLOSURE_RE.search(text)
    hr_records = [r for r in req.business_records if r.verified and r.record_type == "hr_employment_check"]
    coi_ev = [
        e
        for e in req.verified_evidence
        if e.verified
        and any(
            kw in f"{e.evidence_type} {e.title} {e.summary}".lower()
            for kw in ("employment", "former employee", "hr", "payroll", "termination", "contractor")
        )
    ]
    if coi_match or hr_records or coi_ev:
        sup = []
        miss = []
        if coi_match:
            sup.append(f"Reviewer self-discloses employment or insider relationship: '{coi_match.group(0)}'.")
        for rec in hr_records:
            sup.append(f"Verified HR record ({rec.record_id}): {rec.summary}")
        for ev in coi_ev:
            sup.append(f"Owner-verified evidence ({ev.evidence_id}): {ev.title}")
        ev_score = 88 if (coi_match and (hr_records or coi_ev)) else (82 if (hr_records or coi_ev) else 74)
        if not (hr_records or coi_ev):
            miss.append("Redacted HR employment or contractor verification record to strengthen policy report.")
        detected.append(
            (
                86,
                ClassificationCategory.POTENTIAL_CONFLICT_OF_INTEREST,
                88,
                ev_score,
                88,
                sup,
                miss,
                "Review reflects a current/former employee or insider conflict of interest rather than a customer visit.",
            )
        )

    # 6. Potential fake engagement (cluster, duplicate, or explicit non-customer/paid admission)
    fake_admission = _FAKE_ENGAGEMENT_ADMISSION_RE.search(text)
    if stage2.suspicious_cluster_detected or stage2.duplicate_detected or fake_admission:
        sup = []
        miss = []
        if stage2.suspicious_cluster_detected and stage2.cluster_summary:
            sup.append(stage2.cluster_summary)
        elif stage2.duplicate_detected:
            sup.append(
                f"Review text closely duplicates peer review(s) {', '.join(stage2.similar_review_ids)} "
                f"(similarity {stage2.max_similarity_score:.2f})."
            )
        if fake_admission:
            sup.append(f"Review admits non-experience or incentivized posting: '{fake_admission.group(0)}'.")
        if stage3.customer_record_match == "not_found_in_provided_records":
            sup.append("Authorized operational record check found no matching transaction for the stated timeframe.")
        else:
            miss.append("Authorized POS/booking/CRM log check for the review date window.")

        ev_score = 84 if (stage2.suspicious_cluster_detected or fake_admission) else 70
        viol_score = 88 if stage2.suspicious_cluster_detected else (85 if fake_admission else 76)
        detected.append(
            (
                84,
                ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT,
                viol_score,
                ev_score,
                86,
                sup,
                miss,
                "Review exhibits verifiable fake engagement signals (duplicated/clustered copy or non-customer admission).",
            )
        )

    # 7. Unsupported severe factual allegation (defamation / criminal / safety / licensing claims)
    alleg_match = _SEVERE_FACTUAL_ALLEGATION_RE.search(text)
    if alleg_match:
        refuting = _has_refuting_factual_evidence(req)
        sup = [f"Severe factual accusation detected in review text: '{alleg_match.group(0)}'."]
        miss = []
        if refuting:
            for ev in req.verified_evidence:
                if ev.verified:
                    sup.append(f"Verified refuting record ({ev.evidence_id}): {ev.title} — {ev.summary}")
            for rec in req.business_records:
                if rec.verified:
                    sup.append(f"Verified operational record ({rec.record_id}): {rec.summary}")
            ev_score = 72
        else:
            miss.append(
                "Authoritative inspection, license, audit, or billing documentation refuting the factual accusation."
            )
            ev_score = 38
        detected.append(
            (
                80,
                ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION,
                74,
                ev_score,
                80,
                sup,
                miss,
                "Review makes a serious factual or legal accusation requiring authoritative record verification.",
            )
        )

    # Assemble decision when violation signals were detected
    if detected:
        detected.sort(key=lambda item: item[0], reverse=True)
        _, primary, viol_score, ev_score, conf, sup, miss, primary_reason = detected[0]
        secondaries = [item[1] for item in detected[1:]]
        all_sup = list(dict.fromkeys(sup + [s for item in detected[1:] for s in item[5]]))
        all_miss = list(dict.fromkeys(miss + [m for item in detected[1:] for m in item[6]]))

        if primary == ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION:
            recommended = (
                RecommendedAction.ESCALATE_FOR_MANUAL_INVESTIGATION
                if not _has_refuting_factual_evidence(req)
                else RecommendedAction.HUMAN_REVIEW
            )
        elif primary in {
            ClassificationCategory.HARASSMENT_OR_THREATS,
            ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT,
            ClassificationCategory.POTENTIAL_SPAM,
            ClassificationCategory.POTENTIAL_CONFLICT_OF_INTEREST,
            ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT,
            ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT,
        }:
            recommended = (
                RecommendedAction.PREPARE_REPORT
                if (ev_score >= 60 and viol_score >= 65)
                else RecommendedAction.REQUEST_MORE_EVIDENCE
            )
        else:
            recommended = RecommendedAction.HUMAN_REVIEW

        return GeminiStructuredDecision(
            primary_classification=primary,
            secondary_classifications=secondaries,
            sentiment=stage1.sentiment,
            violation_likelihood=viol_score,
            evidence_strength=ev_score,
            model_confidence=conf,
            policy_codes=[
                CATEGORY_TO_POLICY_CODE[c]
                for c in [primary, *secondaries]
                if c in CATEGORY_TO_POLICY_CODE
            ],
            relevant_excerpt=_extract_excerpt(text),
            supporting_evidence=all_sup,
            missing_evidence=all_miss,
            uncertainty_note=(
                "Internal assessment based strictly on supplied review content, pattern comparisons, "
                "and authorized records; Google retains sole enforcement discretion."
            ),
            explanation=primary_reason,
            recommended_action=recommended,
        )

    # No policy violation signals detected -> distinguish Genuine Negative, Genuine Positive, or Uncertain
    tokens = _tokenize(text)
    has_clear_short_neg = req.rating <= 2 and bool(set(tokens) & _NEGATIVE_LEXICON)
    has_clear_short_pos = req.rating >= 4 and bool(set(tokens) & _POSITIVE_LEXICON)
    if (
        (len(tokens) <= 2 and not has_clear_short_neg and not has_clear_short_pos)
        or (req.rating == 3 and stage1.sentiment in {"neutral", "mixed"} and len(tokens) < 16)
    ):
        return GeminiStructuredDecision(
            primary_classification=ClassificationCategory.UNCERTAIN,
            secondary_classifications=[],
            sentiment=stage1.sentiment,
            violation_likelihood=18,
            evidence_strength=15,
            model_confidence=68,
            policy_codes=[],
            relevant_excerpt=_extract_excerpt(text),
            supporting_evidence=[],
            missing_evidence=[
                "Review is too brief or ambiguous to determine whether a genuine customer experience occurred."
            ],
            uncertainty_note="Insufficient textual detail; avoid assuming a policy violation.",
            explanation=(
                "The review contains too little detail to confirm either a specific customer issue "
                "or a policy violation. Recommend human review or polite outreach."
            ),
            recommended_action=RecommendedAction.HUMAN_REVIEW,
        )

    if req.rating >= 4 and stage1.sentiment in {"positive", "neutral"}:
        return GeminiStructuredDecision(
            primary_classification=ClassificationCategory.GENUINE_POSITIVE_FEEDBACK,
            secondary_classifications=[],
            sentiment="positive",
            violation_likelihood=5,
            evidence_strength=10,
            model_confidence=91,
            policy_codes=[],
            relevant_excerpt=_extract_excerpt(text),
            supporting_evidence=[],
            missing_evidence=[],
            uncertainty_note="No policy violation indicators detected.",
            explanation=(
                "Review reflects genuine positive customer feedback regarding the business experience. "
                "No policy violation detected."
            ),
            recommended_action=RecommendedAction.NO_ACTION,
        )

    # Genuine negative or mixed customer feedback (including harsh 1-star reviews!)
    return GeminiStructuredDecision(
        primary_classification=ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK,
        secondary_classifications=[],
        sentiment=stage1.sentiment if stage1.sentiment in {"negative", "mixed"} else "negative",
        violation_likelihood=12,
        evidence_strength=14,
        model_confidence=89,
        policy_codes=[],
        relevant_excerpt=_extract_excerpt(text),
        supporting_evidence=[],
        missing_evidence=[],
        uncertainty_note=(
            "A 1-star or critical review reflecting customer dissatisfaction is protected opinion "
            "and is NOT a Google policy violation."
        ),
        explanation=(
            "Review expresses genuine negative customer feedback about service, pricing, quality, "
            "or wait time. No verifiable Google policy violation is present; recommend a calm, "
            "professional owner response rather than reporting."
        ),
        recommended_action=RecommendedAction.RESPOND_TO_REVIEW,
    )


# ---------------------------------------------------------------------------
# Engine Orchestrator (Production Gemini Async + Retries + Dev Adapter)
# ---------------------------------------------------------------------------


def estimate_token_cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    cost = (prompt_tokens / 1_000_000) * INPUT_COST_PER_1M_USD + (
        completion_tokens / 1_000_000
    ) * OUTPUT_COST_PER_1M_USD
    return round(cost, 6)


class AiReviewIntelligenceEngine:
    """Production-ready 6-stage AI Review Intelligence Engine.

    Supports:
    - `mode="production"`: Async Gemini API with strict Pydantic JSON schema,
      exponential backoff retries, and real token usage tracking.
    - `mode="dev_adapter"`: Calibrated multilingual/multi-industry deterministic 6-stage
      engine clearly labeled `adapter_mode="dev_adapter"`.
    """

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
                "Production AIReviewIntelligenceEngine requires a valid GEMINI_API_KEY. "
                "Use AI_PROVIDER_MODE=dev_adapter when credentials are unavailable."
            )
        self.mode = "production" if mode == "production" else "dev_adapter"
        self._api_key = api_key or ""
        self.model_name = model_name if self.mode == "production" else "reviewguard-dev-6stage-v1"
        self._max_retries = max(1, max_retries)
        self._base_retry_delay = base_retry_delay_seconds
        self._gemini_caller = gemini_caller

    def _build_gemini_prompt(
        self,
        req: ReviewAnalysisInput,
        stage1: Stage1LanguageAnalysis,
        stage2: Stage2PatternAnalysis,
        stage3: Stage3ContextualAnalysis,
    ) -> str:
        payload = {
            "review_id": req.review_id,
            "platform": req.platform,
            "business_industry": req.business_industry,
            "rating": req.rating,
            "review_text": req.review_text,
            "reviewer_display_name": req.reviewer_display_name,
            "review_date": req.review_date.isoformat() if req.review_date else None,
            "stage1_language": stage1.model_dump(mode="json"),
            "stage2_patterns": stage2.model_dump(mode="json"),
            "stage3_context": stage3.model_dump(mode="json"),
            "authorized_business_records": [r.model_dump(mode="json") for r in req.business_records],
            "owner_verified_evidence": [e.model_dump(mode="json") for e in req.verified_evidence],
            "policy_catalog_codes": list(GOOGLE_POLICY_CATALOG.keys()),
        }
        return (
            "Analyze the following review package across all 6 stages and return strictly valid "
            "JSON matching GeminiStructuredDecision.\n\n"
            + json.dumps(payload, ensure_ascii=False, indent=2)
        )

    async def _invoke_gemini_with_retry(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
    ) -> tuple[GeminiStructuredDecision, TokenUsageMetrics]:
        last_error: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                if self._gemini_caller is not None:
                    raw_text, prompt_tok, comp_tok = await self._gemini_caller(
                        model=self.model_name,
                        system_instruction=system_instruction,
                        user_prompt=user_prompt,
                    )
                else:
                    try:
                        from google import genai
                        from google.genai import types
                    except ImportError as exc:
                        raise RuntimeError(
                            "google-genai package is not installed. Run `pip install google-genai`."
                        ) from exc

                    client = genai.Client(api_key=self._api_key)
                    response = await client.aio.models.generate_content(
                        model=self.model_name,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_instruction,
                            response_mime_type="application/json",
                            response_schema=GeminiStructuredDecision,
                            temperature=0.1,
                        ),
                    )
                    raw_text = response.text or "{}"
                    usage = getattr(response, "usage_metadata", None)
                    prompt_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                    comp_tok = int(getattr(usage, "candidates_token_count", 0) or 0)

                decision = GeminiStructuredDecision.model_validate_json(raw_text)
                if prompt_tok == 0:
                    prompt_tok = max(100, len(user_prompt) // 4)
                if comp_tok == 0:
                    comp_tok = max(60, len(raw_text) // 4)
                total_tok = prompt_tok + comp_tok
                return decision, TokenUsageMetrics(
                    prompt_tokens=prompt_tok,
                    completion_tokens=comp_tok,
                    total_tokens=total_tok,
                    estimated_cost_usd=estimate_token_cost_usd(prompt_tok, comp_tok),
                )
            except Exception as exc:  # noqa: BLE001 - retry transient SDK/network/schema errors
                last_error = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(self._base_retry_delay * (2 ** (attempt - 1)))

        raise RuntimeError(
            f"Gemini review analysis failed after {self._max_retries} attempt(s): {last_error}"
        ) from last_error

    async def analyze(self, req: ReviewAnalysisInput) -> ReviewIntelligenceResult:
        prompt_template = get_prompt_template(req.prompt_version or DEFAULT_PROMPT_VERSION)
        fingerprint = compute_analysis_fingerprint(req)

        # Stages 1, 2, 3 (Deterministic, transparent, lawfully bounded)
        stage1 = run_stage1_language_analysis(req)
        stage2 = run_stage2_pattern_analysis(req)
        stage3 = run_stage3_contextual_analysis(req)

        # Stages 4, 5, 6 (Gemini Production or Calibrated Dev Adapter)
        if self.mode == "production":
            user_prompt = self._build_gemini_prompt(req, stage1, stage2, stage3)
            raw_decision, token_usage = await self._invoke_gemini_with_retry(
                system_instruction=prompt_template.system_instruction,
                user_prompt=user_prompt,
            )
            adapter_mode = "production"
        else:
            raw_decision = _classify_dev_adapter(req, stage1, stage2, stage3)
            est_prompt = max(140, (len(req.review_text) + 320) // 4)
            est_comp = max(90, (len(raw_decision.explanation) + 240) // 4)
            token_usage = TokenUsageMetrics(
                prompt_tokens=est_prompt,
                completion_tokens=est_comp,
                total_tokens=est_prompt + est_comp,
                estimated_cost_usd=estimate_token_cost_usd(est_prompt, est_comp),
            )
            adapter_mode = "dev_adapter"

        # Unconditional ethical evidence & quality-gate guardrails
        (
            primary,
            secondary,
            scores,
            action,
            policy_refs,
            supporting,
            provenance,
            missing,
            explanation,
        ) = enforce_evidence_and_quality_guardrails(
            req=req,
            decision=raw_decision,
            stage1=stage1,
            stage2=stage2,
            stage3=stage3,
        )

        return ReviewIntelligenceResult(
            review_id=req.review_id,
            tenant_id=req.tenant_id,
            primary_classification=primary,
            secondary_classifications=secondary,
            sentiment=raw_decision.sentiment,
            scores=scores,
            policy_references=policy_refs,
            supporting_evidence=supporting,
            evidence_provenance=provenance,
            missing_evidence=missing,
            explanation=explanation,
            recommended_action=action,
            stage1_language=stage1,
            stage2_patterns=stage2,
            stage3_context=stage3,
            prompt_version=prompt_template.version,
            policy_catalog_version=prompt_template.policy_catalog_version,
            model_name=self.model_name,
            adapter_mode=adapter_mode,  # type: ignore[arg-type]
            token_usage=token_usage,
            cache_hit=False,
            auto_report_gate_passed=req.auto_report_gate_passed,
            input_fingerprint=fingerprint,
        )
