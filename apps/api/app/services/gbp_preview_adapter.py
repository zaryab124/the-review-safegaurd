"""Interactive Phase 3 GBP Workspace preview adapter (backed by MockGoogleReviewsProvider & CSV parser).

Allows exploring the OAuth connection flow, location selector, VoiceOfMerchant
verification badges, review sync, owner reply publishing, and CSV import in the
frontend console even before live PostgreSQL/Google credentials are configured.
All mock and CSV records carry explicit `data_origin` tags.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from review_ingestion import MockGoogleReviewsProvider, parse_reviews_csv

GBP_SCOPE = "https://www.googleapis.com/auth/business.manage"


class GbpInteractivePreviewStore:
    def __init__(self) -> None:
        self._provider = MockGoogleReviewsProvider()
        self.connected = True
        self.status = "dev_adapter"
        self.last_refreshed_at = datetime.now(UTC).isoformat()
        self.connected_location_ids: set[str] = {
            "gbp-loc-austin-01",
            "gbp-loc-houston-02",
        }
        self.synced_reviews: dict[str, dict[str, Any]] = {}
        self.sync_runs: list[dict[str, Any]] = []
        self._seeded = False

    async def _ensure_seed(self) -> None:
        if self._seeded:
            return
        self._seeded = True
        await self.sync_locations(sync_mode="initial")

    async def get_state(self) -> dict[str, Any]:
        await self._ensure_seed()
        accounts = await self._provider.list_accounts(access_token="dev-preview-token")
        all_locations: list[dict[str, Any]] = []
        for acct in accounts:
            page = await self._provider.list_locations(
                access_token="dev-preview-token", account_name=acct.account_name
            )
            for loc in page.locations:
                item = loc.model_dump(mode="json")
                item["connected"] = loc.google_location_id in self.connected_location_ids
                all_locations.append(item)

        reviews = sorted(
            self.synced_reviews.values(),
            key=lambda r: r["updated_at"],
            reverse=True,
        )
        return {
            "oauth": {
                "connected": self.connected,
                "status": self.status,
                "adapter_mode": "dev_adapter",
                "scope": GBP_SCOPE,
                "token_storage": "Encrypted at rest (v1 Fernet AES+HMAC) • Never stores Google passwords",
                "last_refreshed_at": self.last_refreshed_at,
                "separate_from_signin": True,
            },
            "accounts": [a.model_dump(mode="json") for a in accounts],
            "discovered_locations": all_locations,
            "connected_location_ids": sorted(self.connected_location_ids),
            "reviews": reviews,
            "sync_runs": self.sync_runs[:12],
            "compliance_notice": (
                "Official Google Business Profile Reviews API (v1alpha) supports reading reviews "
                "and publishing/updating approved owner replies only. No customer-review deletion "
                "endpoint or Google Maps scraping is implemented."
            ),
        }

    async def toggle_connection(self, *, action: str) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        if action == "disconnect":
            self.connected = False
            self.status = "revoked"
            self.last_refreshed_at = None
        elif action == "refresh":
            self.connected = True
            self.status = "dev_adapter"
            self.last_refreshed_at = now
        else:
            self.connected = True
            self.status = "dev_adapter"
            self.last_refreshed_at = now
        return await self.get_state()

    async def set_connected_locations(self, location_ids: list[str]) -> dict[str, Any]:
        self.connected_location_ids = set(location_ids)
        return await self.get_state()

    async def sync_locations(self, *, sync_mode: str = "incremental") -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        accounts = await self._provider.list_accounts(access_token="dev-preview-token")
        loc_titles: dict[str, str] = {}
        for acct in accounts:
            page = await self._provider.list_locations(
                access_token="dev-preview-token", account_name=acct.account_name
            )
            for loc in page.locations:
                loc_titles[loc.google_location_id] = loc.title

        created = 0
        updated = 0
        replies = 0
        pages = 0
        for loc_id in sorted(self.connected_location_ids):
            token: str | None = None
            while True:
                page = await self._provider.list_reviews(
                    access_token="dev-preview-token",
                    google_location_id=loc_id,
                    page_size=2,
                    page_token=token,
                )
                pages += 1
                for rev in page.reviews:
                    key = f"{rev.google_location_id}:{rev.google_review_id}"
                    record = {
                        "google_review_id": rev.google_review_id,
                        "google_location_id": rev.google_location_id,
                        "location_name": loc_titles.get(loc_id, loc_id),
                        "reviewer_display_name": rev.reviewer_display_name,
                        "star_rating": rev.star_rating,
                        "comment": rev.comment,
                        "created_at": rev.created_at.isoformat(),
                        "updated_at": rev.updated_at.isoformat(),
                        "owner_reply": rev.owner_reply.model_dump(mode="json")
                        if rev.owner_reply
                        else None,
                        "data_origin": rev.data_origin.value,
                        "last_synced_at": now,
                    }
                    if key not in self.synced_reviews:
                        created += 1
                    elif self.synced_reviews[key]["updated_at"] != record["updated_at"]:
                        updated += 1
                    if rev.owner_reply:
                        replies += 1
                    self.synced_reviews[key] = record
                token = page.next_page_token
                if not token:
                    break

        self.sync_runs.insert(
            0,
            {
                "id": f"sync-{uuid4().hex[:8]}",
                "location_name": f"{len(self.connected_location_ids)} Connected Location(s)",
                "sync_mode": sync_mode,
                "data_origin": "mock_provider",
                "status": "succeeded",
                "pages_fetched": pages,
                "reviews_created": created,
                "reviews_updated": updated,
                "replies_synced": replies,
                "retry_count": 0,
                "rate_limit_hits": 0,
                "error_message": None,
                "started_at": now,
                "finished_at": now,
            },
        )
        return await self.get_state()

    async def publish_reply(
        self, *, google_location_id: str, google_review_id: str, comment: str
    ) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        key = f"{google_location_id}:{google_review_id}"
        existing = self.synced_reviews.get(key)
        if existing and existing["data_origin"] == "mock_provider":
            reply = await self._provider.upsert_owner_reply(
                access_token="dev-preview-token",
                google_location_id=google_location_id,
                google_review_id=google_review_id,
                comment=comment,
            )
            existing["owner_reply"] = reply.model_dump(mode="json")
            existing["updated_at"] = now
            existing["last_synced_at"] = now
        elif existing:
            existing["owner_reply"] = {
                "comment": comment,
                "updated_at": now,
                "moderation_status": "PENDING",
            }
            existing["updated_at"] = now
        return await self.get_state()

    async def import_csv(
        self, *, google_location_id: str, location_name: str, csv_content: str
    ) -> dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        parsed = parse_reviews_csv(csv_content, google_location_id=google_location_id)
        created = 0
        updated = 0
        for rev in parsed.reviews:
            key = f"{rev.google_location_id}:{rev.google_review_id}"
            record = {
                "google_review_id": rev.google_review_id,
                "google_location_id": rev.google_location_id,
                "location_name": location_name,
                "reviewer_display_name": rev.reviewer_display_name,
                "star_rating": rev.star_rating,
                "comment": rev.comment,
                "created_at": rev.created_at.isoformat(),
                "updated_at": rev.updated_at.isoformat(),
                "owner_reply": rev.owner_reply.model_dump(mode="json")
                if rev.owner_reply
                else None,
                "data_origin": rev.data_origin.value,
                "last_synced_at": now,
            }
            if key not in self.synced_reviews:
                created += 1
            else:
                updated += 1
            self.synced_reviews[key] = record

        self.sync_runs.insert(
            0,
            {
                "id": f"csv-{uuid4().hex[:8]}",
                "location_name": location_name,
                "sync_mode": "csv_import",
                "data_origin": "csv_import",
                "status": "partial_failure" if parsed.errors and parsed.reviews else (
                    "failed" if parsed.errors and not parsed.reviews else "succeeded"
                ),
                "pages_fetched": 1,
                "reviews_created": created,
                "reviews_updated": updated,
                "replies_synced": sum(1 for r in parsed.reviews if r.owner_reply),
                "retry_count": 0,
                "rate_limit_hits": 0,
                "error_message": "; ".join(parsed.errors[:3]) if parsed.errors else None,
                "started_at": now,
                "finished_at": now,
            },
        )
        state = await self.get_state()
        return {
            "state": state,
            "import_summary": {
                "created": created,
                "updated": updated,
                "skipped_rows": parsed.skipped_rows,
                "errors": parsed.errors,
            },
        }


_preview_store = GbpInteractivePreviewStore()


def get_gbp_preview_store() -> GbpInteractivePreviewStore:
    return _preview_store
