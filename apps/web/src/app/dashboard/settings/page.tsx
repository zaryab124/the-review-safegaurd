"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { Lock, Settings, Trash2 } from "lucide-react";

import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Label,
  useToast
} from "@reviewguard/ui";

import { useAuth } from "@/lib/auth-context";
import { liveApi } from "@/lib/live-api";

export default function BusinessSettingsPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { user, activeMembership, refreshAccount, logout } = useAuth();

  const [fullName, setFullName] = React.useState(user?.full_name || "");
  const [timezone, setTimezone] = React.useState(user?.timezone || "UTC");
  const [workspaceName, setWorkspaceName] = React.useState(
    activeMembership?.tenant_name || ""
  );
  const [savingProfile, setSavingProfile] = React.useState(false);

  const [currentPassword, setCurrentPassword] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [savingPassword, setSavingPassword] = React.useState(false);

  const [deletePhrase, setDeletePhrase] = React.useState("");
  const [deleting, setDeleting] = React.useState(false);

  React.useEffect(() => {
    if (user) {
      setFullName(user.full_name || "");
      setTimezone(user.timezone || "UTC");
    }
    if (activeMembership) {
      setWorkspaceName(activeMembership.tenant_name || "");
    }
  }, [user, activeMembership]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingProfile(true);
    try {
      await liveApi.updateAccount({
        full_name: fullName.trim(),
        timezone: timezone.trim() || "UTC"
      });
      if (workspaceName.trim() && workspaceName.trim() !== activeMembership?.tenant_name) {
        await liveApi.updateCurrentTenant({ name: workspaceName.trim() }).catch(() => {});
      }
      await refreshAccount();
      toast({
        title: "Settings saved",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Could not update settings",
        description: err instanceof Error ? err.message : "Update failed.",
        variant: "destructive"
      });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPassword(true);
    try {
      await liveApi.changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      toast({
        title: "Password updated",
        description: "All other active sessions were signed out.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Password update failed",
        description: err instanceof Error ? err.message : "Check your current password.",
        variant: "destructive"
      });
    } finally {
      setSavingPassword(false);
    }
  };

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setDeleting(true);
    try {
      await liveApi.deleteAccount(deletePhrase.trim());
      await logout();
      toast({
        title: "Account deleted",
        description: "Your profile has been anonymized and all sessions closed.",
        variant: "default"
      });
      router.replace("/login");
    } catch (err) {
      toast({
        title: "Account deletion failed",
        description: err instanceof Error ? err.message : "Type DELETE to confirm.",
        variant: "destructive"
      });
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Account &amp; Workspace Settings</h1>
        <p className="text-sm text-muted-foreground">
          Update your profile, workspace name, password, or permanently close your account.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Settings className="h-4 w-4 text-primary" />
            Profile &amp; Workspace
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSaveProfile} className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="set-name">Full Name</Label>
              <Input
                id="set-name"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="set-email">Email</Label>
              <Input id="set-email" value={user?.email || ""} disabled />
            </div>
            <div className="space-y-1">
              <Label htmlFor="set-ws">Workspace Name</Label>
              <Input
                id="set-ws"
                value={workspaceName}
                onChange={(e) => setWorkspaceName(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="set-tz">Timezone</Label>
              <Input
                id="set-tz"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
              />
            </div>
            <div>
              <Button type="submit" size="sm" disabled={savingProfile}>
                {savingProfile ? "Saving..." : "Save Changes"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Lock className="h-4 w-4 text-primary" />
            Change Password
          </CardTitle>
          <CardDescription>
            Updating your password automatically signs out all other devices.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleChangePassword} className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1">
              <Label htmlFor="cp-cur">Current Password</Label>
              <Input
                id="cp-cur"
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="cp-new">New Password (min 10 chars)</Label>
              <Input
                id="cp-new"
                type="password"
                required
                minLength={10}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            <div className="flex items-end">
              <Button type="submit" size="sm" disabled={savingPassword}>
                {savingPassword ? "Updating..." : "Update Password"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <Card className="border-destructive/40">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base text-destructive">
            <Trash2 className="h-4 w-4" />
            Danger Zone — Delete Account
          </CardTitle>
          <CardDescription>
            Permanently anonymizes your user account and revokes all active sessions.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleDeleteAccount} className="flex flex-col gap-3 sm:flex-row">
            <Input
              required
              placeholder='Type "DELETE" to confirm'
              value={deletePhrase}
              onChange={(e) => setDeletePhrase(e.target.value)}
              className="max-w-sm"
            />
            <Button
              type="submit"
              variant="destructive"
              size="sm"
              disabled={deleting || deletePhrase.trim() !== "DELETE"}
            >
              {deleting ? "Deleting..." : "Permanently Delete Account"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
