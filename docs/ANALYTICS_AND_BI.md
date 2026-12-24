# Phase 7 — Review Analytics and Business Intelligence Architecture

**Product:** AI ReviewGuard (IMPACT Enterprise)  
**Backend Modules:** [`analytics_engine.py`](../apps/api/app/services/analytics_engine.py), [`analytics_export.py`](../apps/api/app/services/analytics_export.py), [`analytics_service.py`](../apps/api/app/services/analytics_service.py)  
**API Prefix:** `/api/v1/analytics/*`  
**Migration:** [`0007_phase7_analytics_schedules.py`](../apps/api/alembic/versions/0007_phase7_analytics_schedules.py)

---

## 1. Dashboard & Advanced Analytics

All queries are strictly isolated by `tenant_id` (enforced both in SQLAlchemy predicates and PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY`) and support `start_date`, `end_date`, `location_id`, and `client_id` filters.

### Dashboard KPIs
- Total review count & period-over-period review growth (current window vs equal-length prior window)
- Average rating & 1★–5★ rating distribution
- Positive, neutral, and negative sentiment distribution
- Potential policy violation distribution (joined with latest Phase 4 `review_analysis` records)
- Location comparison (volume, avg rating, positive %, response rate, avg response time, violations, unresolved complaints, top complaint)
- Response rate (%) & average/median response time (hours)
- Unresolved customer complaints count & prioritized queue

### Advanced BI Algorithms
- **Frequently Mentioned Complaints:** Extracts 8 universal themes across negative reviews (`slow_delivery`, `staff_communication`, `wait_time`, `billing_pricing`, `product_quality`, `cleanliness_facility`, `support_followup`, `order_accuracy`) with mention count, share of negative reviews, affected locations, and supporting review IDs.
- **Product & Service Feedback Extraction:** Classifies extracted themes into `product` vs `service` dimensions with positive vs negative mention counts and net satisfaction percentage.
- **Customer Satisfaction Trends:** Daily (≤ 45 days) or weekly (> 45 days) series tracking review volume, average rating, positive/negative share, response rate, and anomaly markers.
- **Emerging Complaint Detection:** Splits the active window at its midpoint and flags complaint themes rising by ≥ 25% (`recent_mentions >= 2` and `recent_mentions > earlier_mentions`).
- **Review Similarity Clusters:** Runs pairwise token Jaccard + bigram Dice similarity (`≥ 0.62`) to group duplicated or coordinated reviews with shared 3-gram phrases and affected locations.
- **Sudden Review-Volume Anomaly Detection:** Computes daily review volume mean & standard deviation across the window, flagging days with `count >= 3` and either `z_score >= 1.6` or `multiplier >= 2.2x` baseline.

---

## 2. Grounded AI Insights

Every entry in `ai_insights` is deterministically grounded in actual reviews returned by the tenant-scoped query:
- Emits concrete executive summaries (e.g., recurring multi-location complaints, emerging complaint deltas, rising positive product quality mentions, volume spikes, and similarity clusters).
- Always includes exact `supporting_review_count`, `supporting_review_ids`, and `affected_locations`.
- Emits zero insights when no supporting review data exists (preventing fabricated metrics).

---

## 3. Agency Analytics, CSV/PDF Exports & Scheduled Summaries

- **Multi-Client & Multi-Location Comparisons:** `/api/v1/analytics/agency` and `/api/v1/analytics/agency/clients/{client_id}`.
- **Native Exports (`/api/v1/analytics/export?format=csv|pdf`):** Streams real UTF-8 CSV files and valid multi-page native PDF 1.4 (`%PDF-1.4`) executive reports with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
- **Scheduled Reporting Summaries (`analytics_report_schedules`):** Tenant-isolated, RLS-protected table storing `daily`, `weekly`, or `monthly` schedules (`pdf`, `csv`, or `both`) with email recipient lists, immediate `run-now` dispatch, and ARQ background cron execution (`dispatch_scheduled_analytics_cron`).

---

## 4. REST API Reference (`/api/v1/analytics`)

| Method | Path | Permission | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/analytics/dashboard` | `reviews:read` | Dashboard + advanced analytics + grounded AI insights |
| `GET` | `/api/v1/analytics/agency` | `clients:read` | Multi-client & multi-location comparative BI |
| `GET` | `/api/v1/analytics/agency/clients/{client_id}` | `clients:read` | Client-specific analytics report |
| `GET` | `/api/v1/analytics/export` | `reports:read` | Download real `CSV` or `PDF` report (`?format=csv\|pdf`) |
| `GET` | `/api/v1/analytics/schedules` | `reports:read` | List scheduled reporting summaries |
| `POST` | `/api/v1/analytics/schedules` | `reports:draft` | Create a scheduled reporting summary |
| `PATCH` | `/api/v1/analytics/schedules/{schedule_id}` | `reports:draft` | Update/pause/resume a schedule |
| `DELETE` | `/api/v1/analytics/schedules/{schedule_id}` | `reports:draft` | Delete a schedule |
| `POST` | `/api/v1/analytics/schedules/{schedule_id}/run-now` | `reports:draft` | Queue immediate summary dispatch |
