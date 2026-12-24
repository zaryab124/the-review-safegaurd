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

export default function AdminGovernancePage() {
  const [prompts, setPrompts] = React.useState<Array<Record<string, any>>>([]);
  const [policies, setPolicies] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pRes, polRes] = await Promise.all([
        liveApi.getAdminPrompts(),
        liveApi.getAdminPolicies()
      ]);
      setPrompts(pRes.items || []);
      setPolicies(polRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load governance data.");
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
        title="Could not load AI Governance"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">AI Prompts &amp; Policy Rules</h1>
          <p className="text-sm text-muted-foreground">
            Versioned prompts and policy rules managed in the database.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">AI Prompt Versions ({prompts.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          {prompts.length === 0 ? (
            <p>Using default built-in prompt registry.</p>
          ) : (
            prompts.map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium text-foreground">
                  {p.prompt_key} ({p.version})
                </span>
                <Badge variant={p.is_active ? "success" : "secondary"}>
                  {p.is_active ? "Active" : "Draft"}
                </Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Policy Rule Versions ({policies.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          {policies.length === 0 ? (
            <p>Using default versioned Google policy catalog.</p>
          ) : (
            policies.map((pol) => (
              <div
                key={pol.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium text-foreground">
                  {pol.policy_code} ({pol.version})
                </span>
                <Badge variant={pol.is_published ? "success" : "secondary"}>
                  {pol.is_published ? "Published" : "Draft"}
                </Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
