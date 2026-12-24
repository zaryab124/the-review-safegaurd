"""Interactive Phase 6 AI Response Studio Preview Store connected to GBP Preview Store."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from statistics import median
from typing import Any
from uuid import UUID, uuid4

from ai_intelligence import (
    AiResponseStudioEngine,
    BrandVoiceConfig,
    ResponseCategory,
    ResponseGenerationRequest,
    ResponseLength,
    ResponseTone,
    assess_human_intervention,
    assess_response_repetition,
    scan_response_privacy_risks,
)
from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError, ResourceNotFoundError

DEMO_TENANT_ID = UUID("00000000-0000-0000-0000-00000000d601")


class ResponseStudioInteractivePreviewStore:
    def __init__(self) -> None:
        settings = get_settings()
        self._engine = AiResponseStudioEngine(
            mode=settings.ai_provider_mode,
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
        )
        self._brand_voice = BrandVoiceConfig(
            brand_personality="Warm, transparent, solutions-first hospitality & care team.",
            preferred_language="auto",
            communication_style="Specific, empathetic, never defensive, and privacy-safe.",
            default_tone=ResponseTone.PROFESSIONAL,
            words_to_avoid=["unfortunately", "policy dictates", "calm down", "your fault"],
            customer_service_guidelines=(
                "Reference specific details from the customer's visit, never disclose private "
                "personal/billing/medical details publicly, and invite offline resolution."
            ),
            support_contact_instruction="email care@northstar-demo.example or call our guest desk",
        )
        self._reviews: dict[str, dict[str, Any]] = {}
        self._responses: dict[str, dict[str, Any]] = {}
        self._initialized = False

    async def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        now = datetime.now(UTC)

        seeded_reviews = [
            {
                "review_id": "rev-6001",
                "google_review_id": "g-rev-6001",
                "google_location_id": "locations/44019283",
                "business_name": "Northstar Dental & Care (Demo)",
                "location_name": "Northstar — Downtown Austin",
                "reviewer_display_name": "Hannah T.",
                "star_rating": 5,
                "sentiment": "positive",
                "review_text": (
                    "The hygienist explained every step clearly, the clinic was spotless, "
                    "and check-in was smooth and on time. Truly friendly staff!"
                ),
                "published_at": (now - timedelta(days=3, hours=4)).isoformat(),
                "owner_reply_text": (
                    "Hi Hannah, thank you for highlighting how smooth your check-in was and "
                    "recognizing our hygienist's thorough care at Northstar Dental & Care. "
                    "We look forward to seeing you at your next visit!"
                ),
                "owner_reply_updated_at": (now - timedelta(days=3, hours=1)).isoformat(),
            },
            {
                "review_id": "rev-6002",
                "google_review_id": "g-rev-6002",
                "google_location_id": "locations/44019283",
                "business_name": "Northstar Dental & Care (Demo)",
                "location_name": "Northstar — Downtown Austin",
                "reviewer_display_name": "Marcus L.",
                "star_rating": 2,
                "sentiment": "negative",
                "review_text": (
                    "Our invoice had an unexpected lab fee that nobody mentioned up front, "
                    "and billing felt overpriced compared to the quote."
                ),
                "published_at": (now - timedelta(days=2, hours=5)).isoformat(),
                "owner_reply_text": None,
                "owner_reply_updated_at": None,
            },
            {
                "review_id": "rev-6003",
                "google_review_id": "g-rev-6003",
                "google_location_id": "locations/44019991",
                "business_name": "Harbor Express Retail (Demo)",
                "location_name": "Harbor Express — Waterfront",
                "reviewer_display_name": "Sofía R.",
                "star_rating": 1,
                "sentiment": "negative",
                "review_text": (
                    "El envío llegó con tres días de retraso y el paquete venía dañado. "
                    "Llamé dos veces y todavía sigo sin respuesta de atención al cliente."
                ),
                "published_at": (now - timedelta(days=1, hours=8)).isoformat(),
                "owner_reply_text": None,
                "owner_reply_updated_at": None,
            },
            {
                "review_id": "rev-6004",
                "google_review_id": "g-rev-6004",
                "google_location_id": "locations/44019283",
                "business_name": "Northstar Dental & Care (Demo)",
                "location_name": "Northstar — Downtown Austin",
                "reviewer_display_name": "Daniel W.",
                "star_rating": 1,
                "sentiment": "negative",
                "review_text": (
                    "I am contacting my attorney and filing a formal legal complaint over "
                    "what happened during my billing dispute and alleged fraud."
                ),
                "published_at": (now - timedelta(hours=14)).isoformat(),
                "owner_reply_text": None,
                "owner_reply_updated_at": None,
            },
            {
                "review_id": "rev-6005",
                "google_review_id": "g-rev-6005",
                "google_location_id": "locations/44019991",
                "business_name": "Harbor Express Retail (Demo)",
                "location_name": "Harbor Express — Waterfront",
                "reviewer_display_name": "Camille D.",
                "star_rating": 5,
                "sentiment": "positive",
                "review_text": (
                    "Service rapide et équipe très professionnelle, commande parfaite dès le lendemain."
                ),
                "published_at": (now - timedelta(days=1, hours=2)).isoformat(),
                "owner_reply_text": (
                    "Bonjour Camille, merci beaucoup pour votre retour positif sur la rapidité "
                    "de notre service chez Harbor Express !"
                ),
                "owner_reply_updated_at": (now - timedelta(days=1)).isoformat(),
            },
        ]
        for rev in seeded_reviews:
            self._reviews[rev["review_id"]] = rev

        # Seed initial AI drafts for the 3 unanswered reviews so the Response Studio is rich immediately
        for rid, tone in (
            ("rev-6002", ResponseTone.EMPATHETIC),
            ("rev-6003", ResponseTone.EMPATHETIC),
            ("rev-6004", ResponseTone.FORMAL),
        ):
            await self.generate_for_review(
                review_id=rid,
                tone=tone,
                preferred_length=ResponseLength.MEDIUM,
                language_override=None,
            )

    def _recent_reply_texts(self, exclude_id: str | None = None) -> list[str]:
        texts = [
            r["owner_reply_text"]
            for r in self._reviews.values()
            if r.get("owner_reply_text")
        ]
        for resp in self._responses.values():
            if resp["id"] != exclude_id:
                texts.append(resp.get("published_body") or resp["draft_body"])
        return texts[:12]

    def _compute_analytics(self) -> dict[str, Any]:
        reviews = list(self._reviews.values())
        total = len(reviews)
        answered = [r for r in reviews if r.get("owner_reply_text")]
        unanswered = [r for r in reviews if not r.get("owner_reply_text")]
        rate_pct = round((len(answered) / total) * 100.0, 1) if total > 0 else 0.0

        hours_list: list[float] = []
        sentiment_dist: dict[str, int] = {"positive": 0, "neutral": 0, "negative": 0}
        buckets: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"reviews_received": 0, "responses_published": 0, "hours": []}
        )
        for rev in reviews:
            pub_dt = datetime.fromisoformat(rev["published_at"])
            day_key = pub_dt.strftime("%Y-%m-%d")
            buckets[day_key]["reviews_received"] += 1
            if rev.get("owner_reply_text"):
                buckets[day_key]["responses_published"] += 1
                sent = rev.get("sentiment", "neutral")
                sentiment_dist[sent] = sentiment_dist.get(sent, 0) + 1
                if rev.get("owner_reply_updated_at"):
                    rep_dt = datetime.fromisoformat(rev["owner_reply_updated_at"])
                    delta = max(0.0, round((rep_dt - pub_dt).total_seconds() / 3600.0, 2))
                    hours_list.append(delta)
                    buckets[day_key]["hours"].append(delta)

        tone_dist: dict[str, int] = {t.value: 0 for t in ResponseTone}
        cat_dist: dict[str, int] = {c.value: 0 for c in ResponseCategory}
        sensitive_held = 0
        privacy_flagged = 0
        for resp in self._responses.values():
            if resp["tone"] in tone_dist:
                tone_dist[resp["tone"]] += 1
            if resp["response_category"] in cat_dist:
                cat_dist[resp["response_category"]] += 1
            if resp["requires_human_intervention"] and resp["status"] != "published":
                sensitive_held += 1
            if resp["privacy_risk_detected"]:
                privacy_flagged += 1

        perf = []
        for day in sorted(buckets.keys()):
            b = buckets[day]
            perf.append(
                {
                    "period": day,
                    "reviews_received": b["reviews_received"],
                    "responses_published": b["responses_published"],
                    "response_rate_pct": round(
                        (b["responses_published"] / b["reviews_received"]) * 100.0, 1
                    ),
                    "avg_response_time_hours": (
                        round(sum(b["hours"]) / len(b["hours"]), 2) if b["hours"] else None
                    ),
                }
            )

        return {
            "total_reviews": total,
            "answered_reviews": len(answered),
            "unanswered_reviews": len(unanswered),
            "response_rate_pct": rate_pct,
            "avg_response_time_hours": (
                round(sum(hours_list) / len(hours_list), 2) if hours_list else None
            ),
            "median_response_time_hours": (
                round(float(median(hours_list)), 2) if hours_list else None
            ),
            "response_sentiment": sentiment_dist,
            "tone_breakdown": tone_dist,
            "category_breakdown": cat_dist,
            "sensitive_held_for_human_approval": sensitive_held,
            "privacy_risks_flagged": privacy_flagged,
            "performance_over_time": perf,
            "oldest_unanswered_reviews": [
                {
                    "review_id": r["review_id"],
                    "reviewer_display_name": r["reviewer_display_name"],
                    "star_rating": r["star_rating"],
                    "sentiment": r["sentiment"],
                    "published_at": r["published_at"],
                    "excerpt": r["review_text"][:140],
                }
                for r in unanswered[:5]
            ],
        }

    async def get_state(self) -> dict[str, Any]:
        await self._ensure_initialized()
        responses = sorted(
            self._responses.values(), key=lambda x: x["updated_at"], reverse=True
        )
        return {
            "demo_data": True,
            "adapter_mode": self._engine.mode,
            "model_name": self._engine.model_name,
            "response_categories": [c.value for c in ResponseCategory],
            "tones": [t.value for t in ResponseTone],
            "brand_voice": self._brand_voice.model_dump(mode="json"),
            "analytics": self._compute_analytics(),
            "reviews": list(self._reviews.values()),
            "responses": responses,
        }

    async def update_brand_voice(self, config: BrandVoiceConfig) -> dict[str, Any]:
        await self._ensure_initialized()
        self._brand_voice = config
        return self._brand_voice.model_dump(mode="json")

    async def generate_for_review(
        self,
        *,
        review_id: str,
        tone: ResponseTone | None = None,
        preferred_length: ResponseLength = ResponseLength.MEDIUM,
        language_override: str | None = None,
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        rev = self._reviews.get(review_id)
        if rev is None:
            raise ResourceNotFoundError("Review", review_id)

        req = ResponseGenerationRequest(
            tenant_id=DEMO_TENANT_ID,
            review_id=review_id,
            business_name=rev["business_name"],
            location_name=rev["location_name"],
            reviewer_display_name=rev["reviewer_display_name"],
            rating=rev["star_rating"],
            review_text=rev["review_text"],
            tone=tone,
            preferred_length=preferred_length,
            language_override=language_override,
            brand_voice=self._brand_voice,
            recent_replies=self._recent_reply_texts(),
        )
        gen = await self._engine.generate(req)
        now_iso = datetime.now(UTC).isoformat()
        resp_id = f"rsp-{uuid4().hex[:6]}"
        item = {
            "id": resp_id,
            "review_id": review_id,
            "location_name": rev["location_name"],
            "google_review_id": rev["google_review_id"],
            "google_location_id": rev["google_location_id"],
            "reviewer_display_name": rev["reviewer_display_name"],
            "star_rating": rev["star_rating"],
            "review_sentiment": rev["sentiment"],
            "original_review_text": rev["review_text"],
            "response_category": gen.response_category.value,
            "tone": gen.tone.value,
            "selected_length": gen.preferred_length.value,
            "language_code": gen.target_language,
            "variants": gen.variants.model_dump(mode="json"),
            "draft_body": gen.selected_reply,
            "draft_version": 1,
            "published_body": None,
            "status": "draft",
            "requires_human_intervention": gen.human_intervention.requires_human_intervention,
            "sensitivity_flags": gen.human_intervention.sensitivity_flags,
            "intervention_reasons": gen.human_intervention.reasons,
            "human_reviewed_sensitive": False,
            "privacy_risk_detected": gen.privacy_scan.privacy_risk_detected,
            "privacy_findings": [f.model_dump(mode="json") for f in gen.privacy_scan.findings],
            "avoided_words_found": gen.privacy_scan.avoided_words_found,
            "uniqueness_score": gen.repetition.uniqueness_score,
            "google_reply_synced": False,
            "google_moderation_status": None,
            "model_name": gen.model_name,
            "adapter_mode": gen.adapter_mode,
            "approved_at": None,
            "published_at": None,
            "created_at": now_iso,
            "updated_at": now_iso,
            "history": [
                {
                    "id": f"rh-{uuid4().hex[:6]}",
                    "event_type": "draft_generated",
                    "draft_version": 1,
                    "note": (
                        f"Generated {gen.tone.value} {gen.target_language.upper()} "
                        f"variants ({gen.response_category.value})."
                    ),
                    "created_at": now_iso,
                }
            ],
        }
        self._responses[resp_id] = item
        return item

    async def edit_draft(
        self,
        response_id: str,
        *,
        draft_body: str | None = None,
        selected_length: ResponseLength | None = None,
        tone: ResponseTone | None = None,
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        item = self._responses.get(response_id)
        if item is None:
            raise ResourceNotFoundError("ReviewResponse", response_id)
        if item["status"] == "published":
            raise AppError(
                code="RESPONSE_ALREADY_PUBLISHED",
                message="Published responses cannot be edited directly.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if selected_length is not None:
            item["selected_length"] = selected_length.value
            if draft_body is None:
                draft_body = item["variants"][selected_length.value]
        if tone is not None:
            item["tone"] = tone.value
        if draft_body is not None:
            item["draft_body"] = draft_body.strip()

        privacy = scan_response_privacy_risks(
            item["draft_body"], words_to_avoid=self._brand_voice.words_to_avoid
        )
        intervention = assess_human_intervention(
            review_text=item["original_review_text"],
            rating=item["star_rating"],
            response_category=ResponseCategory(item["response_category"]),
            privacy_scan=privacy,
        )
        rep = assess_response_repetition(
            item["draft_body"], self._recent_reply_texts(exclude_id=response_id)
        )

        item["privacy_risk_detected"] = privacy.privacy_risk_detected
        item["privacy_findings"] = [f.model_dump(mode="json") for f in privacy.findings]
        item["avoided_words_found"] = privacy.avoided_words_found
        item["requires_human_intervention"] = intervention.requires_human_intervention
        item["sensitivity_flags"] = intervention.sensitivity_flags
        item["intervention_reasons"] = intervention.reasons
        item["uniqueness_score"] = rep.uniqueness_score
        item["draft_version"] += 1
        if item["status"] == "approved":
            item["status"] = "draft"
            item["approved_at"] = None
            item["human_reviewed_sensitive"] = False

        now_iso = datetime.now(UTC).isoformat()
        item["updated_at"] = now_iso
        item["history"].append(
            {
                "id": f"rh-{uuid4().hex[:6]}",
                "event_type": "draft_edited",
                "draft_version": item["draft_version"],
                "note": f"Edited draft to v{item['draft_version']} (uniqueness {rep.uniqueness_score}/100).",
                "created_at": now_iso,
            }
        )
        return item

    async def approve(
        self, response_id: str, *, human_reviewed_sensitive: bool = False
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        item = self._responses.get(response_id)
        if item is None:
            raise ResourceNotFoundError("ReviewResponse", response_id)
        privacy = scan_response_privacy_risks(
            item["draft_body"], words_to_avoid=self._brand_voice.words_to_avoid
        )
        if privacy.has_blocking_high_risk:
            raise AppError(
                code="PRIVACY_RISK_BLOCKED",
                message="Remove personal, medical, or account privacy disclosures before approving.",
                status_code=status.HTTP_400_BAD_REQUEST,
                details={"findings": [f.model_dump(mode="json") for f in privacy.findings]},
            )
        if item["requires_human_intervention"] and not human_reviewed_sensitive:
            raise AppError(
                code="SENSITIVE_REVIEW_CONFIRMATION_REQUIRED",
                message="Confirm manual human review of this sensitive complaint before approving.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        now_iso = datetime.now(UTC).isoformat()
        item["status"] = "approved"
        item["approved_at"] = now_iso
        item["updated_at"] = now_iso
        item["human_reviewed_sensitive"] = True
        item["history"].append(
            {
                "id": f"rh-{uuid4().hex[:6]}",
                "event_type": "response_approved",
                "draft_version": item["draft_version"],
                "note": "Owner reviewed privacy scan and approved reply for Google publication.",
                "created_at": now_iso,
            }
        )
        return item

    async def publish_to_google(self, response_id: str) -> dict[str, Any]:
        await self._ensure_initialized()
        item = self._responses.get(response_id)
        if item is None:
            raise ResourceNotFoundError("ReviewResponse", response_id)
        if item["status"] != "approved":
            raise AppError(
                code="HUMAN_APPROVAL_REQUIRED",
                message="Approve the response before publishing to Google Business Profile.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        privacy = scan_response_privacy_risks(
            item["draft_body"], words_to_avoid=self._brand_voice.words_to_avoid
        )
        if privacy.has_blocking_high_risk:
            raise AppError(
                code="PRIVACY_RISK_BLOCKED",
                message="High-severity privacy risk detected; redact before publishing.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        now_iso = datetime.now(UTC).isoformat()
        item["status"] = "published"
        item["published_body"] = item["draft_body"]
        item["published_at"] = now_iso
        item["updated_at"] = now_iso
        item["google_reply_synced"] = True
        item["google_moderation_status"] = "PUBLISHED_PREVIEW_ADAPTER"

        rev = self._reviews.get(item["review_id"])
        if rev is not None:
            rev["owner_reply_text"] = item["published_body"]
            rev["owner_reply_updated_at"] = now_iso

        item["history"].append(
            {
                "id": f"rh-{uuid4().hex[:6]}",
                "event_type": "published_to_google",
                "draft_version": item["draft_version"],
                "note": "Published approved owner reply through GBP Reviews API adapter.",
                "created_at": now_iso,
            }
        )
        return item


@lru_cache
def get_response_studio_preview_store() -> ResponseStudioInteractivePreviewStore:
    return ResponseStudioInteractivePreviewStore()
