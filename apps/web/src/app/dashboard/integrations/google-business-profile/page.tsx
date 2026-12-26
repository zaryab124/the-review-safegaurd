"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, Plug, RefreshCw, Sparkles, Unplug } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

function GoogleBusinessProfileInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const [integrations, setIntegrations] = React.useState<Array<Record<string, any>>>([]);
  const [syncRuns, setSyncRuns] = React.useState<Array<Record<string, any>>>([]);
  const [locations, setLocations] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const handledCallbackRef = React.useRef(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [iRes, sRes, lRes] = await Promise.all([
        liveApi.listGbpIntegrations(),
        liveApi.listSyncRuns(),
        liveApi.listLocations()
      ]);
      setIntegrations(iRes.items || []);
      setSyncRuns(sRes.items || []);
      setLocations(lRes.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load GBP setup.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  // Also support Google redirecting directly to /dashboard/integrations/google-business-profile?code=...&state=...
  React.useEffect(() => {
    const code = searchParams.get("code");
    const state = searchParams.get("state");
    if (!code || !state || handledCallbackRef.current) return;
    handledCallbackRef.current = true;
    setBusy(true);
    (async () => {
      try {
        await liveApi.completeGbpOAuth({ state, code });
        const synced = await liveApi.syncBulkGbp();
        toast({
          title: "Google Business Profile Connected & Synced!",
          description: `Pulled ${synced.reviews_created} review(s) across ${synced.locations_synced} location(s) and classified 1★–5★ buckets.`,
          variant: "success"
        });
        router.replace("/dashboard");
      } catch (err) {
        toast({
          title: "Could not finish Google OAuth",
          description: err instanceof Error ? err.message : "Please try connecting again.",
          variant: "destructive"
        });
      } finally {
        setBusy(false);
      }
    })();
  }, [router, searchParams, toast]);

  const handleFullAutoSync = async () => {
    setBusy(true);
    try {
      const res = await liveApi.syncBulkGbp();
      toast({
        title: "All Google Locations & Reviews Synced!",
        description: `Synced ${res.locations_synced} location(s), pulled ${res.reviews_created} new review(s), and auto-classified ${res.classified_count} into 1★–5★ buckets.`,
        variant: "success"
      });
      router.push("/dashboard");
    } catch (err) {
      toast({
        title: "Auto-sync failed",
        description: err instanceof Error ? err.message : "Connect your Google account first.",
        variant: "destructive"
      });
    } finally {
      setBusy(false);
    }
  };

  const handleConnect = async () => {
    setBusy(true);
    try {
      const start = await liveApi.startGbpOAuth();
      if (start.mode === "production" && start.authorization_url) {
        window.location.href = start.authorization_url;
        return;
      }
      // In local dev mode without live Google Cloud OAuth credentials, guide user clearly
      toast({
        title: "Google OAuth Credentials Not Configured Yet",
        description:
          "Set GOOGLE_GBP_MODE=production + Google Cloud OAuth credentials in production (see GOOGLE_OAUTH_SETUP_GUIDE.md). Meanwhile, you can add or import real reviews via CSV on the Reviews page.",
        variant: "default"
      });
    } catch (err) {
      toast({
        title: "Could not start Google OAuth",
        description: err instanceof Error ? err.message : "Try again.",
        variant: "destructive"
      });
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async (id: string) => {
    setBusy(true);
    try {
      await liveApi.disconnectGbpIntegration(id);
      toast({ title: "Google Business Profile disconnected", variant: "default" });
      await loadData();
    } catch (err) {
      toast({
        title: "Disconnect failed",
        description: err instanceof Error ? err.message : "Failed",
        variant: "destructive"
      });
    } finally {
      setBusy(false);
    }
  };

  const handleSyncLocation = async (locationId: string) => {
    setBusy(true);
    try {
      const res = await liveApi.syncGbpLocation(locationId, "manual");
      toast({
        title: "Sync completed",
        description: `Created ${res.reviews_created ?? 0}, updated ${res.reviews_updated ?? 0} reviews.`,
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Sync failed",
        description: err instanceof Error ? err.message : "Connect a verified Google location first.",
        variant: "destructive"
      });
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Unable to load Google Business Profile"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Google Business Profile Integration
          </h1>
          <p className="text-sm text-muted-foreground">
            Uses official Google OAuth (`business.manage`) — strictly separate from Google Sign-In.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          {integrations.some((i) => i.status === "connected" || i.status === "dev_adapter") ? (
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => void handleFullAutoSync()}>
              <Sparkles className="h-3.5 w-3.5" />
              1-Click Sync &amp; Classify All Reviews
            </Button>
          ) : null}
          <Button size="sm" disabled={busy} onClick={() => void handleConnect()}>
            <Plug className="h-3.5 w-3.5" />
            Connect Google Business Profile
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Connection Status</CardTitle>
          <CardDescription>
            Don&apos;t have Google API approval yet? You can still use every AI feature today by adding or importing CSV reviews on the{" "}
            <Link href="/dashboard/reviews" className="font-medium text-primary underline">
              Reviews page
            </Link>
            .
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-xs">
          {integrations.length === 0 ? (
            <p className="text-muted-foreground">
              No Google Business Profile account connected to this workspace.
            </p>
          ) : (
            integrations.map((integ) => (
              <div
                key={integ.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3"
              >
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  <span className="font-semibold">{integ.external_account_id || "Connected"}</span>
                  <Badge variant="outline">{integ.status}</Badge>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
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

      {locations.some((l) => l.google_location_id) ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Connected Google Locations</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            {locations
              .filter((l) => l.google_location_id)
              .map((l) => (
                <div
                  key={l.id}
                  className="flex items-center justify-between rounded-lg border border-border p-3"
                >
                  <span className="font-medium">{l.name}</span>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => void handleSyncLocation(l.id)}
                  >
                    Sync Reviews Now
                  </Button>
                </div>
              ))}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent Sync History ({syncRuns.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs text-muted-foreground">
          {syncRuns.length === 0 ? (
            <p>No sync runs recorded yet.</p>
          ) : (
            syncRuns.map((run) => (
              <div
                key={run.id}
                className="flex items-center justify-between rounded-lg border border-border p-2.5"
              >
                <span>
                  {run.sync_mode} &middot; Created {run.reviews_created}, Updated {run.reviews_updated}
                </span>
                <Badge variant={run.status === "completed" ? "success" : "secondary"}>
                  {run.status}
                </Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function GoogleBusinessProfilePage() {
  return (
    <React.Suspense fallback={<DashboardSkeleton cards={2} />}>
      <GoogleBusinessProfileInner />
    </React.Suspense>
  );
}
