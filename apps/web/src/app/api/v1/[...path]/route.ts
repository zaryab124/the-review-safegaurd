import { NextRequest, NextResponse } from "next/server";

import { getServerApiBaseUrl } from "@/lib/env";

export const dynamic = "force-dynamic";

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  const { path } = await context.params;
  const targetBase = getServerApiBaseUrl();
  const search = request.nextUrl.search || "";
  const targetUrl = `${targetBase}/${path.join("/")}${search}`;

  const forwardHeaders = new Headers();
  const accept = request.headers.get("accept");
  forwardHeaders.set("Accept", accept || "application/json");
  const contentType = request.headers.get("content-type");
  if (contentType) forwardHeaders.set("Content-Type", contentType);
  for (const headerName of [
    "authorization",
    "x-admin-authorization",
    "idempotency-key",
    "x-request-id"
  ]) {
    const val = request.headers.get(headerName);
    if (val) forwardHeaders.set(headerName, val);
  }

  try {
    const hasBody = !["GET", "HEAD"].includes(request.method.toUpperCase());
    const body = hasBody ? await request.arrayBuffer() : undefined;
    const upstream = await fetch(targetUrl, {
      method: request.method,
      headers: forwardHeaders,
      body,
      cache: "no-store"
    });

    const responseBuffer = await upstream.arrayBuffer();
    const outHeaders = new Headers({
      "Content-Type":
        upstream.headers.get("content-type") || "application/json",
      "X-Request-ID": upstream.headers.get("x-request-id") || ""
    });
    const disposition = upstream.headers.get("content-disposition");
    if (disposition) outHeaders.set("Content-Disposition", disposition);
    const nosniff = upstream.headers.get("x-content-type-options");
    if (nosniff) outHeaders.set("X-Content-Type-Options", nosniff);

    return new NextResponse(responseBuffer, {
      status: upstream.status,
      headers: outHeaders
    });
  } catch (err) {
    const isVercelUnconfigured =
      Boolean(process.env.VERCEL) &&
      (targetBase.includes("localhost") || targetBase.includes("127.0.0.1"));
    return NextResponse.json(
      {
        error: {
          code: "UPSTREAM_API_UNAVAILABLE",
          message: isVercelUnconfigured
            ? "FastAPI backend URL is not configured on Vercel yet. Set INTERNAL_API_BASE_URL and NEXT_PUBLIC_API_BASE_URL in Vercel Environment Variables to your deployed FastAPI URL (e.g., https://ai-reviewguard-api.onrender.com/api/v1) and redeploy."
            : err instanceof Error
              ? `FastAPI backend unavailable: ${err.message}`
              : "FastAPI backend is currently unreachable.",
          request_id: "web-proxy",
          status_code: 503,
          timestamp: new Date().toISOString()
        }
      },
      { status: 503 }
    );
  }
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function PATCH(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function PUT(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}
