"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Select,
  useToast
} from "@reviewguard/ui";

import { useAuth } from "@/lib/auth-context";

export default function SignupPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { registerBusiness, registerAgency, isAuthenticated } = useAuth();

  const [accountType, setAccountType] = React.useState<"business" | "agency">(
    "business"
  );
  const [orgName, setOrgName] = React.useState("");
  const [fullName, setFullName] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [errorMessage, setErrorMessage] = React.useState<string | null>(null);
  const [submitting, setSubmitting] = React.useState(false);

  React.useEffect(() => {
    if (isAuthenticated) {
      router.replace("/dashboard");
    }
  }, [isAuthenticated, router]);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    if (password.length < 10) {
      setErrorMessage("Please choose a strong password with at least 10 characters.");
      return;
    }
    setSubmitting(true);
    try {
      if (accountType === "agency") {
        await registerAgency({
          email: email.trim(),
          password,
          full_name: fullName.trim(),
          agency_name: orgName.trim()
        });
        toast({
          title: "Agency account created",
          description: `Welcome, ${fullName.trim()}! Your isolated agency workspace is ready.`,
          variant: "success"
        });
        router.replace("/agency");
      } else {
        await registerBusiness({
          email: email.trim(),
          password,
          full_name: fullName.trim(),
          organization_name: orgName.trim(),
          tenant_type: "multi_location_business"
        });
        toast({
          title: "Workspace created",
          description: `Welcome, ${fullName.trim()}! Follow the 4 quick steps to add your first location and reviews.`,
          variant: "success"
        });
        router.replace("/dashboard");
      }
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : "Could not create your account.";
      setErrorMessage(msg);
      toast({
        title: "Signup failed",
        description: msg,
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-md flex-col justify-center px-6 py-14">
      <Card>
        <CardHeader className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-primary" />
              <span className="text-sm font-semibold">AI ReviewGuard</span>
            </div>
            <Badge variant="outline">IMPACT Enterprise</Badge>
          </div>
          <CardTitle className="text-xl">Create your account</CardTitle>
          <CardDescription>
            Start with a clean, private workspace for your business or agency.
          </CardDescription>
        </CardHeader>

        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            {errorMessage ? (
              <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                {errorMessage}
              </div>
            ) : null}

            <div className="space-y-1.5">
              <Label htmlFor="signup-type">Account Type</Label>
              <Select
                id="signup-type"
                value={accountType}
                onChange={(e) =>
                  setAccountType(e.target.value as "business" | "agency")
                }
              >
                <option value="business">Business (1 or more locations)</option>
                <option value="agency">Marketing Agency (Manage multiple clients)</option>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="signup-org">
                {accountType === "agency" ? "Agency Name" : "Business Name"}
              </Label>
              <Input
                id="signup-org"
                required
                minLength={2}
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                placeholder={
                  accountType === "agency" ? "e.g., BrightPath Marketing" : "e.g., Sunrise Coffee Roasters"
                }
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="signup-name">Your Full Name</Label>
              <Input
                id="signup-name"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Your name"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="signup-email">Work Email</Label>
              <Input
                id="signup-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@yourcompany.com"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="signup-password">Password</Label>
              <Input
                id="signup-password"
                type="password"
                required
                minLength={10}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 10 characters"
              />
            </div>

            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? "Creating your workspace..." : "Create Free Workspace"}
            </Button>
          </form>
        </CardContent>

        <CardFooter className="justify-between border-t border-border pt-4 text-xs text-muted-foreground">
          <span>Already have an account?</span>
          <Link href="/login" className="font-medium text-primary hover:underline">
            Sign in
          </Link>
        </CardFooter>
      </Card>
    </div>
  );
}
