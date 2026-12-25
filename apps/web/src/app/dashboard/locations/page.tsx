"use client";

import * as React from "react";
import Link from "next/link";
import {
  Globe,
  LocateFixed,
  MapPin,
  Plus,
  RefreshCw,
  Search,
  Trash2
} from "lucide-react";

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
  Select,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { GLOBAL_COUNTRIES, getCountryDisplayName } from "@/lib/countries";
import { ApiClientError, liveApi } from "@/lib/live-api";

interface PlaceSuggestion {
  display_name: string;
  name_suggestion: string;
  address_line1: string;
  city: string;
  region: string;
  postal_code: string;
  country_code: string;
  country_name: string;
}

export default function BusinessLocationsPage() {
  const { toast } = useToast();
  const [locations, setLocations] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  // Global search & direct browser GPS state
  const [searchQuery, setSearchQuery] = React.useState("");
  const [searching, setSearching] = React.useState(false);
  const [suggestions, setSuggestions] = React.useState<PlaceSuggestion[]>([]);
  const [detectingGps, setDetectingGps] = React.useState(false);

  // Form fields (global — never locked to US)
  const [name, setName] = React.useState("");
  const [address, setAddress] = React.useState("");
  const [city, setCity] = React.useState("");
  const [region, setRegion] = React.useState("");
  const [postalCode, setPostalCode] = React.useState("");
  const [country, setCountry] = React.useState("");
  const [timezone, setTimezone] = React.useState("UTC");
  const [creating, setCreating] = React.useState(false);

  React.useEffect(() => {
    try {
      const detectedTz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      if (detectedTz) setTimezone(detectedTz);
    } catch {
      // Fallback to UTC
    }
  }, []);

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

  const applyPlace = (place: PlaceSuggestion) => {
    if (!name.trim() && place.name_suggestion) {
      setName(place.name_suggestion);
    }
    if (place.address_line1) setAddress(place.address_line1);
    if (place.city) setCity(place.city);
    if (place.region) setRegion(place.region);
    if (place.postal_code) setPostalCode(place.postal_code);
    if (place.country_code) setCountry(place.country_code.toUpperCase());
    setSuggestions([]);
  };

  const handleDetectCurrentLocation = () => {
    if (typeof window === "undefined" || !("geolocation" in navigator)) {
      toast({
        title: "Geolocation unavailable",
        description:
          "Your browser does not support direct GPS access. Use Global Search or enter your address manually.",
        variant: "destructive"
      });
      return;
    }
    setDetectingGps(true);
    navigator.geolocation.getCurrentPosition(
      async (position) => {
        try {
          const { latitude, longitude } = position.coords;
          const place = await liveApi.reverseGeocodeLocation(latitude, longitude);
          applyPlace(place);
          toast({
            title: "Current location detected",
            description:
              [place.city, place.region, place.country_name].filter(Boolean).join(", ") ||
              "Address fields updated automatically.",
            variant: "success"
          });
        } catch (err) {
          toast({
            title: "Could not look up address",
            description:
              err instanceof Error
                ? err.message
                : "Please enter your city and country manually.",
            variant: "destructive"
          });
        } finally {
          setDetectingGps(false);
        }
      },
      (geoErr) => {
        setDetectingGps(false);
        toast({
          title: "Location permission needed",
          description:
            geoErr.code === geoErr.PERMISSION_DENIED
              ? "Please allow Location Access in your browser address bar, or use Global Search below."
              : "Could not read your device location. Try Global Search or enter manually.",
          variant: "destructive"
        });
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
    );
  };

  const handleGlobalSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (searchQuery.trim().length < 2) return;
    setSearching(true);
    try {
      const res = await liveApi.searchGlobalPlaces(searchQuery.trim());
      const items = res.items || [];
      setSuggestions(items);
      if (items.length === 0) {
        toast({
          title: "No matching places found",
          description: "Try a city, street, or postal code anywhere worldwide.",
          variant: "default"
        });
      }
    } catch (err) {
      toast({
        title: "Search unavailable",
        description: err instanceof Error ? err.message : "Enter your address manually.",
        variant: "destructive"
      });
    } finally {
      setSearching(false);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await liveApi.createLocation({
        name: name.trim(),
        address_line1: address.trim() || undefined,
        city: city.trim() || undefined,
        region: region.trim() || undefined,
        postal_code: postalCode.trim() || undefined,
        country_code: country ? country.toUpperCase() : undefined,
        timezone: timezone.trim() || "UTC"
      });
      setName("");
      setAddress("");
      setCity("");
      setRegion("");
      setPostalCode("");
      setCountry("");
      setSearchQuery("");
      setSuggestions([]);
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
          <h1 className="text-2xl font-bold tracking-tight">Business Locations (Worldwide)</h1>
          <p className="text-sm text-muted-foreground">
            Step 1: Add your store, clinic, or office anywhere in the world—use direct GPS detection, global address search, or manual entry.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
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

      {/* Add Location Card with Direct GPS + Global Place Search */}
      <Card>
        <CardHeader className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <Plus className="h-4 w-4 text-primary" />
              Add a Business Location
            </CardTitle>
            <CardDescription>
              Supports all countries worldwide. Starter plan includes up to 2 locations.
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={detectingGps}
            onClick={handleDetectCurrentLocation}
          >
            <LocateFixed className="h-3.5 w-3.5 text-primary" />
            {detectingGps ? "Detecting GPS..." : "Use My Current Location"}
          </Button>
        </CardHeader>
        <CardContent className="space-y-5">
          {/* Global Place Search */}
          <div className="rounded-lg border border-border bg-muted/25 p-3.5 space-y-2.5">
            <form onSubmit={handleGlobalSearch} className="flex flex-col gap-2 sm:flex-row">
              <div className="relative flex-1">
                <Input
                  placeholder="Search any city, street, or address worldwide (e.g., Gulberg Lahore, Downtown Dubai, Oxford St London)..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
              </div>
              <Button type="submit" variant="secondary" size="sm" disabled={searching}>
                <Search className="h-3.5 w-3.5" />
                {searching ? "Searching..." : "Search Worldwide"}
              </Button>
            </form>

            {suggestions.length > 0 ? (
              <div className="space-y-1">
                <p className="text-[11px] font-medium text-muted-foreground">
                  Click a result to auto-fill your address:
                </p>
                <div className="grid gap-1.5">
                  {suggestions.map((s, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => applyPlace(s)}
                      className="flex items-start gap-2 rounded-md border border-border bg-background px-3 py-2 text-left text-xs transition-colors hover:border-primary hover:bg-primary/5"
                    >
                      <Globe className="mt-0.5 h-3.5 w-3.5 shrink-0 text-primary" />
                      <span className="line-clamp-2">{s.display_name}</span>
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </div>

          {/* Location Form */}
          <form onSubmit={handleCreate} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="loc-name">Business / Branch Name *</Label>
              <Input
                id="loc-name"
                required
                minLength={2}
                placeholder="e.g., Main Branch, City Clinic, Flagship Store"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="loc-address">Street Address</Label>
              <Input
                id="loc-address"
                placeholder="Street, building, or area"
                value={address}
                onChange={(e) => setAddress(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-city">City</Label>
              <Input
                id="loc-city"
                placeholder="e.g., Lahore, Dubai, London"
                value={city}
                onChange={(e) => setCity(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-region">State / Province / Region</Label>
              <Input
                id="loc-region"
                placeholder="e.g., Punjab, Dubai, Ontario"
                value={region}
                onChange={(e) => setRegion(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-postal">Postal / ZIP Code</Label>
              <Input
                id="loc-postal"
                placeholder="Optional"
                value={postalCode}
                onChange={(e) => setPostalCode(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="loc-country">Country (Global)</Label>
              <Select
                id="loc-country"
                value={country}
                onChange={(e) => setCountry(e.target.value)}
              >
                <option value="">Select any country...</option>
                {GLOBAL_COUNTRIES.map((c) => (
                  <option key={c.code} value={c.code}>
                    {c.name} ({c.code})
                  </option>
                ))}
              </Select>
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="loc-tz">Timezone (Auto-detected)</Label>
              <Input
                id="loc-tz"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                placeholder="e.g., Asia/Karachi, Asia/Dubai, Europe/London"
              />
            </div>
            <div className="flex items-end sm:col-span-2">
              <Button type="submit" className="w-full" disabled={creating}>
                {creating ? "Saving Location..." : "Save Location"}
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
              description="Click 'Use My Current Location', search any city worldwide, or enter your branch details above."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Location Name</TableHead>
                    <TableHead>City / Country</TableHead>
                    <TableHead>Timezone</TableHead>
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
                        {[
                          loc.city,
                          loc.region,
                          getCountryDisplayName(loc.country_code)
                        ]
                          .filter(Boolean)
                          .join(", ") || "—"}
                      </TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">
                        {loc.timezone || "UTC"}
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
