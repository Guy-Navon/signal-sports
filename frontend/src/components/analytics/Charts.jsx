import React, { useState } from "react";

// Small SVG charts for the owner dashboard (#674, #675). One series per
// chart, one hue (the console's steel blue), thin bars with rounded data ends,
// a recessive baseline, sparse axis labels and a hover/focus readout. Every
// chart also renders its numbers as a visually hidden table.

const BAR_FILL = "hsl(var(--signal-feed))";

/**
 * @param {{ data: Array<{ label: string, value: number, title?: string }>, height?: number,
 *           format?: (v: number) => string, ariaLabel: string }} props
 */
export function BarChart({ data, height = 120, format = (v) => String(v), ariaLabel }) {
  const [active, setActive] = useState(/** @type {number | null} */ (null));
  const max = Math.max(1, ...data.map((d) => d.value));
  const width = 600;
  const plotTop = 18;
  const plotHeight = height - plotTop - 20;
  const step = width / Math.max(1, data.length);
  const barWidth = Math.max(2, Math.min(28, step - 2));
  const labelEvery = Math.max(1, Math.ceil(data.length / 6));
  const shown = active !== null ? data[active] : null;

  return (
    <figure className="m-0">
      <div className="text-xs text-text-secondary h-5" aria-live="polite">
        {shown ? `${shown.title ?? shown.label}: ${format(shown.value)}` : ""}
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-auto"
        role="img"
        aria-label={ariaLabel}
        onMouseLeave={() => setActive(null)}
      >
        <line x1="0" x2={width} y1={plotTop + plotHeight} y2={plotTop + plotHeight}
              stroke="currentColor" className="text-border" strokeWidth="1" />
        {data.map((d, i) => {
          const h = d.value > 0 ? Math.max(2, (d.value / max) * plotHeight) : 0;
          // RTL reading order: the first (oldest) day sits on the right.
          const x = width - (i + 1) * step + (step - barWidth) / 2;
          const y = plotTop + plotHeight - h;
          const r = Math.min(4, barWidth / 2, h);
          return (
            <g key={d.label} onMouseEnter={() => setActive(i)} onFocus={() => setActive(i)} tabIndex={-1}>
              <rect x={width - (i + 1) * step} y={0} width={step} height={height} fill="transparent" />
              {h > 0 && (
                <path
                  d={`M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + barWidth - r} Q${x + barWidth},${y} ${x + barWidth},${y + r} V${y + h} Z`}
                  fill={BAR_FILL}
                  opacity={active === null || active === i ? 1 : 0.45}
                />
              )}
              {i % labelEvery === 0 && (
                <text x={x + barWidth / 2} y={height - 4} textAnchor="middle" fontSize="11"
                      fill="currentColor" className="text-text-dim">
                  {d.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <table className="sr-only">
        <caption>{ariaLabel}</caption>
        <tbody>
          {data.map((d) => (
            <tr key={d.label}><th scope="row">{d.title ?? d.label}</th><td>{format(d.value)}</td></tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

/**
 * Horizontal bars with the number beside each label (ranked lists, rates).
 * @param {{ rows: Array<{ key: string, label: React.ReactNode, value: number, display?: string }>, max?: number }} props
 */
export function HBars({ rows, max }) {
  const top = max ?? Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="space-y-1.5">
      {rows.map((r) => (
        <li key={r.key} className="text-xs">
          <div className="flex justify-between gap-2">
            <span className="truncate">{r.label}</span>
            <span className="text-text-secondary tabular-nums">{r.display ?? r.value}</span>
          </div>
          <div className="h-1.5 mt-0.5 rounded-full bg-surface-3 overflow-hidden">
            <div className="h-full rounded-full" style={{ width: `${(r.value / top) * 100}%`, background: BAR_FILL }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** A headline number with its label. */
export function StatTile({ label, value, hint = null }) {
  return (
    <div className="rounded-lg border border-border p-3 min-w-0">
      <div className="text-xs text-text-dim">{label}</div>
      <div className="text-xl font-semibold tabular-nums">{value}</div>
      {hint && <div className="text-xs text-text-dim truncate">{hint}</div>}
    </div>
  );
}
