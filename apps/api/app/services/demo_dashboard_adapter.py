"""Explicitly labeled Demo Data Adapter for Phase 1 UI/UX dashboards.

All payloads returned by this module carry `meta.is_demo_data = True` and
`meta.data_source = "demo_adapter"`. No fake third-party API calls are made;
production database queries will replace this adapter behind the same typed
contracts in subsequent phases.
"""
from __future__ import annotations

import math
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

DEMO_NOTICE = (
    "Demo dataset active (Phase 1 UI/UX adapter). Metrics and sample reviews are "
    "illustrative fixtures until live platform connectors and database records are synced."
)


def _meta() -> dict[str, Any]:
    return {
        "is_demo_data": True,
        "data_source": "demo_adapter",
        "notice": DEMO_NOTICE,
        "generated_at": datetime.now(UTC).isoformat(),
    }


def _seed_locations() -> list[dict[str, Any]]:
    return [
        {
            "id": "loc-austin-hq",
            "name": "Meridian Clinic — Austin Downtown",
            "city": "Austin",
            "region": "TX",
            "total_reviews": 418,
            "average_rating": 4.6,
            "flagged_reviews": 11,
            "open_reports": 4,
            "response_rate": 94,
            "sync_status": "dev_adapter",
        },
        {
            "id": "loc-dallas-north",
            "name": "Meridian Clinic — Dallas North",
            "city": "Dallas",
            "region": "TX",
            "total_reviews": 326,
            "average_rating": 4.4,
            "flagged_reviews": 9,
            "open_reports": 3,
            "response_rate": 89,
            "sync_status": "dev_adapter",
        },
        {
            "id": "loc-houston-med",
            "name": "Meridian Clinic — Houston Medical Center",
            "city": "Houston",
            "region": "TX",
            "total_reviews": 295,
            "average_rating": 4.1,
            "flagged_reviews": 14,
            "open_reports": 5,
            "response_rate": 81,
            "sync_status": "attention",
        },
        {
            "id": "loc-denver-west",
            "name": "Meridian Wellness — Denver Cherry Creek",
            "city": "Denver",
            "region": "CO",
            "total_reviews": 244,
            "average_rating": 4.7,
            "flagged_reviews": 4,
            "open_reports": 1,
            "response_rate": 96,
            "sync_status": "dev_adapter",
        },
        {
            "id": "loc-phoenix-scottsdale",
            "name": "Meridian Wellness — Scottsdale",
            "city": "Scottsdale",
            "region": "AZ",
            "total_reviews": 199,
            "average_rating": 4.3,
            "flagged_reviews": 6,
            "open_reports": 2,
            "response_rate": 86,
            "sync_status": "dev_adapter",
        },
    ]


def _seed_reviews() -> list[dict[str, Any]]:
    return [
        {
            "id": "rev-9001",
            "reviewer_name": "Jordan K. (Unverified)",
            "reviewer_profile_note": "Account created 48h ago • 1 review total",
            "rating": 1,
            "content": (
                "Do not waste your time here! Go to FastCare Clinic across the street instead, "
                "use promo code FAST50 on fastcare-promo.example for half off."
            ),
            "platform": "google_business_profile",
            "location_id": "loc-houston-med",
            "location_name": "Meridian Clinic — Houston Medical Center",
            "published_at": "2026-12-22T18:40:00Z",
            "sentiment": "negative",
            "ai_classification": "spam_or_fake_content",
            "evidence_status": "verified",
            "review_status": "awaiting_approval",
            "ai_findings": {
                "suspicion_score": 0.94,
                "confidence": 0.92,
                "severity": "critical",
                "primary_category": "spam_or_fake_content",
                "secondary_categories": ["conflict_of_interest"],
                "summary": (
                    "Review explicitly redirects customers to a named competitor with an "
                    "external promotional link and coupon code, strongly indicating commercial spam."
                ),
                "signals": [
                    "Contains promotional URL and discount code targeting a competing business",
                    "No matching patient intake record within 90 days",
                    "Account history shows single post within 48 hours of creation",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-101",
                    "title": "Captured review body & timestamp screenshot",
                    "evidence_type": "screenshot",
                    "status": "verified",
                    "summary": "Archived full review text showing external URL and competitor promo code.",
                    "captured_at": "2026-12-22T19:02:00Z",
                },
                {
                    "id": "ev-102",
                    "title": "CRM appointment cross-check attestation",
                    "evidence_type": "operational_log",
                    "status": "verified",
                    "summary": "Front desk manager confirmed zero matching bookings in Q4.",
                    "captured_at": "2026-12-22T19:15:00Z",
                },
            ],
            "policy_references": [
                {
                    "code": "GBP-SPAM-01",
                    "platform": "google_business_profile",
                    "title": "Spam and Fake Content — Promotional Links",
                    "excerpt": (
                        "Reviews should not be used for advertising, promotional links, "
                        "or commercial solicitation for competing businesses."
                    ),
                }
            ],
            "recommended_next_steps": [
                "Approve prepared policy-violation dossier in Reporting Center",
                "Submit legitimate flag via Google Business Profile moderation portal",
                "Avoid posting defensive public replies containing patient data",
            ],
            "suggested_response": (
                "Thank you for your feedback. We take every review seriously, though we have "
                "no record of a visit matching this account. Please contact our patient relations "
                "team directly if you visited our Houston location."
            ),
        },
        {
            "id": "rev-9002",
            "reviewer_name": "Marcus Vance",
            "reviewer_profile_note": "Former contractor (HR match)",
            "rating": 1,
            "content": (
                "Management refused to renew my staffing contract last month so I am warning "
                "everyone not to support this clinic. Terrible leadership!"
            ),
            "platform": "google_business_profile",
            "location_id": "loc-austin-hq",
            "location_name": "Meridian Clinic — Austin Downtown",
            "published_at": "2026-12-21T14:22:00Z",
            "sentiment": "negative",
            "ai_classification": "conflict_of_interest",
            "evidence_status": "verified",
            "review_status": "under_review",
            "ai_findings": {
                "suspicion_score": 0.91,
                "confidence": 0.95,
                "severity": "high",
                "primary_category": "conflict_of_interest",
                "secondary_categories": ["off_topic"],
                "summary": (
                    "Author explicitly states an employment/contract dispute rather than a "
                    "genuine customer experience, directly matching conflict-of-interest criteria."
                ),
                "signals": [
                    "Self-disclosed former contractor/employment relationship in review text",
                    "Zero description of patient care or customer service experience",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-201",
                    "title": "Redacted HR vendor termination confirmation",
                    "evidence_type": "internal_attestation",
                    "status": "verified",
                    "summary": "Confirms author worked as staffing contractor ending Nov 2026.",
                    "captured_at": "2026-12-21T16:10:00Z",
                }
            ],
            "policy_references": [
                {
                    "code": "GBP-COI-02",
                    "platform": "google_business_profile",
                    "title": "Conflict of Interest — Current or Former Employees",
                    "excerpt": (
                        "Posting negative content about a current or former employer to settle "
                        "employment grievances is prohibited."
                    ),
                }
            ],
            "recommended_next_steps": [
                "Monitor submitted platform moderation ticket #GBP-44812",
                "Keep HR documentation strictly internal — never mention employment in public reply",
            ],
            "suggested_response": (
                "We strive to maintain a respectful environment for our patients and partners. "
                "For administrative inquiries, please reach out to our corporate office directly."
            ),
        },
        {
            "id": "rev-9003",
            "reviewer_name": "Elena Rostova",
            "reviewer_profile_note": "Local Guide • 42 reviews",
            "rating": 5,
            "content": (
                "Check-in took under three minutes and Dr. Patel explained every step clearly. "
                "Cleanest clinic lobby in Austin."
            ),
            "platform": "google_business_profile",
            "location_id": "loc-austin-hq",
            "location_name": "Meridian Clinic — Austin Downtown",
            "published_at": "2026-12-21T11:05:00Z",
            "sentiment": "positive",
            "ai_classification": "none_detected",
            "evidence_status": "none",
            "review_status": "resolved",
            "ai_findings": {
                "suspicion_score": 0.04,
                "confidence": 0.98,
                "severity": "low",
                "primary_category": "none_detected",
                "secondary_categories": [],
                "summary": "Authentic positive customer experience with specific visit details.",
                "signals": ["Established reviewer history", "Specific operational praise"],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [],
            "policy_references": [],
            "recommended_next_steps": [
                "Send warm appreciation reply via Response Studio",
                "Share positive mention with Austin clinic staff",
            ],
            "suggested_response": (
                "Thank you so much for sharing your visit experience, Elena! We will gladly "
                "pass along your kind words to Dr. Patel and our Austin front-desk team."
            ),
        },
        {
            "id": "rev-9004",
            "reviewer_name": "AnonGuest882",
            "reviewer_profile_note": "Part of 4-review cluster in 18 minutes",
            "rating": 1,
            "content": (
                "The parking garage downtown raised rates by $5 and city construction blocked "
                "Congress Ave. Ridiculous city planning!"
            ),
            "platform": "yelp",
            "location_id": "loc-austin-hq",
            "location_name": "Meridian Clinic — Austin Downtown",
            "published_at": "2026-12-20T21:14:00Z",
            "sentiment": "negative",
            "ai_classification": "off_topic",
            "evidence_status": "collecting",
            "review_status": "investigating",
            "ai_findings": {
                "suspicion_score": 0.78,
                "confidence": 0.86,
                "severity": "medium",
                "primary_category": "off_topic",
                "secondary_categories": [],
                "summary": (
                    "Comment complains solely about municipal parking garage rates and street "
                    "construction unrelated to the business's services."
                ),
                "signals": [
                    "No interaction with business staff or services described",
                    "Focuses entirely on third-party municipal infrastructure",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-401",
                    "title": "Lease boundary map confirming city-operated garage",
                    "evidence_type": "document",
                    "status": "pending",
                    "summary": "Awaiting property manager confirmation that garage is municipal.",
                    "captured_at": "2026-12-21T08:30:00Z",
                }
            ],
            "policy_references": [
                {
                    "code": "YELP-REL-01",
                    "platform": "yelp",
                    "title": "Relevance — Firsthand Consumer Experience",
                    "excerpt": (
                        "Reviews must reflect a direct consumer experience with the business "
                        "rather than unrelated political, social, or municipal commentary."
                    ),
                }
            ],
            "recommended_next_steps": [
                "Finish attaching municipal garage ownership confirmation",
                "Escalate dossier to Reporting Center for compliance approval",
            ],
            "suggested_response": (
                "We understand downtown construction can be frustrating. While the public "
                "garage is operated by the city, we validate parking at our reception desk "
                "for all visitors—feel free to ask our team on your next visit."
            ),
        },
        {
            "id": "rev-9005",
            "reviewer_name": "Devon S.",
            "reviewer_profile_note": "Verified Trustpilot reviewer",
            "rating": 2,
            "content": (
                "Wait time was 45 minutes past my scheduled slot. Nurse was very kind once "
                "called back, but scheduling needs serious improvement."
            ),
            "platform": "trustpilot",
            "location_id": "loc-dallas-north",
            "location_name": "Meridian Clinic — Dallas North",
            "published_at": "2026-12-20T16:45:00Z",
            "sentiment": "negative",
            "ai_classification": "none_detected",
            "evidence_status": "none",
            "review_status": "monitoring",
            "ai_findings": {
                "suspicion_score": 0.08,
                "confidence": 0.96,
                "severity": "low",
                "primary_category": "none_detected",
                "secondary_categories": [],
                "summary": (
                    "Legitimate operational feedback regarding appointment wait time. "
                    "Do NOT flag for removal; route to customer service response workflow."
                ),
                "signals": [
                    "Specific, balanced feedback noting both delay and courteous staff",
                    "No policy violation criteria triggered",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [],
            "policy_references": [],
            "recommended_next_steps": [
                "Respond empathetically in Response Studio acknowledging the delay",
                "Log operational ticket for Dallas North afternoon scheduling buffer",
            ],
            "suggested_response": (
                "Thank you for bringing this to our attention, Devon. A 45-minute wait falls "
                "short of our standard, and we are reviewing afternoon scheduling at our Dallas "
                "North clinic. We appreciate your kind note about our nursing staff."
            ),
        },
        {
            "id": "rev-9006",
            "reviewer_name": "R. Morales",
            "reviewer_profile_note": "Posted full personal phone & home address of staff member",
            "rating": 1,
            "content": (
                "Receptionist Sarah M. (home phone 555-019-8821, lives on Oak Ridge) refused "
                "to waive my late fee. Call her yourself!"
            ),
            "platform": "google_business_profile",
            "location_id": "loc-dallas-north",
            "location_name": "Meridian Clinic — Dallas North",
            "published_at": "2026-12-20T09:12:00Z",
            "sentiment": "negative",
            "ai_classification": "personal_information",
            "evidence_status": "verified",
            "review_status": "awaiting_approval",
            "ai_findings": {
                "suspicion_score": 0.97,
                "confidence": 0.97,
                "severity": "critical",
                "primary_category": "personal_information",
                "secondary_categories": ["harassment_or_hate_speech"],
                "summary": (
                    "High-priority doxxing and privacy violation: exposes private contact "
                    "information of an individual staff member and encourages harassment."
                ),
                "signals": [
                    "Contains personal phone number and residential street identifier",
                    "Direct call-to-action encouraging harassment of an employee",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-601",
                    "title": "Timestamped privacy-violation capture",
                    "evidence_type": "screenshot",
                    "status": "verified",
                    "summary": "Preserved full text with PII masked in internal report copy.",
                    "captured_at": "2026-12-20T09:20:00Z",
                }
            ],
            "policy_references": [
                {
                    "code": "GBP-PII-01",
                    "platform": "google_business_profile",
                    "title": "Personal Information & Harassment",
                    "excerpt": (
                        "Content that exposes private personal information (phone numbers, "
                        "addresses) or encourages harassment of individuals is strictly prohibited."
                    ),
                }
            ],
            "recommended_next_steps": [
                "Expedite approval and submit urgent privacy takedown request",
                "Notify location operations lead to support affected employee",
            ],
            "suggested_response": (
                "We are committed to protecting the safety and privacy of our team and visitors. "
                "Please contact our central billing office directly to discuss account policies."
            ),
        },
        {
            "id": "rev-9007",
            "reviewer_name": "Priya Nair",
            "reviewer_profile_note": "Verified patient visit",
            "rating": 5,
            "content": (
                "Booking online was effortless and my lab results arrived the same afternoon. "
                "Highly recommend Cherry Creek."
            ),
            "platform": "google_business_profile",
            "location_id": "loc-denver-west",
            "location_name": "Meridian Wellness — Denver Cherry Creek",
            "published_at": "2026-12-19T19:30:00Z",
            "sentiment": "positive",
            "ai_classification": "none_detected",
            "evidence_status": "none",
            "review_status": "resolved",
            "ai_findings": {
                "suspicion_score": 0.03,
                "confidence": 0.99,
                "severity": "low",
                "primary_category": "none_detected",
                "secondary_categories": [],
                "summary": "Genuine positive patient review with concrete service touchpoints.",
                "signals": ["Natural phrasing", "Matches location service catalog"],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [],
            "policy_references": [],
            "recommended_next_steps": ["Publish appreciation response"],
            "suggested_response": (
                "Thank you for the wonderful review, Priya! We are glad online booking and "
                "same-day lab turnaround made your visit smooth."
            ),
        },
        {
            "id": "rev-9008",
            "reviewer_name": "CryptoDeals_2026",
            "reviewer_profile_note": "Posted identical copy across 14 businesses",
            "rating": 1,
            "content": (
                "Scam! Recover lost crypto funds instantly by messaging @FastRecoverBot on Telegram."
            ),
            "platform": "facebook",
            "location_id": "loc-houston-med",
            "location_name": "Meridian Clinic — Houston Medical Center",
            "published_at": "2026-12-19T12:18:00Z",
            "sentiment": "negative",
            "ai_classification": "spam_or_fake_content",
            "evidence_status": "verified",
            "review_status": "report_drafted",
            "ai_findings": {
                "suspicion_score": 0.99,
                "confidence": 0.99,
                "severity": "critical",
                "primary_category": "spam_or_fake_content",
                "secondary_categories": ["off_topic"],
                "summary": "Automated phishing/crypto-recovery spam completely unrelated to healthcare.",
                "signals": [
                    "Known Telegram recovery bot scam template",
                    "Zero relevance to clinic services",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-801",
                    "title": "Cross-page spam pattern log",
                    "evidence_type": "pattern_log",
                    "status": "verified",
                    "summary": "Identical text observed across multiple unrelated business pages.",
                    "captured_at": "2026-12-19T12:30:00Z",
                }
            ],
            "policy_references": [
                {
                    "code": "META-SPAM-04",
                    "platform": "facebook",
                    "title": "Community Standards — Spam & Deceptive Links",
                    "excerpt": "Unsolicited commercial spam and fraudulent recovery solicitations are removed.",
                }
            ],
            "recommended_next_steps": [
                "Move drafted dossier to approval queue",
                "Report spam account via Meta Page Moderation tools",
            ],
            "suggested_response": "No public reply recommended for obvious bot spam.",
        },
        {
            "id": "rev-9009",
            "reviewer_name": "Hannah Lindqvist",
            "reviewer_profile_note": "Repeat patient • 9 reviews",
            "rating": 4,
            "content": (
                "Great clinicians and thorough follow-up notes. Signage from the main avenue "
                "could be slightly larger for first-time visitors."
            ),
            "platform": "google_business_profile",
            "location_id": "loc-phoenix-scottsdale",
            "location_name": "Meridian Wellness — Scottsdale",
            "published_at": "2026-12-18T17:04:00Z",
            "sentiment": "positive",
            "ai_classification": "none_detected",
            "evidence_status": "none",
            "review_status": "new",
            "ai_findings": {
                "suspicion_score": 0.05,
                "confidence": 0.97,
                "severity": "low",
                "primary_category": "none_detected",
                "secondary_categories": [],
                "summary": "Constructive 4-star customer review with actionable wayfinding feedback.",
                "signals": ["Authentic constructive suggestion"],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [],
            "policy_references": [],
            "recommended_next_steps": [
                "Reply thanking reviewer and share signage note with Scottsdale facilities",
            ],
            "suggested_response": (
                "Thank you for your thoughtful feedback, Hannah! We are glad you felt well "
                "cared for and have shared your helpful signage note with our Scottsdale team."
            ),
        },
        {
            "id": "rev-9010",
            "reviewer_name": "Dr. Gregory Vance (Unverified)",
            "reviewer_profile_note": "Uses clinic medical director's name",
            "rating": 1,
            "content": (
                "I am the medical director here and I'm telling patients our equipment isn't "
                "calibrated. Go elsewhere."
            ),
            "platform": "trustpilot",
            "location_id": "loc-houston-med",
            "location_name": "Meridian Clinic — Houston Medical Center",
            "published_at": "2026-12-18T08:50:00Z",
            "sentiment": "negative",
            "ai_classification": "impersonation",
            "evidence_status": "collecting",
            "review_status": "investigating",
            "ai_findings": {
                "suspicion_score": 0.93,
                "confidence": 0.90,
                "severity": "critical",
                "primary_category": "impersonation",
                "secondary_categories": ["spam_or_fake_content"],
                "summary": (
                    "Author impersonates a named executive/medical director to make damaging "
                    "false claims about clinical calibration."
                ),
                "signals": [
                    "Claims executive authority under an unverified Trustpilot account",
                    "Identity mismatch confirmed by internal directory",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-1001",
                    "title": "Signed identity affidavit from Medical Director",
                    "evidence_type": "affidavit",
                    "status": "pending",
                    "summary": "Compliance legal team collecting signed non-authorship statement.",
                    "captured_at": "2026-12-18T11:20:00Z",
                }
            ],
            "policy_references": [
                {
                    "code": "TP-IMP-03",
                    "platform": "trustpilot",
                    "title": "Impersonation & Defamatory Misrepresentation",
                    "excerpt": "Accounts misrepresenting affiliation with or impersonating staff violate guidelines.",
                }
            ],
            "recommended_next_steps": [
                "Complete signed non-authorship attestation",
                "Submit formal Trustpilot whistleblower/impersonation report",
            ],
            "suggested_response": (
                "This post does not come from our medical leadership. All diagnostic equipment "
                "at Meridian Clinic undergoes accredited calibration audits."
            ),
        },
        {
            "id": "rev-9011",
            "reviewer_name": "Carlos Mendez",
            "reviewer_profile_note": "Local Guide • 19 reviews",
            "rating": 3,
            "content": (
                "Service itself was fine and staff was polite, though insurance verification "
                "took longer than expected at the desk."
            ),
            "platform": "google_business_profile",
            "location_id": "loc-phoenix-scottsdale",
            "location_name": "Meridian Wellness — Scottsdale",
            "published_at": "2026-12-17T15:10:00Z",
            "sentiment": "neutral",
            "ai_classification": "none_detected",
            "evidence_status": "none",
            "review_status": "monitoring",
            "ai_findings": {
                "suspicion_score": 0.06,
                "confidence": 0.95,
                "severity": "low",
                "primary_category": "none_detected",
                "secondary_categories": [],
                "summary": "Neutral legitimate customer feedback regarding insurance verification time.",
                "signals": ["Balanced factual account"],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [],
            "policy_references": [],
            "recommended_next_steps": ["Send helpful follow-up via Response Studio"],
            "suggested_response": (
                "Thank you for your feedback, Carlos. We are streamlining pre-visit insurance "
                "verification to make check-in faster next time."
            ),
        },
        {
            "id": "rev-9012",
            "reviewer_name": "T. Becker",
            "reviewer_profile_note": "3 identical 1-star posts across Texas locations",
            "rating": 1,
            "content": "Worst place ever!! Never even went inside, heard rumors online. 0 stars!!",
            "platform": "yelp",
            "location_id": "loc-dallas-north",
            "location_name": "Meridian Clinic — Dallas North",
            "published_at": "2026-12-16T22:05:00Z",
            "sentiment": "negative",
            "ai_classification": "off_topic",
            "evidence_status": "insufficient",
            "review_status": "investigating",
            "ai_findings": {
                "suspicion_score": 0.84,
                "confidence": 0.88,
                "severity": "high",
                "primary_category": "off_topic",
                "secondary_categories": ["spam_or_fake_content"],
                "summary": (
                    "Reviewer explicitly admits never visiting the location and repeating "
                    "secondhand rumors across multiple branch pages."
                ),
                "signals": [
                    "Explicit admission: 'Never even went inside'",
                    "Duplicate rating burst across 3 locations in 12 minutes",
                ],
                "model_name": "gemini-2.5-flash (demo fixture)",
                "adapter_mode": "dev_adapter",
            },
            "evidence_items": [
                {
                    "id": "ev-1201",
                    "title": "Cross-location duplicate timestamps",
                    "evidence_type": "pattern_log",
                    "status": "missing",
                    "summary": "Capture screenshots of the other two duplicate Yelp reviews to strengthen dossier.",
                    "captured_at": "2026-12-17T09:00:00Z",
                }
            ],
            "policy_references": [
                {
                    "code": "YELP-FH-02",
                    "platform": "yelp",
                    "title": "Firsthand Experience Requirement",
                    "excerpt": "Reviews based on secondhand rumors without visiting the business are ineligible.",
                }
            ],
            "recommended_next_steps": [
                "Collect screenshots of duplicate reviews across Austin and Houston",
                "Prepare unified multi-location report once evidence is verified",
            ],
            "suggested_response": (
                "We welcome genuine feedback from visitors who have experienced our care. "
                "If you have any questions about our clinic, please contact our team directly."
            ),
        },
    ]


class DemoDashboardRepository:
    """Stateful in-memory demo store so Phase 1 UI actions persist during local sessions."""

    def __init__(self) -> None:
        self._reviews: list[dict[str, Any]] = _seed_reviews()
        self._locations: list[dict[str, Any]] = _seed_locations()

    def get_business_overview(self) -> dict[str, Any]:
        reviews = self._reviews
        violations = [r for r in reviews if r["ai_classification"] != "none_detected"]
        investigating = [r for r in reviews if r["review_status"] == "investigating"]
        awaiting = [r for r in reviews if r["review_status"] == "awaiting_approval"]
        under_review = [r for r in reviews if r["review_status"] == "under_review"]

        return {
            "meta": _meta(),
            "workspace_name": "Meridian Health & Hospitality Group",
            "tenant_id": "01950000-0000-7000-8000-000000000001",
            "summary": {
                "total_reviews": 1482,
                "total_reviews_delta": "+11.4% vs last 30d",
                "average_rating": 4.42,
                "average_rating_delta": "+0.14 pts vs last 30d",
                "potential_policy_violations": 44 + max(0, len(violations) - 8),
                "potential_policy_violations_delta": "-6.2% vs last 30d",
                "reviews_requiring_investigation": 12 + max(0, len(investigating) - 3),
                "reports_awaiting_approval": 5 + max(0, len(awaiting) - 2),
                "reports_under_review": 8 + max(0, len(under_review) - 1),
            },
            "sentiment_distribution": [
                {"sentiment": "positive", "count": 1112, "percentage": 75},
                {"sentiment": "neutral", "count": 178, "percentage": 12},
                {"sentiment": "negative", "count": 192, "percentage": 13},
            ],
            "rating_trends": [
                {"period": "Jul", "average_rating": 4.21, "review_count": 205, "flagged_count": 11},
                {"period": "Aug", "average_rating": 4.28, "review_count": 232, "flagged_count": 9},
                {"period": "Sep", "average_rating": 4.31, "review_count": 248, "flagged_count": 10},
                {"period": "Oct", "average_rating": 4.36, "review_count": 251, "flagged_count": 8},
                {"period": "Nov", "average_rating": 4.39, "review_count": 269, "flagged_count": 7},
                {"period": "Dec", "average_rating": 4.42, "review_count": 277, "flagged_count": 6},
            ],
            "location_performance": deepcopy(self._locations),
            "recent_activity": [
                {
                    "id": "act-1",
                    "timestamp": "2026-12-22T19:15:00Z",
                    "actor": "AI Intelligence Engine",
                    "action": "Flagged critical spam & competitor promo link (94% suspicion)",
                    "target": "rev-9001 • Houston Medical Center",
                    "category": "ai_detection",
                },
                {
                    "id": "act-2",
                    "timestamp": "2026-12-22T17:40:00Z",
                    "actor": "Claire Donovan (Compliance Lead)",
                    "action": "Verified privacy screenshot evidence and queued dossier",
                    "target": "rev-9006 • Dallas North",
                    "category": "report",
                },
                {
                    "id": "act-3",
                    "timestamp": "2026-12-21T16:10:00Z",
                    "actor": "Marcus Chen (Operations Admin)",
                    "action": "Submitted conflict-of-interest dossier for moderation review",
                    "target": "rev-9002 • Austin Downtown",
                    "category": "report",
                },
                {
                    "id": "act-4",
                    "timestamp": "2026-12-21T11:45:00Z",
                    "actor": "Response Studio",
                    "action": "Drafted appreciation response for 5-star review",
                    "target": "rev-9003 • Austin Downtown",
                    "category": "response",
                },
                {
                    "id": "act-5",
                    "timestamp": "2026-12-20T14:05:00Z",
                    "actor": "System RLS Monitor",
                    "action": "Verified PostgreSQL FORCE RLS isolation on tenant session",
                    "target": "tenant_id 01950000-...0001",
                    "category": "system",
                },
            ],
        }

    def list_reviews(
        self,
        *,
        q: str | None = None,
        rating: int | None = None,
        sentiment: str | None = None,
        classification: str | None = None,
        evidence_status: str | None = None,
        review_status: str | None = None,
        location_id: str | None = None,
        page: int = 1,
        page_size: int = 6,
    ) -> dict[str, Any]:
        filtered = list(self._reviews)
        if q:
            needle = q.strip().lower()
            filtered = [
                r
                for r in filtered
                if needle in r["reviewer_name"].lower()
                or needle in r["content"].lower()
                or needle in r["location_name"].lower()
                or needle in r["id"].lower()
            ]
        if rating is not None:
            filtered = [r for r in filtered if r["rating"] == rating]
        if sentiment:
            filtered = [r for r in filtered if r["sentiment"] == sentiment]
        if classification:
            filtered = [r for r in filtered if r["ai_classification"] == classification]
        if evidence_status:
            filtered = [r for r in filtered if r["evidence_status"] == evidence_status]
        if review_status:
            filtered = [r for r in filtered if r["review_status"] == review_status]
        if location_id:
            filtered = [r for r in filtered if r["location_id"] == location_id]

        total_items = len(filtered)
        safe_page_size = max(1, min(page_size, 50))
        total_pages = max(1, math.ceil(total_items / safe_page_size))
        safe_page = max(1, min(page, total_pages))
        start = (safe_page - 1) * safe_page_size
        end = start + safe_page_size

        return {
            "meta": _meta(),
            "pagination": {
                "page": safe_page,
                "page_size": safe_page_size,
                "total_items": total_items,
                "total_pages": total_pages,
            },
            "items": deepcopy(filtered[start:end]),
        }

    def update_review_status(
        self, *, review_id: str, review_status: str, evidence_status: str | None = None
    ) -> dict[str, Any] | None:
        for item in self._reviews:
            if item["id"] == review_id:
                item["review_status"] = review_status
                if evidence_status:
                    item["evidence_status"] = evidence_status
                return deepcopy(item)
        return None

    def get_business_workspace_bundle(self) -> dict[str, Any]:
        overview = self.get_business_overview()
        return {
            "meta": _meta(),
            "intelligence": {
                "adapter_mode": "dev_adapter",
                "model_name": "gemini-2.5-flash (Development Adapter)",
                "total_analyzed_30d": 412,
                "precision_benchmark_pct": 94.6,
                "avg_triage_latency_ms": 620,
                "categories": [
                    {
                        "category": "spam_or_fake_content",
                        "label": "Spam & Fake Content",
                        "count": 16,
                        "avg_confidence": 0.93,
                        "high_severity_count": 11,
                    },
                    {
                        "category": "conflict_of_interest",
                        "label": "Conflict of Interest",
                        "count": 9,
                        "avg_confidence": 0.91,
                        "high_severity_count": 7,
                    },
                    {
                        "category": "off_topic",
                        "label": "Off-Topic / No Visit",
                        "count": 11,
                        "avg_confidence": 0.85,
                        "high_severity_count": 4,
                    },
                    {
                        "category": "personal_information",
                        "label": "Personal Information (PII)",
                        "count": 4,
                        "avg_confidence": 0.96,
                        "high_severity_count": 4,
                    },
                    {
                        "category": "impersonation",
                        "label": "Staff Impersonation",
                        "count": 4,
                        "avg_confidence": 0.89,
                        "high_severity_count": 3,
                    },
                ],
                "clusters": [
                    {
                        "id": "cl-01",
                        "title": "Texas Multi-Branch Duplicate 1-Star Burst",
                        "pattern_type": "Velocity & Lexical Similarity",
                        "affected_locations": 3,
                        "review_count": 5,
                        "severity": "high",
                        "detected_at": "2026-12-19T14:20:00Z",
                        "summary": (
                            "Five 1-star posts published within 22 minutes across Austin, Dallas, "
                            "and Houston share 84% bigram overlap and unverified new accounts."
                        ),
                    },
                    {
                        "id": "cl-02",
                        "title": "Competitor Promo URL Injection",
                        "pattern_type": "Commercial Spam Signature",
                        "affected_locations": 2,
                        "review_count": 3,
                        "severity": "critical",
                        "detected_at": "2026-12-22T18:45:00Z",
                        "summary": (
                            "External coupon redirects pointing to fastcare-promo.example detected "
                            "in Houston and Dallas Google listings."
                        ),
                    },
                ],
            },
            "reports": [
                {
                    "id": "rpt-401",
                    "review_id": "rev-9001",
                    "location_name": "Meridian Clinic — Houston Medical Center",
                    "platform": "google_business_profile",
                    "policy_category": "spam_or_fake_content",
                    "status": "ready_for_submission",
                    "evidence_count": 2,
                    "confidence": 0.94,
                    "assigned_to": "Claire Donovan",
                    "updated_at": "2026-12-22T19:15:00Z",
                    "executive_summary": (
                        "Verified promotional competitor URL and coupon code with zero matching "
                        "Q4 patient booking records."
                    ),
                },
                {
                    "id": "rpt-402",
                    "review_id": "rev-9006",
                    "location_name": "Meridian Clinic — Dallas North",
                    "platform": "google_business_profile",
                    "policy_category": "personal_information",
                    "status": "ready_for_submission",
                    "evidence_count": 1,
                    "confidence": 0.97,
                    "assigned_to": "Claire Donovan",
                    "updated_at": "2026-12-20T09:25:00Z",
                    "executive_summary": (
                        "Urgent employee privacy violation exposing personal phone and street name."
                    ),
                },
                {
                    "id": "rpt-403",
                    "review_id": "rev-9002",
                    "location_name": "Meridian Clinic — Austin Downtown",
                    "platform": "google_business_profile",
                    "policy_category": "conflict_of_interest",
                    "status": "submitted",
                    "evidence_count": 2,
                    "confidence": 0.95,
                    "assigned_to": "Marcus Chen",
                    "updated_at": "2026-12-21T16:40:00Z",
                    "executive_summary": (
                        "Former staffing contractor disclosed employment dispute; HR attestation archived."
                    ),
                },
                {
                    "id": "rpt-404",
                    "review_id": "rev-9010",
                    "location_name": "Meridian Clinic — Houston Medical Center",
                    "platform": "trustpilot",
                    "policy_category": "impersonation",
                    "status": "evidence_collecting",
                    "evidence_count": 1,
                    "confidence": 0.90,
                    "assigned_to": "Legal Compliance",
                    "updated_at": "2026-12-18T11:25:00Z",
                    "executive_summary": (
                        "Impersonation of clinic medical director; awaiting signed affidavit."
                    ),
                },
                {
                    "id": "rpt-405",
                    "review_id": "rev-8840",
                    "location_name": "Meridian Wellness — Scottsdale",
                    "platform": "google_business_profile",
                    "policy_category": "spam_or_fake_content",
                    "status": "resolved",
                    "evidence_count": 3,
                    "confidence": 0.96,
                    "assigned_to": "Marcus Chen",
                    "updated_at": "2026-12-12T10:15:00Z",
                    "executive_summary": (
                        "Platform moderation confirmed policy violation and removed spam entry."
                    ),
                },
            ],
            "responses": [
                {
                    "id": "res-1",
                    "review_id": "rev-9005",
                    "reviewer_name": "Devon S.",
                    "location_name": "Meridian Clinic — Dallas North",
                    "rating": 2,
                    "sentiment": "negative",
                    "original_excerpt": "Wait time was 45 minutes past my scheduled slot. Nurse was very kind once called back.",
                    "draft_reply": (
                        "Thank you for bringing this to our attention, Devon. A 45-minute wait falls "
                        "short of our commitment, and our Dallas North team is adjusting afternoon "
                        "scheduling buffers. We truly appreciate your kind note about our nursing staff."
                    ),
                    "tone": "empathetic",
                    "status": "draft",
                    "updated_at": "2026-12-21T09:15:00Z",
                },
                {
                    "id": "res-2",
                    "review_id": "rev-9009",
                    "reviewer_name": "Hannah Lindqvist",
                    "location_name": "Meridian Wellness — Scottsdale",
                    "rating": 4,
                    "sentiment": "positive",
                    "original_excerpt": "Great clinicians and thorough follow-up notes. Signage from the main avenue could be larger.",
                    "draft_reply": (
                        "Thank you for the thoughtful review, Hannah! We are delighted you felt well "
                        "cared for and have passed your helpful signage suggestion to our Scottsdale team."
                    ),
                    "tone": "professional",
                    "status": "approved",
                    "updated_at": "2026-12-19T14:20:00Z",
                },
                {
                    "id": "res-3",
                    "review_id": "rev-9011",
                    "reviewer_name": "Carlos Mendez",
                    "location_name": "Meridian Wellness — Scottsdale",
                    "rating": 3,
                    "sentiment": "neutral",
                    "original_excerpt": "Staff was polite, though insurance verification took longer than expected.",
                    "draft_reply": (
                        "Thank you for sharing your visit feedback, Carlos. We are streamlining "
                        "pre-visit insurance verification so check-in moves faster on your next visit."
                    ),
                    "tone": "concise",
                    "status": "draft",
                    "updated_at": "2026-12-18T10:00:00Z",
                },
            ],
            "analytics": {
                "platform_breakdown": [
                    {
                        "platform": "google_business_profile",
                        "label": "Google Business Profile",
                        "review_count": 982,
                        "average_rating": 4.48,
                        "violation_rate_pct": 2.9,
                    },
                    {
                        "platform": "yelp",
                        "label": "Yelp",
                        "review_count": 214,
                        "average_rating": 4.19,
                        "violation_rate_pct": 3.7,
                    },
                    {
                        "platform": "trustpilot",
                        "label": "Trustpilot",
                        "review_count": 168,
                        "average_rating": 4.35,
                        "violation_rate_pct": 2.4,
                    },
                    {
                        "platform": "facebook",
                        "label": "Facebook Recommendations",
                        "review_count": 118,
                        "average_rating": 4.52,
                        "violation_rate_pct": 4.2,
                    },
                ],
                "resolution_sla_hours": 14.5,
                "response_coverage_pct": 89.4,
                "evidence_completion_pct": 84.0,
                "rating_trends": overview["rating_trends"],
                "sentiment_distribution": overview["sentiment_distribution"],
            },
            "locations": overview["location_performance"],
            "team": [
                {
                    "id": "tm-1",
                    "full_name": "Claire Donovan",
                    "email": "claire.donovan@meridian.example",
                    "role": "owner",
                    "scope_label": "All 5 Locations",
                    "status": "active",
                    "last_active_at": "2026-12-23T14:10:00Z",
                },
                {
                    "id": "tm-2",
                    "full_name": "Marcus Chen",
                    "email": "marcus.chen@meridian.example",
                    "role": "admin",
                    "scope_label": "Texas Region (3 Locations)",
                    "status": "active",
                    "last_active_at": "2026-12-23T11:42:00Z",
                },
                {
                    "id": "tm-3",
                    "full_name": "Sonia Alvarez",
                    "email": "sonia.alvarez@meridian.example",
                    "role": "analyst",
                    "scope_label": "Houston & Dallas",
                    "status": "active",
                    "last_active_at": "2026-12-22T18:20:00Z",
                },
                {
                    "id": "tm-4",
                    "full_name": "David Brooks",
                    "email": "david.brooks@meridian.example",
                    "role": "reviewer",
                    "scope_label": "Denver & Scottsdale",
                    "status": "invited",
                    "last_active_at": "2026-12-20T09:00:00Z",
                },
            ],
            "integrations": [
                {
                    "id": "int-gbp",
                    "name": "Google Business Profile",
                    "category": "review_source",
                    "status": "connected_demo",
                    "adapter_mode": "dev_adapter",
                    "synced_locations": 5,
                    "last_sync_at": "2026-12-23T19:00:00Z",
                    "description": "Development adapter supplying synthetic location reviews until OAuth credentials are provisioned.",
                },
                {
                    "id": "int-gemini",
                    "name": "Google Gemini Intelligence",
                    "category": "ai_engine",
                    "status": "connected_demo",
                    "adapter_mode": "dev_adapter",
                    "synced_locations": 5,
                    "last_sync_at": "2026-12-23T19:00:00Z",
                    "description": "Structured policy risk classification and evidence cues. Switch AI_PROVIDER_MODE=production with GEMINI_API_KEY.",
                },
                {
                    "id": "int-yelp",
                    "name": "Yelp Business Connector",
                    "category": "review_source",
                    "status": "requires_credentials",
                    "adapter_mode": "dev_adapter",
                    "synced_locations": 0,
                    "last_sync_at": None,
                    "description": "Partner API credentials required for live ingestion.",
                },
                {
                    "id": "int-trustpilot",
                    "name": "Trustpilot Business API",
                    "category": "review_source",
                    "status": "available",
                    "adapter_mode": "dev_adapter",
                    "synced_locations": 0,
                    "last_sync_at": None,
                    "description": "Connect Trustpilot domain profiles for policy triage.",
                },
                {
                    "id": "int-slack",
                    "name": "Slack & Webhook Alerts",
                    "category": "notifications",
                    "status": "connected_demo",
                    "adapter_mode": "dev_adapter",
                    "synced_locations": 5,
                    "last_sync_at": "2026-12-23T18:45:00Z",
                    "description": "DevelopmentNotificationAdapter capturing critical alerts locally.",
                },
            ],
            "billing": {
                "plan_name": "Growth Multi-Location",
                "billing_cycle": "annual",
                "monthly_price_usd": 399,
                "renewal_date": "2027-06-01",
                "usage": {
                    "locations_used": 5,
                    "locations_limit": 15,
                    "ai_analyses_used": 412,
                    "ai_analyses_limit": 2500,
                    "seats_used": 4,
                    "seats_limit": 10,
                },
                "invoices": [
                    {
                        "id": "inv-01",
                        "invoice_number": "INV-2026-1201",
                        "period": "Dec 2026",
                        "amount_usd": 399,
                        "status": "paid",
                        "issued_at": "2026-12-01",
                    },
                    {
                        "id": "inv-02",
                        "invoice_number": "INV-2026-1101",
                        "period": "Nov 2026",
                        "amount_usd": 399,
                        "status": "paid",
                        "issued_at": "2026-11-01",
                    },
                    {
                        "id": "inv-03",
                        "invoice_number": "INV-2027-0101",
                        "period": "Jan 2027",
                        "amount_usd": 399,
                        "status": "upcoming",
                        "issued_at": "2027-01-01",
                    },
                ],
            },
            "settings": {
                "organization_name": "Meridian Health & Hospitality Group",
                "workspace_slug": "meridian-health",
                "primary_timezone": "America/Chicago",
                "auto_triage_threshold": 0.72,
                "require_human_approval_for_reports": True,
                "email_alerts_enabled": True,
                "weekly_digest_enabled": True,
                "evidence_retention_days": 365,
            },
        }

    def get_agency_overview(self) -> dict[str, Any]:
        clients = [
            {
                "id": "cli-meridian",
                "name": "Meridian Health Group",
                "industry": "Healthcare Clinics",
                "locations_count": 5,
                "total_reviews": 1482,
                "average_rating": 4.42,
                "flagged_reviews": 44,
                "reports_awaiting_approval": 5,
                "reports_under_review": 8,
                "account_manager": "Natalie Ross",
                "status": "active",
                "last_report_at": "2026-12-22T18:00:00Z",
            },
            {
                "id": "cli-harbor",
                "name": "Harborview Hospitality",
                "industry": "Boutique Hotels",
                "locations_count": 8,
                "total_reviews": 2910,
                "average_rating": 4.56,
                "flagged_reviews": 29,
                "reports_awaiting_approval": 3,
                "reports_under_review": 6,
                "account_manager": "Natalie Ross",
                "status": "active",
                "last_report_at": "2026-12-21T15:30:00Z",
            },
            {
                "id": "cli-summit",
                "name": "Summit Auto Collision",
                "industry": "Automotive Services",
                "locations_count": 11,
                "total_reviews": 1845,
                "average_rating": 4.08,
                "flagged_reviews": 53,
                "reports_awaiting_approval": 7,
                "reports_under_review": 11,
                "account_manager": "Tariq Haddad",
                "status": "attention",
                "last_report_at": "2026-12-22T12:15:00Z",
            },
            {
                "id": "cli-verve",
                "name": "Verve Dental Collective",
                "industry": "Dental Practices",
                "locations_count": 6,
                "total_reviews": 1120,
                "average_rating": 4.71,
                "flagged_reviews": 14,
                "reports_awaiting_approval": 1,
                "reports_under_review": 3,
                "account_manager": "Tariq Haddad",
                "status": "active",
                "last_report_at": "2026-12-20T09:40:00Z",
            },
            {
                "id": "cli-northstar",
                "name": "Northstar Home Comfort",
                "industry": "HVAC & Home Services",
                "locations_count": 4,
                "total_reviews": 490,
                "average_rating": 4.33,
                "flagged_reviews": 8,
                "reports_awaiting_approval": 2,
                "reports_under_review": 1,
                "account_manager": "Lauren Kim",
                "status": "onboarding",
                "last_report_at": "2026-12-19T16:00:00Z",
            },
        ]

        return {
            "meta": _meta(),
            "agency_name": "Apex Reputation Partners",
            "summary": {
                "active_clients": 5,
                "managed_locations": 34,
                "total_reviews": 7847,
                "portfolio_average_rating": 4.44,
                "potential_policy_violations": 148,
                "reviews_requiring_investigation": 31,
                "reports_awaiting_approval": 18,
                "reports_under_review": 29,
            },
            "sentiment_distribution": [
                {"sentiment": "positive", "count": 5964, "percentage": 76},
                {"sentiment": "neutral", "count": 863, "percentage": 11},
                {"sentiment": "negative", "count": 1020, "percentage": 13},
            ],
            "rating_trends": [
                {"period": "Jul", "average_rating": 4.29, "review_count": 1120, "flagged_count": 32},
                {"period": "Aug", "average_rating": 4.33, "review_count": 1240, "flagged_count": 29},
                {"period": "Sep", "average_rating": 4.37, "review_count": 1310, "flagged_count": 26},
                {"period": "Oct", "average_rating": 4.40, "review_count": 1355, "flagged_count": 22},
                {"period": "Nov", "average_rating": 4.42, "review_count": 1392, "flagged_count": 20},
                {"period": "Dec", "average_rating": 4.44, "review_count": 1430, "flagged_count": 19},
            ],
            "clients": clients,
            "locations": [
                {
                    "id": "aloc-1",
                    "client_id": "cli-meridian",
                    "client_name": "Meridian Health Group",
                    "location_name": "Austin Downtown Clinic",
                    "city": "Austin, TX",
                    "average_rating": 4.6,
                    "total_reviews": 418,
                    "flagged_reviews": 11,
                    "sync_status": "dev_adapter",
                },
                {
                    "id": "aloc-2",
                    "client_id": "cli-meridian",
                    "client_name": "Meridian Health Group",
                    "location_name": "Houston Medical Center",
                    "city": "Houston, TX",
                    "average_rating": 4.1,
                    "total_reviews": 295,
                    "flagged_reviews": 14,
                    "sync_status": "attention",
                },
                {
                    "id": "aloc-3",
                    "client_id": "cli-harbor",
                    "client_name": "Harborview Hospitality",
                    "location_name": "Harborview Marina Hotel",
                    "city": "San Diego, CA",
                    "average_rating": 4.68,
                    "total_reviews": 612,
                    "flagged_reviews": 5,
                    "sync_status": "dev_adapter",
                },
                {
                    "id": "aloc-4",
                    "client_id": "cli-summit",
                    "client_name": "Summit Auto Collision",
                    "location_name": "Summit — Plano East",
                    "city": "Plano, TX",
                    "average_rating": 3.92,
                    "total_reviews": 244,
                    "flagged_reviews": 19,
                    "sync_status": "attention",
                },
                {
                    "id": "aloc-5",
                    "client_id": "cli-verve",
                    "client_name": "Verve Dental Collective",
                    "location_name": "Verve — Midtown",
                    "city": "Atlanta, GA",
                    "average_rating": 4.78,
                    "total_reviews": 334,
                    "flagged_reviews": 2,
                    "sync_status": "dev_adapter",
                },
                {
                    "id": "aloc-6",
                    "client_id": "cli-northstar",
                    "client_name": "Northstar Home Comfort",
                    "location_name": "Northstar — Columbus HQ",
                    "city": "Columbus, OH",
                    "average_rating": 4.35,
                    "total_reviews": 182,
                    "flagged_reviews": 3,
                    "sync_status": "dev_adapter",
                },
            ],
            "consolidated_reports": [
                {
                    "id": "cr-2026-12",
                    "title": "December 2026 Portfolio Reputation & Compliance Summary",
                    "period": "Dec 1 – Dec 24, 2026",
                    "clients_covered": 5,
                    "locations_covered": 34,
                    "violations_flagged": 19,
                    "reports_approved": 14,
                    "status": "ready",
                    "generated_at": "2026-12-23T08:00:00Z",
                },
                {
                    "id": "cr-2026-q4",
                    "title": "Q4 Executive Client Evidence & Takedown Outcomes",
                    "period": "Oct – Dec 2026",
                    "clients_covered": 5,
                    "locations_covered": 34,
                    "violations_flagged": 61,
                    "reports_approved": 49,
                    "status": "ready",
                    "generated_at": "2026-12-21T14:30:00Z",
                },
                {
                    "id": "cr-2027-01",
                    "title": "January 2027 Scheduled Monthly Rollup",
                    "period": "Jan 2027",
                    "clients_covered": 5,
                    "locations_covered": 34,
                    "violations_flagged": 0,
                    "reports_approved": 0,
                    "status": "scheduled",
                    "generated_at": "2027-01-01T06:00:00Z",
                },
            ],
            "team_permissions": [
                {
                    "id": "ap-1",
                    "member_name": "Natalie Ross",
                    "email": "natalie@apexreputation.example",
                    "role": "agency_manager",
                    "assigned_clients": ["Meridian Health Group", "Harborview Hospitality"],
                    "can_approve_reports": True,
                    "can_manage_whitelabel": True,
                    "can_invite_members": True,
                },
                {
                    "id": "ap-2",
                    "member_name": "Tariq Haddad",
                    "email": "tariq@apexreputation.example",
                    "role": "agency_manager",
                    "assigned_clients": ["Summit Auto Collision", "Verve Dental Collective"],
                    "can_approve_reports": True,
                    "can_manage_whitelabel": False,
                    "can_invite_members": True,
                },
                {
                    "id": "ap-3",
                    "member_name": "Lauren Kim",
                    "email": "lauren@apexreputation.example",
                    "role": "analyst",
                    "assigned_clients": ["Northstar Home Comfort", "Summit Auto Collision"],
                    "can_approve_reports": False,
                    "can_manage_whitelabel": False,
                    "can_invite_members": False,
                },
            ],
            "white_label": {
                "agency_brand_name": "Apex Shield Intelligence",
                "custom_domain": "portal.apexreputation.example",
                "support_email": "support@apexreputation.example",
                "primary_accent_hex": "#1D4ED8",
                "hide_powered_by_badge": True,
                "custom_report_footer": "Prepared confidentially by Apex Reputation Partners • Policy Compliance Division",
            },
            "recent_activity": [
                {
                    "id": "aact-1",
                    "timestamp": "2026-12-23T15:12:00Z",
                    "actor": "Tariq Haddad",
                    "action": "Escalated 3 duplicate competitor reviews for evidence review",
                    "target": "Summit Auto Collision",
                    "category": "report",
                },
                {
                    "id": "aact-2",
                    "timestamp": "2026-12-23T11:25:00Z",
                    "actor": "Natalie Ross",
                    "action": "Published December consolidated client dossier",
                    "target": "All 5 Client Accounts",
                    "category": "report",
                },
                {
                    "id": "aact-3",
                    "timestamp": "2026-12-22T16:40:00Z",
                    "actor": "Lauren Kim",
                    "action": "Completed location import for onboarding client",
                    "target": "Northstar Home Comfort (4 locations)",
                    "category": "team",
                },
            ],
        }

    def get_agency_client_detail(self, client_id: str) -> dict[str, Any] | None:
        overview = self.get_agency_overview()
        client = next((c for c in overview["clients"] if c["id"] == client_id), None)
        if not client:
            return None

        business_overview = self.get_business_overview()
        flagged = [r for r in self._reviews if r["ai_classification"] != "none_detected"][:4]
        return {
            "meta": _meta(),
            "client": client,
            "sentiment_distribution": [
                {"sentiment": "positive", "count": int(client["total_reviews"] * 0.74), "percentage": 74},
                {"sentiment": "neutral", "count": int(client["total_reviews"] * 0.13), "percentage": 13},
                {"sentiment": "negative", "count": int(client["total_reviews"] * 0.13), "percentage": 13},
            ],
            "rating_trends": business_overview["rating_trends"],
            "locations": business_overview["location_performance"][: max(2, min(4, client["locations_count"]))],
            "recent_flagged_reviews": deepcopy(flagged),
            "recent_activity": business_overview["recent_activity"][:3],
        }

    def get_platform_admin_overview(self) -> dict[str, Any]:
        return {
            "meta": _meta(),
            "kpis": {
                "total_users": 1284,
                "total_users_delta": "+9.2% vs last 30d",
                "total_tenants": 168,
                "total_tenants_delta": "+14 net new (30d)",
                "connected_integrations": 412,
                "monthly_recurring_revenue_usd": 84650,
                "mrr_delta": "+12.8% MoM",
                "api_requests_24h": 482910,
                "ai_analyses_24h": 14620,
                "ai_tokens_30d": 184_500_000,
                "avg_api_latency_ms": 42,
            },
            "subscription_analytics": {
                "tiers": [
                    {"tier": "Enterprise (IMPACT)", "tenants": 12, "mrr_usd": 28800, "share_pct": 34},
                    {"tier": "Agency Partner", "tenants": 38, "mrr_usd": 30400, "share_pct": 36},
                    {"tier": "Growth Multi-Location", "tenants": 52, "mrr_usd": 18200, "share_pct": 21},
                    {"tier": "Starter Business", "tenants": 66, "mrr_usd": 7250, "share_pct": 9},
                ],
                "monthly_mrr_trend": [
                    {"month": "Jul", "mrr_usd": 58400, "net_new_tenants": 9},
                    {"month": "Aug", "mrr_usd": 63100, "net_new_tenants": 11},
                    {"month": "Sep", "mrr_usd": 68900, "net_new_tenants": 12},
                    {"month": "Oct", "mrr_usd": 74200, "net_new_tenants": 13},
                    {"month": "Nov", "mrr_usd": 79150, "net_new_tenants": 11},
                    {"month": "Dec", "mrr_usd": 84650, "net_new_tenants": 14},
                ],
                "trial_conversion_pct": 38.4,
                "monthly_churn_pct": 1.4,
            },
            "api_consumption": [
                {
                    "endpoint_group": "/api/v1/dashboard/*",
                    "requests_24h": 214300,
                    "p95_latency_ms": 58,
                    "error_rate_pct": 0.04,
                },
                {
                    "endpoint_group": "/api/v1/reviews/*",
                    "requests_24h": 152840,
                    "p95_latency_ms": 74,
                    "error_rate_pct": 0.08,
                },
                {
                    "endpoint_group": "/api/v1/intelligence/*",
                    "requests_24h": 68420,
                    "p95_latency_ms": 640,
                    "error_rate_pct": 0.12,
                },
                {
                    "endpoint_group": "/api/v1/health/*",
                    "requests_24h": 47350,
                    "p95_latency_ms": 9,
                    "error_rate_pct": 0.00,
                },
            ],
            "ai_consumption": [
                {
                    "tenant_name": "Apex Reputation Partners",
                    "model_name": "gemini-2.5-flash",
                    "analyses_30d": 18420,
                    "tokens_30d": 42_100_000,
                    "estimated_cost_usd": 318.40,
                },
                {
                    "tenant_name": "Meridian Health Group",
                    "model_name": "gemini-2.5-flash",
                    "analyses_30d": 6210,
                    "tokens_30d": 14_800_000,
                    "estimated_cost_usd": 112.90,
                },
                {
                    "tenant_name": "Harborview Hospitality",
                    "model_name": "gemini-2.5-flash",
                    "analyses_30d": 9430,
                    "tokens_30d": 22_300_000,
                    "estimated_cost_usd": 169.80,
                },
                {
                    "tenant_name": "Summit Auto Collision",
                    "model_name": "gemini-2.5-flash",
                    "analyses_30d": 5110,
                    "tokens_30d": 12_150_000,
                    "estimated_cost_usd": 92.50,
                },
            ],
            "connected_integrations_breakdown": [
                {
                    "provider": "Google Business Profile",
                    "connected_tenants": 154,
                    "healthy_pct": 99.3,
                    "adapter_mode": "dev_adapter",
                },
                {
                    "provider": "Google Gemini AI",
                    "connected_tenants": 168,
                    "healthy_pct": 99.8,
                    "adapter_mode": "dev_adapter",
                },
                {
                    "provider": "Yelp Business",
                    "connected_tenants": 48,
                    "healthy_pct": 96.4,
                    "adapter_mode": "dev_adapter",
                },
                {
                    "provider": "Trustpilot",
                    "connected_tenants": 42,
                    "healthy_pct": 98.1,
                    "adapter_mode": "dev_adapter",
                },
            ],
            "system_monitoring": {
                "api_uptime_30d_pct": 99.97,
                "worker_queue_depth": 14,
                "rls_policy_coverage_pct": 100.0,
                "services": [
                    {
                        "name": "FastAPI Gateway (/api/v1)",
                        "status": "operational",
                        "latency_ms": 18,
                        "detail": "Active uvicorn process with request-id tracing",
                    },
                    {
                        "name": "PostgreSQL Multi-Tenant Store (FORCE RLS)",
                        "status": "dev_adapter",
                        "latency_ms": 0,
                        "detail": "Inspect live probe card below for real container status",
                    },
                    {
                        "name": "Redis + ARQ Async Workers",
                        "status": "dev_adapter",
                        "latency_ms": 0,
                        "detail": "Inspect live probe card below for real Redis status",
                    },
                    {
                        "name": "Gemini AI Intelligence Adapter",
                        "status": "dev_adapter",
                        "latency_ms": 12,
                        "detail": "Development adapter active until GEMINI_API_KEY provisioned",
                    },
                ],
            },
            "tenants": [
                {
                    "id": "01950000-0000-7000-8000-000000000001",
                    "name": "Meridian Health Group",
                    "slug": "meridian-health",
                    "tenant_type": "business",
                    "plan_tier": "Growth Multi-Location",
                    "status": "active",
                    "users_count": 14,
                    "locations_count": 5,
                    "monthly_mrr_usd": 399,
                    "ai_tokens_30d": 14_800_000,
                    "rls_verified": True,
                    "created_at": "2026-04-12",
                },
                {
                    "id": "01950000-0000-7000-8000-000000000002",
                    "name": "Apex Reputation Partners",
                    "slug": "apex-reputation",
                    "tenant_type": "agency",
                    "plan_tier": "Agency Partner",
                    "status": "active",
                    "users_count": 28,
                    "locations_count": 34,
                    "monthly_mrr_usd": 899,
                    "ai_tokens_30d": 42_100_000,
                    "rls_verified": True,
                    "created_at": "2026-02-04",
                },
                {
                    "id": "01950000-0000-7000-8000-000000000003",
                    "name": "Harborview Hospitality",
                    "slug": "harborview-hotels",
                    "tenant_type": "enterprise",
                    "plan_tier": "Enterprise (IMPACT)",
                    "status": "active",
                    "users_count": 41,
                    "locations_count": 22,
                    "monthly_mrr_usd": 2400,
                    "ai_tokens_30d": 22_300_000,
                    "rls_verified": True,
                    "created_at": "2026-01-19",
                },
                {
                    "id": "01950000-0000-7000-8000-000000000004",
                    "name": "Northstar Home Comfort",
                    "slug": "northstar-comfort",
                    "tenant_type": "business",
                    "plan_tier": "Starter Business",
                    "status": "trial",
                    "users_count": 5,
                    "locations_count": 4,
                    "monthly_mrr_usd": 149,
                    "ai_tokens_30d": 3_200_000,
                    "rls_verified": True,
                    "created_at": "2026-12-10",
                },
                {
                    "id": "01950000-0000-7000-8000-000000000005",
                    "name": "Pacific Retail Holdings",
                    "slug": "pacific-retail",
                    "tenant_type": "enterprise",
                    "plan_tier": "Enterprise (IMPACT)",
                    "status": "suspended",
                    "users_count": 19,
                    "locations_count": 16,
                    "monthly_mrr_usd": 0,
                    "ai_tokens_30d": 0,
                    "rls_verified": True,
                    "created_at": "2025-11-08",
                },
            ],
            "users": [
                {
                    "id": "usr-01",
                    "full_name": "Claire Donovan",
                    "email": "claire.donovan@meridian.example",
                    "tenant_name": "Meridian Health Group",
                    "role": "owner",
                    "status": "active",
                    "last_login_at": "2026-12-23T14:10:00Z",
                },
                {
                    "id": "usr-02",
                    "full_name": "Natalie Ross",
                    "email": "natalie@apexreputation.example",
                    "tenant_name": "Apex Reputation Partners",
                    "role": "agency_manager",
                    "status": "active",
                    "last_login_at": "2026-12-23T16:45:00Z",
                },
                {
                    "id": "usr-03",
                    "full_name": "Jordan Patel",
                    "email": "j.patel@harborview.example",
                    "tenant_name": "Harborview Hospitality",
                    "role": "admin",
                    "status": "active",
                    "last_login_at": "2026-12-23T12:04:00Z",
                },
                {
                    "id": "usr-04",
                    "full_name": "David Brooks",
                    "email": "david.brooks@meridian.example",
                    "tenant_name": "Meridian Health Group",
                    "role": "reviewer",
                    "status": "invited",
                    "last_login_at": "2026-12-20T09:00:00Z",
                },
            ],
            "audit_logs": [
                {
                    "id": "aud-901",
                    "timestamp": "2026-12-23T19:42:10Z",
                    "tenant_name": "Meridian Health Group",
                    "actor_email": "claire.donovan@meridian.example",
                    "action": "report.approved",
                    "resource_type": "review_report",
                    "resource_id": "rpt-402",
                    "ip_address": "198.51.100.14",
                    "request_id": "req-8a2c4f10",
                    "outcome": "success",
                },
                {
                    "id": "aud-902",
                    "timestamp": "2026-12-23T18:19:03Z",
                    "tenant_name": "Apex Reputation Partners",
                    "actor_email": "natalie@apexreputation.example",
                    "action": "whitelabel.updated",
                    "resource_type": "agency_settings",
                    "resource_id": "cli-agency-02",
                    "ip_address": "203.0.113.88",
                    "request_id": "req-7b1e39d2",
                    "outcome": "success",
                },
                {
                    "id": "aud-903",
                    "timestamp": "2026-12-23T17:04:55Z",
                    "tenant_name": "Pacific Retail Holdings",
                    "actor_email": "ops@pacificretail.example",
                    "action": "api.access_attempt",
                    "resource_type": "tenant_session",
                    "resource_id": "01950000-...0005",
                    "ip_address": "192.0.2.41",
                    "request_id": "req-3f9a11c4",
                    "outcome": "denied",
                },
                {
                    "id": "aud-904",
                    "timestamp": "2026-12-23T15:30:18Z",
                    "tenant_name": "Harborview Hospitality",
                    "actor_email": "j.patel@harborview.example",
                    "action": "rls.policy_check",
                    "resource_type": "database_guard",
                    "resource_id": "verify-rls",
                    "ip_address": "198.51.100.92",
                    "request_id": "req-1d44b891",
                    "outcome": "success",
                },
                {
                    "id": "aud-905",
                    "timestamp": "2026-12-23T13:11:40Z",
                    "tenant_name": "Meridian Health Group",
                    "actor_email": "marcus.chen@meridian.example",
                    "action": "team.member_invited",
                    "resource_type": "team_member",
                    "resource_id": "tm-4",
                    "ip_address": "198.51.100.14",
                    "request_id": "req-9c02e4a7",
                    "outcome": "success",
                },
            ],
        }

    def record_contact_inquiry(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "inquiry_id": f"inq-{uuid4().hex[:8]}",
            "received_at": datetime.now(UTC).isoformat(),
            "adapter_mode": "dev_adapter",
            "message": (
                f"Thank you, {payload['full_name']}. Your inquiry for {payload['company_name']} "
                "was captured by the Phase 1 Development Adapter (no external CRM/email dispatched)."
            ),
        }


_repo = DemoDashboardRepository()


def get_demo_dashboard_repo() -> DemoDashboardRepository:
    return _repo
