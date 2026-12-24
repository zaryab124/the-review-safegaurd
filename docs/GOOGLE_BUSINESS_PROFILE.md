# Google Business Profile Integration Architecture (Phase 3)

**Owner:** IMPACT Enterprise  
**Scope:** Official Google Business Profile OAuth 2.0, Location Discovery & Verification, Review Synchronization, Owner Reply Management, and Development Mode (Mock Provider + CSV Import).

---

## 1. Official Google APIs & Isolation Boundary

All communication with Google Business Profile APIs is strictly isolated inside `services/review-ingestion` behind the `GoogleReviewsProvider` protocol ([gbp_provider.py](../services/review-ingestion/review_ingestion/gbp_provider.py)):

| Capability | Official Google API Service | Endpoint |
| :--- | :--- | :--- |
| Authorized accounts | Account Management API (`v1`) | `GET https://mybusinessaccountmanagement.googleapis.com/v1/accounts` |
| Accessible locations | Business Information API (`v1`) | `GET https://mybusinessbusinessinformation.googleapis.com/v1/{parent=accounts/*}/locations` |
| Verified location check | Verifications API (`v1`) | `GET https://mybusinessverifications.googleapis.com/v1/{name=locations/*}/VoiceOfMerchantState` |
| Paginated reviews | Business Profile Reviews API (`v1alpha`) | `GET https://businessprofilereviews.googleapis.com/v1alpha/{parent=locations/*}/reviews` |
| Review details & reply moderation state | Business Profile Reviews API (`v1alpha`) | `GET https://businessprofilereviews.googleapis.com/v1alpha/{name=locations/*/reviews/*}` |
| Review summary | Business Profile Reviews API (`v1alpha`) | `GET https://businessprofilereviews.googleapis.com/v1alpha/{name=locations/*/reviewSummary}` |
| Publish / update owner reply | Business Profile Reviews API (`v1alpha`) | `PATCH https://businessprofilereviews.googleapis.com/v1alpha/{name=locations/*/reviews/*/reply}?updateMask=comment` |
| Delete owner reply | Business Profile Reviews API (`v1alpha`) | `DELETE https://businessprofilereviews.googleapis.com/v1alpha/{name=locations/*/reviews/*/reply}` |

Because `businessprofilereviews.googleapis.com` is currently `v1alpha`, isolating all REST URLs, pagination cursors, `starRating` parsing, and `reviewReplyState` extraction behind `GoogleReviewsProvider` guarantees that future `v1alpha -> v1` Google changes only touch one adapter class without affecting FastAPI routes, database models, or the Next.js UI.

---

## 2. OAuth 2.0 Security & Purpose Separation

- **Dedicated Integration Scope**: `https://www.googleapis.com/auth/business.manage` with `access_type=offline&prompt=consent`.
- **Strictly Separate from Google Sign-In**: Google Sign-In uses separate `GOOGLE_SIGNIN_*` credentials (`openid email profile`) and state purpose `google_signin`. Google Business Profile uses `GOOGLE_GBP_*` credentials and state purpose `google_business_profile` bound to `tenant_id`. Cross-purpose state reuse is rejected (`OAUTH_PURPOSE_MISMATCH`).
- **Encrypted Token Storage**: Access and refresh tokens are encrypted at rest inside `integrations.credentials_encrypted` using `CredentialEncryptor` (`v1:` Fernet AES+HMAC). Google passwords are **never** requested or stored.
- **Token Refresh & Reauthorization**: `ensure_valid_access_token()` automatically refreshes tokens expiring within 5 minutes or upon HTTP `401`. If refresh is rejected (`invalid_grant` or missing refresh token), the integration transitions to `status = "reauth_required"` so operators can reauthorize cleanly via `/api/v1/gbp/oauth/start`.
- **Revocation & Disconnection**: `POST /api/v1/gbp/integrations/{id}/disconnect` calls Google's `https://oauth2.googleapis.com/revoke` endpoint (in production mode), wipes `credentials_encrypted = NULL`, sets `status = "revoked"`, and logs an immutable audit event.

---

## 3. Data Model, Deduplication & Data Origin Separation

Migration [`0003_phase3_gbp_integration.py`](../apps/api/alembic/versions/0003_phase3_gbp_integration.py) stores all required review metadata on `reviews`:
- `google_review_id` & `external_review_id` (unique per `(tenant_id, platform, external_review_id)` to prevent duplicate reviews)
- `google_location_id`
- `reviewer_name` (nullable when omitted by Google)
- `rating` (1–5), `body`, `published_at` (`createTime`), `external_updated_at` (`updateTime`)
- `owner_reply_text`, `owner_reply_updated_at`, `reply_moderation_status` (`APPROVED`, `PENDING`, `REJECTED`, `STATE_UNSPECIFIED`)
- `last_synced_at`
- `data_origin` (`google_gbp` | `mock_provider` | `csv_import` | `manual`) — strictly distinguishes live Google API data from mock development data and CSV uploads across both API queries and UI badges.

---

## 4. Background Synchronization & Polling Architecture

Google's Business Profile Reviews API does **not** guarantee review-change webhooks. AI ReviewGuard uses scheduled polling:
- **Initial Historical Sync (`sync_mode="initial"`)**: Walks every `nextPageToken` page and populates `last_incremental_watermark`.
- **Incremental Sync (`sync_mode="incremental"`)**: Requests `orderBy=updateTime desc` and stops paginating once reviews are older than `location.last_incremental_watermark`.
- **Scheduled Polling (`sync_mode="scheduled"`)**: ARQ cron job (`scheduled_gbp_polling_cron`, every 15 minutes in [worker.py](../apps/api/app/queue/worker.py)) polls connected verified locations inside per-tenant `open_tenant_worker_session()` RLS transactions.
- **Retry, Rate-Limit & Failure Monitoring**: Exponential backoff on HTTP `5xx` and `Retry-After`-aware backoff on HTTP `429`. Every run creates a tenant-isolated `sync_runs` row recording `pages_fetched`, `reviews_created`, `reviews_updated`, `replies_synced`, `retry_count`, `rate_limit_hits`, `status`, and `error_message` (queried via `GET /api/v1/gbp/sync-runs`).

---

## 5. Platform Compliance Restrictions

1. **No Customer Review Deletion**: Google's Business Profile Reviews API only supports reading customer reviews and managing owner replies (`PATCH`/`DELETE` on `.../reply`). AI ReviewGuard intentionally exposes NO customer-review deletion endpoint.
2. **Approved Owner Replies Only**: `PUT /api/v1/gbp/reviews/{review_id}/reply` requires `Permission.RESPONSES_APPROVE` and explicit `approved: true`.
3. **No Scraping or Unauthorized Automation**: Zero Google Maps scraping, headless browser automation, or credential-bypass mechanisms exist anywhere in the codebase.

---

## 6. Development Mode (Mock Provider & CSV Import)

When `GOOGLE_GBP_MODE=dev_adapter` (default without live Google OAuth credentials):
- `MockGoogleReviewsProvider` provides realistic multi-account, verified/unverified location, multi-page review, summary, and reply flows tagged `data_origin = "mock_provider"`.
- `POST /api/v1/gbp/locations/{location_id}/import-csv` (and the CSV importer in `/dashboard/integrations/google-business-profile`) ingests deduplicated reviews tagged `data_origin = "csv_import"`.
