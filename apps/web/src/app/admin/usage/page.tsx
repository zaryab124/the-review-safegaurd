"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";

import { Button, ErrorState } from "@reviewguard/ui";

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AdminUsagePage() {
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
      setError(err instanceof Error ? err.message : "Could not load usage telemetry.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  if (loading) return <DashboardSkeleton cards={4} />;
  if (error || !data) {
    return (
      <ErrorState
        title="Could not load Usage & Costs"
        message={error || "No telemetry available."}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">API &amp; AI Consumption</h1>
          <p className="text-sm text-muted-foreground">
            Real platform consumption recorded from live tenant usage.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="API Consumption" value={String(data.api_consumption_total ?? 0)} />
        <MetricCard
          label="AI Analyses Completed"
          value={String(data.ai_analyses_completed ?? 0)}
        />
        <MetricCard
          label="AI Spend (USD)"
          value={`$${Number(data.ai_costs_usd ?? 0).toFixed(4)}`}
        />
        <MetricCard label="Reviews Processed" value={String(data.reviews_processed ?? 0)} />
      </section>
    </div>
  );
}
