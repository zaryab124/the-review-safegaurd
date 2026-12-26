import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Copy,
  Link2,
  ShieldCheck,
  Sparkles,
  Star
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
    icon: Link2,
    title: "Paste the Google Review Link & Text",
    description:
      "Copy the link of any 1-star or suspicious review from Google Maps, pick the stars, and paste the review text."
  },
  {
    step: "Step 2",
    icon: ShieldCheck,
    title: "Instant Analysis (Appeal vs. Reply)",
    description:
      "AI instantly checks if it violates Google's rules (spam, fake review, competitor, threats) or if it's a real customer complaint."
  },
  {
    step: "Step 3",
    icon: Copy,
    title: "Copy Your Ready-Made Appeal or Reply",
    description:
      "Click Copy, open Google's official removal form in 1 click, submit your appeal, and track whether Google removes it."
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
              <Badge variant="secondary">Simple Google Review Help</Badge>
            </div>
            <h1 className="text-4xl font-bold tracking-tight text-foreground sm:text-5xl">
              Paste a 1-star Google review. Get your appeal &amp; reply in seconds.
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-muted-foreground">
              Built for everyday business owners—no technical setup needed. Just
              copy the review link from Google, paste the review text, and AI
              ReviewGuard checks whether it breaks Google&apos;s rules, writes your
              removal appeal letter, and prepares a polite customer reply.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button size="lg" asChild>
                <Link href="/signup">
                  Start Free — Check a Review
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
              <Button variant="outline" size="lg" asChild>
                <Link href="/login">Sign In</Link>
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pt-2 text-xs text-muted-foreground">
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                Zero technical setup required
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                Works worldwide for any Google Business Profile
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-primary" />
                100% Google policy-safe
              </span>
            </div>
          </div>

          {/* 3-Step Visual Card */}
          <div className="lg:col-span-5">
            <Card className="border-border shadow-md">
              <CardHeader className="border-b border-border pb-4">
                <div className="flex items-center gap-2">
                  <Star className="h-4 w-4 fill-amber-400 text-amber-400" />
                  <CardTitle className="text-sm">How Simple It Is (3 Steps)</CardTitle>
                </div>
                <CardDescription className="text-xs">
                  Handle a bad Google review in under 1 minute
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3 pt-5 text-sm">
                {SIMPLE_STEPS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <div
                      key={item.step}
                      className="flex items-start gap-3 rounded-lg border border-border bg-muted/25 p-3.5"
                    >
                      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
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
                    Try It Now Free
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </Button>
              </CardContent>
            </Card>
          </div>
        </div>
      </section>

      {/* Plain-English Benefits */}
      <section className="mx-auto max-w-6xl px-6 py-16">
        <div className="grid gap-5 md:grid-cols-3">
          <Card>
            <CardHeader>
              <ShieldCheck className="mb-2 h-5 w-5 text-primary" />
              <CardTitle className="text-base">Spot Rule-Breaking Reviews</CardTitle>
              <CardDescription>
                Instantly checks 1-star reviews for spam links, fake customers,
                competitor attacks, harassment, or hate speech.
              </CardDescription>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader>
              <Copy className="mb-2 h-5 w-5 text-primary" />
              <CardTitle className="text-base">Ready-to-Send Google Appeals</CardTitle>
              <CardDescription>
                Writes a clear, policy-backed Google removal appeal for you to
                copy straight into Google&apos;s official removal form.
              </CardDescription>
            </CardHeader>
          </Card>
          <Card>
            <CardHeader>
              <Sparkles className="mb-2 h-5 w-5 text-primary" />
              <CardTitle className="text-base">Polite Customer Replies</CardTitle>
              <CardDescription>
                When a 1-star review is from a real unhappy customer, get a calm,
                professional reply ready to copy and post in seconds.
              </CardDescription>
            </CardHeader>
          </Card>
        </div>
      </section>
    </div>
  );
}
