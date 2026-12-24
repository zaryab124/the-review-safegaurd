import Link from "next/link";
import {
  ArrowRight,
  Brain,
  Building2,
  CheckCircle2,
  FileCheck2,
  MapPin,
  MessageSquareQuote,
  ShieldCheck,
  Sparkles
} from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from "@reviewguard/ui";

const SIMPLE_STEPS = [
  {
    step: "Step 1",
    icon: ShieldCheck,
    title: "Create Your Account",
    description:
      "Sign up as a Business or Marketing Agency. Your workspace starts clean and strictly isolated from other accounts."
  },
  {
    step: "Step 2",
    icon: MapPin,
    title: "Add Locations & Reviews",
    description:
      "Add your business location, then connect Google Business Profile, upload a CSV file, or paste reviews directly."
  },
  {
    step: "Step 3",
    icon: Brain,
    title: "Run AI Review Check",
    description:
      "Check any review in one click to separate genuine customer feedback from potential spam, threats, or policy violations."
  },
  {
    step: "Step 4",
    icon: Sparkles,
    title: "Reply or Report Safely",
    description:
      "Generate polite, privacy-safe replies for customers, or attach proof and prepare a structured Google policy report."
  }
];

const CAPABILITIES = [
  {
    icon: Brain,
    title: "AI Review Intelligence",
    description:
      "Analyzes reviews across languages and industries to identify potential spam, fake engagement, conflicts of interest, harassment, or genuine customer feedback."
  },
  {
    icon: FileCheck2,
    title: "Evidence Vault & Policy Reports",
    description:
      "Upload screenshots or receipts, attach investigation notes, and generate structured policy drafts that always require human approval before manual Google submission."
  },
  {
    icon: Sparkles,
    title: "AI Reply Studio",
    description:
      "Configure your brand voice, generate short/medium/detailed replies, automatically scan for personal privacy leaks, and publish approved replies."
  },
  {
    icon: Building2,
    title: "Built for Businesses & Agencies",
    description:
      "Manage a single shop, a multi-location brand, or an agency portfolio with client access controls, CSV/PDF reports, and white-label branding."
  }
];

export default function LandingPage() {
  return (
    <div>
      {/* Hero */}
      <section className="border-b border-border bg-card">
        <div className="mx-auto grid max-w-6xl gap-10 px-6 py-16 lg:grid-cols-12 lg:items-center lg:py-24">
          <div className="space-y-6 lg:col-span-7">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="outline">IMPACT Enterprise</Badge>
              <Badge variant="secondary">AI Reputation Intelligence</Badge>
            </div>
            <h1 className="text-4xl font-bold tracking-tight text-foreground sm:text-5xl">
              Manage reviews, spot policy violations, and reply with confidence.
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-muted-foreground">
              AI ReviewGuard makes review management simple for any business or
              agency: bring in your reviews, check suspicious posts with AI,
              organize real evidence, and write professional customer replies—all
              inside your private, secured workspace.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button size="lg" asChild>
                <Link href="/signup">
                  Create Free Account
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
              <Button variant="outline" size="lg" asChild>
                <Link href="/login">Sign In</Link>
              </Button>
              <Button variant="ghost" size="lg" asChild>
                <Link href="/how-it-works">See How It Works</Link>
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs text-muted-foreground">
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                Private tenant-isolated data
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                Human approval before every action
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                Google Business Profile & CSV support
              </span>
            </div>
          </div>

          {/* Simple 4-Step Flow Card */}
          <div className="lg:col-span-5">
            <Card className="border-border shadow-md">
              <CardHeader className="border-b border-border pb-4">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-primary" />
                  <CardTitle className="text-sm">Simple 4-Step Working Flow</CardTitle>
                </div>
                <CardDescription className="text-xs">
                  Go from signup to actionable review insights in minutes
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 pt-5 text-sm">
                {SIMPLE_STEPS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <div
                      key={item.step}
                      className="flex items-start gap-3 rounded-lg border border-border bg-muted/25 p-3"
                    >
                      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                        <Icon className="h-4 w-4" />
                      </div>
                      <div>
                        <p className="text-xs font-semibold text-foreground">
                          {item.step}: {item.title}
                        </p>
                        <p className="mt-0.5 text-xs text-muted-foreground">
                          {item.description}
                        </p>
                      </div>
                    </div>
                  );
                })}
                <Button size="sm" className="w-full" asChild>
                  <Link href="/signup">
                    Get Started Now
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>

      {/* Capabilities */}
      <section className="mx-auto max-w-6xl px-6 py-16 lg:py-20">
        <div className="max-w-2xl space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-primary">
            Core Capabilities
          </p>
          <h2 className="text-2xl font-bold tracking-tight sm:text-3xl">
            Everything you need to protect and grow your online reputation.
          </h2>
          <p className="text-sm text-muted-foreground">
            Clear workflows that never invent fake evidence or publish replies
            without your approval.
          </p>
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-2">
          {CAPABILITIES.map((cap) => {
            const Icon = cap.icon;
            return (
              <Card key={cap.title}>
                <CardHeader>
                  <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-muted/40 text-primary">
                    <Icon className="h-4.5 w-4.5" />
                  </div>
                  <CardTitle className="text-base">{cap.title}</CardTitle>
                  <CardDescription className="leading-relaxed">
                    {cap.description}
                  </CardDescription>
                </CardHeader>
              </Card>
            );
          })}
        </div>
      </section>

      {/* Account Types */}
      <section className="border-y border-border bg-muted/25">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <div className="space-y-1.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">
              Choose Your Workspace
            </p>
            <h2 className="text-2xl font-bold tracking-tight">
              Simple workspaces built for businesses and agencies
            </h2>
          </div>

          <div className="mt-8 grid gap-5 md:grid-cols-2">
            <Card>
              <CardHeader>
                <MessageSquareQuote className="mb-2 h-5 w-5 text-primary" />
                <CardTitle className="text-base">Business Workspace</CardTitle>
                <CardDescription>
                  Add your store or clinic locations, bring in customer reviews, run
                  AI checks, publish approved replies, and track rating trends.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Button size="sm" asChild>
                  <Link href="/signup">Create Business Workspace</Link>
                </Button>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <Building2 className="mb-2 h-5 w-5 text-primary" />
                <CardTitle className="text-base">Agency Workspace</CardTitle>
                <CardDescription>
                  Manage multiple clients, keep each client&apos;s Google permissions
                  separate, export branded PDF/CSV reports, and customize your white-label portal.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <Button variant="outline" size="sm" asChild>
                  <Link href="/signup">Create Agency Workspace</Link>
                </Button>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>
    </div>
  );
}
