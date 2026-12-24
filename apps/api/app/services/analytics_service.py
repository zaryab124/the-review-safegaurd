"""Phase 7 DB-backed Tenant-Isolated Analytics, Exports & Scheduled Reporting Summaries."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ResourceNotFoundError
from app.db.models import (
    AnalyticsReportSchedule,
    AuditLog,
    Client,
    Location,
    Notification,
    Review,
    ReviewAnalysis,
    Tenant,
)
from app.services.agency_service import is_white_label_eligible
from app.services.analytics_engine import (
    AnalyticsReviewRecord,
    compute_business_and_agency_analytics,
)
from app.services.analytics_export import render_analytics_csv, render_analytics_pdf
from app.services.auth_service import slugify


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _compute_next_run(cadence: str, now: datetime | None = None) -> datetime:
    ref = now or datetime.now(UTC)
    if cadence == "daily":
        return ref + timedelta(days=1)
    if cadence == "monthly":
        return ref + timedelta(days=30)
    return ref + timedelta(days=7)


async def _load_tenant_review_records(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    location_id: UUID | None = None,
    client_id: UUID | None = None,
    allowed_client_ids: set[str] | None = None,
) -> tuple[list[AnalyticsReviewRecord], list[AnalyticsReviewRecord], str]:
    """Load strictly tenant-scoped current & prior-period review records."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    scope_label = tenant.name if tenant else "Workspace"

    # Validate explicit filters belong to this tenant (prevent cross-tenant probing)
    if location_id is not None:
        loc_obj = (
            await session.execute(
                select(Location).where(
                    Location.id == location_id, Location.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if loc_obj is None:
            raise ResourceNotFoundError("Location", str(location_id))
        scope_label = f"{scope_label} — {loc_obj.name}"

    if client_id is not None:
        cli_obj = (
            await session.execute(
                select(Client).where(
                    Client.id == client_id, Client.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if cli_obj is None:
            raise ResourceNotFoundError("Client", str(client_id))
        scope_label = f"{scope_label} — Client: {cli_obj.name}"

    # Pre-load tenant locations and clients strictly scoped by tenant_id
    locs = {
        loc.id: loc
        for loc in (
            await session.execute(select(Location).where(Location.tenant_id == tenant_id))
        )
        .scalars()
        .all()
    }
    clients = {
        cli.id: cli
        for cli in (
            await session.execute(select(Client).where(Client.tenant_id == tenant_id))
        )
        .scalars()
        .all()
    }

    # Latest Phase 4 AI analysis per review for this tenant
    analyses_rows = (
        await session.execute(
            select(ReviewAnalysis).where(
                ReviewAnalysis.tenant_id == tenant_id,
                ReviewAnalysis.is_latest.is_(True),
            )
        )
    ).scalars().all()
    analysis_by_review: dict[UUID, str] = {
        a.review_id: a.primary_category for a in analyses_rows
    }

    # Load tenant reviews matching optional location/client filters
    stmt = (
        select(Review)
        .where(Review.tenant_id == tenant_id)
        .order_by(Review.published_at.desc())
    )
    if location_id is not None:
        stmt = stmt.where(Review.location_id == location_id)
    if client_id is not None:
        matching_loc_ids = [
            lid for lid, loc in locs.items() if loc.client_id == client_id
        ]
        if matching_loc_ids:
            stmt = stmt.where(
                (Review.client_id == client_id)
                | (Review.location_id.in_(matching_loc_ids))
            )
        else:
            stmt = stmt.where(Review.client_id == client_id)

    all_reviews = (await session.execute(stmt)).scalars().all()

    if allowed_client_ids is not None:
        filtered_reviews = []
        for rev in all_reviews:
            loc = locs.get(rev.location_id)
            cid = rev.client_id or (loc.client_id if loc else None)
            if cid is not None and str(cid) in allowed_client_ids:
                filtered_reviews.append(rev)
        all_reviews = filtered_reviews

    def _to_record(rev: Review) -> AnalyticsReviewRecord:
        loc = locs.get(rev.location_id)
        cid = rev.client_id or (loc.client_id if loc else None)
        cli = clients.get(cid) if cid else None
        return AnalyticsReviewRecord(
            review_id=str(rev.id),
            location_id=str(rev.location_id),
            location_name=loc.name if loc else "Unknown Location",
            client_id=str(cid) if cid else None,
            client_name=cli.name if cli else None,
            rating=rev.rating,
            sentiment=rev.sentiment,
            body=rev.body or "",
            published_at=_ensure_utc(rev.published_at),
            owner_reply_text=rev.owner_reply_text,
            owner_reply_updated_at=(
                _ensure_utc(rev.owner_reply_updated_at)
                if rev.owner_reply_updated_at
                else None
            ),
            primary_violation_category=analysis_by_review.get(rev.id),
            workflow_status=rev.workflow_status,
        )

    now = datetime.now(UTC)
    resolved_end = _ensure_utc(end_date) if end_date else now
    if start_date is not None:
        resolved_start = _ensure_utc(start_date)
        window_delta = max(timedelta(days=1), resolved_end - resolved_start)
        prior_start = resolved_start - window_delta
        current_recs = [
            _to_record(r)
            for r in all_reviews
            if resolved_start <= _ensure_utc(r.published_at) <= resolved_end
        ]
        prior_recs = [
            _to_record(r)
            for r in all_reviews
            if prior_start <= _ensure_utc(r.published_at) < resolved_start
        ]
    else:
        # All-time current records; compare latest 30 days vs prior 30 days for growth
        current_recs = [_to_record(r) for r in all_reviews]
        cutoff_30 = resolved_end - timedelta(days=30)
        cutoff_60 = resolved_end - timedelta(days=60)
        prior_recs = [
            _to_record(r)
            for r in all_reviews
            if cutoff_60 <= _ensure_utc(r.published_at) < cutoff_30
        ]

    return current_recs, prior_recs, scope_label


async def get_tenant_analytics_report(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    location_id: UUID | None = None,
    client_id: UUID | None = None,
    allowed_client_ids: set[str] | None = None,
) -> dict[str, Any]:
    current_recs, prior_recs, scope_label = await _load_tenant_review_records(
        session,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
        client_id=client_id,
        allowed_client_ids=allowed_client_ids,
    )
    report = compute_business_and_agency_analytics(
        current_records=current_recs,
        prior_records=prior_recs,
        scope_label=scope_label,
        start_date=start_date,
        end_date=end_date,
        location_filter_id=str(location_id) if location_id else None,
        client_filter_id=str(client_id) if client_id else None,
    )
    # Include available tenant locations & clients for UI filter dropdowns (respecting manager scope)
    locs = (
        await session.execute(
            select(Location)
            .where(Location.tenant_id == tenant_id)
            .order_by(Location.name.asc())
        )
    ).scalars().all()
    clients = (
        await session.execute(
            select(Client)
            .where(Client.tenant_id == tenant_id)
            .order_by(Client.name.asc())
        )
    ).scalars().all()
    if allowed_client_ids is not None:
        clients = [c for c in clients if str(c.id) in allowed_client_ids]
        locs = [
            loc
            for loc in locs
            if loc.client_id is not None and str(loc.client_id) in allowed_client_ids
        ]

    report["available_locations"] = [
        {"id": str(loc.id), "name": loc.name, "client_id": str(loc.client_id) if loc.client_id else None}
        for loc in locs
    ]
    report["available_clients"] = [
        {"id": str(c.id), "name": c.name, "industry": c.industry} for c in clients
    ]

    # Attach active agency white-label report branding if eligible
    tenant_obj = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    wl_eligible, _ = await is_white_label_eligible(session, tenant_id=tenant_id)
    if tenant_obj is not None and wl_eligible and tenant_obj.white_label_settings:
        wl = tenant_obj.white_label_settings
        rb = wl.get("report_branding", {})
        brand_name = wl.get("brand_name") or tenant_obj.name
        report["white_label_branding"] = {
            "enabled": True,
            "brand_name": brand_name,
            "logo_url": wl.get("logo_url"),
            "primary_color_hex": wl.get("primary_color_hex", "#1D4ED8"),
            "secondary_color_hex": wl.get("secondary_color_hex", "#0F172A"),
            "header_title": rb.get("header_title") or f"{brand_name} — Executive Reputation Report",
            "footer_text": rb.get("footer_text") or f"Prepared by {brand_name}.",
            "hide_reviewguard_attribution": bool(
                rb.get("hide_reviewguard_attribution", False)
            ),
        }
    else:
        report["white_label_branding"] = {"enabled": False}
    return report


async def export_tenant_analytics(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    export_format: Literal["csv", "pdf"],
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    location_id: UUID | None = None,
    client_id: UUID | None = None,
    allowed_client_ids: set[str] | None = None,
) -> tuple[bytes, str, str]:
    report = await get_tenant_analytics_report(
        session,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
        client_id=client_id,
        allowed_client_ids=allowed_client_ids,
    )
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    wl = report.get("white_label_branding") or {}
    file_prefix = (
        f"{slugify(wl.get('brand_name', 'agency'))}-analytics"
        if wl.get("enabled")
        else "reviewguard-analytics"
    )
    if export_format == "pdf":
        return (
            render_analytics_pdf(report),
            "application/pdf",
            f"{file_prefix}-{stamp}.pdf",
        )
    return (
        render_analytics_csv(report),
        "text/csv; charset=utf-8",
        f"{file_prefix}-{stamp}.csv",
    )


# ---------------------------------------------------------------------------
# Scheduled Reporting Summaries CRUD & Dispatch
# ---------------------------------------------------------------------------


def serialize_schedule(row: AnalyticsReportSchedule) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "tenant_id": str(row.tenant_id),
        "client_id": str(row.client_id) if row.client_id else None,
        "location_id": str(row.location_id) if row.location_id else None,
        "name": row.name,
        "cadence": row.cadence,
        "export_format": row.export_format,
        "recipients": list(row.recipients or []),
        "is_active": row.is_active,
        "next_run_at": row.next_run_at.isoformat() if row.next_run_at else None,
        "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }


async def list_schedules(
    session: AsyncSession, *, tenant_id: UUID
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(AnalyticsReportSchedule)
            .where(AnalyticsReportSchedule.tenant_id == tenant_id)
            .order_by(AnalyticsReportSchedule.created_at.desc())
        )
    ).scalars().all()
    return [serialize_schedule(r) for r in rows]


async def create_schedule(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID | None,
    name: str,
    cadence: Literal["daily", "weekly", "monthly"],
    export_format: Literal["pdf", "csv", "both"],
    recipients: list[str],
    client_id: UUID | None = None,
    location_id: UUID | None = None,
) -> dict[str, Any]:
    if client_id is not None:
        exists = (
            await session.execute(
                select(Client.id).where(Client.id == client_id, Client.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
        if exists is None:
            raise ResourceNotFoundError("Client", str(client_id))
    if location_id is not None:
        exists = (
            await session.execute(
                select(Location.id).where(
                    Location.id == location_id, Location.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            raise ResourceNotFoundError("Location", str(location_id))

    row = AnalyticsReportSchedule(
        tenant_id=tenant_id,
        client_id=client_id,
        location_id=location_id,
        created_by_user_id=actor_user_id,
        name=name.strip(),
        cadence=cadence,
        export_format=export_format,
        recipients=[r.strip() for r in recipients if r.strip()],
        is_active=True,
        next_run_at=_compute_next_run(cadence),
    )
    session.add(row)
    await session.flush()

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="analytics.schedule_created",
            resource_type="analytics_report_schedule",
            resource_id=str(row.id),
            outcome="success",
            details={"cadence": cadence, "export_format": export_format},
        )
    )
    await session.flush()
    return serialize_schedule(row)


async def update_schedule(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    schedule_id: UUID,
    actor_user_id: UUID | None,
    updates: dict[str, Any],
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(AnalyticsReportSchedule).where(
                AnalyticsReportSchedule.id == schedule_id,
                AnalyticsReportSchedule.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("AnalyticsReportSchedule", str(schedule_id))

    for field_name in ("name", "cadence", "export_format", "recipients", "is_active"):
        if field_name in updates and updates[field_name] is not None:
            setattr(row, field_name, updates[field_name])
    if "cadence" in updates and updates["cadence"] is not None:
        row.next_run_at = _compute_next_run(row.cadence)

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="analytics.schedule_updated",
            resource_type="analytics_report_schedule",
            resource_id=str(row.id),
            outcome="success",
            details={"fields": sorted(updates.keys())},
        )
    )
    await session.flush()
    return serialize_schedule(row)


async def delete_schedule(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    schedule_id: UUID,
    actor_user_id: UUID | None,
) -> None:
    row = (
        await session.execute(
            select(AnalyticsReportSchedule).where(
                AnalyticsReportSchedule.id == schedule_id,
                AnalyticsReportSchedule.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("AnalyticsReportSchedule", str(schedule_id))

    await session.delete(row)
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="analytics.schedule_deleted",
            resource_type="analytics_report_schedule",
            resource_id=str(schedule_id),
            outcome="success",
        )
    )
    await session.flush()


async def dispatch_scheduled_summary_now(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    schedule_id: UUID,
    actor_user_id: UUID | None,
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(AnalyticsReportSchedule).where(
                AnalyticsReportSchedule.id == schedule_id,
                AnalyticsReportSchedule.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("AnalyticsReportSchedule", str(schedule_id))

    now = datetime.now(UTC)
    window_days = 1 if row.cadence == "daily" else (30 if row.cadence == "monthly" else 7)
    report = await get_tenant_analytics_report(
        session,
        tenant_id=tenant_id,
        start_date=now - timedelta(days=window_days),
        end_date=now,
        location_id=row.location_id,
        client_id=row.client_id,
    )
    dash = report["dashboard"]
    tenant_obj = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    wl_eligible, _ = await is_white_label_eligible(session, tenant_id=tenant_id)
    email_brand = (
        (tenant_obj.white_label_settings or {}).get("email_branding", {})
        if (tenant_obj is not None and wl_eligible and tenant_obj.white_label_settings)
        else {}
    )
    sender_name = email_brand.get("sender_name") or (
        (tenant_obj.white_label_settings or {}).get("brand_name")
        if (tenant_obj is not None and wl_eligible and tenant_obj.white_label_settings)
        else "AI ReviewGuard"
    )
    footer_sig = email_brand.get("footer_signature") or "Powered by AI ReviewGuard — IMPACT Enterprise"

    summary_body = (
        f"Scheduled {row.cadence.title()} Summary ({row.name}): "
        f"{dash['total_review_count']} reviews, {dash['average_rating']}/5.0 avg rating, "
        f"{dash['response_rate_pct']}% response rate, "
        f"{dash['unresolved_customer_complaints_count']} unresolved complaints, "
        f"{len(report['ai_insights'])} grounded AI insight(s). Format: {row.export_format.upper()}.\n\n"
        f"{footer_sig}"
    )

    notifications_created = 0
    for recipient in row.recipients or []:
        session.add(
            Notification(
                tenant_id=tenant_id,
                user_id=actor_user_id,
                channel="email",
                recipient=recipient,
                subject=f"[{sender_name}] {row.name} ({row.cadence.title()} Analytics Summary)",
                body=summary_body,
                status="queued",
                adapter_mode="dev_adapter",
                metadata_json={
                    "schedule_id": str(row.id),
                    "export_format": row.export_format,
                    "total_reviews": dash["total_review_count"],
                    "sender_name": sender_name,
                    "reply_to_email": email_brand.get("reply_to_email"),
                },
            )
        )
        notifications_created += 1

    row.last_run_at = now
    row.next_run_at = _compute_next_run(row.cadence, now)

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="analytics.schedule_dispatched",
            resource_type="analytics_report_schedule",
            resource_id=str(row.id),
            outcome="success",
            details={
                "recipients_count": notifications_created,
                "export_format": row.export_format,
            },
        )
    )
    await session.flush()
    return {
        "schedule": serialize_schedule(row),
        "notifications_queued": notifications_created,
        "summary_preview": summary_body,
    }
