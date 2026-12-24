"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  ErrorState
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AdminTenantsPage() {
  const [tenants, setTenants] = React.useState<Array<Record<string, any>>>([]);
  const [users, setUsers] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [tRes, uRes] = await Promise.all([
        liveApi.getAdminTenants(),
        liveApi.getAdminUsers()
      ]);
      setTenants(tRes.items || []);
      setUsers(uRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load tenants and users.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load Tenants & Users"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Tenants &amp; Users</h1>
          <p className="text-sm text-muted-foreground">
            Live registered accounts and tenant workspaces.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Tenants ({tenants.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {tenants.map((t) => (
            <div
              key={t.id}
              className="flex items-center justify-between rounded-lg border border-border p-3"
            >
              <div>
                <p className="font-semibold">{t.name}</p>
                <p className="text-muted-foreground">
                  {t.tenant_type} &middot; Plan: {t.plan_tier}
                </p>
              </div>
              <Badge variant={t.status === "active" ? "success" : "destructive"}>
                {t.status}
              </Badge>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Users ({users.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {users.map((u) => (
            <div
              key={u.id}
              className="flex items-center justify-between rounded-lg border border-border p-3"
            >
              <div>
                <p className="font-semibold">{u.full_name}</p>
                <p className="text-muted-foreground">{u.email}</p>
              </div>
              <Badge variant={u.is_active ? "success" : "destructive"}>
                {u.is_active ? "Active" : "Suspended"}
              </Badge>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
