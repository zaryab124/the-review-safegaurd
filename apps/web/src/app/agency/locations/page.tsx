"use client";

import * as React from "react";
import Link from "next/link";
import { MapPin, RefreshCw } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  ErrorState
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { getCountryDisplayName } from "@/lib/countries";
import { liveApi } from "@/lib/live-api";

export default function AgencyLocationsPage() {
  const [locations, setLocations] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listLocations();
      setLocations(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load locations.");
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
        title="Could not load client locations"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Client Locations</h1>
          <p className="text-sm text-muted-foreground">
            All locations managed across your agency clients.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button size="sm" asChild>
            <Link href="/agency/clients">Add via Clients</Link>
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Locations ({locations.length})</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {locations.length === 0 ? (
            <EmptyState
              icon={<MapPin className="h-8 w-8 text-muted-foreground" />}
              title="No client locations yet"
              description="Open Clients to add a client and create its locations."
            />
          ) : (
            locations.map((loc) => (
              <div
                key={loc.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <div>
                  <p className="font-medium text-foreground">{loc.name}</p>
                  <p className="text-muted-foreground">
                    {[loc.city, loc.region, getCountryDisplayName(loc.country_code)]
                      .filter(Boolean)
                      .join(", ") || "—"}
                  </p>
                </div>
                <Badge variant={loc.is_active ? "success" : "secondary"}>
                  {loc.is_active ? "Active" : "Inactive"}
                </Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
