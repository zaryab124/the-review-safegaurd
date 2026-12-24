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

export default function AdminSubscriptionsPage() {
  const [data, setData] = React.useState<Record<string, any> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAdminSubscriptions();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load subscriptions.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error || !data) {
    return (
      <ErrorState
        title="Could not load Subscriptions"
        message={error || "No data returned."}
        onRetry={() => void loadData()}
      />
    );
  }

  const plans: Array<Record<string, any>> = data.plans || [];
  const subs: Array<Record<string, any>> = data.subscriptions || [];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Subscriptions &amp; Plans</h1>
          <p className="text-sm text-muted-foreground">
            Live database plan tiers and tenant subscriptions.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Plan Tiers ({plans.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {plans.map((p) => (
            <div
              key={p.code}
              className="flex items-center justify-between rounded-lg border border-border p-3"
            >
              <span className="font-semibold">{p.display_name}</span>
              <Badge variant="outline">
                {p.limits?.location_limit ?? p.location_limit} locations
              </Badge>
            </div>
          ))}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Active Tenant Subscriptions ({subs.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          {subs.length === 0 ? (
            <p>No subscriptions found.</p>
          ) : (
            subs.map((s) => (
              <div
                key={s.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium text-foreground">
                  Tenant {s.tenant_id} — {s.plan_tier}
                </span>
                <Badge variant="success">{s.status}</Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
