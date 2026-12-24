"""Phase 2 end-to-end integration & security test suite.

Exercises real async SQLAlchemy persistence (in-memory SQLite) against FastAPI
routes for:
- Email registration, verification, login, refresh rotation, logout, password reset
- Separate Google Sign-In OAuth vs Google Business Profile Integration OAuth
- Integration credential encryption at rest & API masking
- Cross-tenant access attempts, IDOR, cross-tenant FK injection, unverified header spoofing
- Granular permission grants & role/permission escalation blocking
- Unauthorized access, JWT expiry, server-side session expiry
- Account update, password change, and account deletion + session revocation
- Background worker tenant context validation
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import UUID

import httpx
import jwt
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import CredentialEncryptor
from app.core.rbac import Permission, RoleName
from app.db.base import Base, utcnow
from app.db.models import AuditLog, Integration, User, UserSession
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.queue.worker import require_valid_job_tenant_id
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def phase2_env() -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager, Settings]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase2-integration-test-jwt-secret-min-32-chars",
        credentials_encryption_key="phase2-integration-test-encryption-key-32-chars",
        google_signin_mode="dev_adapter",
        google_gbp_mode="dev_adapter",
        ai_provider_mode="dev_adapter",
    )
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
        yield client, db_manager, settings

    await db_manager.dispose()


async def _register(
    client: httpx.AsyncClient,
    *,
    email: str,
    password: str = "StrongPass!2026",
    full_name: str = "Test Operator",
    org: str = "Test Org",
    tenant_type: str = "marketing_agency",
) -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "organization_name": org,
            "tenant_type": tenant_type,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_email_auth_verification_refresh_password_reset_and_logout(
    phase2_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = phase2_env

    # 1. Register with Argon2id password hashing + initial tenant
    reg = await _register(
        client,
        email="owner@meridian.example",
        full_name="Claire Donovan",
        org="Meridian Clinics",
        tenant_type="multi_location_business",
    )
    access_token = reg["session"]["access_token"]
    refresh_token = reg["session"]["refresh_token"]
    verify_token = reg["dev_verification_token"]

    async with db_manager.session_factory() as session:
        user_row = (
            await session.execute(select(User).where(User.email == "owner@meridian.example"))
        ).scalar_one()
        assert user_row.password_hash is not None
        assert user_row.password_hash.startswith("$argon2id$")
        assert "StrongPass!2026" not in user_row.password_hash

    # 2. Verify email + block token replay
    v_ok = await client.post("/api/v1/auth/verify-email/confirm", json={"token": verify_token})
    assert v_ok.status_code == 200
    assert v_ok.json()["email_verified"] is True

    v_replay = await client.post("/api/v1/auth/verify-email/confirm", json={"token": verify_token})
    assert v_replay.status_code == 400
    assert v_replay.json()["error"]["code"] == "TOKEN_INVALID"

    # 3. Refresh token rotation invalidates previous refresh token
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["refresh_token"]
    assert new_refresh != refresh_token

    reused_refresh = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
    )
    assert reused_refresh.status_code == 401

    # 4. Password reset revokes ALL active sessions immediately
    reset_req = await client.post(
        "/api/v1/auth/password-reset/request", json={"email": "owner@meridian.example"}
    )
    assert reset_req.status_code == 200
    reset_token = reset_req.json()["dev_reset_token"]

    reset_ok = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": reset_token, "new_password": "RotatedPass!2026"},
    )
    assert reset_ok.status_code == 200
    assert reset_ok.json()["revoked_sessions"] >= 1

    # Previous access token must now fail immediately because session was revoked
    revoked_call = await client.get("/api/v1/account", headers=_auth_header(access_token))
    assert revoked_call.status_code == 401

    # Old password fails, new password succeeds
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@meridian.example", "password": "StrongPass!2026"},
    )
    assert bad_login.status_code == 401

    good_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@meridian.example", "password": "RotatedPass!2026"},
    )
    assert good_login.status_code == 200
    fresh_access = good_login.json()["session"]["access_token"]

    # 5. Logout revokes active session immediately
    logout = await client.post("/api/v1/auth/logout", headers=_auth_header(fresh_access))
    assert logout.status_code == 200
    after_logout = await client.get("/api/v1/account", headers=_auth_header(fresh_access))
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_google_signin_and_gbp_oauth_strict_separation_and_credential_encryption(
    phase2_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = phase2_env

    # 1. Start Google Sign-In OAuth (identity scopes only)
    signin_start = await client.get("/api/v1/auth/oauth/google/start")
    assert signin_start.status_code == 200
    signin_data = signin_start.json()
    assert signin_data["oauth_purpose"] == "google_signin"
    assert signin_data["scopes"] == ["openid", "email", "profile"]
    assert "business.manage" not in " ".join(signin_data["scopes"])

    # Complete Google Sign-In
    signin_cb = await client.post(
        "/api/v1/auth/oauth/google/callback",
        json={
            "state": signin_data["state"],
            "dev_email": "google.owner@agency.example",
            "dev_full_name": "Google Owner",
        },
    )
    assert signin_cb.status_code == 200
    access_token = signin_cb.json()["session"]["access_token"]

    # 2. Start Google Business Profile OAuth (separate integration scope)
    gbp_start = await client.get(
        "/api/v1/integrations/google-business-profile/oauth/start",
        headers=_auth_header(access_token),
    )
    assert gbp_start.status_code == 200
    gbp_data = gbp_start.json()
    assert gbp_data["oauth_purpose"] == "google_business_profile"
    assert gbp_data["scopes"] == ["https://www.googleapis.com/auth/business.manage"]

    # 3. OAuth purpose confusion attack: using GBP state on Sign-In callback MUST fail
    cross_purpose = await client.post(
        "/api/v1/auth/oauth/google/callback",
        json={"state": gbp_data["state"], "dev_email": "attacker@evil.example"},
    )
    assert cross_purpose.status_code == 400
    assert cross_purpose.json()["error"]["code"] == "OAUTH_PURPOSE_MISMATCH"

    # 4. Complete fresh GBP OAuth and verify credentials are encrypted at rest and masked in API
    gbp_start2 = await client.get(
        "/api/v1/integrations/google-business-profile/oauth/start",
        headers=_auth_header(access_token),
    )
    gbp_cb = await client.post(
        "/api/v1/integrations/google-business-profile/oauth/callback",
        headers=_auth_header(access_token),
        json={"state": gbp_start2.json()["state"], "external_account_id": "gbp-loc-777"},
    )
    assert gbp_cb.status_code == 200
    integration_resp = gbp_cb.json()
    assert integration_resp["credentials_stored"] is True
    assert "credentials_encrypted" not in integration_resp
    assert "access_token" not in integration_resp

    async with db_manager.session_factory() as session:
        stored = (
            await session.execute(
                select(Integration).where(Integration.id == UUID(integration_resp["id"]))
            )
        ).scalar_one()
        assert stored.credentials_encrypted is not None
        assert stored.credentials_encrypted.startswith("v1:")
        assert "dev-gbp-access" not in stored.credentials_encrypted
        encryptor = CredentialEncryptor(settings.credentials_encryption_key)
        decrypted = encryptor.decrypt_dict(stored.credentials_encrypted)
        assert decrypted["scope"] == "https://www.googleapis.com/auth/business.manage"


@pytest.mark.asyncio
async def test_cross_tenant_isolation_idor_and_unverified_header_spoofing(
    phase2_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = phase2_env

    tenant_a = await _register(
        client,
        email="owner.a@agency-alpha.example",
        org="Agency Alpha",
        tenant_type="marketing_agency",
    )
    tenant_b = await _register(
        client,
        email="owner.b@agency-beta.example",
        org="Agency Beta",
        tenant_type="marketing_agency",
    )

    token_a = tenant_a["session"]["access_token"]
    token_b = tenant_b["session"]["access_token"]
    tenant_a_id = tenant_a["tenant"]["id"]
    tenant_b_id = tenant_b["tenant"]["id"]

    # Tenant A creates a client and a location
    cli_a = await client.post(
        "/api/v1/clients",
        headers=_auth_header(token_a),
        json={"name": "Alpha Dental", "industry": "Healthcare"},
    )
    assert cli_a.status_code == 201
    client_a_id = cli_a.json()["id"]

    loc_a = await client.post(
        "/api/v1/locations",
        headers=_auth_header(token_a),
        json={"name": "Alpha Austin HQ", "client_id": client_a_id, "city": "Austin"},
    )
    assert loc_a.status_code == 201
    loc_a_id = loc_a.json()["id"]

    # Cross-tenant tenant detail access MUST be denied (403) + audited
    cross_tenant = await client.get(
        f"/api/v1/tenants/{tenant_a_id}", headers=_auth_header(token_b)
    )
    assert cross_tenant.status_code == 403

    # Cross-tenant switch-tenant attempt MUST be denied (403)
    switch_deny = await client.post(
        "/api/v1/auth/switch-tenant",
        headers=_auth_header(token_b),
        json={"tenant_id": tenant_a_id},
    )
    assert switch_deny.status_code == 403

    # Cross-tenant IDOR on clients & locations MUST return 404 (not leaking existence)
    assert (
        await client.get(f"/api/v1/clients/{client_a_id}", headers=_auth_header(token_b))
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/locations/{loc_a_id}", headers=_auth_header(token_b))
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/locations/{loc_a_id}",
            headers=_auth_header(token_b),
            json={"name": "Hijacked Location"},
        )
    ).status_code == 404

    # Cross-tenant FK linkage attempt (Tenant B creating location referencing Tenant A's client_id)
    fk_attack = await client.post(
        "/api/v1/locations",
        headers=_auth_header(token_b),
        json={"name": "Cross FK", "client_id": client_a_id},
    )
    assert fk_attack.status_code == 403

    # Spoofing an unverified X-Tenant-ID / X-Dev-Tenant-ID header MUST NOT change tenant scope
    spoof_list = await client.get(
        "/api/v1/clients",
        headers={
            **_auth_header(token_b),
            "X-Tenant-ID": tenant_a_id,
            "X-Dev-Tenant-ID": tenant_a_id,
        },
    )
    assert spoof_list.status_code == 200
    assert spoof_list.json()["items"] == []

    # Forging JWT `tid` claim to Tenant A while reusing Tenant B's valid `sid` MUST fail (401)
    decoded_b = jwt.decode(
        token_b,
        settings.auth_jwt_secret,
        algorithms=[settings.auth_jwt_algorithm],
        audience=settings.auth_jwt_audience,
        issuer=settings.auth_jwt_issuer,
    )
    decoded_b["tid"] = tenant_a_id
    decoded_b["tenant_id"] = tenant_a_id
    forged_tid_token = jwt.encode(
        decoded_b, settings.auth_jwt_secret, algorithm=settings.auth_jwt_algorithm
    )
    forged_resp = await client.get("/api/v1/clients", headers=_auth_header(forged_tid_token))
    assert forged_resp.status_code == 401

    # Confirm denied cross-tenant attempt was recorded in audit_logs
    async with db_manager.session_factory() as session:
        denied_logs = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == UUID(tenant_b_id),
                    AuditLog.outcome == "denied",
                )
            )
        ).scalars().all()
        assert len(denied_logs) >= 2


@pytest.mark.asyncio
async def test_granular_permissions_and_role_escalation_prevention(
    phase2_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, _, _ = phase2_env

    owner = await _register(
        client,
        email="agency.owner@apex.example",
        org="Apex Partners",
        tenant_type="marketing_agency",
    )
    owner_token = owner["session"]["access_token"]

    # Owner cannot assign SUPER_ADMIN or grant platform:admin
    super_attempt = await client.post(
        "/api/v1/members",
        headers=_auth_header(owner_token),
        json={
            "email": "fake.super@apex.example",
            "full_name": "Fake Super",
            "role": RoleName.SUPER_ADMIN.value,
        },
    )
    assert super_attempt.status_code == 403

    perm_escalation = await client.post(
        "/api/v1/members",
        headers=_auth_header(owner_token),
        json={
            "email": "escalated@apex.example",
            "full_name": "Perm Escalator",
            "role": RoleName.ANALYST.value,
            "granted_permissions": [Permission.PLATFORM_ADMIN.value],
        },
    )
    assert perm_escalation.status_code == 403

    # Register a separate user and invite them as SUPPORT_AGENT inside Apex Partners
    agent_reg = await _register(
        client,
        email="support@apex.example",
        org="Temp Personal",
        tenant_type="individual_business",
    )
    invite = await client.post(
        "/api/v1/members",
        headers=_auth_header(owner_token),
        json={
            "email": "support@apex.example",
            "full_name": "Support Agent",
            "role": RoleName.SUPPORT_AGENT.value,
        },
    )
    assert invite.status_code == 201
    agent_member_id = invite.json()["id"]

    # Support agent switches into Apex Partners tenant
    agent_switch = await client.post(
        "/api/v1/auth/switch-tenant",
        headers=_auth_header(agent_reg["session"]["access_token"]),
        json={"tenant_id": owner["tenant"]["id"]},
    )
    assert agent_switch.status_code == 200
    agent_token = agent_switch.json()["access_token"]

    # SUPPORT_AGENT lacks clients:create and members:update_role -> 403
    assert (
        await client.post(
            "/api/v1/clients",
            headers=_auth_header(agent_token),
            json={"name": "Unauthorized Client"},
        )
    ).status_code == 403

    assert (
        await client.patch(
            f"/api/v1/members/{agent_member_id}",
            headers=_auth_header(agent_token),
            json={"role": RoleName.AGENCY_OWNER.value},
        )
    ).status_code == 403

    # Owner grants granular `clients:create` permission to SUPPORT_AGENT without changing role!
    grant_resp = await client.patch(
        f"/api/v1/members/{agent_member_id}",
        headers=_auth_header(owner_token),
        json={"granted_permissions": [Permission.CLIENTS_CREATE.value]},
    )
    assert grant_resp.status_code == 200
    assert Permission.CLIENTS_CREATE.value in grant_resp.json()["effective_permissions"]

    # Now SUPPORT_AGENT can create a client via granular permission, but STILL cannot invite members
    allowed_client = await client.post(
        "/api/v1/clients",
        headers=_auth_header(agent_token),
        json={"name": "Granular Permission Client"},
    )
    assert allowed_client.status_code == 201

    still_blocked = await client.post(
        "/api/v1/members",
        headers=_auth_header(agent_token),
        json={
            "email": "another@apex.example",
            "full_name": "Blocked Invite",
            "role": RoleName.ANALYST.value,
        },
    )
    assert still_blocked.status_code == 403

    # Verify /roles and /permissions endpoints
    roles_resp = await client.get("/api/v1/roles", headers=_auth_header(owner_token))
    assert roles_resp.status_code == 200
    assert len(roles_resp.json()["items"]) == 7

    perms_resp = await client.get("/api/v1/permissions", headers=_auth_header(agent_token))
    assert perms_resp.status_code == 200
    assert Permission.CLIENTS_CREATE.value in perms_resp.json()["effective_permissions"]


@pytest.mark.asyncio
async def test_unauthorized_access_session_expiry_and_account_deletion(
    phase2_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, settings = phase2_env

    # 1. Unauthorized access without Bearer token
    assert (await client.get("/api/v1/account")).status_code == 401
    assert (await client.get("/api/v1/tenants")).status_code == 401

    reg = await _register(
        client,
        email="ephemeral@company.example",
        org="Ephemeral Co",
        tenant_type="individual_business",
    )
    token = reg["session"]["access_token"]
    refresh = reg["session"]["refresh_token"]
    session_id = UUID(reg["session"]["session_id"])

    # 2. Expired JWT token is rejected (401)
    decoded = jwt.decode(
        token,
        settings.auth_jwt_secret,
        algorithms=[settings.auth_jwt_algorithm],
        audience=settings.auth_jwt_audience,
        issuer=settings.auth_jwt_issuer,
    )
    decoded["exp"] = int((utcnow() - timedelta(minutes=5)).timestamp())
    expired_jwt = jwt.encode(
        decoded, settings.auth_jwt_secret, algorithm=settings.auth_jwt_algorithm
    )
    assert (await client.get("/api/v1/account", headers=_auth_header(expired_jwt))).status_code == 401

    # 3. Server-side session expiry rejects both access token and refresh token
    async with db_manager.session_factory() as session:
        sess_row = (
            await session.execute(select(UserSession).where(UserSession.id == session_id))
        ).scalar_one()
        sess_row.expires_at = utcnow() - timedelta(minutes=1)
        await session.commit()

    assert (await client.get("/api/v1/account", headers=_auth_header(token))).status_code == 401
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    ).status_code == 401

    # 4. Sign back in, update profile, then delete account
    relogin = await client.post(
        "/api/v1/auth/login",
        json={"email": "ephemeral@company.example", "password": "StrongPass!2026"},
    )
    assert relogin.status_code == 200
    live_token = relogin.json()["session"]["access_token"]
    live_refresh = relogin.json()["session"]["refresh_token"]

    upd = await client.patch(
        "/api/v1/account",
        headers=_auth_header(live_token),
        json={"full_name": "Updated Name", "timezone": "America/Chicago"},
    )
    assert upd.status_code == 200
    assert upd.json()["timezone"] == "America/Chicago"

    # Wrong confirmation phrase rejected
    bad_del = await client.request(
        "DELETE",
        "/api/v1/account",
        headers=_auth_header(live_token),
        json={"confirm_phrase": "NOPE"},
    )
    assert bad_del.status_code == 400

    # Confirmed deletion revokes all sessions & anonymizes PII
    del_resp = await client.request(
        "DELETE",
        "/api/v1/account",
        headers=_auth_header(live_token),
        json={"confirm_phrase": "DELETE"},
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True

    # Access token, refresh token, and email login must ALL fail after deletion
    assert (await client.get("/api/v1/account", headers=_auth_header(live_token))).status_code == 401
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": live_refresh})
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"email": "ephemeral@company.example", "password": "StrongPass!2026"},
        )
    ).status_code == 401


def test_background_worker_requires_valid_tenant_id() -> None:
    with pytest.raises(ValueError, match="explicit tenant_id"):
        require_valid_job_tenant_id("")
    with pytest.raises(ValueError, match="Invalid tenant_id"):
        require_valid_job_tenant_id("not-a-uuid")
