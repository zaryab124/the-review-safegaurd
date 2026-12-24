"use client";

import * as React from "react";
import { KeyRound, RefreshCw, UserPlus } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  ErrorState,
  Input,
  Label,
  Select,
  useToast
} from "@reviewguard/ui";

import { DashboardSkeleton } from "@/components/charts/metrics-charts";
import { liveApi } from "@/lib/live-api";

export default function AgencyPermissionsPage() {
  const { toast } = useToast();
  const [members, setMembers] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);
  const [email, setEmail] = React.useState("");
  const [role, setRole] = React.useState("AGENCY_MANAGER");
  const [busy, setBusy] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listMembers();
      setMembers(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load agency team.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await liveApi.inviteMember({ email: email.trim(), role });
      setEmail("");
      toast({ title: "Agency team member added", variant: "success" });
      await loadData();
    } catch (err) {
      toast({
        title: "Invite failed",
        description: err instanceof Error ? err.message : "Failed",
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
        title="Could not load team permissions"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Agency Team Permissions</h1>
          <p className="text-sm text-muted-foreground">
            Manage Agency Owners, Agency Managers, Analysts, and Support staff.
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
            <UserPlus className="h-4 w-4 text-primary" />
            Invite Agency Team Member
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleAdd} className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <Label htmlFor="ag-email">Email *</Label>
              <Input
                id="ag-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="manager@agency.com"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="ag-role">Role</Label>
              <Select id="ag-role" value={role} onChange={(e) => setRole(e.target.value)}>
                <option value="AGENCY_MANAGER">Agency Manager</option>
                <option value="ANALYST">Analyst</option>
                <option value="SUPPORT_AGENT">Support Agent</option>
              </Select>
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={busy}>
                Add Member
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <KeyRound className="h-4 w-4 text-primary" />
            Team Members ({members.length})
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-xs">
          {members.map((m) => (
            <div
              key={m.id}
              className="flex items-center justify-between rounded-lg border border-border p-3"
            >
              <div>
                <p className="font-medium text-foreground">{m.full_name || m.email}</p>
                <p className="text-muted-foreground">{m.email}</p>
              </div>
              <Badge variant="outline">{String(m.role || "").replaceAll("_", " ")}</Badge>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
