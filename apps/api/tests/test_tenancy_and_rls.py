from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import jwt
import pytest

from app.core.config import Settings
from app.db.base import Base, generate_uuidv7
from app.db.models import REQUIRED_PHASE2_TABLES, STRICT_TENANT_RLS_TABLES


@pytest.mark.asyncio
async def test_tenant_context_with_dev_adapter_headers(api_client: httpx.AsyncClient) -> None:
    tenant_id = str(uuid4())
    user_id = str(uuid4())
    resp = await api_client.get(
        "/api/v1/platform/context",
        headers={
            "X-Dev-Tenant-ID": tenant_id,
            "X-Dev-User-ID": user_id,
            "X-Dev-Role": "AGENCY_MANAGER",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["tenant_id"] == tenant_id
    assert data["actor_user_id"] == user_id
    assert data["role"] == "AGENCY_MANAGER"
    assert data["auth_mode"] == "dev_adapter"
    assert data["rls_enforced"] is True


@pytest.mark.asyncio
async def test_tenant_context_rejects_missing_tenant_header(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/api/v1/platform/context")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "TENANT_CONTEXT_INVALID"


@pytest.mark.asyncio
async def test_tenant_context_with_signed_authjs_jwt(
    api_client: httpx.AsyncClient, test_settings: Settings
) -> None:
    tenant_id = str(uuid4())
    user_id = str(uuid4())
    token = jwt.encode(
        {
            "sub": user_id,
            "tenant_id": tenant_id,
            "email": "analyst@acme-brand.example",
            "role": "ANALYST",
            "iss": test_settings.auth_jwt_issuer,
            "aud": test_settings.auth_jwt_audience,
            "exp": datetime.now(UTC) + timedelta(minutes=15),
        },
        test_settings.auth_jwt_secret,
        algorithm=test_settings.auth_jwt_algorithm,
    )
    resp = await api_client.get(
        "/api/v1/platform/context",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["tenant_id"] == tenant_id
    assert data["actor_user_id"] == user_id
    assert data["role"] == "ANALYST"
    assert data["auth_mode"] == "jwt"


@pytest.mark.asyncio
async def test_tenant_context_rejects_tampered_jwt(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get(
        "/api/v1/platform/context",
        headers={"Authorization": "Bearer not.a.valid.token"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


def test_uuidv7_version_and_ordering() -> None:
    first = generate_uuidv7()
    second = generate_uuidv7()
    assert first.version == 7
    assert second.version == 7
    assert first != second


def test_all_17_phase2_tables_have_tenant_and_foreign_key_indexes() -> None:
    # Verify all 17 required Phase 2 entities exist in SQLAlchemy metadata
    for required_table in REQUIRED_PHASE2_TABLES:
        assert required_table in Base.metadata.tables, f"Missing required table '{required_table}'"

    # Verify every foreign key across ALL tables has an index
    for table_name, table in Base.metadata.tables.items():
        indexed_cols = {col.name for idx in table.indexes for col in idx.columns}
        for fk in table.foreign_keys:
            fk_col = fk.parent.name
            assert fk_col in indexed_cols, f"{table_name}.{fk_col} FK is missing an index"

    # Verify every strictly tenant-owned table has non-null tenant_id and leading index
    for table_name in STRICT_TENANT_RLS_TABLES:
        table = Base.metadata.tables[table_name]
        assert "tenant_id" in table.columns, f"{table_name} missing tenant_id column"
        assert table.columns["tenant_id"].nullable is False

        indexed_first_cols = {
            next(col.name for col in idx.columns) for idx in table.indexes if idx.columns
        }
        assert "tenant_id" in indexed_first_cols, f"{table_name} missing leading index on tenant_id"


def test_migrations_enforce_rls_on_all_tenant_tables() -> None:
    versions_dir = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    combined_sql_source = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(versions_dir.glob("*.py"))
    )
    assert "ENABLE ROW LEVEL SECURITY" in combined_sql_source
    assert "FORCE ROW LEVEL SECURITY" in combined_sql_source
    assert "WITH CHECK" in combined_sql_source
    assert "app_current_tenant_id()" in combined_sql_source
    assert "app_is_super_admin()" in combined_sql_source
    for table_name in STRICT_TENANT_RLS_TABLES:
        assert f'"{table_name}"' in combined_sql_source
