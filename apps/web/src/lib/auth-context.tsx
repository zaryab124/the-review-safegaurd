"use client";

import * as React from "react";

import {
  type AccountMembership,
  type AccountProfile,
  type StoredAdminToken,
  getStoredAdminToken,
  getStoredTokens,
  liveApi,
  setStoredAdminToken,
  setStoredTokens
} from "@/lib/live-api";

export interface AuthContextValue {
  user: AccountProfile | null;
  activeMembership: AccountMembership | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  adminSession: StoredAdminToken | null;
  login: (email: string, password: string) => Promise<AccountProfile>;
  registerBusiness: (payload: {
    email: string;
    password: string;
    full_name: string;
    organization_name: string;
    tenant_type?: "individual_business" | "multi_location_business";
  }) => Promise<AccountProfile>;
  registerAgency: (payload: {
    email: string;
    password: string;
    full_name: string;
    agency_name: string;
  }) => Promise<AccountProfile>;
  logout: () => Promise<void>;
  refreshAccount: () => Promise<AccountProfile | null>;
  switchTenant: (tenantId: string) => Promise<AccountProfile | null>;
  elevateAdmin: (reason: string) => Promise<StoredAdminToken>;
  clearAdminSession: () => void;
}

const AuthContext = React.createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = React.useState<AccountProfile | null>(null);
  const [isLoading, setIsLoading] = React.useState(true);
  const [adminSession, setAdminSession] = React.useState<StoredAdminToken | null>(null);

  const hydrateAccount = React.useCallback(async (): Promise<AccountProfile | null> => {
    const tokens = getStoredTokens();
    if (!tokens) {
      setUser(null);
      setAdminSession(null);
      return null;
    }
    try {
      const profile = await liveApi.getAccount();
      setUser(profile);
      setAdminSession(getStoredAdminToken());
      return profile;
    } catch {
      setStoredTokens(null);
      setStoredAdminToken(null);
      setUser(null);
      setAdminSession(null);
      return null;
    }
  }, []);

  React.useEffect(() => {
    let active = true;
    hydrateAccount().finally(() => {
      if (active) setIsLoading(false);
    });
    return () => {
      active = false;
    };
  }, [hydrateAccount]);

  const login = React.useCallback(
    async (email: string, password: string): Promise<AccountProfile> => {
      const res = await liveApi.login({ email, password });
      setStoredTokens({
        accessToken: res.session.access_token,
        refreshToken: res.session.refresh_token
      });
      setStoredAdminToken(null);
      setAdminSession(null);
      const profile = await liveApi.getAccount();
      setUser(profile);
      return profile;
    },
    []
  );

  const registerBusiness = React.useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name: string;
      organization_name: string;
      tenant_type?: "individual_business" | "multi_location_business";
    }): Promise<AccountProfile> => {
      const res = await liveApi.register(payload);
      setStoredTokens({
        accessToken: res.session.access_token,
        refreshToken: res.session.refresh_token
      });
      const profile = await liveApi.getAccount();
      setUser(profile);
      return profile;
    },
    []
  );

  const registerAgency = React.useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name: string;
      agency_name: string;
    }): Promise<AccountProfile> => {
      const res = await liveApi.registerAgency({ ...payload, plan_tier: "agency" });
      setStoredTokens({
        accessToken: res.session.access_token,
        refreshToken: res.session.refresh_token
      });
      const profile = await liveApi.getAccount();
      setUser(profile);
      return profile;
    },
    []
  );

  const logout = React.useCallback(async () => {
    try {
      await liveApi.logout();
    } catch {
      // Clear local session regardless of server response
    }
    setStoredTokens(null);
    setStoredAdminToken(null);
    setUser(null);
    setAdminSession(null);
  }, []);

  const switchTenant = React.useCallback(
    async (tenantId: string): Promise<AccountProfile | null> => {
      const res = await liveApi.switchTenant(tenantId);
      const accessToken = res.access_token || res.session?.access_token;
      const refreshToken = res.refresh_token || res.session?.refresh_token;
      if (accessToken && refreshToken) {
        setStoredTokens({ accessToken, refreshToken });
      }
      return hydrateAccount();
    },
    [hydrateAccount]
  );

  const elevateAdmin = React.useCallback(async (reason: string) => {
    const res = await liveApi.elevateAdmin(reason);
    const tokenObj: StoredAdminToken = {
      adminAccessToken: res.admin_access_token,
      expiresAt: res.expires_at,
      scopes: res.granted_scopes || []
    };
    setStoredAdminToken(tokenObj);
    setAdminSession(tokenObj);
    return tokenObj;
  }, []);

  const clearAdminSession = React.useCallback(() => {
    setStoredAdminToken(null);
    setAdminSession(null);
  }, []);

  const activeMembership = React.useMemo(() => {
    if (!user) return null;
    return (
      user.memberships.find((m) => m.tenant_id === user.active_tenant_id) ||
      user.memberships[0] ||
      null
    );
  }, [user]);

  const value = React.useMemo<AuthContextValue>(
    () => ({
      user,
      activeMembership,
      isLoading,
      isAuthenticated: Boolean(user),
      adminSession,
      login,
      registerBusiness,
      registerAgency,
      logout,
      refreshAccount: hydrateAccount,
      switchTenant,
      elevateAdmin,
      clearAdminSession
    }),
    [
      user,
      activeMembership,
      isLoading,
      adminSession,
      login,
      registerBusiness,
      registerAgency,
      logout,
      hydrateAccount,
      switchTenant,
      elevateAdmin,
      clearAdminSession
    ]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside <AuthProvider>.");
  }
  return ctx;
}
