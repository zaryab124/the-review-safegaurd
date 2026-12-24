# Phase 6 — AI Response Studio Architecture

**Product:** AI ReviewGuard (IMPACT Enterprise)  
**AI Engine Module:** [`services/ai-intelligence/ai_intelligence/response_studio.py`](../services/ai-intelligence/ai_intelligence/response_studio.py)  
**API Prefix:** `/api/v1/responses/*`  
**Migration:** [`0006_phase6_response_studio.py`](../apps/api/alembic/versions/0006_phase6_response_studio.py)

---

## 1. Response Categories, Tones, Lengths & Languages

- **9 Response Categories (`ResponseCategory`):** `POSITIVE_REVIEW`, `NEUTRAL_REVIEW`, `NEGATIVE_REVIEW`, `CUSTOMER_COMPLAINT`, `SERVICE_COMPLAINT`, `PRODUCT_COMPLAINT`, `DELIVERY_COMPLAINT`, `PRICING_COMPLAINT`, `UNRESOLVED_ISSUE`.
- **3 Length Variants (`ResponseLength`):** Every generation produces `short`, `medium`, and `detailed` replies simultaneously so operators can switch lengths and refine copy prior to approval.
- **4 Tones (`ResponseTone`):** `formal`, `friendly`, `empathetic`, `professional`.
- **Multilingual Generation:** Automatically matches the customer's detected review language (`en`, `es`, `fr`, `de`, `pt`, etc.) or respects an explicit Brand Voice `preferred_language` / per-request `language_override`.

---

## 2. Brand Voice & Anti-Repetition

Businesses configure tenant-wide (or location-specific) Brand Voice rules in `brand_voice_profiles` (RLS-protected):
- `brand_personality`
- `preferred_language`
- `communication_style`
- `default_tone`
- `words_to_avoid`
- `customer_service_guidelines`
- `support_contact_instruction`

**Anti-Repetition Guard (`assess_response_repetition`):** Compares candidate replies against the tenant's 12 most recent replies, detects repeated 4-word openings and generic clichés, rotates review-specific phrasing, and exposes a `uniqueness_score` (0–100).

---

## 3. Privacy Risk Detection & Human-Approval Publishing Gate

Every generated draft and every human edit is scanned by `scan_response_privacy_risks` and `assess_human_intervention`:

- **Privacy Risk Scanner:** Flags personal email addresses, phone numbers, payment/SSN numbers, street addresses, medical/HIPAA disclosures (diagnoses, prescriptions, treatments, MRNs), specific invoice/order/account numbers, and Brand Voice `words_to_avoid`. High-severity privacy risks **block both approval and publishing** (`400 PRIVACY_RISK_BLOCKED`) until redacted.
- **Human Intervention Detector:** Identifies reviews involving **legal disputes**, **threats**, **personal data**, **serious allegations**, or **unresolved escalations**. Sensitive responses can **never** be automatically published and require both explicit `human_reviewed_sensitive=true` confirmation and `Permission.RESPONSES_APPROVE`.
- **Official Google Publishing:** Approved replies publish through Phase 3's `gbp_sync_service.publish_approved_owner_reply` (`PUT https://businessprofilereviews.googleapis.com/v1alpha/locations/{locationId}/reviews/{reviewId}/reply`, or `MockGoogleReviewsProvider` in dev mode) and write append-only `response_events` + `audit_logs`.

---

## 4. REST API Reference (`/api/v1/responses`)

| Method | Path | Permission | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/responses/brand-voice` | `responses:read` | Fetch active tenant or location Brand Voice settings |
| `PUT` | `/api/v1/responses/brand-voice` | `responses:approve` | Configure Brand Voice personality, language, style, avoided words & guidelines |
| `GET` | `/api/v1/responses/analytics` | `responses:read` | Response rate, avg/median response time, unanswered reviews, sentiment & time-series performance |
| `POST` | `/api/v1/responses/privacy-check` | `responses:draft` | Run live privacy risk & avoided-words scan on arbitrary text |
| `POST` | `/api/v1/responses/reviews/{review_id}/generate` | `responses:draft` | Generate short, medium & detailed replies for a review |
| `GET` | `/api/v1/responses` | `responses:read` | List response drafts & published replies with history |
| `GET` | `/api/v1/responses/{response_id}` | `responses:read` | View response detail and append-only `response_events` history |
| `PATCH` | `/api/v1/responses/{response_id}` | `responses:draft` | Edit draft text/length/tone (auto re-runs privacy & repetition scans, resets approval) |
| `POST` | `/api/v1/responses/{response_id}/approve` | `responses:approve` | Human approval gate (blocks unresolved high-risk privacy disclosures & unconfirmed sensitive replies) |
| `POST` | `/api/v1/responses/{response_id}/publish` | `responses:approve` | Publish approved owner reply via official Google Business Profile Reviews API |
