import { SignJWT } from "jose";
import type { TeamRole } from "@reviewguard/shared-types";

export interface BackendTokenClaims {
  userId: string;
  tenantId: string;
  email: string;
  role: TeamRole;
}

/**
 * Mints a short-lived signed JWT accepted by FastAPI `resolve_auth_context`.
 * Runs exclusively on the Next.js server (Server Components / Route Handlers).
 */
export async function mintBackendAccessToken(
  claims: BackendTokenClaims
): Promise<string> {
  const secret = process.env.AUTH_JWT_SECRET;
  if (!secret || secret.startsWith("CHANGE_ME")) {
    throw new Error(
      "AUTH_JWT_SECRET is not configured. Set a strong secret matching the FastAPI backend."
    );
  }

  const issuer = process.env.AUTH_JWT_ISSUER || "ai-reviewguard";
  const audience = process.env.AUTH_JWT_AUDIENCE || "ai-reviewguard-api";
  const key = new TextEncoder().encode(secret);

  return new SignJWT({
    tenant_id: claims.tenantId,
    email: claims.email,
    role: claims.role
  })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(claims.userId)
    .setIssuer(issuer)
    .setAudience(audience)
    .setIssuedAt()
    .setExpirationTime("15m")
    .sign(key);
}
