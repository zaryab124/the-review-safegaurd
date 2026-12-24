"use client";

import * as React from "react";
import { Building2, Mail, ShieldCheck } from "lucide-react";

import type { ContactInquiryReceipt } from "@reviewguard/shared-types";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  Input,
  Label,
  Select,
  Textarea,
  useToast
} from "@reviewguard/ui";

import { liveRequest } from "@/lib/live-api";

export default function ContactPage() {
  const { toast } = useToast();
  const [fullName, setFullName] = React.useState("");
  const [workEmail, setWorkEmail] = React.useState("");
  const [companyName, setCompanyName] = React.useState("");
  const [accountType, setAccountType] = React.useState<
    "business" | "agency" | "enterprise"
  >("business");
  const [locationsBand, setLocationsBand] = React.useState("5-20 locations");
  const [message, setMessage] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const [receipt, setReceipt] = React.useState<ContactInquiryReceipt | null>(null);
  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await liveRequest<ContactInquiryReceipt>("/public/contact", {
        method: "POST",
        auth: false,
        body: {
          full_name: fullName,
          work_email: workEmail,
          company_name: companyName,
          account_type: accountType,
          locations_band: locationsBand,
          message
        }
      });
      setReceipt(res);
      toast({
        title: "Inquiry received",
        description: `Reference ${res.inquiry_id} logged via ${res.adapter_mode}.`,
        variant: "success"
      });
      setFullName("");
      setWorkEmail("");
      setCompanyName("");
      setMessage("");
    } catch (err) {
      const text = err instanceof Error ? err.message : "Failed to submit inquiry.";
      setErrorMsg(text);
      toast({
        title: "Submission failed",
        description: text,
        variant: "destructive"
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto grid max-w-5xl gap-8 px-6 py-16 lg:grid-cols-12">
      <div className="space-y-5 lg:col-span-5">
        <Badge variant="outline">Contact IMPACT Enterprise</Badge>
        <h1 className="text-3xl font-bold tracking-tight">
          Speak with our SaaS & compliance architects
        </h1>
        <p className="text-sm leading-relaxed text-muted-foreground">
          Whether you manage five locations or an agency portfolio of fifty
          brands, we will help design your rollout, SSO federation, and review
          governance workflows.
        </p>

        <div className="space-y-3 pt-2 text-sm">
          <div className="flex items-start gap-3 rounded-lg border border-border bg-card p-3.5">
            <Mail className="mt-0.5 h-4 w-4 text-primary" />
            <div>
              <p className="font-medium">Enterprise Desk</p>
              <p className="text-xs text-muted-foreground">
                enterprise@impact-enterprise.example
              </p>
            </div>
          </div>
          <div className="flex items-start gap-3 rounded-lg border border-border bg-card p-3.5">
            <Building2 className="mt-0.5 h-4 w-4 text-primary" />
            <div>
              <p className="font-medium">Agency Partnerships</p>
              <p className="text-xs text-muted-foreground">
                White-label portals and portfolio volume pricing
              </p>
            </div>
          </div>
          <div className="flex items-start gap-3 rounded-lg border border-border bg-card p-3.5">
            <ShieldCheck className="mt-0.5 h-4 w-4 text-primary" />
            <div>
              <p className="font-medium">Security Reviews</p>
              <p className="text-xs text-muted-foreground">
                PostgreSQL RLS documentation & architecture walkthroughs
              </p>
            </div>
          </div>
        </div>
      </div>

      <div className="lg:col-span-7">
        <Card>
          <CardHeader>
            <CardTitle className="text-lg">Send an inquiry</CardTitle>
            <CardDescription>
              Submits to FastAPI <code>POST /api/v1/public/contact</code> (development adapter).
            </CardDescription>
          </CardHeader>
          <CardContent>
            {receipt ? (
              <div className="mb-5 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-4 text-xs">
                <p className="font-semibold text-foreground">
                  Inquiry captured ({receipt.inquiry_id})
                </p>
                <p className="mt-1 text-muted-foreground">{receipt.message}</p>
              </div>
            ) : null}
            {errorMsg ? (
              <div
                role="alert"
                className="mb-5 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
              >
                {errorMsg}
              </div>
            ) : null}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="full-name">Full Name</Label>
                  <Input
                    id="full-name"
                    required
                    minLength={2}
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Claire Donovan"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="work-email">Work Email</Label>
                  <Input
                    id="work-email"
                    type="email"
                    required
                    value={workEmail}
                    onChange={(e) => setWorkEmail(e.target.value)}
                    placeholder="claire@company.com"
                  />
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-3">
                <div className="space-y-1.5 sm:col-span-1">
                  <Label htmlFor="company-name">Company</Label>
                  <Input
                    id="company-name"
                    required
                    minLength={2}
                    value={companyName}
                    onChange={(e) => setCompanyName(e.target.value)}
                    placeholder="Your Company Name"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="account-type">Account Type</Label>
                  <Select
                    id="account-type"
                    value={accountType}
                    onChange={(e) =>
                      setAccountType(
                        e.target.value as "business" | "agency" | "enterprise"
                      )
                    }
                  >
                    <option value="business">Business</option>
                    <option value="agency">Agency</option>
                    <option value="enterprise">Enterprise</option>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="locations-band">Locations</Label>
                  <Select
                    id="locations-band"
                    value={locationsBand}
                    onChange={(e) => setLocationsBand(e.target.value)}
                  >
                    <option value="1-4 locations">1–4 locations</option>
                    <option value="5-20 locations">5–20 locations</option>
                    <option value="21-100 locations">21–100 locations</option>
                    <option value="100+ locations">100+ locations</option>
                  </Select>
                </div>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="message">How can we help?</Label>
                <Textarea
                  id="message"
                  required
                  minLength={10}
                  rows={4}
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  placeholder="Share your review platforms, location count, and compliance requirements..."
                />
              </div>

              <Button type="submit" disabled={submitting} className="w-full sm:w-auto">
                {submitting ? "Submitting..." : "Submit Inquiry"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
