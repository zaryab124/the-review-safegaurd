"use client";

import * as React from "react";
import Link from "next/link";
import { MapPin, Plus, RefreshCw, Trash2 } from "lucide-react";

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
  Input,
  Label,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { ApiClientError, liveApi } from "@/lib/live-api";

export default function BusinessLocationsPage() {
  const { toast } = useToast();
  const [locations, setLocations] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [name, setName] = React.useState("");
  const [address, setAddress] = React.useState("");
  const [city, setCity] = React.useState("");
  const [region, setRegion] = React.useState("");
  const [country, setCountry] = React.useState("US");
  const [creating, setCreating] = React.useState(false);

  const loadLocations = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listLocations();
      setLocations(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load locations.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadLocations();
  }, [loadLocations]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await liveApi.createLocation({
        name: name.trim(),
        address_line1: address.trim() || undefined,
        city: city.trim() || undefined,
        region: region.trim() || undefined,
        country_code: country.trim().toUpperCase() || "US"
      });
      setName("");
      setAddress("");
      setCity("");
      setRegion("");
      toast({
        title: "Location added",
        description: "You can now add or import reviews for this location.",
        variant: "success"
      });
      await loadLocations();
    } catch (err) {
      const isQuota = err instanceof ApiClientError && err.status === 402;
      toast({
        title: isQuota ? "Location limit reached" : "Could not add location",
        description:
          err instanceof Error
            ? err.message
            : "Please check your inputs and try again.",
        variant: "destructive"
      });
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async (locId: string, locName: string) => {
    if (!window.confirm(`Remove location "${locName}" from your workspace?`)) return;
    try {
      await liveApi.deleteLocation(locId);
      toast({
        title: "Location removed",
        description: `"${locName}" has been deleted.`,
        variant: "default"
      });
      await loadLocations();
    } catch (err) {
      toast({
        title: "Delete failed",
        description: err instanceof Error ? err.message : "Could not delete location.",
        variant: "destructive"
      });
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load locations"
        message={error}
        onRetry={() => void loadLocations()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Business Locations</h1>
          <p className="text-sm text-muted-foreground">
            Step 1: Add each store, office, or branch whose reviews you want to manage.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={() => void loadLocations()}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </Button>
          <Button variant="outline" size="sm" asChild>
            <Link href="/dashboard/integrations/google-business-profile">
              Connect Google Business Profile
            </Link>
          </Button>
        </div>
      </div>

      {/* Add Location Form */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Plus className="h-4 w-4 text-primary" />
            Add a Business Location
          </CardTitle>
          <CardDescription>
            Starter plan includes up to 2 locations. Upgrade anytime in Plan &amp; Billing.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreate} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div className="space-y-1 lg:col-span-2">
              <Label htmlFor="loc-name">Location Name *</Label>
              <Input
                id="loc-name"
                required
                minLength={2}
                placeholder="e.g., Main Street Clinic"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-address">Street Address</Label>
              <Input
                id="loc-address"
                placeholder="123 Oak Ave"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-city">City</Label>
              <Input
                id="loc-city"
                placeholder="Austin"
                value={city}
                onChange={(e) => setCity(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-country">Country (2-letter)</Label>
              <Input
                id="loc-country"
                maxLength={2}
                placeholder="US"
                value={country}
                onChange={(e) => setCountry(e.target.value)}
              />
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={creating}>
                {creating ? "Adding..." : "Add Location"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Locations Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Your Locations ({locations.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {locations.length === 0 ? (
            <EmptyState
              icon={<MapPin className="h-8 w-8 text-muted-foreground" />}
              title="No locations added yet"
              description="Use the form above to add your first business location, then proceed to Step 2 (Reviews)."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Location Name</TableHead>
                    <TableHead>City / Country</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {locations.map((loc) => (
                    <TableRow key={loc.id}>
                      <TableCell className="font-medium">
                        <div>{loc.name}</div>
                        {loc.address_line1 ? (
                          <div className="text-xs text-muted-foreground">
                            {loc.address_line1}
                          </div>
                        ) : null}
                      </TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {[loc.city, loc.region, loc.country_code]
                          .filter(Boolean)
                          .join(", ") || "—"}
                      </TableCell>
                      <TableCell>
                        <Badge variant={loc.is_active ? "success" : "secondary"}>
                          {loc.is_active ? "Active" : "Inactive"}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="flex justify-end gap-2">
                          <Button variant="outline" size="sm" asChild>
                            <Link href="/dashboard/reviews">Manage Reviews</Link>
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => void handleDelete(loc.id, loc.name)}
                            aria-label={`Delete ${loc.name}`}
                          >
                            <Trash2 className="h-4 w-4 text-destructive" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
