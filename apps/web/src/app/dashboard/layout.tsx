import { DashboardShell } from "@/components/layout/dashboard-shell";

export default function BusinessDashboardLayout({
  children
}: {
  children: React.ReactNode;
}) {
  return <DashboardShell portal="business">{children}</DashboardShell>;
}
