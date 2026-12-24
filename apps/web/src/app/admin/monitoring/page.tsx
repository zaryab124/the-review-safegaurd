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

import { DashboardSkeleton, MetricCard } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AdminMonitoringPage() {
  const [data, setData] = React.useState<Record<string, any> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAdminMonitoring();
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load monitoring telemetry.");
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
        title="Could not load System Health"
        message={error || "Monitoring unavailable."}
        onRetry={() => void loadData()}
      />
    );
  }

  const alerts: Array<Record<string, any>> = data.active_alerts || [];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Operational Monitoring &amp; Alerts</h1>
          <p className="text-sm text-muted-foreground">
            Live backend, database, Redis, queue, and AI latency telemetry.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Backend Status"
          value={String(data.backend_health?.status || "healthy").toUpperCase()}
        />
        <MetricCard
          label="Database Status"
          value={String(data.database_health?.status || "unknown").toUpperCase()}
        />
        <MetricCard
          label="Redis Queue"
          value={String(data.redis_health?.status || "unknown").toUpperCase()}
        />
        <MetricCard
          label="Queue Backlog"
          value={String(data.queue_backlog ?? 0)}
        />
      </section>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Active Alerts ({alerts.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          {alerts.length === 0 ? (
            <p>No active operational alerts.</p>
          ) : (
            alerts.map((a) => (
              <div
                key={a.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium text-foreground">{a.title}</span>
                <Badge variant="destructive">{a.severity}</Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
