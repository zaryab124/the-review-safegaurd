# Phase 5 — AI Evidence and Reporting Center Architecture

**Product:** AI ReviewGuard (IMPACT Enterprise)  
**Service Package:** [`services/reporting/reporting/`](../services/reporting/reporting/)  
**API Prefixes:** `/api/v1/evidence/*`, `/api/v1/reports/*`  
**Migration:** [`0005_phase5_evidence_and_reporting.py`](../apps/api/alembic/versions/0005_phase5_evidence_and_reporting.py)

---

## 1. Compliance Boundaries & Non-Guarantee Policy

AI ReviewGuard provides structured documentation, evidence management, and human-operated reporting workflows for legitimate Google Business Profile policy concerns:

- **No simulated Google submissions:** Moving a report to `SUBMITTED_EXTERNALLY` requires explicit human attestation (`human_submission_confirmed=true`) and an operator-recorded submission date after the user manually submits via Google's official portal.
- **No automated browser bots:** AI ReviewGuard never scrapes Google Maps, never bypasses Google access controls, and never runs unauthorized browser automation (`automated_submission_supported = false`).
- **No guaranteed removal claims:** Every report draft, analytics summary, and UI surface explicitly discloses that AI scores and recommendations are internal assessments only and never guarantee that Google will remove a review.

Official Google reporting references linked in every report dossier:
- Google Business Profile Reviews Management Tool: `https://support.google.com/business/workflow/9945796`
- Google Help Center — Flag inappropriate reviews: `https://support.google.com/business/answer/4596773`
- Google Prohibited & Restricted Content Policy: `https://support.google.com/contributionpolicy/answer/7400114`

---

## 2. Evidence Management & Upload Security

Supported evidence kinds (`EvidenceKind`):
- `screenshot` (`image/png`, `image/jpeg`, `image/webp`)
- `business_document` (`application/pdf`, `text/plain`, `text/csv`, `.docx`)
- `transaction_reference` (structured POS/invoice reference + source & date)
- `appointment_reference` (structured booking/schedule reference + source & date)
- `investigation_note` (internal investigator record + source & date)
- `outcome_evidence` (Google email decision screenshots/PDFs tagged `evidence_role="outcome"`)

### Multi-Layer File Validation & Malware Risk Scanning ([`security.py`](../services/reporting/reporting/security.py))
Every file upload undergoes:
1. **Filename Sanitization:** Rejects null bytes, path traversal (`..`, `/`, `\`), and dangerous/double executable extensions (`.exe`, `.js`, `.ps1`, `.svg`, `.html`, `.docm`, etc.).
2. **MIME & Size Allowlist:** Rejects empty files and files exceeding `EVIDENCE_MAX_FILE_SIZE_BYTES` (default 10 MB).
3. **Magic-Byte Signature Verification:** Verifies real PNG, JPEG, WEBP, PDF (`%PDF-`), UTF-8 text/CSV, or OOXML DOCX (`word/` structure + zip-bomb uncompressed limit + `vbaProject.bin` macro check).
4. **Malware & Active-Content Scan:** Quarantines EICAR signatures, Windows PE (`MZ`), Linux ELF (`\x7fELF`), Mach-O binaries, shell shebangs (`#!`), embedded `<script>` payloads, and PDF active directives (`/JavaScript`, `/JS`, `/Launch`, `/OpenAction`, `/EmbeddedFile`). Blocked attempts are durably written to `audit_logs` (`outcome="denied"`).
5. **Tenant-Isolated Blob Storage ([`evidence_storage.py`](../apps/api/app/services/evidence_storage.py)):** Files are stored strictly under `<root>/<tenant_id>/<review_id>/<uuid>_<sanitized>` with `resolve().is_relative_to(root)` containment, SHA-256 digests, and `X-Content-Type-Options: nosniff` on download.
6. **Append-Only Evidence History (`evidence_events`):** Every upload, metadata update, verification, report link, and download writes a tenant-isolated, RLS-protected `evidence_events` record.

---

## 3. Structured AI Report Preparation (11 Required Fields)

`ReportDraftingService.build_structured_report()` generates a complete structured report containing:

1. `business_name`
2. `google_location`
3. `review_reference` (review ID, Google review ID, platform, reviewer display name, star rating, published date)
4. `original_review_text`
5. `suspected_policy_category`
6. `relevant_google_policy` (policy code, version, policy name, explanation)
7. `exact_content_supporting_concern`
8. `supporting_evidence` (and linked `outcome_evidence`)
9. `violation_explanation`
10. `missing_information`
11. `recommended_reporting_action`

Business owners can review AI classifications, examine supporting evidence, edit draft fields (incrementing `draft_version` and writing `draft_edited` to `report_events`), and approve or reject recommendations.

---

## 4. Exact 11-State Report Workflow

```mermaid
flowchart LR
    DETECTED --> INVESTIGATING
    DETECTED --> NEEDS_EVIDENCE
    INVESTIGATING --> NEEDS_EVIDENCE
    INVESTIGATING --> READY_FOR_APPROVAL
    NEEDS_EVIDENCE --> READY_FOR_APPROVAL
    READY_FOR_APPROVAL --> APPROVED
    READY_FOR_APPROVAL --> NEEDS_EVIDENCE
    APPROVED --> SUBMITTED_EXTERNALLY
    SUBMITTED_EXTERNALLY --> UNDER_REVIEW
    UNDER_REVIEW --> REMOVED
    UNDER_REVIEW --> NOT_REMOVED
    NOT_REMOVED --> APPEALED
    APPEALED --> UNDER_REVIEW
    APPEALED --> REMOVED
    APPEALED --> NOT_REMOVED
    REMOVED --> CLOSED
    NOT_REMOVED --> CLOSED
```

- `READY_FOR_APPROVAL` → `APPROVED` requires `Permission.REPORTS_APPROVE` via `POST /api/v1/reports/{id}/approve`.
- `APPROVED` → `SUBMITTED_EXTERNALLY` requires `Permission.REPORTS_SUBMIT` and `human_submission_confirmed=true` via `POST /api/v1/reports/{id}/record-submission`.
- Every transition and draft edit is recorded in append-only `report_events` and `audit_logs`.

---

## 5. REST API Reference

### Evidence (`/api/v1/evidence`)
| Method | Path | Permission | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/evidence/upload` | `evidence:manage` | Multipart upload (screenshot/document/outcome) with malware scan |
| `POST` | `/api/v1/evidence/records` | `evidence:manage` | Add transaction/appointment ref or investigation note |
| `GET` | `/api/v1/evidence/reviews/{review_id}` | `evidence:read` | List evidence & history linked to a review |
| `GET` | `/api/v1/evidence/{evidence_id}/history` | `evidence:read` | Retrieve append-only `evidence_events` history |
| `PATCH` | `/api/v1/evidence/{evidence_id}` | `evidence:manage` | Verify/reject evidence or link to a report |
| `GET` | `/api/v1/evidence/{evidence_id}/download` | `evidence:read` | Secure tenant-scoped file download |

### Reporting Center (`/api/v1/reports`)
| Method | Path | Permission | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/reports/prepare` | `reports:draft` | Prepare 11-field AI report draft |
| `GET` | `/api/v1/reports` | `reports:read` | List cases filtered by 11-state workflow status |
| `GET` | `/api/v1/reports/analytics` | `reports:read` | Reporting analytics (detected, approved, submitted, outcomes, appeals, time-to-resolution) |
| `GET` | `/api/v1/reports/{report_id}` | `reports:read` | Full 11-field dossier, evidence, Google guidance, and audit trail |
| `PATCH` | `/api/v1/reports/{report_id}` | `reports:draft` | Edit report draft (increments `draft_version`) |
| `POST` | `/api/v1/reports/{report_id}/transition` | `reports:draft` | Validated workflow transition |
| `POST` | `/api/v1/reports/{report_id}/approve` | `reports:approve` | Human owner approval (`READY_FOR_APPROVAL -> APPROVED`) |
| `POST` | `/api/v1/reports/{report_id}/reject` | `reports:approve` | Reject recommendation with mandatory reason |
| `POST` | `/api/v1/reports/{report_id}/record-submission` | `reports:submit` | Record human-confirmed external Google submission date & case ID |
| `POST` | `/api/v1/reports/{report_id}/record-outcome` | `reports:submit` | Record Google's response, outcome (`REMOVED`/`NOT_REMOVED`), or `APPEALED` |
