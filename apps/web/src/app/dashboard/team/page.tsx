"use client";

import * as React from "react";
import { RefreshCw, Trash2, UserPlus, Users } from "lucide-react";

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
import { liveApi } from "@/lib/live-api";

export default function BusinessTeamPage() {
  const { toast } = useToast();
  const [members, setMembers] = React.useState<Array<Record<string, any>>>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [email, setEmail] = React.useState("");
  const [fullName, setFullName] = React.useState("");
  const [role, setRole] = React.useState("BUSINESS_MANAGER");
  const [inviting, setInviting] = React.useState(false);

  const loadData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await liveApi.listMembers();
      setMembers(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load team members.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviting(true);
    try {
      await liveApi.inviteMember({
        email: email.trim(),
        full_name: fullName.trim() || undefined,
        role
      });
      setEmail("");
      setFullName("");
      toast({
        title: "Team member added",
        variant: "success"
      });
      await loadData();
    } catch (err) {
      toast({
        title: "Could not invite member",
        description: err instanceof Error ? err.message : "Invite failed.",
        variant: "destructive"
      });
    } finally {
      setInviting(false);
    }
  };

  const handleRemove = async (memberId: string, label: string) => {
    if (!window.confirm(`Remove ${label} from this workspace?`)) return;
    try {
      await liveApi.removeMember(memberId);
      toast({ title: "Member removed", variant: "default" });
      await loadData();
    } catch (err) {
      toast({
        title: "Remove failed",
        description: err instanceof Error ? err.message : "Could not remove member.",
        variant: "destructive"
      });
    }
  };

  if (loading) return <DashboardSkeleton cards={2} />;
  if (error) {
    return (
      <ErrorState
        title="Could not load Team"
        message={error}
        onRetry={() => void loadData()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Team Members</h1>
          <p className="text-sm text-muted-foreground">
            Invite staff with role-based permissions (Managers, Analysts, or Support Agents).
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
            Add a Team Member
          </CardTitle>
          <CardDescription>
            Each role receives strict granular permissions inside your workspace only.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleInvite} className="grid gap-3 sm:grid-cols-4">
            <div className="space-y-1">
              <Label htmlFor="tm-email">Work Email *</Label>
              <Input
                id="tm-email"
                type="email"
                required
                placeholder="teammate@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="tm-name">Full Name</Label>
              <Input
                id="tm-name"
                placeholder="Optional"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="tm-role">Role</Label>
              <Select
                id="tm-role"
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                <option value="BUSINESS_MANAGER">Business Manager (Full Operations)</option>
                <option value="SUPPORT_AGENT">Support Agent (Draft Replies Only)</option>
                <option value="ANALYST">Analyst (Read-Only Reports)</option>
              </Select>
            </div>
            <div className="flex items-end">
              <Button type="submit" className="w-full" disabled={inviting}>
                {inviting ? "Adding..." : "Add Member"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Workspace Members ({members.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {members.length === 0 ? (
            <EmptyState
              icon={<Users className="h-8 w-8 text-muted-foreground" />}
              title="No members listed"
              description="Use the form above to add teammates."
            />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Name &amp; Email</TableHead>
                    <TableHead>Role</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {members.map((m) => (
                    <TableRow key={m.id}>
                      <TableCell>
                        <div className="font-medium">{m.full_name || "Member"}</div>
                        <div className="text-xs text-muted-foreground">{m.email}</div>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">
                          {String(m.role || "").replaceAll("_", " ")}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <Badge variant={m.status === "active" ? "success" : "secondary"}>
                          {m.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        {m.role !== "BUSINESS_OWNER" && m.role !== "AGENCY_OWNER" ? (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => void handleRemove(m.id, m.email)}
                          >
                            <Trash2 className="h-4 w-4 text-destructive" />
                          </Button>
                        ) : (
                          <span className="text-xs text-muted-foreground">Owner</span>
                        )}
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
