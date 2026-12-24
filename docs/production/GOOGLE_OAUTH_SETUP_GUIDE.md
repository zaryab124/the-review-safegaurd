# AI ReviewGuard — Google OAuth & Business Profile API Setup Guide

**Owner:** IMPACT Enterprise  
**Security Architecture:** Two strictly separated OAuth 2.0 Clients and Consent Purposes (User Identity Sign-In vs. Google Business Profile Review Management).

---

## 1. Strict Purpose Separation (Mandatory)

AI ReviewGuard **never** mixes identity login scopes with Google Business Profile management scopes:

| OAuth Purpose | Env Prefix | Scopes Requested | Backend Callback Route |
| :--- | :--- | :--- | :--- |
| **1. Google Sign-In (User Identity ONLY)** | `GOOGLE_SIGNIN_*` | `openid email profile` | `/api/v1/auth/oauth/google/callback` |
| **2. Google Business Profile (Reviews & Replies ONLY)** | `GOOGLE_GBP_*` | `https://www.googleapis.com/auth/business.manage` | `/api/v1/gbp/oauth/callback` |

This ensures users who sign in with Google do not grant Business Profile access, and business owners can connect or revoke GBP integrations independently without affecting their login account.

---

## 2. Google Cloud Console Setup

### Step 1 — Create or Select a Google Cloud Project
1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a dedicated production project (e.g., `impact-ai-reviewguard-prod`).
2. Enable billing and restrict IAM access to platform owners.

### Step 2 — Request Google Business Profile API Access
Google restricts Business Profile APIs to approved projects:
1. Submit the official **Google Business Profile API Access Request** form referencing your Google Cloud Project number and IMPACT Enterprise business website/privacy policy.
2. Once approved, enable the following APIs in **APIs & Services -> Library**:
   - **My Business Account Management API** (`mybusinessaccountmanagement.googleapis.com`)
   - **My Business Business Information API** (`mybusinessbusinessinformation.googleapis.com`)
   - **My Business Verifications API** (`mybusinessverifications.googleapis.com`, for `VoiceOfMerchantState`)
   - **Business Profile Reviews API** (`businessprofilereviews.googleapis.com`, currently `v1alpha` — isolated behind `GoogleReviewsProvider` in `services/review-ingestion`)

### Step 3 — Configure OAuth Consent Screen
1. Navigate to **APIs & Services -> OAuth consent screen** (User Type: **External**).
2. Set:
   - **App Name**: `AI ReviewGuard by IMPACT Enterprise`
   - **Support Email & Developer Contact**: Official IMPACT Enterprise domain emails
   - **Authorized Domains**: `<your-domain>` (e.g., `aireviewguard.com`)
   - **Privacy Policy & Terms of Service URLs**: Published HTTPS pages explaining review data usage, human-in-the-loop reply publishing, and token revocation.
3. Add scopes:
   - Non-sensitive: `openid`, `email`, `profile`
   - Sensitive/Restricted (requires Google OAuth app verification + demo video): `https://www.googleapis.com/auth/business.manage`
4. Submit for **Google OAuth App Verification** prior to general public launch (until verified, only explicitly listed Test Users can authorize `business.manage`).

### Step 4 — Create Two Separate OAuth 2.0 Web Client IDs

#### Client #1 — Google Sign-In (`GOOGLE_SIGNIN_*`)
- **Name**: `AI ReviewGuard — User Sign-In (Prod)`
- **Authorized JavaScript Origins**: `https://app.<your-domain>`
- **Authorized Redirect URIs**: `https://app.<your-domain>/auth/google/callback`
- Store Client ID & Secret in `GOOGLE_SIGNIN_CLIENT_ID`, `GOOGLE_SIGNIN_CLIENT_SECRET`, `GOOGLE_SIGNIN_REDIRECT_URI`, and set `GOOGLE_SIGNIN_MODE=production`.

#### Client #2 — Google Business Profile (`GOOGLE_GBP_*`)
- **Name**: `AI ReviewGuard — Business Profile Integration (Prod)`
- **Authorized JavaScript Origins**: `https://app.<your-domain>`
- **Authorized Redirect URIs**: `https://app.<your-domain>/dashboard/integrations/google-gbp/callback`
- Store Client ID & Secret in `GOOGLE_GBP_CLIENT_ID`, `GOOGLE_GBP_CLIENT_SECRET`, `GOOGLE_GBP_REDIRECT_URI`, and set `GOOGLE_GBP_MODE=production`.

---

## 3. Token Security, Refresh & Revocation Lifecycle

- **CSRF State Binding**: `GET /api/v1/gbp/oauth/start` issues a cryptographically random `state` bound to `(tenant_id, user_id, oauth_purpose)` and expires after single use.
- **Offline Refresh Tokens**: Authorization requests pass `access_type=offline&prompt=consent` so Google issues a refresh token.
- **Encryption at Rest**: Access & refresh tokens are encrypted via Fernet/AES (`CREDENTIALS_ENCRYPTION_KEY`) before being persisted to `integrations.credentials_encrypted` with `credentials_key_version`. Raw tokens are **never** logged or returned by any API endpoint (including privileged `/api/v1/admin/*`).
- **Auto-Refresh & Reauthorization**: When Google returns `401`, `gbp_sync_service` attempts refresh automatically; if the user revoked access in Google Account Settings (`invalid_grant`), the integration transitions to `reauth_required` and prompts reconnection.
- **Disconnection**: `POST /api/v1/gbp/integrations/{id}/disconnect` (or emergency admin disconnect) revokes the OAuth token at Google's revocation endpoint and wipes `credentials_encrypted`.

---

## 4. Compliance & Official API Boundaries

- **Owner Replies Only**: Google's Reviews API supports reading reviews and publishing/updating owner replies. It **does not** provide an API to delete customer reviews.
- **No Scraping / No Automated Reporting Bots**: AI ReviewGuard prepares evidence-backed policy violation drafts for human approval and links business owners to Google's official reporting workflow; it never scrapes Google Maps or automates CAPTCHA/reporting submission.
- **Scheduled Polling**: Because Google's Reviews API does not guarantee review-change webhooks, the ARQ worker runs `scheduled_gbp_polling_cron` every 15 minutes with rate-limit `Retry-After` backoff and DLQ monitoring.
