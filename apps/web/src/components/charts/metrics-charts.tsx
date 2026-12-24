"use client";

import * as React from "react";
import { Info } from "lucide-react";

import type {
  DataSourceMeta,
  RatingDistributionItem,
  RatingTrendPoint,
  SatisfactionTrendPoint,
  SentimentSlice
} from "@reviewguard/shared-types";
import { Badge, Card, CardContent, CardHeader, CardTitle, Skeleton, cn } from "@reviewguard/ui";

export function DemoDataBanner({ meta }: { meta?: DataSourceMeta | null }) {
  if (!meta?.is_demo_data) return null;
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/30 bg-amber-500/8 px-3.5 py-2 text-xs text-foreground"
    >
      <div className="flex items-center gap-2">
        <Info className="h-3.5 w-3.5 shrink-0 text-amber-600 dark:text-amber-400" />
        <span>
          <strong className="font-semibold">Demo Data:</strong> {meta.notice}
        </span>
      </div>
      <Badge variant="outline" className="font-mono text-[10px]">
        source: {meta.data_source}
      </Badge>
    </div>
  );
}

export interface MetricCardProps {
  label: string;
  value: string | number;
  delta?: string;
  tone?: "default" | "positive" | "warning" | "danger";
  icon?: React.ReactNode;
}

export function MetricCard({
  label,
  value,
  delta,
  tone = "default",
  icon
}: MetricCardProps) {
  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          {icon ? <div className="text-muted-foreground">{icon}</div> : null}
        </div>
        <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
          {value}
        </p>
        {delta ? (
          <p
            className={cn(
              "mt-1 text-xs font-medium",
              tone === "positive" && "text-emerald-600 dark:text-emerald-400",
              tone === "warning" && "text-amber-600 dark:text-amber-400",
              tone === "danger" && "text-destructive",
              tone === "default" && "text-muted-foreground"
            )}
          >
            {delta}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function RatingTrendChart({
  data,
  title = "Rating Trend (6 Months)"
}: {
  data: RatingTrendPoint[];
  title?: string;
}) {
  const [hoveredIdx, setHoveredIdx] = React.useState<number | null>(null);
  if (!data.length) return null;

  const width = 520;
  const height = 180;
  const padX = 34;
  const padY = 20;
  const minRating = 3.5;
  const maxRating = 5.0;

  const points = data.map((item, idx) => {
    const x =
      data.length === 1
        ? width / 2
        : padX + (idx / (data.length - 1)) * (width - padX * 2);
    const ratio = (item.average_rating - minRating) / (maxRating - minRating);
    const y = height - padY - Math.max(0, Math.min(1, ratio)) * (height - padY * 2);
    return { x, y, item };
  });

  const polyline = points.map((p) => `${p.x},${p.y}`).join(" ");
  const active = hoveredIdx !== null ? points[hoveredIdx] : points[points.length - 1];

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-sm font-semibold">{title}</CardTitle>
        {active ? (
          <div className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
            <span className="font-semibold text-foreground">
              {active.item.period}: {active.item.average_rating.toFixed(2)}★
            </span>
            <span>({active.item.review_count} reviews)</span>
          </div>
        ) : null}
      </CardHeader>
      <CardContent>
        <svg
          viewBox={`0 0 ${width} ${height + 20}`}
          className="h-48 w-full overflow-visible"
          role="img"
          aria-label={title}
        >
          {[3.5, 4.0, 4.5, 5.0].map((tick) => {
            const ratio = (tick - minRating) / (maxRating - minRating);
            const y = height - padY - ratio * (height - padY * 2);
            return (
              <g key={tick}>
                <line
                  x1={padX}
                  x2={width - padX}
                  y1={y}
                  y2={y}
                  stroke="currentColor"
                  className="text-border"
                  strokeDasharray="3 3"
                />
                <text
                  x={4}
                  y={y + 3}
                  fontSize="10"
                  className="fill-muted-foreground font-mono"
                >
                  {tick.toFixed(1)}
                </text>
              </g>
            );
          })}

          <polyline
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            className="text-primary"
            points={polyline}
          />

          {points.map((pt, idx) => (
            <g
              key={pt.item.period}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className="cursor-pointer"
            >
              <circle
                cx={pt.x}
                cy={pt.y}
                r={hoveredIdx === idx ? 5.5 : 4}
                className="fill-primary stroke-background"
                strokeWidth="2"
              />
              <text
                x={pt.x}
                y={height + 8}
                textAnchor="middle"
                fontSize="11"
                className="fill-muted-foreground"
              >
                {pt.item.period}
              </text>
            </g>
          ))}
        </svg>
      </CardContent>
    </Card>
  );
}

export function SentimentDistributionCard({
  slices,
  title = "Review Sentiment Distribution"
}: {
  slices: SentimentSlice[];
  title?: string;
}) {
  const colorMap: Record<string, string> = {
    positive: "bg-emerald-600 dark:bg-emerald-500",
    neutral: "bg-slate-400 dark:bg-slate-500",
    negative: "bg-rose-600 dark:bg-rose-500"
  };

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-semibold">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          className="flex h-3 w-full overflow-hidden rounded-full bg-muted"
          aria-label="Sentiment distribution bar"
        >
          {slices.map((slice) => (
            <div
              key={slice.sentiment}
              style={{ width: `${slice.percentage}%` }}
              className={cn("h-full", colorMap[slice.sentiment] || "bg-primary")}
              title={`${slice.sentiment}: ${slice.percentage}%`}
            />
          ))}
        </div>

        <div className="grid grid-cols-3 gap-3">
          {slices.map((slice) => (
            <div
              key={slice.sentiment}
              className="rounded-lg border border-border bg-muted/25 p-3"
            >
              <div className="flex items-center gap-1.5">
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    colorMap[slice.sentiment] || "bg-primary"
                  )}
                />
                <span className="text-xs font-medium capitalize text-muted-foreground">
                  {slice.sentiment}
                </span>
              </div>
              <p className="mt-1.5 text-lg font-semibold tabular-nums">
                {slice.percentage}%
              </p>
              <p className="text-[11px] text-muted-foreground tabular-nums">
                {slice.count.toLocaleString()} reviews
              </p>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

export function ProgressMeter({
  label,
  value,
  max,
  suffix = ""
}: {
  label: string;
  value: number;
  max: number;
  suffix?: string;
}) {
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-foreground">{label}</span>
        <span className="font-mono text-muted-foreground tabular-nums">
          {value.toLocaleString()} / {max.toLocaleString()}
          {suffix} ({pct}%)
        </span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
        <div
          className={cn(
            "h-full rounded-full transition-all",
            pct >= 90 ? "bg-destructive" : pct >= 75 ? "bg-amber-500" : "bg-primary"
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export function RatingDistributionChart({
  items,
  title = "Rating Distribution"
}: {
  items: RatingDistributionItem[];
  title?: string;
}) {
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-sm font-semibold">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-2.5">
        {items.map((row) => (
          <div key={row.stars} className="flex items-center gap-3 text-xs">
            <span className="w-10 font-mono font-semibold tabular-nums">
              {row.stars} ★
            </span>
            <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-muted">
              <div
                className={cn(
                  "h-full rounded-full transition-all",
                  row.stars >= 4
                    ? "bg-emerald-600 dark:bg-emerald-500"
                    : row.stars === 3
                      ? "bg-amber-500"
                      : "bg-rose-600 dark:bg-rose-500"
                )}
                style={{ width: `${row.percentage}%` }}
              />
            </div>
            <span className="w-20 text-right font-mono text-muted-foreground tabular-nums">
              {row.count} ({row.percentage}%)
            </span>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

export function SatisfactionVolumeChart({
  data,
  title = "Customer Satisfaction & Volume Trend"
}: {
  data: SatisfactionTrendPoint[];
  title?: string;
}) {
  const [hoveredIdx, setHoveredIdx] = React.useState<number | null>(null);
  if (!data.length) {
    return (
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-sm font-semibold">{title}</CardTitle>
        </CardHeader>
        <CardContent className="py-8 text-center text-xs text-muted-foreground">
          No trend points available in the selected filter window.
        </CardContent>
      </Card>
    );
  }

  const width = 560;
  const height = 200;
  const padX = 36;
  const padY = 22;
  const maxVol = Math.max(1, ...data.map((d) => d.review_count));
  const barWidth = Math.max(8, Math.min(28, (width - padX * 2) / Math.max(1, data.length) - 4));

  const points = data.map((item, idx) => {
    const x =
      data.length === 1
        ? width / 2
        : padX + (idx / (data.length - 1)) * (width - padX * 2);
    const ratingRatio = (item.average_rating - 1.0) / 4.0;
    const y = height - padY - Math.max(0, Math.min(1, ratingRatio)) * (height - padY * 2);
    const barH = (item.review_count / maxVol) * (height - padY * 2) * 0.72;
    return { x, y, barH, item };
  });

  const polyline = points.map((p) => `${p.x},${p.y}`).join(" ");
  const active = hoveredIdx !== null ? points[hoveredIdx] : points[points.length - 1];

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0 pb-2">
        <CardTitle className="text-sm font-semibold">{title}</CardTitle>
        {active ? (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground tabular-nums">
            <span className="font-mono font-semibold text-foreground">
              {active.item.period}
            </span>
            <span>{active.item.average_rating.toFixed(2)}★</span>
            <span>· {active.item.review_count} reviews</span>
            <span>· {active.item.positive_pct}% pos</span>
            {active.item.is_volume_anomaly && (
              <Badge variant="destructive" className="text-[10px]">
                Volume Anomaly
              </Badge>
            )}
          </div>
        ) : null}
      </CardHeader>
      <CardContent>
        <svg
          viewBox={`0 0 ${width} ${height + 24}`}
          className="h-56 w-full overflow-visible"
          role="img"
          aria-label={title}
        >
          {[1, 2, 3, 4, 5].map((tick) => {
            const ratio = (tick - 1) / 4;
            const y = height - padY - ratio * (height - padY * 2);
            return (
              <g key={tick}>
                <line
                  x1={padX}
                  x2={width - padX}
                  y1={y}
                  y2={y}
                  stroke="currentColor"
                  className="text-border"
                  strokeDasharray="3 3"
                />
                <text
                  x={4}
                  y={y + 3}
                  fontSize="10"
                  className="fill-muted-foreground font-mono"
                >
                  {tick}.0
                </text>
              </g>
            );
          })}

          {points.map((pt, idx) => (
            <rect
              key={`bar-${pt.item.period}`}
              x={pt.x - barWidth / 2}
              y={height - padY - pt.barH}
              width={barWidth}
              height={pt.barH}
              rx={3}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className={cn(
                "cursor-pointer transition-opacity",
                pt.item.is_volume_anomaly
                  ? "fill-rose-500/45"
                  : hoveredIdx === idx
                    ? "fill-primary/40"
                    : "fill-primary/20"
              )}
            />
          ))}

          <polyline
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            className="text-primary"
            points={polyline}
          />

          {points.map((pt, idx) => (
            <g
              key={pt.item.period}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className="cursor-pointer"
            >
              <circle
                cx={pt.x}
                cy={pt.y}
                r={pt.item.is_volume_anomaly ? 6 : hoveredIdx === idx ? 5.5 : 3.5}
                className={cn(
                  "stroke-background",
                  pt.item.is_volume_anomaly ? "fill-destructive" : "fill-primary"
                )}
                strokeWidth="2"
              />
              {(idx === 0 ||
                idx === points.length - 1 ||
                idx % Math.max(1, Math.floor(points.length / 5)) === 0) && (
                <text
                  x={pt.x}
                  y={height + 10}
                  textAnchor="middle"
                  fontSize="10"
                  className="fill-muted-foreground font-mono"
                >
                  {pt.item.period.slice(5)}
                </text>
              )}
            </g>
          ))}
        </svg>
      </CardContent>
    </Card>
  );
}

export function DashboardSkeleton({ cards = 6 }: { cards?: number }) {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading dashboard">
      <div className="space-y-2">
        <Skeleton className="h-7 w-56" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: cards }).map((_, idx) => (
          <Card key={idx}>
            <CardContent className="space-y-3 p-5">
              <Skeleton className="h-3.5 w-28" />
              <Skeleton className="h-7 w-20" />
              <Skeleton className="h-3 w-36" />
            </CardContent>
          </Card>
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-64 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    </div>
  );
}
