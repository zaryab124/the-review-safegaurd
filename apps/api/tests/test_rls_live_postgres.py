import os
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.core.config import get_settings
from app.db.models import Client, Location, Tenant
from app.db.session import DatabaseManager, set_rls_tenant_context

LIVE_DB_ENABLED = os.getenv("RUN_LIVE_DB_TESTS") == "1"


@pytest.mark.skipif(
    not LIVE_DB_ENABLED,
    reason="Set RUN_LIVE_DB_TESTS=1 with a migrated PostgreSQL database to run live RLS tests.",
)
@pytest.mark.asyncio
async def test_postgres_rls_blocks_cross_tenant_reads_and_writes() -> None:
    """End-to-end verification that PostgreSQL FORCE RLS isolates tenants."""
    settings = get_settings()
    db = DatabaseManager(settings)
    tenant_a_id = uuid4()
    tenant_b_id = uuid4()
    user_actor_id = uuid4()
    slug_suffix = uuid4().hex[:8]

    try:
        async with db.session_factory() as session:
            async with session.begin():
                await set_rls_tenant_context(session, tenant_a_id, user_id=user_actor_id)
                session.add(
                    Tenant(
                        id=tenant_a_id,
                        slug=f"rls-a-{slug_suffix}",
                        name="RLS Test Tenant A",
                        tenant_type="marketing_agency",
                    )
                )
                await session.flush()
                client_a = Client(
                    tenant_id=tenant_a_id,
                    name="Alpha Dental",
                    slug=f"alpha-dental-{slug_suffix}",
                )
                session.add(client_a)
                await session.flush()
                session.add(
                    Location(
                        tenant_id=tenant_a_id,
                        client_id=client_a.id,
                        name="Alpha Austin Clinic",
                    )
                )

            async with session.begin():
                await set_rls_tenant_context(session, tenant_b_id, user_id=user_actor_id)
                session.add(
                    Tenant(
                        id=tenant_b_id,
                        slug=f"rls-b-{slug_suffix}",
                        name="RLS Test Tenant B",
                        tenant_type="individual_business",
                    )
                )
                await session.flush()
                session.add(
                    Client(
                        tenant_id=tenant_b_id,
                        name="Beta Hospitality",
                        slug=f"beta-hosp-{slug_suffix}",
                    )
                )

            # Tenant A must only see Alpha Dental
            async with session.begin():
                await set_rls_tenant_context(session, tenant_a_id, user_id=user_actor_id)
                rows_a = (await session.scalars(select(Client))).all()
                assert len(rows_a) == 1
                assert rows_a[0].tenant_id == tenant_a_id
                assert rows_a[0].name == "Alpha Dental"

            # Tenant B must not be able to insert a client claiming Tenant A's tenant_id
            with pytest.raises(ProgrammingError):
                async with session.begin():
                    await set_rls_tenant_context(session, tenant_b_id, user_id=user_actor_id)
                    session.add(
                        Client(
                            tenant_id=tenant_a_id,
                            name="Cross-Tenant Forgery Attempt",
                            slug=f"forged-{slug_suffix}",
                        )
                    )
                    await session.flush()

            # Clean up test tenants under their respective contexts
            for tid in (tenant_a_id, tenant_b_id):
                async with session.begin():
                    await set_rls_tenant_context(session, tid, user_id=user_actor_id)
                    await session.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tid})
    finally:
        await db.dispose()
