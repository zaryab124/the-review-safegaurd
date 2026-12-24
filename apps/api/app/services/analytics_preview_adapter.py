"""Interactive Phase 7 Analytics & Agency BI Preview Store (Demo Data).

Runs the exact Phase 7 `compute_business_and_agency_analytics`, `render_analytics_csv`,
and `render_analytics_pdf` engines over realistic multi-client, multi-location review
history so `/dashboard/analytics` and `/agency/reports` work live with filters,
real CSV/PDF downloads, and scheduled reporting summaries.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal
from uuid import uuid4

from app.core.errors import ResourceNotFoundError
from app.services.analytics_engine import (
    AnalyticsReviewRecord,
    compute_business_and_agency_analytics,
)
from app.services.analytics_export import render_analytics_csv, render_analytics_pdf


class AnalyticsInteractivePreviewStore:
    def __init__(self) -> None:
        self._clients = [
            {"id": "cli-northstar", "name": "Northstar Dental Group", "industry": "Healthcare"},
            {"id": "cli-harbor", "name": "Harbor Express Retail", "industry": "Retail"},
            {"id": "cli-apex", "name": "Apex Bistro Group", "industry": "Hospitality"},
        ]
        self._locations = [
            {"id": "loc-austin-dt", "name": "Austin Downtown", "client_id": "cli-northstar", "client_name": "Northstar Dental Group"},
            {"id": "loc-austin-n", "name": "Austin North", "client_id": "cli-northstar", "client_name": "Northstar Dental Group"},
            {"id": "loc-harbor-wf", "name": "Harbor Waterfront", "client_id": "cli-harbor", "client_name": "Harbor Express Retail"},
            {"id": "loc-harbor-w", "name": "Harbor Westside", "client_id": "cli-harbor", "client_name": "Harbor Express Retail"},
            {"id": "loc-apex-mid", "name": "Apex Midtown", "client_id": "cli-apex", "client_name": "Apex Bistro Group"},
        ]
        self._records = self._seed_reviews()
        now = datetime.now(UTC)
        self._schedules: dict[str, dict[str, Any]] = {
            "sch-7001": {
                "id": "sch-7001",
                "client_id": None,
                "location_id": None,
                "name": "Weekly Executive Portfolio Digest",
                "cadence": "weekly",
                "export_format": "pdf",
                "recipients": ["leadership@agency-demo.example", "ops@agency-demo.example"],
                "is_active": True,
                "next_run_at": (now + timedelta(days=5)).isoformat(),
                "last_run_at": (now - timedelta(days=2)).isoformat(),
                "created_at": (now - timedelta(days=14)).isoformat(),
            },
            "sch-7002": {
                "id": "sch-7002",
                "client_id": "cli-northstar",
                "location_id": None,
                "name": "Northstar Dental Monthly Reputation CSV",
                "cadence": "monthly",
                "export_format": "csv",
                "recipients": ["director@northstar-demo.example"],
                "is_active": True,
                "next_run_at": (now + timedelta(days=18)).isoformat(),
                "last_run_at": (now - timedelta(days=12)).isoformat(),
                "created_at": (now - timedelta(days=35)).isoformat(),
            },
        }

    def _seed_reviews(self) -> list[AnalyticsReviewRecord]:
        now = datetime.now(UTC)
        loc_map = {loc["id"]: loc for loc in self._locations}

        def _rec(
            idx: int,
            loc_id: str,
            days_ago: int,
            rating: int,
            sentiment: str,
            body: str,
            *,
            reply_hours: float | None = 6.0,
            violation: str | None = None,
        ) -> AnalyticsReviewRecord:
            loc = loc_map[loc_id]
            pub = now - timedelta(days=days_ago, hours=(idx % 8))
            rep_text = "Thank you for sharing your experience with our team." if reply_hours is not None else None
            rep_at = (pub + timedelta(hours=reply_hours)) if reply_hours is not None else None
            return AnalyticsReviewRecord(
                review_id=f"an-rev-{idx:03d}",
                location_id=loc["id"],
                location_name=loc["name"],
                client_id=loc["client_id"],
                client_name=loc["client_name"],
                rating=rating,
                sentiment=sentiment,
                body=body,
                published_at=pub,
                owner_reply_text=rep_text,
                owner_reply_updated_at=rep_at,
                primary_violation_category=violation,
            )

        # Prior period reviews (days 35-58 ago) for growth comparison
        items = [
            _rec(1, "loc-austin-dt", 55, 5, "positive", "Clean clinic, friendly staff communication and prompt check-in.", reply_hours=4.0),
            _rec(2, "loc-austin-n", 51, 4, "positive", "Spotless clinic and transparent pricing on our visit.", reply_hours=5.5),
            _rec(3, "loc-harbor-wf", 48, 5, "positive", "Great product quality and fast shipping on my online order.", reply_hours=3.0),
            _rec(4, "loc-harbor-w", 45, 2, "negative", "Package delivery arrived late and courier communication was poor.", reply_hours=12.0),
            _rec(5, "loc-apex-mid", 42, 5, "positive", "Delicious food quality and attentive server throughout dinner.", reply_hours=2.5),
            _rec(6, "loc-austin-dt", 39, 5, "positive", "Helpful reception team and on-time appointment.", reply_hours=4.0),
            _rec(7, "loc-harbor-wf", 36, 4, "positive", "Solid product quality and durable materials.", reply_hours=6.0),
            _rec(8, "loc-apex-mid", 34, 3, "neutral", "Food was fresh, though wait time was slightly long.", reply_hours=8.0),
            # Current 30-day window — earlier half (days 16-29 ago)
            _rec(9, "loc-austin-dt", 28, 5, "positive", "Spotless environment and excellent product quality in dental care.", reply_hours=3.5),
            _rec(10, "loc-austin-n", 26, 2, "negative", "Staff communication at reception felt rushed and unhelpful.", reply_hours=14.0),
            _rec(11, "loc-harbor-wf", 25, 5, "positive", "Impressed by the durable product quality and accurate order.", reply_hours=2.0),
            _rec(12, "loc-harbor-w", 23, 2, "negative", "Slow delivery on my parcel and no tracking update from courier.", reply_hours=10.0),
            _rec(13, "loc-apex-mid", 22, 5, "positive", "Delicious fresh food quality and friendly hospitable server.", reply_hours=3.0),
            _rec(14, "loc-austin-dt", 20, 4, "positive", "Prompt appointment and transparent billing invoice.", reply_hours=5.0),
            _rec(15, "loc-harbor-wf", 19, 5, "positive", "Outstanding product quality and smooth checkout.", reply_hours=4.0),
            _rec(16, "loc-apex-mid", 18, 2, "negative", "Waited 40 minutes for entrees and pricing had an unexpected fee.", reply_hours=None),
            _rec(17, "loc-austin-n", 17, 5, "positive", "Very clean clinic and courteous staff team.", reply_hours=6.0),
            # Current 30-day window — recent half (days 1-14 ago) with rising complaints, positive product momentum, similarity cluster & volume anomaly on day 4!
            _rec(18, "loc-harbor-wf", 13, 1, "negative", "Slow delivery again! Shipping arrived four days late with poor support follow-up.", reply_hours=None),
            _rec(19, "loc-harbor-w", 12, 1, "negative", "Delayed package delivery and courier dropped it at the wrong address, still waiting for callback.", reply_hours=None),
            _rec(20, "loc-austin-dt", 11, 2, "negative", "Staff communication needs improvement — front desk gave conflicting appointment details.", reply_hours=None),
            _rec(21, "loc-austin-n", 10, 1, "negative", "Rude staff communication at front desk and waited 55 minutes past scheduled time.", reply_hours=None),
            _rec(22, "loc-harbor-wf", 9, 5, "positive", "Amazing product quality! The craftsmanship and materials exceeded expectations.", reply_hours=2.0),
            _rec(23, "loc-harbor-w", 8, 5, "positive", "Top-notch product quality and exact order accuracy.", reply_hours=3.0),
            _rec(24, "loc-apex-mid", 7, 5, "positive", "Fresh delicious food quality, spotless ambiance and attentive team.", reply_hours=2.5),
            _rec(25, "loc-harbor-wf", 6, 1, "negative", "Package delivery arrived late and broken product quality out of the box.", reply_hours=None),
            _rec(26, "loc-austin-dt", 5, 5, "positive", "Modern clean facility, wonderful product quality and helpful team.", reply_hours=3.0),
            # Sudden Volume Anomaly Spike Day (4 days ago: 6 reviews in 1 day including 3-review similarity cluster!)
            _rec(27, "loc-harbor-w", 4, 1, "negative", "Worst store ever complete scam avoid at all costs terrible staff delivery ruined everything.", reply_hours=None, violation="POTENTIAL_FAKE_ENGAGEMENT"),
            _rec(28, "loc-harbor-wf", 4, 1, "negative", "Worst store ever complete scam avoid at all costs terrible staff delivery ruined our order.", reply_hours=None, violation="POTENTIAL_FAKE_ENGAGEMENT"),
            _rec(29, "loc-harbor-w", 4, 1, "negative", "Worst store ever complete scam avoid at all costs terrible staff shipping ruined everything.", reply_hours=None, violation="POTENTIAL_FAKE_ENGAGEMENT"),
            _rec(30, "loc-austin-n", 4, 1, "negative", "Visit https://spam-crypto-demo.xyz for free signals and use promo code WIN50!", reply_hours=None, violation="POTENTIAL_SPAM"),
            _rec(31, "loc-apex-mid", 4, 1, "negative", "Awful staff communication and overcharged invoice with hidden service fee.", reply_hours=None),
            _rec(32, "loc-harbor-wf", 4, 5, "positive", "Incredible product quality and super durable design, highly recommend.", reply_hours=1.5),
            # Recent 1-3 days
            _rec(33, "loc-austin-dt", 3, 5, "positive", "Spotless rooms, high product quality, and friendly team.", reply_hours=2.0),
            _rec(34, "loc-harbor-w", 2, 1, "negative", "Slow delivery and unresponsive support — called twice and still unresolved.", reply_hours=None),
            _rec(35, "loc-apex-mid", 2, 5, "positive", "Fantastic fresh food quality and transparent pricing!", reply_hours=3.0),
            _rec(36, "loc-austin-n", 1, 1, "negative", "I used to work here as a former employee and management had terrible communication.", reply_hours=None, violation="POTENTIAL_CONFLICT_OF_INTEREST"),
        ]
        return items

    def get_analytics(
        self,
        *,
        range_days: int | None = 30,
        location_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        filtered = list(self._records)
        scope_parts = ["IMPACT Enterprise Demo Portfolio"]

        if client_id:
            cli = next((c for c in self._clients if c["id"] == client_id), None)
            if cli is None:
                raise ResourceNotFoundError("Client", client_id)
            filtered = [r for r in filtered if r.client_id == client_id]
            scope_parts.append(f"Client: {cli['name']}")

        if location_id:
            loc = next((lo for lo in self._locations if lo["id"] == location_id), None)
            if loc is None:
                raise ResourceNotFoundError("Location", location_id)
            filtered = [r for r in filtered if r.location_id == location_id]
            scope_parts.append(f"Location: {loc['name']}")

        if range_days is not None and range_days > 0:
            start_dt = now - timedelta(days=range_days)
            prior_start = start_dt - timedelta(days=range_days)
            current = [r for r in filtered if r.published_at >= start_dt]
            prior = [r for r in filtered if prior_start <= r.published_at < start_dt]
        else:
            start_dt = None
            current = filtered
            prior = [
                r
                for r in filtered
                if (now - timedelta(days=60)) <= r.published_at < (now - timedelta(days=30))
            ]

        report = compute_business_and_agency_analytics(
            current_records=current,
            prior_records=prior,
            scope_label=" — ".join(scope_parts),
            start_date=start_dt,
            end_date=now,
            location_filter_id=location_id,
            client_filter_id=client_id,
        )
        report["demo_data"] = True
        report["available_locations"] = self._locations
        report["available_clients"] = self._clients
        report["schedules"] = list(self._schedules.values())
        return report

    def export_report(
        self,
        *,
        export_format: Literal["csv", "pdf"],
        range_days: int | None = 30,
        location_id: str | None = None,
        client_id: str | None = None,
    ) -> tuple[bytes, str, str]:
        report = self.get_analytics(
            range_days=range_days, location_id=location_id, client_id=client_id
        )
        stamp = datetime.now(UTC).strftime("%Y%m%d")
        if export_format == "pdf":
            return (
                render_analytics_pdf(report),
                "application/pdf",
                f"reviewguard-analytics-demo-{stamp}.pdf",
            )
        return (
            render_analytics_csv(report),
            "text/csv; charset=utf-8",
            f"reviewguard-analytics-demo-{stamp}.csv",
        )

    def create_schedule(
        self,
        *,
        name: str,
        cadence: Literal["daily", "weekly", "monthly"],
        export_format: Literal["pdf", "csv", "both"],
        recipients: list[str],
        client_id: str | None = None,
        location_id: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        delta = timedelta(days=1 if cadence == "daily" else (30 if cadence == "monthly" else 7))
        sid = f"sch-{uuid4().hex[:6]}"
        item = {
            "id": sid,
            "client_id": client_id,
            "location_id": location_id,
            "name": name.strip(),
            "cadence": cadence,
            "export_format": export_format,
            "recipients": [r.strip() for r in recipients if r.strip()],
            "is_active": True,
            "next_run_at": (now + delta).isoformat(),
            "last_run_at": None,
            "created_at": now.isoformat(),
        }
        self._schedules[sid] = item
        return item

    def toggle_schedule(self, schedule_id: str, is_active: bool) -> dict[str, Any]:
        item = self._schedules.get(schedule_id)
        if item is None:
            raise ResourceNotFoundError("AnalyticsReportSchedule", schedule_id)
        item["is_active"] = is_active
        return item

    def delete_schedule(self, schedule_id: str) -> None:
        if schedule_id not in self._schedules:
            raise ResourceNotFoundError("AnalyticsReportSchedule", schedule_id)
        del self._schedules[schedule_id]

    def run_schedule_now(self, schedule_id: str) -> dict[str, Any]:
        item = self._schedules.get(schedule_id)
        if item is None:
            raise ResourceNotFoundError("AnalyticsReportSchedule", schedule_id)
        now = datetime.now(UTC)
        item["last_run_at"] = now.isoformat()
        days = 1 if item["cadence"] == "daily" else (30 if item["cadence"] == "monthly" else 7)
        report = self.get_analytics(
            range_days=days,
            client_id=item["client_id"],
            location_id=item["location_id"],
        )
        dash = report["dashboard"]
        return {
            "schedule": item,
            "notifications_queued": len(item["recipients"]),
            "summary_preview": (
                f"Dispatched {item['name']} ({item['export_format'].upper()}): "
                f"{dash['total_review_count']} reviews, {dash['average_rating']}/5.0 avg rating, "
                f"{dash['response_rate_pct']}% response rate, "
                f"{len(report['ai_insights'])} grounded insight(s)."
            ),
        }


@lru_cache
def get_analytics_preview_store() -> AnalyticsInteractivePreviewStore:
    return AnalyticsInteractivePreviewStore()
