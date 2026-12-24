import NextAuth from "next-auth";
import Credentials from "next-auth/providers/credentials";

const devAuthEnabled =
  process.env.NODE_ENV !== "production" &&
  process.env.AUTH_DEV_ADAPTER_ENABLED !== "false";

/**
 * Auth.js v5 configuration for AI ReviewGuard.
 *
 * Phase 0 provides a clearly labeled Development Auth Adapter for local
 * multi-tenant testing when OIDC/SSO IdP credentials are not yet provisioned.
 * In production, replace or augment `providers` with a managed OIDC/OAuth
 * identity provider (e.g., Auth0, Okta, Clerk, Cognito, or Google Workspace).
 */
export const { handlers, auth, signIn, signOut } = NextAuth({
  trustHost: true,
  session: {
    strategy: "jwt"
  },
  providers: devAuthEnabled
    ? [
        Credentials({
          id: "dev-tenant-adapter",
          name: "Development Tenant Adapter (Local Only)",
          credentials: {
            email: {
              label: "Operator Email",
              type: "email",
              placeholder: "operator@impact-enterprise.local"
            },
            tenantId: {
              label: "Tenant UUID",
              type: "text",
              placeholder: "01950000-0000-7000-8000-000000000001"
            },
            role: {
              label: "Role",
              type: "text",
              placeholder: "owner"
            }
          },
          async authorize(credentials) {
            if (!devAuthEnabled) {
              return null;
            }
            const email =
              typeof credentials?.email === "string" && credentials.email.trim()
                ? credentials.email.trim()
                : "dev-operator@impact-enterprise.local";
            const tenantId =
              typeof credentials?.tenantId === "string" &&
              credentials.tenantId.trim()
                ? credentials.tenantId.trim()
                : "01950000-0000-7000-8000-000000000001";
            const role =
              typeof credentials?.role === "string" && credentials.role.trim()
                ? credentials.role.trim()
                : "owner";

            return {
              id: "01950000-0000-7000-8000-000000000099",
              email,
              name: `Dev Operator (${role})`,
              tenantId,
              role
            };
          }
        })
      ]
    : [],
  callbacks: {
    async jwt({ token, user }) {
      if (user) {
        token.tenantId = (user as { tenantId?: string }).tenantId;
        token.role = (user as { role?: string }).role ?? "viewer";
      }
      return token;
    },
    async session({ session, token }) {
      if (session.user) {
        (session.user as { tenantId?: string }).tenantId = token.tenantId as
          | string
          | undefined;
        (session.user as { role?: string }).role =
          (token.role as string | undefined) ?? "viewer";
      }
      return session;
    }
  }
});
