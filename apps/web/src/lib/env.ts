export const publicEnv = {
  appName: process.env.NEXT_PUBLIC_APP_NAME || "AI ReviewGuard",
  orgName: process.env.NEXT_PUBLIC_ORG_NAME || "IMPACT Enterprise",
  appVersion: process.env.NEXT_PUBLIC_APP_VERSION || "0.1.0",
  apiBaseUrl: (
    process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1"
  ).replace(/\/+$/, "")
};

export function getServerApiBaseUrl(): string {
  return (
    process.env.INTERNAL_API_BASE_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    "http://localhost:8000/api/v1"
  ).replace(/\/+$/, "");
}
