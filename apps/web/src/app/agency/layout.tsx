import { DashboardShell } from "@/components/layout/dashboard-shell";

export default function AgencyLayout({
  children
}: {
  children: React.ReactNode;
}) {
  return <DashboardShell portal="agency">{children}</DashboardShell>;
}
