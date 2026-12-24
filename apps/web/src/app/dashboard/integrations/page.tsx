"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, Plug, RefreshCw, Unplug } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function BusinessIntegrationsPage() {
  const { toast } = useToast();
  const [integrations, setIntegrations] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listGbpIntegrations();
      setIntegrations(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load integrations.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleDisconnect = async (id: string) => {
    if (!window.confirm("Disconnect this Google Business Profile integration and revoke stored tokens?")) {
      return;
    }
    try {
      await liveApi.disconnectGbpIntegration(id);
      toast({
        title: "Integration disconnected",
        description: "OAuth tokens were revoked and wiped.",
        variant: "default"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Disconnect failed",
        description: err instanceof Error ? err.message : "Could not disconnect.",
        variant: "destructive"
      });
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load integrations"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Google Business Profile Connect</h1>
          <p className="text-sm text-muted-foreground">
            Optionally connect your official Google Business Profile to sync reviews and publish approved owner replies.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" asChild>
            <Link href="/dashboard/integrations/google-business-profile">
              Open GBP Setup
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Connected Accounts ({integrations.length})</CardTitle>
          <CardDescription>
            OAuth refresh tokens are encrypted at rest and never exposed in the UI.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {integrations.length === 0 ? (
            <EmptyState
              icon={<Plug className="h-8 w-8 text-muted-foreground" />}
              title="No Google Business Profile connected yet"
              description="Open GBP Setup to connect Google OAuth, or import reviews directly via CSV / manual entry on the Reviews page."
            />
          ) : (
            integrations.map((integ) => (
              <div
                key={integ.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border p-4 text-xs"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-foreground">
                      Google Business Profile
                    </span>
                    <Badge variant={integ.status === "connected" ? "success" : "secondary"}>
                      {integ.status}
                    </Badge>
                    <Badge variant="outline">{integ.data_origin}</Badge>
                  </div>
                  <p className="mt-1 text-muted-foreground">
                    Account: {integ.external_account_id || "Authorized"} &middot; Credentials encrypted:{" "}
                    {integ.credentials_stored ? "Yes" : "No"}
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void handleDisconnect(integ.id)}
                >
                  <Unplug className="h-3.5 w-3.5" />
                  Disconnect
                </Button>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
