# Phase 4 — AI Review Intelligence Engine Architecture

**Product:** AI ReviewGuard (IMPACT Enterprise)  
**Service Package:** [`services/ai-intelligence/ai_intelligence/`](../services/ai-intelligence/ai_intelligence/)  
**API Prefix:** `/api/v1/intelligence/*`  
**Migration:** [`0004_phase4_ai_intelligence.py`](../apps/api/alembic/versions/0004_phase4_ai_intelligence.py)

---

## 1. Design Principles & Non-Negotiable Evidence Rules

The AI Review Intelligence Engine evaluates customer reviews across **all business industries** and **multiple languages** to separate genuine customer feedback from potential Google Business Profile policy violations.

Every inference (both live Gemini API responses and the calibrated development adapter) passes unconditionally through a deterministic post-processor (`enforce_evidence_and_quality_guardrails`) enforcing five ethical invariants:

1. **Never fabricate evidence:** Provenance records (`evidence_provenance`) are constructed strictly from verified inputs supplied to the pipeline (`review_text`, `review_metadata`, `business_record`, `owner_verified_evidence`, `pattern_comparison`).
2. **Never claim a reviewer is fake without sufficient evidence:** An unmatched display name in POS/CRM records (`customer_matched=false`) or an anonymous reviewer alone cannot assert `POTENTIAL_FAKE_ENGAGEMENT` or trigger `PREPARE_REPORT`.
3. **Never confuse a 1-star review with a policy violation:** Harsh or dissatisfied 1-star complaints remain `GENUINE_NEGATIVE_FEEDBACK` with `RESPOND_TO_REVIEW`.
4. **Never infer competitor conflict from negative sentiment or unknown identity:** `POTENTIAL_COMPETITOR_CONFLICT` requires either explicit competitor redirection in review text or verified affiliation evidence; otherwise the post-processor strips the category.
5. **Never deploy automatic `PREPARE_REPORT` recommendations until evaluation thresholds pass:** Until an `AiEvaluationRun` for the active `prompt_version` satisfies all configurable thresholds (`gate_passed=true`), any `PREPARE_REPORT` action is downgraded to `HUMAN_REVIEW`.

---

## 2. Classification Taxonomy (10 Categories, Multi-Label)

| Category | Policy Violation? | Google Policy Code |
| --- | --- | --- |
| `POTENTIAL_FAKE_ENGAGEMENT` | Yes | `GBP-POL-FAKE-01` |
| `POTENTIAL_SPAM` | Yes | `GBP-POL-SPAM-02` |
| `POTENTIAL_COMPETITOR_CONFLICT` | Yes | `GBP-POL-COMP-03` |
| `POTENTIAL_CONFLICT_OF_INTEREST` | Yes | `GBP-POL-COI-04` |
| `HARASSMENT_OR_THREATS` | Yes | `GBP-POL-HARASS-05` |
| `HATE_OR_DISCRIMINATORY_CONTENT` | Yes | `GBP-POL-HATE-06` |
| `UNSUPPORTED_FACTUAL_ALLEGATION` | Yes | `GBP-POL-ALLEG-07` |
| `GENUINE_NEGATIVE_FEEDBACK` | No | — |
| `GENUINE_POSITIVE_FEEDBACK` | No | — |
| `UNCERTAIN` | No | — |

Reviews may receive one `primary_classification` and zero or more `secondary_classifications` (e.g., `POTENTIAL_SPAM` + `POTENTIAL_COMPETITOR_CONFLICT`).

---

## 3. Six-Stage Processing Pipeline

```mermaid
flowchart LR
    S1["Stage 1: Language Analysis"] --> S2["Stage 2: Text Pattern & Cluster Analysis"]
    S2 --> S3["Stage 3: Lawfully Authorized Context"]
    S3 --> S4["Stage 4: Versioned Policy Mapping"]
    S4 --> S5["Stage 5: 3 Independent 0-100 Scores"]
    S5 --> S6["Stage 6: Guardrails, Gate & Action"]
```

- **Stage 1 — Language Analysis:** Detects language (`en`, `es`, `fr`, `de`, `pt`, `ar`, etc.), sentiment (`positive`, `neutral`, `negative`, `mixed`), review intent, offensive/threatening markers, and concrete factual claims.
- **Stage 2 — Text Pattern Analysis:** Extracts repeated phrases, compares token Jaccard + word-bigram Dice similarity against same-location tenant peer reviews, detects near-duplicates (`>= 0.72`), and flags suspicious clusters when at least 3 reviews share high similarity.
- **Stage 3 — Contextual Analysis:** Restricts context to lawfully available, authorized inputs (review text, publication dates, business-provided operational records, metadata, owner-verified evidence). Records explicit `safeguard_checks_passed`.
- **Stage 4 — Policy Analysis:** Maps substantiated violations to versioned policy catalog entries (`google-gbp-policy-2026.1`) with policy explanation, verbatim excerpt, supporting evidence, missing evidence, confidence, and uncertainty notes.
- **Stage 5 — Independent Scoring (0–100):**
  - `violation_likelihood` (0–100)
  - `evidence_strength` (0–100)
  - `model_confidence` (0–100)
  - Explicitly labeled as internal assessment scores — **not** Google's probability of review removal.
- **Stage 6 — Recommended Action:** Outputs one of six exact actions: `HUMAN_REVIEW`, `REQUEST_MORE_EVIDENCE`, `PREPARE_REPORT`, `RESPOND_TO_REVIEW`, `NO_ACTION`, or `ESCALATE_FOR_MANUAL_INVESTIGATION`.

---

## 4. Performance, Versioning, Caching & Tenant Cost Controls

- **Asynchronous Execution & Retries:** `AiReviewIntelligenceEngine` executes Gemini calls asynchronously (`google-genai` `client.aio.models.generate_content`) with strict Pydantic JSON schema decoding (`GeminiStructuredDecision`) and bounded exponential backoff retries. Background ARQ jobs (`analyze_stored_review_job`) run inside `open_tenant_worker_session` with PostgreSQL RLS active.
- **Prompt & Policy Versioning:** Prompts live in `PROMPT_REGISTRY` (`rg-intel-v1.0.0`, default `rg-intel-v1.1.0`) paired with `POLICY_CATALOG_VERSION = "google-gbp-policy-2026.1"`.
- **Deterministic Caching & Full History:** Inputs are hashed with SHA-256 (`compute_analysis_fingerprint`). Matching `(tenant_id, review_id, input_fingerprint, prompt_version, auto_report_gate_passed)` returns cached results (`cache_hit=true`) at zero token cost. Setting `force_reanalysis=true` or changing `prompt_version` appends a new `review_analysis` row while marking earlier versions `is_latest=false`.
- **Per-Tenant Cost & Token Limits:** `subscriptions` stores `monthly_ai_cost_limit_usd`, `monthly_ai_token_limit`, and `ai_analysis_limit`. Each uncached execution logs `UsageRecord` metrics (`ai_tokens`, `ai_cost_microusd`, `ai_analysis_count`). Exceeding a tenant limit raises HTTP `429 AI_BUDGET_EXCEEDED`.

---

## 5. Evaluation Suite & Quality Gating

The labeled evaluation dataset ([`eval_dataset.json`](../services/ai-intelligence/ai_intelligence/eval_dataset.json), version `rg-eval-multilingual-v1.0`) spans **10 industries** and **5 languages** (`en`, `es`, `fr`, `de`, `pt`) across all 10 categories, including harsh 1-star genuine reviews and unmatched anonymous reviewers.

`run_evaluation_suite` computes:
- **Precision**, **Recall**, and **F1 Score**
- **False-Positive Rate (FPR)** and **False-Negative Rate (FNR)**
- **Overall & Per-Category Accuracy** across all 10 categories
- **Calibration Quality:** Expected Calibration Error (**ECE** across 5 bins) and **Brier Score**

Default `EvaluationThresholds` (configurable per run):
- `min_precision >= 0.85`
- `min_recall >= 0.85`
- `max_false_positive_rate <= 0.10`
- `max_false_negative_rate <= 0.15`
- `min_category_accuracy >= 0.85`
- `max_expected_calibration_error <= 0.18`
- `max_brier_score <= 0.20`

Results persist to PostgreSQL table `ai_evaluation_runs` (protected by `ENABLE` + `FORCE ROW LEVEL SECURITY`).

---

## 6. REST API Endpoints (`/api/v1/intelligence`)

| Method | Path | Required Permission | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/intelligence/analyze` | `reviews:analyze` | Ad-hoc 6-stage review classification |
| `POST` | `/api/v1/intelligence/reviews/{review_id}/analyze` | `reviews:analyze` | DB-backed review analysis with caching, peer clustering, DB evidence & history |
| `GET` | `/api/v1/intelligence/reviews/{review_id}/history` | `reviews:read` | Full versioned analysis history for a review |
| `GET` | `/api/v1/intelligence/prompts` | `reviews:read` | Prompt registry, 10 categories, 6 actions, and policy catalog |
| `GET` | `/api/v1/intelligence/budget` | `reviews:read` | Monthly tenant AI cost/token usage vs limits & auto-report gate state |
| `PATCH` | `/api/v1/intelligence/budget` | `billing:manage` | Update tenant monthly AI cost, token, and count limits |
| `POST` | `/api/v1/intelligence/evaluate` | `reviews:analyze` | Execute labeled evaluation suite & persist quality gate run |
| `GET` | `/api/v1/intelligence/evaluations` | `reviews:read` | List persisted evaluation runs & calibration breakdowns |
