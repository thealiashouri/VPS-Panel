import { useId } from "react";
import { cx } from "../lib/format";

export type Series = {
  key: string;
  label: string;
  color: string;
  format?: (value: number) => string;
};

type Row = Record<string, number | string>;

export function AreaChart({
  data,
  series,
  height = 180,
  unit = "",
  stacked = false,
}: {
  data: Row[];
  series: Series[];
  height?: number;
  unit?: string;
  stacked?: boolean;
}) {
  const gradientId = useId().replace(/:/g, "");
  const width = 640;
  const padding = { top: 12, right: 8, bottom: 20, left: 34 };
  const innerWidth = width - padding.left - padding.right;
  const innerHeight = height - padding.top - padding.bottom;
  const values = data.flatMap((row) => series.map((item) => Number(row[item.key] ?? 0)));
  const maxValue = Math.max(1, ...values);
  const niceMax = niceCeil(maxValue);
  const stepX = data.length > 1 ? innerWidth / (data.length - 1) : innerWidth;

  const seriesPaths = series.map((item) => {
    const points = data.map((row, index) => {
      const value = Number(row[item.key] ?? 0);
      const x = padding.left + index * stepX;
      const y = padding.top + innerHeight - (value / niceMax) * innerHeight;
      return { x, y };
    });
    const line = points.map((point, index) => `${index === 0 ? "M" : "L"}${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(" ");
    const area = points.length
      ? `${line} L${padding.left + (data.length - 1) * stepX},${padding.top + innerHeight} L${padding.left},${padding.top + innerHeight} Z`
      : "";
    return { ...item, line, area, points };
  });

  const ticks = 4;

  return (
    <div className="w-full">
      <div className="mb-2 flex flex-wrap items-center gap-3 text-[11px] text-slate-500 dark:text-slate-400">
        {series.map((item) => (
          <span key={item.key} className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} />
            {item.label}
          </span>
        ))}
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={series.map((item) => item.label).join(", ")} className="h-auto w-full">
        <defs>
          {series.map((item, index) => (
            <linearGradient key={item.key} id={`${gradientId}-${index}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={item.color} stopOpacity={0.28} />
              <stop offset="100%" stopColor={item.color} stopOpacity={0.02} />
            </linearGradient>
          ))}
        </defs>
        {Array.from({ length: ticks + 1 }).map((_, index) => {
          const y = padding.top + (innerHeight / ticks) * index;
          const value = niceMax - (niceMax / ticks) * index;
          return (
            <g key={index}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} stroke="currentColor" className="text-slate-200 dark:text-white/[0.06]" strokeWidth={1} />
              <text x={padding.left - 6} y={y + 3} textAnchor="end" fontSize={9} fill="currentColor" className="text-slate-400 dark:text-slate-500">
                {formatTick(value, unit)}
              </text>
            </g>
          );
        })}
        {seriesPaths.map((item, index) =>
          stacked ? null : (
            <g key={item.key}>
              <path d={item.area} fill={`url(#${gradientId}-${index})`} />
              <path d={item.line} fill="none" stroke={item.color} strokeWidth={1.8} strokeLinejoin="round" strokeLinecap="round" />
            </g>
          ),
        )}
        {data.length === 0 ? (
          <text x={width / 2} y={height / 2} textAnchor="middle" fontSize={11} fill="currentColor" className="text-slate-400">
            No samples yet
          </text>
        ) : null}
      </svg>
    </div>
  );
}

function formatTick(value: number, unit: string): string {
  if (unit === "%") return `${Math.round(value)}`;
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(0)}M`;
  if (value >= 1024) return `${(value / 1024).toFixed(0)}K`;
  return `${Math.round(value)}`;
}

function niceCeil(value: number): number {
  const magnitude = Math.pow(10, Math.floor(Math.log10(value)));
  const normalized = value / magnitude;
  const nice = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
  return nice * magnitude;
}

export function Gauge({ value, label, sublabel, tone = "#4661f2", size = 108 }: { value: number; label: string; sublabel?: string; tone?: string; size?: number }) {
  const clamped = Math.max(0, Math.min(100, value));
  const stroke = 8;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference - (clamped / 100) * circumference;
  return (
    <div className="flex items-center gap-4">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="shrink-0 -rotate-90">
        <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="currentColor" strokeWidth={stroke} className="text-slate-200 dark:text-white/[0.07]" />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={tone}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 500ms ease" }}
        />
      </svg>
      <div>
        <p className="text-2xl font-semibold text-slate-900 dark:text-white">{clamped.toFixed(0)}%</p>
        <p className="text-xs font-medium text-slate-600 dark:text-slate-300">{label}</p>
        {sublabel ? <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">{sublabel}</p> : null}
      </div>
    </div>
  );
}

export function Sparkline({ data, color = "#4661f2", height = 36 }: { data: number[]; color?: string; height?: number }) {
  const width = 120;
  const max = Math.max(1, ...data);
  const step = data.length > 1 ? width / (data.length - 1) : width;
  const path = data
    .map((value, index) => `${index === 0 ? "M" : "L"}${(index * step).toFixed(1)},${(height - (value / max) * (height - 4) - 2).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className={cx("h-9 w-full")} aria-hidden="true">
      <path d={path} fill="none" stroke={color} strokeWidth={1.5} strokeLinecap="round" />
    </svg>
  );
}
