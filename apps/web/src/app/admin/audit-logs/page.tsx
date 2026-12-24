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
import { formatDateTimeShort } from "@/lib/format";
import { liveApi } from "@/lib/live-api";

export default function AdminAuditLogsPage() {
  const [logs, setLogs] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAdminAuditLogs();
      setLogs(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load audit logs.");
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
        title="Could not load Audit Logs"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Security Audit Logs</h1>
          <p className="text-sm text-muted-foreground">
            Immutable record of authentication, tenant, and privileged admin actions.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent Audit Events ({logs.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {logs.length === 0 ? (
            <p className="text-muted-foreground">No audit entries recorded yet.</p>
          ) : (
            logs.map((entry) => (
              <div
                key={entry.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3"
              >
                <div>
                  <span className="font-mono font-semibold text-foreground">
                    {entry.action}
                  </span>
                  <span className="ml-2 text-muted-foreground">
                    {entry.resource_type} ({entry.resource_id})
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={entry.outcome === "success" ? "success" : "destructive"}>
                    {entry.outcome}
                  </Badge>
                  <span className="text-muted-foreground">
                    {entry.created_at ? formatDateTimeShort(entry.created_at) : ""}
                  </span>
                </div>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
