"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, LocateFixed, Mail, MapPin, Plus } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  ErrorState,
  Input,
  Label,
  Select,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { GLOBAL_COUNTRIES, getCountryDisplayName } from "@/lib/countries";
import { liveApi } from "@/lib/live-api";

export default function AgencyClientDetailPage() {
  const params = useParams<{ clientId: string }>();
  const clientId = params?.clientId;
  const { toast } = useToast();

  const [clientData, setClientData] = React.useState<Record<string, any> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [locName, setLocName] = React.useState("");
  const [locCity, setLocCity] = React.useState("");
  const [locRegion, setLocRegion] = React.useState("");
  const [locCountry, setLocCountry] = React.useState("");
  const [detecting, setDetecting] = React.useState(false);
  const [inviteEmail, setInviteEmail] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  const loadData = React.useCallback(async () => {
    if (!clientId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.getAgencyClient(clientId);
      setClientData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load client.");
    } finally {
      setLoading(false);
    }
  }, [clientId]);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleDetectGps = () => {
    if (typeof window === "undefined" || !("geolocation" in navigator)) {
      toast({
        title: "Geolocation unavailable",
        description: "Please choose the city and country manually.",
        variant: "destructive"
      });
      return;
    }
    setDetecting(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const place = await liveApi.reverseGeocodeLocation(
            pos.coords.latitude,
            pos.coords.longitude
          );
          if (place.city) setLocCity(place.city);
          if (place.region) setLocRegion(place.region);
          if (place.country_code) setLocCountry(place.country_code.toUpperCase());
          if (!locName.trim() && place.name_suggestion) setLocName(place.name_suggestion);
          toast({ title: "Location detected", variant: "success" });
        } catch (err) {
          toast({
            title: "Lookup failed",
            description: err instanceof Error ? err.message : "Enter manually.",
            variant: "destructive"
          });
        } finally {
          setDetecting(false);
        }
      },
      () => {
        setDetecting(false);
        toast({
          title: "Location permission denied",
          description: "Allow browser location access or select any country below.",
          variant: "destructive"
        });
      }
    );
  };

  const handleAddLocation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clientId) return;
    setBusy(true);
    try {
      await liveApi.createAgencyClientLocation(clientId, {
        name: locName.trim(),
        city: locCity.trim() || undefined,
        region: locRegion.trim() || undefined,
        country_code: locCountry ? locCountry.toUpperCase() : undefined
      });
      setLocName("");
      setLocCity("");
      setLocRegion("");
      setLocCountry("");
      toast({ title: "Client location added", variant: "success" });
      await loadData();
    } catch (err) {
      toast({
        title: "Failed to add location",
        description: err instanceof Error ? err.message : "Failed",
        variant: "destructive"
      });
    } finally {
      setBusy(false);
    }
  };

  const handleInviteOwner = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clientId) return;
    setBusy(true);
    try {
      await liveApi.inviteAgencyClientOwner(clientId, {
        invited_email: inviteEmail.trim(),
        invited_role: "BUSINESS_OWNER"
      });
      setInviteEmail("");
      toast({
        title: "Client owner invitation created",
        description: "The client owner controls which Google permissions they grant your agency.",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Invitation failed",
        description: err instanceof Error ? err.message : "Failed",
        variant: "destructive"
      });
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error || !clientData) {
    return (
      <ErrorState
        title="Could not load client"
        message={error || "Client not found."}
        onRetry={() => void loadData()}
      />
    );
  }

  const locs: Array<Record<string, any>> = clientData.locations || [];

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button variant="outline" size="sm" asChild>
          <Link href="/agency/clients">
            <ArrowLeft className="h-3.5 w-3.5" />
            All Clients
          </Link>
        </Button>
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            {clientData.name || clientData.client?.name}
          </h1>
          <p className="text-xs text-muted-foreground">
            Industry: {clientData.industry || clientData.client?.industry || "General"}
          </p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Plus className="h-4 w-4 text-primary" />
              Add Client Location (Worldwide)
            </CardTitle>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={detecting}
              onClick={handleDetectGps}
            >
              <LocateFixed className="h-3.5 w-3.5" />
              {detecting ? "Detecting..." : "Use My Location"}
            </Button>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleAddLocation} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="cl-loc-name">Location Name *</Label>
                <Input
                  id="cl-loc-name"
                  required
                  value={locName}
                  onChange={(e) => setLocName(e.target.value)}
                  placeholder="Main Branch"
                />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1">
                  <Label htmlFor="cl-loc-city">City</Label>
                  <Input
                    id="cl-loc-city"
                    value={locCity}
                    onChange={(e) => setLocCity(e.target.value)}
                    placeholder="e.g., Lahore, Dubai, London"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="cl-loc-region">State / Province</Label>
                  <Input
                    id="cl-loc-region"
                    value={locRegion}
                    onChange={(e) => setLocRegion(e.target.value)}
                    placeholder="Optional"
                  />
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="cl-loc-country">Country (Global)</Label>
                <Select
                  id="cl-loc-country"
                  value={locCountry}
                  onChange={(e) => setLocCountry(e.target.value)}
                >
                  <option value="">Select any country...</option>
                  {GLOBAL_COUNTRIES.map((c) => (
                    <option key={c.code} value={c.code}>
                      {c.name} ({c.code})
                    </option>
                  ))}
                </Select>
              </div>
              <Button type="submit" size="sm" disabled={busy}>
                Add Location
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Mail className="h-4 w-4 text-primary" />
              Invite Client Owner
            </CardTitle>
            <CardDescription>
              Clients stay in full control of their Google account access grants.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleInviteOwner} className="space-y-3">
              <div className="space-y-1">
                <Label htmlFor="cl-inv-email">Client Owner Email *</Label>
                <Input
                  id="cl-inv-email"
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="owner@clientbusiness.com"
                />
              </div>
              <Button type="submit" size="sm" disabled={busy}>
                Send Invitation
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <MapPin className="h-4 w-4 text-primary" />
            Client Locations ({locs.length})
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {locs.length === 0 ? (
            <p className="text-muted-foreground">No locations added for this client yet.</p>
          ) : (
            locs.map((l) => (
              <div
                key={l.id}
                className="flex items-center justify-between rounded-lg border border-border p-3"
              >
                <span className="font-medium">{l.name}</span>
                <Badge variant="outline">
                  {[l.city, getCountryDisplayName(l.country_code)].filter(Boolean).join(", ") ||
                    "Location"}
                </Badge>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}
