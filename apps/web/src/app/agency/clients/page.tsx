"use client";

import * as React from "react";
import Link from "next/link";
import { Building2, Plus, RefreshCw } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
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
import { liveApi } from "@/lib/live-api";

export default function AgencyClientsPage() {
  const { toast } = useToast();
  const [clients, setClients] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [name, setName] = React.useState("");
  const [industry, setIndustry] = React.useState("");
  const [contactEmail, setContactEmail] = React.useState("");
  const [creating, setCreating] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listAgencyClients();
      setClients(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load clients.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    try {
      await liveApi.createAgencyClient({
        name: name.trim(),
        industry: industry.trim() || undefined,
        contact_email: contactEmail.trim() || undefined
      });
      setName("");
      setIndustry("");
      setContactEmail("");
      toast({ title: "Client created", variant: "success" });
      await loadData();
    } catch (err) {
      toast({
        title: "Could not create client",
        description: err instanceof Error ? err.message : "Failed",
        variant: "destructive"
      });
    } finally {
      setCreating(false);
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load clients"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Agency Clients</h1>
          <p className="text-sm text-muted-foreground">
            Create and manage isolated client portfolios under your agency.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={() => void loadData()}>
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Plus className="h-4 w-4 text-primary" />
            Add a New Client
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreate} className="grid gap-3 sm:grid-cols-4">
            <div className="space-y-1">
              <Label htmlFor="cl-name">Client Business Name *</Label>
              <Input
                id="cl-name"
                required
                minLength={2}
                placeholder="e.g., Harbor Dental"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="cl-ind">Industry</Label>
              <Input
                id="cl-ind"
                placeholder="e.g., dental, hospitality"
                value={industry}
                onChange={(e) => setIndustry(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="cl-email">Contact Email</Label>
              <Input
                id="cl-email"
                type="email"
                placeholder="owner@client.com"
                value={contactEmail}
                onChange={(e) => setContactEmail(e.target.value)}
              />
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={creating}>
                {creating ? "Creating..." : "Create Client"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Your Clients ({clients.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {clients.length === 0 ? (
            <EmptyState
              icon={<Building2 className="h-8 w-8 text-muted-foreground" />}
              title="No clients yet"
              description="Add your first client above to assign locations and generate client reports."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Client Name</TableHead>
                    <TableHead>Industry</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {clients.map((c) => (
                    <TableRow key={c.id}>
                      <TableCell className="font-medium">{c.name}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {c.industry || "—"}
                      </TableCell>
                      <TableCell>
                        <Badge variant="success">{c.status || "active"}</Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <Button size="sm" variant="outline" asChild>
                          <Link href={`/agency/clients/${c.id}`}>Open Client</Link>
                        </Button>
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
