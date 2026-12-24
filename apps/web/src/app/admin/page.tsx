"use client";

import * as React from "react";
import { RefreshCw, ShieldCheck } from "lucide-react";

import { Button, ErrorState } from "@reviewguard/ui";

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AdminOverviewPage() {
  const [data, setData] = React.useState<Record<string, any> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAdminOverview();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load platform overview.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <DashboardSkeleton cards={6} />;
  if (error || !data) {
    return (
      <ErrorState
        title="Could not load Platform Overview"
        message={error || "No data returned."}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Platform Overview</h1>
          <p className="text-sm text-muted-foreground">
            Live database telemetry across all AI ReviewGuard tenants (zero OAuth tokens or customer PII).
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Registered Users"
          value={String(data.total_registered_users ?? 0)}
          icon={<ShieldCheck className="h-4 w-4" />}
        />
        <MetricCard label="Active Tenants" value={String(data.active_tenants ?? 0)} />
        <MetricCard
          label="Active Subscriptions"
          value={String(data.active_subscriptions ?? 0)}
        />
        <MetricCard
          label="Connected Locations"
          value={String(data.total_connected_locations ?? 0)}
        />
        <MetricCard label="Reviews Processed" value={String(data.reviews_processed ?? 0)} />
        <MetricCard
          label="AI Analyses Completed"
          value={String(data.ai_analyses_completed ?? 0)}
        />
        <MetricCard label="Reporting Cases" value={String(data.reporting_cases ?? 0)} />
        <MetricCard
          label="Platform MRR"
          value={`$${Number(data.platform_revenue_monthly_usd ?? 0).toFixed(2)}`}
        />
      </section>
    </div>
  );
}
