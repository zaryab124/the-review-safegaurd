"use client";

import Link from "next/link";
import { ArrowRight, BookOpen, Copy, Download, Link2, ShieldCheck } from "lucide-react";

import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle
} from "@reviewguard/ui";

const SIMPLE_3_STEPS = [
  {
    step: "Step 1",
    icon: Link2,
    title: "Copy the Google Review Link & Paste It Here",
    description:
      "Find the bad or suspicious review on Google Maps or Google Search. Click the 3 dots next to it → Share review → Copy link.",
    bullets: [
      "Open 'Check & Appeal Review' in this app.",
      "Paste the Google link, tap the star rating (1 to 5 stars), and paste the review words.",
      "Tell us if they were a real customer or someone who never visited you, then click 'Analyze & Prepare Appeal'."
    ]
  },
  {
    step: "Step 2",
    icon: ShieldCheck,
    title: "See Instantly Whether You Should Appeal or Reply",
    description:
      "In 2 seconds, we explain in plain English whether the review breaks Google's rules.",
    bullets: [
      "Red / Yellow verdict (Spam, Fake review, Threats, Competitor, Never a customer): You have a case to ask Google to remove it.",
      "Blue verdict (Real unhappy 1-star customer): Google rarely deletes real customer opinions, so we write a calm, polite public reply for you instead."
    ]
  },
  {
    step: "Step 3",
    icon: Copy,
    title: "Copy Your Appeal or Reply & Submit in 1 Click",
    description:
      "No writing from scratch — everything is already written for you.",
    bullets: [
      "To remove a rule-breaking review: click '1. Copy Appeal Text', click '2. Open Google Removal Form', paste it on Google, and click '3. I Submitted This on Google'.",
      "To reply to a real customer: click 'Copy Polite Reply', click 'Open Review to Post Reply', and paste it on Google.",
      "Track all your submitted appeals anytime in 'My Appeals & History'."
    ]
  }
];

export default function UserWorkingFlowGuidePage() {
  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2">
            <BookOpen className="h-5 w-5 text-primary" />
            <h1 className="text-2xl font-bold tracking-tight">
              How It Works (3 Simple Steps)
            </h1>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            No technical setup needed — handle any 1-star or suspicious Google review in under 1 minute.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" asChild>
            <a href="/AI-ReviewGuard-User-Guide.pdf" download>
              <Download className="h-3.5 w-3.5" />
              Download PDF Guide
            </a>
          </Button>
          <Button size="sm" asChild>
            <Link href="/dashboard">
              Check a Review Now
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>
      </div>

      <div className="grid gap-4">
        {SIMPLE_3_STEPS.map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.step}>
              <CardHeader className="flex flex-row items-start gap-3">
                <div className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <Icon className="h-5 w-5" />
                </div>
                <div>
                  <Badge variant="secondary" className="mb-1 text-[10px]">
                    {item.step}
                  </Badge>
                  <CardTitle className="text-base">{item.title}</CardTitle>
                  <CardDescription className="mt-0.5 text-xs">
                    {item.description}
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent>
                <ul className="list-disc space-y-1.5 pl-5 text-xs text-muted-foreground">
                  {item.bullets.map((b, idx) => (
                    <li key={idx}>{b}</li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <Card className="border-border bg-muted/20">
        <CardContent className="p-4 text-xs text-muted-foreground">
          <strong className="text-foreground">Why do you click Submit on Google yourself?</strong>{" "}
          Google does not allow any outside app to automatically delete customer reviews from someone&apos;s Google Business Profile. AI ReviewGuard writes the exact policy appeal for you and opens Google&apos;s official removal form so your appeal stays 100% safe and Google-compliant.
        </CardContent>
      </Card>
    </div>
  );
}
