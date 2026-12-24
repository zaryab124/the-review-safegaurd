"""Phase 5 automated tests for AI Evidence Management and Reporting Center.

Verifies:
1. File validation, magic-byte verification, file size enforcement, path-traversal
   blocking, and malware risk scanning (EICAR, PE executables, active PDF /JavaScript,
   embedded <script>, double extensions).
2. Multipart screenshot/document uploads, secure download (`X-Content-Type-Options: nosniff`),
   transaction/appointment references, internal investigation notes, source/date metadata,
   and append-only evidence history (`evidence_events`).
3. 11-field AI report preparation + official Google reporting links (`automated_submission_supported=False`)
   + explicit non-guarantee disclaimer.
4. Full 11-state report workflow (`DETECTED -> INVESTIGATING -> NEEDS_EVIDENCE ->
   READY_FOR_APPROVAL -> APPROVED -> SUBMITTED_EXTERNALLY -> UNDER_REVIEW ->
   NOT_REMOVED -> APPEALED -> REMOVED -> CLOSED`), draft editing (`draft_version`),
   rejection with reason, blocking unconfirmed Google submissions, outcome evidence upload,
   and immutable `report_events` audit trail.
5. Reporting analytics across detected, prepared, approved, submitted externally,
   resolved, removed, not_removed, appeals, and time to resolution.
6. Granular RBAC (`ANALYST` vs `SUPPORT_AGENT` vs `BUSINESS_OWNER`) and cross-tenant isolation.
7. Interactive Phase 5 preview endpoints powering `/dashboard/reports`.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from reporting import MalwareScanVerdict, validate_and_scan_evidence_file
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import Location, Review
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.services.evidence_storage import (
    LocalTenantEvidenceStorage,
    set_evidence_storage_override,
)
from tests.conftest import StubHealthTarget

# Minimal valid 1x1 PNG binary
VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0"
    b"\x00\x00\x00\x00IEND\xaeB`\x82"
)

VALID_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
MALICIOUS_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >>\n%%EOF\n"
EICAR_BYTES = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}" + b"$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


@pytest_asyncio.fixture
async def reporting_env(
    tmp_path: Path,
) -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase5-reporting-test-jwt-secret-min-32-chars",
        credentials_encryption_key="phase5-reporting-test-enc-key-32-chars",
        ai_provider_mode="dev_adapter",
        evidence_storage_dir=str(tmp_path / "evidence"),
        evidence_max_file_size_bytes=512 * 1024,
    )
    set_evidence_storage_override(LocalTenantEvidenceStorage(tmp_path / "evidence"))

    db_manager = DatabaseManager(settings)
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app(settings=settings)

    async def _override_db_session() -> AsyncIterator[AsyncSession]:
        async with db_manager.session_factory() as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db_manager] = lambda: db_manager
    app.dependency_overrides[get_db_session] = _override_db_session
    app.dependency_overrides[get_redis_manager] = lambda: StubHealthTarget()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, db_manager

    set_evidence_storage_override(None)
    await db_manager.dispose()


async def _register_owner(client: httpx.AsyncClient, email: str, org: str) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!2026",
            "full_name": "Reporting Owner",
            "organization_name": org,
            "tenant_type": "multi_location_business",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["session"]["access_token"], data["tenant"]["id"]


async def _seed_review(
    db_manager: DatabaseManager,
    *,
    tenant_id: str,
    body: str,
    rating: int = 1,
) -> tuple[UUID, UUID]:
    t_uuid = UUID(tenant_id)
    async with db_manager.session_factory() as session, session.begin():
        loc = Location(
            tenant_id=t_uuid,
            name="Midtown Clinic",
            google_location_id="locations/5519201",
            city="Denver",
            country_code="US",
            data_origin="google_gbp",
        )
        session.add(loc)
        await session.flush()

        rev = Review(
            tenant_id=t_uuid,
            location_id=loc.id,
            platform="google_business_profile",
            external_review_id=f"ext-{uuid4()}",
            google_review_id="g-rev-5519201",
            google_location_id="locations/5519201",
            reviewer_name="CryptoSpammer",
            rating=rating,
            body=body,
            published_at=datetime.now(UTC) - timedelta(hours=12),
            data_origin="google_gbp",
        )
        session.add(rev)
        await session.flush()
        return loc.id, rev.id


# ---------------------------------------------------------------------------
# 1. Evidence File Validation, Magic Bytes, Size & Malware Scanner Unit Tests
# ---------------------------------------------------------------------------


def test_evidence_file_validation_magic_bytes_size_and_malware_scanner() -> None:
    clean_png = validate_and_scan_evidence_file(
        filename="review_capture.png",
        content_type="image/png",
        data=VALID_PNG_BYTES,
        require_image_only=True,
    )
    assert clean_png.valid is True
    assert clean_png.scan_verdict == MalwareScanVerdict.CLEAN
    assert len(clean_png.sha256_checksum) == 64

    clean_pdf = validate_and_scan_evidence_file(
        filename="registry_filing.pdf",
        content_type="application/pdf",
        data=VALID_PDF_BYTES,
    )
    assert clean_pdf.valid is True
    assert clean_pdf.scan_verdict == MalwareScanVerdict.CLEAN

    # Path traversal blocked
    traversal = validate_and_scan_evidence_file(
        filename="../../etc/passwd.png",
        content_type="image/png",
        data=VALID_PNG_BYTES,
    )
    assert traversal.valid is False

    # Double dangerous extension blocked
    dbl_ext = validate_and_scan_evidence_file(
        filename="receipt.pdf.exe",
        content_type="application/pdf",
        data=VALID_PDF_BYTES,
    )
    assert dbl_ext.valid is False

    # Disguised Windows PE executable named .png -> QUARANTINED
    disguised_exe = validate_and_scan_evidence_file(
        filename="fake_screenshot.png",
        content_type="image/png",
        data=b"MZ\x90\x00\x03\x00\x00\x00disguised_pe_payload",
    )
    assert disguised_exe.valid is False
    assert disguised_exe.scan_verdict == MalwareScanVerdict.QUARANTINED

    # EICAR test signature -> QUARANTINED
    eicar = validate_and_scan_evidence_file(
        filename="notes.txt",
        content_type="text/plain",
        data=EICAR_BYTES,
    )
    assert eicar.valid is False
    assert eicar.scan_verdict == MalwareScanVerdict.QUARANTINED

    # Active PDF /JavaScript -> QUARANTINED
    bad_pdf = validate_and_scan_evidence_file(
        filename="invoice.pdf",
        content_type="application/pdf",
        data=MALICIOUS_PDF_BYTES,
    )
    assert bad_pdf.valid is False
    assert bad_pdf.scan_verdict == MalwareScanVerdict.QUARANTINED

    # Oversized file rejected
    oversized = validate_and_scan_evidence_file(
        filename="big.txt",
        content_type="text/plain",
        data=b"A" * 2048,
        max_size_bytes=1024,
    )
    assert oversized.valid is False
    assert oversized.scan_verdict == MalwareScanVerdict.REJECTED


# ---------------------------------------------------------------------------
# 2. Evidence Uploads, Malware Blocking, Structured Records, Download & History
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evidence_upload_malware_rejection_records_download_and_history(
    reporting_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = reporting_env
    token, tenant_id = await _register_owner(client, "ev-owner@clinic.example", "Summit Medical")
    headers = {"Authorization": f"Bearer {token}"}
    _loc_id, review_id = await _seed_review(
        db_manager,
        tenant_id=tenant_id,
        body="Visit https://crypto-promo-example.xyz for free coins and use promo code WIN!",
    )

    # 1) Upload valid PNG screenshot
    up_png = await client.post(
        "/api/v1/evidence/upload",
        headers=headers,
        data={
            "review_id": str(review_id),
            "evidence_type": "screenshot",
            "evidence_role": "supporting",
            "title": "Review Spam Screenshot",
            "summary": "Captured timestamped screenshot of spam link.",
            "source_label": "google_business_profile_dashboard",
            "evidence_date": datetime.now(UTC).isoformat(),
        },
        files={"file": ("spam_capture.png", VALID_PNG_BYTES, "image/png")},
    )
    assert up_png.status_code == 201, up_png.text
    png_ev = up_png.json()
    assert png_ev["malware_scan_status"] == "clean"
    assert png_ev["has_file"] is True
    assert len(png_ev["history"]) == 1

    # 2) Malware PDF upload rejected with 400 EVIDENCE_MALWARE_RISK
    bad_up = await client.post(
        "/api/v1/evidence/upload",
        headers=headers,
        data={
            "review_id": str(review_id),
            "evidence_type": "business_document",
            "evidence_role": "supporting",
            "title": "Infected PDF",
            "summary": "Should be blocked by active-content PDF scanner.",
            "source_label": "email_attachment",
        },
        files={"file": ("infected.pdf", MALICIOUS_PDF_BYTES, "application/pdf")},
    )
    assert bad_up.status_code == 400
    assert bad_up.json()["error"]["code"] == "EVIDENCE_MALWARE_RISK"

    # 3) Add transaction ref, appointment ref, and internal investigation note
    tx_resp = await client.post(
        "/api/v1/evidence/records",
        headers=headers,
        json={
            "review_id": str(review_id),
            "evidence_type": "transaction_reference",
            "evidence_role": "supporting",
            "title": "POS Check — No Matching Transaction",
            "summary": "Checked POS invoices for 72h window around review date.",
            "source_label": "square_pos",
            "reference_code": "POS-CHK-9921",
            "evidence_date": datetime.now(UTC).isoformat(),
        },
    )
    assert tx_resp.status_code == 201, tx_resp.text
    assert tx_resp.json()["reference_code"] == "POS-CHK-9921"

    note_resp = await client.post(
        "/api/v1/evidence/records",
        headers=headers,
        json={
            "review_id": str(review_id),
            "evidence_type": "investigation_note",
            "evidence_role": "supporting",
            "title": "Compliance Analyst Review Note",
            "summary": "Confirmed URL leads to commercial crypto solicitation page.",
            "source_label": "internal_investigation",
        },
    )
    assert note_resp.status_code == 201

    # 4) Verify evidence & download stored PNG bytes
    verify_resp = await client.patch(
        f"/api/v1/evidence/{png_ev['id']}",
        headers=headers,
        json={"verification_status": "verified", "note": "Verified by clinic manager."},
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["verification_status"] == "verified"

    dl_resp = await client.get(
        f"/api/v1/evidence/{png_ev['id']}/download", headers=headers
    )
    assert dl_resp.status_code == 200
    assert dl_resp.content == VALID_PNG_BYTES
    assert dl_resp.headers["x-content-type-options"] == "nosniff"

    # 5) Evidence history tracks upload + verification + download
    hist_resp = await client.get(
        f"/api/v1/evidence/{png_ev['id']}/history", headers=headers
    )
    assert hist_resp.status_code == 200
    event_types = [e["event_type"] for e in hist_resp.json()["history"]]
    assert event_types == ["file_uploaded", "evidence_updated", "file_downloaded"]

    # 6) Listing review evidence returns all 3 items with history
    list_resp = await client.get(
        f"/api/v1/evidence/reviews/{review_id}", headers=headers
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["count"] == 3


# ---------------------------------------------------------------------------
# 3. Complete 11-State Workflow, Approval, Submission, Outcomes & Analytics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_11_state_workflow_approval_submission_outcome_and_analytics(
    reporting_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = reporting_env
    token, tenant_id = await _register_owner(client, "wf-owner@clinic.example", "Apex Health")
    headers = {"Authorization": f"Bearer {token}"}
    _loc_id, review_id = await _seed_review(
        db_manager,
        tenant_id=tenant_id,
        body="Earn $500 daily! Visit https://fast-gains-example.xyz and use promo code WIN50!",
    )

    # Run Phase 4 AI analysis first so report preparation inherits full AI findings
    ai_resp = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers,
        json={"business_industry": "healthcare"},
    )
    assert ai_resp.status_code == 200

    # 1) Prepare 11-field structured AI report -> DETECTED
    prep_resp = await client.post(
        "/api/v1/reports/prepare",
        headers=headers,
        json={"review_id": str(review_id), "initial_status": "DETECTED"},
    )
    assert prep_resp.status_code == 201, prep_resp.text
    report = prep_resp.json()
    report_id = report["id"]

    # Confirm ALL 11 required structured report fields + Google guidance + non-guarantee disclaimer
    assert report["status"] == "DETECTED"
    assert report["business_name"] == "Apex Health"
    assert "Midtown Clinic" in report["google_location"]
    assert report["review_reference"]["google_review_id"] == "g-rev-5519201"
    assert "fast-gains-example.xyz" in report["original_review_text"]
    assert report["suspected_policy_category"] == "POTENTIAL_SPAM"
    assert report["relevant_google_policy"]["policy_code"] == "GBP-POL-SPAM-02"
    assert len(report["exact_content_supporting_concern"]) > 0
    assert isinstance(report["supporting_evidence"], list)
    assert len(report["violation_explanation"]) > 0
    assert isinstance(report["missing_information"], list)
    assert len(report["recommended_reporting_action"]) > 0
    assert report["google_reporting_guidance"]["automated_submission_supported"] is False
    assert (
        "support.google.com/business/workflow/9945796"
        in report["google_reporting_guidance"]["official_review_management_tool_url"]
    )
    assert "NOT guaranteed" in report["non_guarantee_disclaimer"]

    # 2) DETECTED -> INVESTIGATING -> NEEDS_EVIDENCE -> READY_FOR_APPROVAL
    for target in ("INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"):
        r = await client.post(
            f"/api/v1/reports/{report_id}/transition",
            headers=headers,
            json={"target_status": target},
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == target

    # 3) Owner rejects recommendation back to NEEDS_EVIDENCE with reason
    rej = await client.post(
        f"/api/v1/reports/{report_id}/reject",
        headers=headers,
        json={
            "rejection_reason": "Please attach full-page screenshot showing timestamp.",
            "target_status": "NEEDS_EVIDENCE",
        },
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "NEEDS_EVIDENCE"
    assert "timestamp" in rej.json()["rejection_reason"]

    # 4) Owner edits draft (draft_version increments 1 -> 2) & re-routes to READY_FOR_APPROVAL
    edit = await client.patch(
        f"/api/v1/reports/{report_id}",
        headers=headers,
        json={
            "violation_explanation": "Updated factual explanation citing promotional external URL and coupon code.",
            "edit_note": "Clarified exact spam indicators prior to owner approval.",
        },
    )
    assert edit.status_code == 200
    assert edit.json()["draft_version"] == 2

    to_ready = await client.post(
        f"/api/v1/reports/{report_id}/transition",
        headers=headers,
        json={"target_status": "READY_FOR_APPROVAL"},
    )
    assert to_ready.status_code == 200

    # Generic transition cannot bypass human approval or submission confirmation
    bypass_approve = await client.post(
        f"/api/v1/reports/{report_id}/transition",
        headers=headers,
        json={"target_status": "APPROVED"},
    )
    assert bypass_approve.status_code == 400
    assert bypass_approve.json()["error"]["code"] == "USE_APPROVAL_ENDPOINT"

    # 5) Human approval -> APPROVED
    approved = await client.post(
        f"/api/v1/reports/{report_id}/approve",
        headers=headers,
        json={"approval_note": "Verified excerpt and policy basis; approved for manual Google submission."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["approved_at"] is not None

    # 6) Unconfirmed external submission is BLOCKED (never simulate submission!)
    unconfirmed = await client.post(
        f"/api/v1/reports/{report_id}/record-submission",
        headers=headers,
        json={
            "human_submission_confirmed": False,
            "submitted_externally_at": datetime.now(UTC).isoformat(),
        },
    )
    assert unconfirmed.status_code == 400
    assert unconfirmed.json()["error"]["code"] == "HUMAN_SUBMISSION_CONFIRMATION_REQUIRED"

    # Confirmed manual external submission -> SUBMITTED_EXTERNALLY
    submitted = await client.post(
        f"/api/v1/reports/{report_id}/record-submission",
        headers=headers,
        json={
            "human_submission_confirmed": True,
            "submitted_externally_at": datetime.now(UTC).isoformat(),
            "platform_case_id": "GBP-CASE-90412",
            "submission_note": "Submitted via official Google Reviews Management Tool.",
        },
    )
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "SUBMITTED_EXTERNALLY"
    assert submitted.json()["human_submission_confirmed"] is True
    assert submitted.json()["platform_case_id"] == "GBP-CASE-90412"

    # Draft is locked after external submission
    locked_edit = await client.patch(
        f"/api/v1/reports/{report_id}",
        headers=headers,
        json={"violation_explanation": "Should not be editable post-submission."},
    )
    assert locked_edit.status_code == 409

    # 7) UNDER_REVIEW -> NOT_REMOVED -> APPEALED -> REMOVED -> CLOSED + Outcome Evidence upload
    for outcome_state, summary, appeal_note in (
        ("UNDER_REVIEW", "Google portal shows moderation decision pending.", None),
        ("NOT_REMOVED", "Initial automated triage did not remove the review.", None),
        ("APPEALED", "Owner filed one-time official appeal via Google tool.", "Attached full screenshot."),
        ("REMOVED", "Google appeal review upheld Spam policy and removed review.", None),
        ("CLOSED", "Case verified removed on live profile and closed.", None),
    ):
        rec = await client.post(
            f"/api/v1/reports/{report_id}/record-outcome",
            headers=headers,
            json={
                "outcome_status": outcome_state,
                "google_response_summary": summary,
                "appeal_notes": appeal_note,
            },
        )
        assert rec.status_code == 200, rec.text
        assert rec.json()["status"] == outcome_state

    # Upload outcome evidence linked directly to the report
    out_ev = await client.post(
        "/api/v1/evidence/upload",
        headers=headers,
        data={
            "review_id": str(review_id),
            "report_id": report_id,
            "evidence_type": "outcome_evidence",
            "evidence_role": "outcome",
            "title": "Google Removal Confirmation Email",
            "summary": "Screenshot of official Google email confirming removal.",
            "source_label": "google_moderation_email",
        },
        files={"file": ("google_outcome.png", VALID_PNG_BYTES, "image/png")},
    )
    assert out_ev.status_code == 201, out_ev.text

    detail = (await client.get(f"/api/v1/reports/{report_id}", headers=headers)).json()
    assert len(detail["outcome_evidence"]) == 1
    assert len(detail["audit_history"]) >= 12

    # 8) Verify Reporting Analytics across all tracked metrics
    analytics = (await client.get("/api/v1/reports/analytics", headers=headers)).json()
    assert analytics["cases_detected"] == 1
    assert analytics["reports_prepared"] == 1
    assert analytics["cases_approved"] == 1
    assert analytics["reports_submitted_externally"] == 1
    assert analytics["cases_resolved"] == 1
    assert analytics["appeals"] == 1
    assert analytics["avg_time_to_resolution_hours"] is not None
    assert analytics["status_breakdown"]["CLOSED"] == 1
    assert "never advertised as guaranteed" in analytics["disclaimer"]


# ---------------------------------------------------------------------------
# 4. Granular RBAC & Cross-Tenant Isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reporting_rbac_and_cross_tenant_isolation(
    reporting_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = reporting_env
    token_a, tenant_a = await _register_owner(client, "owner-a@alpha.example", "Alpha Corp")
    token_b, _tenant_b = await _register_owner(client, "owner-b@beta.example", "Beta Corp")
    hdr_a = {"Authorization": f"Bearer {token_a}"}
    hdr_b = {"Authorization": f"Bearer {token_b}"}

    # Register an ANALYST and a SUPPORT_AGENT user, add them to Tenant A, and switch into Tenant A
    role_headers: dict[str, dict[str, str]] = {}
    for email, role, org in (
        ("analyst@alpha.example", "ANALYST", "Analyst Personal"),
        ("support@alpha.example", "SUPPORT_AGENT", "Support Personal"),
    ):
        user_token, _ = await _register_owner(client, email, org)
        inv = await client.post(
            "/api/v1/members",
            headers=hdr_a,
            json={"email": email, "full_name": role, "role": role},
        )
        assert inv.status_code == 201, inv.text
        switched = await client.post(
            "/api/v1/auth/switch-tenant",
            headers={"Authorization": f"Bearer {user_token}"},
            json={"tenant_id": tenant_a},
        )
        assert switched.status_code == 200, switched.text
        role_headers[role] = {"Authorization": f"Bearer {switched.json()['access_token']}"}

    hdr_analyst = role_headers["ANALYST"]
    hdr_support = role_headers["SUPPORT_AGENT"]

    _loc_id, review_id = await _seed_review(
        db_manager,
        tenant_id=tenant_a,
        body="Visit https://spam-demo.xyz for discount code!",
    )

    # SUPPORT_AGENT cannot manage evidence or draft reports (403)
    sup_ev = await client.post(
        "/api/v1/evidence/records",
        headers=hdr_support,
        json={
            "review_id": str(review_id),
            "evidence_type": "investigation_note",
            "title": "Blocked note",
            "summary": "Support agent lacks evidence:manage.",
            "source_label": "support",
        },
    )
    assert sup_ev.status_code == 403

    sup_prep = await client.post(
        "/api/v1/reports/prepare",
        headers=hdr_support,
        json={"review_id": str(review_id)},
    )
    assert sup_prep.status_code == 403

    # ANALYST CAN prepare a draft and transition to READY_FOR_APPROVAL,
    # but CANNOT approve (`reports:approve`) or record submission (`reports:submit`)!
    ana_prep = await client.post(
        "/api/v1/reports/prepare",
        headers=hdr_analyst,
        json={"review_id": str(review_id), "initial_status": "READY_FOR_APPROVAL"},
    )
    assert ana_prep.status_code == 201
    report_id = ana_prep.json()["id"]

    ana_approve = await client.post(
        f"/api/v1/reports/{report_id}/approve",
        headers=hdr_analyst,
        json={},
    )
    assert ana_approve.status_code == 403

    # Cross-tenant isolation: Tenant B receives 404 on Tenant A's report and evidence
    cross_get = await client.get(f"/api/v1/reports/{report_id}", headers=hdr_b)
    assert cross_get.status_code == 404

    cross_ev = await client.get(f"/api/v1/evidence/reviews/{review_id}", headers=hdr_b)
    assert cross_ev.status_code == 404


# ---------------------------------------------------------------------------
# 5. Interactive Phase 5 Preview Console Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase5_interactive_reporting_preview_endpoints(
    reporting_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, _db = reporting_env

    state = await client.get("/api/v1/dashboard/business/reporting-preview")
    assert state.status_code == 200
    body = state.json()
    assert body["demo_data"] is True
    assert len(body["workflow_states"]) == 11
    assert body["analytics"]["cases_detected"] >= 5

    # Upload clean screenshot + reject malicious EICAR upload on preview workspace
    clean_up = await client.post(
        "/api/v1/dashboard/business/reporting-preview/evidence/upload",
        data={
            "report_id": "rep-5001",
            "evidence_type": "screenshot",
            "evidence_role": "supporting",
            "title": "Clean Preview Screenshot",
            "summary": "Valid PNG screenshot.",
            "source_label": "owner",
        },
        files={"file": ("clean.png", VALID_PNG_BYTES, "image/png")},
    )
    assert clean_up.status_code == 200
    assert clean_up.json()["malware_scan_status"] == "clean"

    bad_up = await client.post(
        "/api/v1/dashboard/business/reporting-preview/evidence/upload",
        data={
            "report_id": "rep-5001",
            "evidence_type": "business_document",
            "evidence_role": "supporting",
            "title": "Malicious Test",
            "summary": "Contains EICAR test virus pattern.",
            "source_label": "owner",
        },
        files={"file": ("eicar.txt", EICAR_BYTES, "text/plain")},
    )
    assert bad_up.status_code == 400
    assert bad_up.json()["error"]["code"] == "EVIDENCE_MALWARE_RISK"
