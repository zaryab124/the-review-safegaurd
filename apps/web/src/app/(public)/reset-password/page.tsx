"use client";

import * as React from "react";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";

import {
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Input,
  Label,
  useToast
} from "@reviewguard/ui";

import { liveApi } from "@/lib/live-api";

export default function ResetPasswordPage() {
  const { toast } = useToast();
  const [step, setStep] = React.useState<"request" | "confirm">("request");
  const [email, setEmail] = React.useState("");
  const [token, setToken] = React.useState("");
  const [newPassword, setNewPassword] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      const res = await liveApi.requestPasswordReset(email.trim());
      if (typeof res.dev_reset_token === "string") {
        setToken(res.dev_reset_token);
      }
      setStep("confirm");
      toast({
        title: "Reset code generated",
        description:
          typeof res.dev_reset_token === "string"
            ? "Local dev mode pre-filled your one-time reset token below."
            : "If an account exists for that email, check your inbox for the reset token.",
        variant: "success"
      });
    } catch (err) {
      toast({
        title: "Reset request failed",
        description: err instanceof Error ? err.message : "Could not process request.",
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      await liveApi.confirmPasswordReset(token.trim(), newPassword);
      toast({
        title: "Password updated",
        description: "All previous sessions were closed. Sign in with your new password.",
        variant: "success"
      });
      setStep("request");
      setNewPassword("");
    } catch (err) {
      toast({
        title: "Password reset failed",
        description: err instanceof Error ? err.message : "Invalid or expired token.",
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-md flex-col justify-center px-6 py-16">
      <Card>
        <CardHeader className="space-y-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-primary" />
            <span className="text-sm font-semibold">AI ReviewGuard</span>
          </div>
          <CardTitle className="text-xl">Reset your password</CardTitle>
          <CardDescription>
            {step === "request"
              ? "Enter your account email to request a one-time reset token."
              : "Paste your reset token and choose a new password (min 10 characters)."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {step === "request" ? (
            <form onSubmit={handleRequest} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="reset-email">Work Email</Label>
                <Input
                  id="reset-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@yourcompany.com"
                />
              </div>
              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? "Requesting..." : "Request Reset Token"}
              </Button>
            </form>
          ) : (
            <form onSubmit={handleConfirm} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="reset-token">Reset Token</Label>
                <Input
                  id="reset-token"
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="Paste one-time reset token"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="reset-password">New Password</Label>
                <Input
                  id="reset-password"
                  type="password"
                  required
                  minLength={10}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="At least 10 characters"
                />
              </div>
              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? "Updating..." : "Set New Password"}
              </Button>
            </form>
          )}
        </CardContent>
        <CardFooter className="justify-between border-t border-border pt-4 text-xs text-muted-foreground">
          <Link href="/login" className="font-medium text-primary hover:underline">
            Back to Sign in
          </Link>
          {step === "confirm" ? (
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground"
              onClick={() => setStep("request")}
            >
              Request another token
            </button>
          ) : null}
        </CardFooter>
      </Card>
    </div>
  );
}
