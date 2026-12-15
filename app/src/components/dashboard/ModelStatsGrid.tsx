import { useMemo, useState } from "react";
import { Check, KeyRound } from "lucide-react";
import type { KeyInventoryResponse, StatsResponse } from "../../types";
import { Card, EmptyState, SectionTitle } from "../ui";
import { compact, formatClock, nf } from "./GatewayOverviewCard";

export function TrafficChart({
  t,
  timeline,
}: {
  t: Record<string, string>;
  timeline: NonNullable<StatsResponse["timeline"]>;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const totalReq = timeline.reduce((a, b) => a + b.requests, 0);
  const totalFail = timeline.reduce((a, b) => a + b.failures, 0);
  const max = Math.max(1, ...timeline.map((b) => b.requests));
  const niceMax = (() => {
    const pow = 10 ** Math.floor(Math.log10(max));
    const n = max / pow;
    return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * pow;
  })();
  const active = hover !== null ? timeline[hover] : null;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-[13px] font-semibold text-fg">{t.trafficTitle}</h3>
          <p className="text-xs text-fg-subtle">{t.last24h}</p>
        </div>
        <div className="tabular text-end text-xs" aria-live="polite">
          {active ? (
            <>
              <div className="font-medium text-fg">
                {formatClock(active.hour)} · {nf.format(active.requests)} {t.requestsUnit}
              </div>
              <div className="text-fg-muted">
                {active.failures > 0 && (
                  <span className="text-danger">
                    {active.failures} {t.failedShort} ·{" "}
                  </span>
                )}
                {active.fallbacks > 0 && (
                  <span className="text-warning">
                    {active.fallbacks} {t.fallbacksShort} ·{" "}
                  </span>
                )}
                {active.requests > 0 ? `${nf.format(Math.round(active.avg_latency_ms))} ms` : "—"}
              </div>
            </>
          ) : (
            <>
              <div className="font-medium text-fg">
                {nf.format(totalReq)} {t.requestsUnit}
              </div>
              <div className={totalFail > 0 ? "text-danger" : "text-fg-subtle"}>
                {nf.format(totalFail)} {t.failedShort}
              </div>
            </>
          )}
        </div>
      </div>

      {timeline.length === 0 || totalReq === 0 ? (
        <EmptyState title={t.noTrafficYet} className="h-44" />
      ) : (
        <div dir="ltr" className="flex flex-1 flex-col">
          <div className="relative min-h-44 flex-1">
            <div className="pointer-events-none absolute inset-0">
              {[1, 0.5, 0].map((f) => (
                <div
                  key={f}
                  className="absolute inset-x-0 border-t border-dashed border-line"
                  style={{ top: `${(1 - f) * 100}%` }}
                >
                  <span className="tabular absolute -top-2 end-0 bg-surface ps-1.5 text-[10px] text-fg-subtle">
                    {compact.format(niceMax * f)}
                  </span>
                </div>
              ))}
            </div>
            <div
              className="absolute inset-0 flex items-end gap-[3px] pe-8"
              onMouseLeave={() => setHover(null)}
            >
              {timeline.map((b, i) => {
                const h = (b.requests / niceMax) * 100;
                const failH = b.requests ? (b.failures / b.requests) * h : 0;
                const fbH = b.requests ? (b.fallbacks / b.requests) * h : 0;
                const dim = hover !== null && hover !== i;
                return (
                  <button
                    key={b.hour}
                    type="button"
                    aria-label={`${formatClock(b.hour)}: ${b.requests}`}
                    onMouseEnter={() => setHover(i)}
                    onFocus={() => setHover(i)}
                    onBlur={() => setHover(null)}
                    className="group relative flex h-full flex-1 flex-col justify-end focus:outline-none"
                  >
                    <span className="absolute inset-0 rounded-sm bg-surface-2 opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
                    <span
                      className={`relative flex w-full flex-col justify-end overflow-hidden rounded-[3px] transition-opacity ${dim ? "opacity-40" : ""}`}
                      style={{ height: `${b.requests ? Math.max(h, 2) : 0}%` }}
                    >
                      <span className="w-full flex-1 bg-accent" />
                      {fbH > 0 && (
                        <span className="w-full bg-warning" style={{ height: `${(fbH / h) * 100}%` }} />
                      )}
                      {failH > 0 && (
                        <span className="w-full bg-danger" style={{ height: `${(failH / h) * 100}%` }} />
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
          <div className="mt-2 flex pe-8 text-[10px] text-fg-subtle">
            {timeline.map((b, i) => (
              <span key={b.hour} className="tabular flex-1 text-center">
                {i % 6 === 0 ? formatClock(b.hour) : ""}
              </span>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-4 text-[11px] text-fg-muted">
            <Legend className="bg-accent" label={t.directOk} />
            <Legend className="bg-warning" label={t.fallbackSavedShort} />
            <Legend className="bg-danger" label={t.failedShort} />
          </div>
        </div>
      )}
    </>
  );
}

function Legend({ className, label }: { className: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`h-2 w-2 rounded-sm ${className}`} />
      {label}
    </span>
  );
}

export function RecentIssues({
  t,
  issues,
}: {
  t: Record<string, string>;
  issues: NonNullable<StatsResponse["recent_issues"]>;
}) {
  if (issues.length === 0) {
    return <EmptyState icon={Check} title={t.noIssues} className="h-44" />;
  }
  return (
    <ul className="-mx-1 divide-y divide-line">
      {issues.map((issue, i) => {
        const failed = issue.status === "failure";
        return (
          <li key={`${issue.timestamp}-${i}`} className="flex items-start gap-3 px-1 py-2.5">
            <span
              className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${failed ? "bg-danger" : "bg-warning"}`}
            />
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-2">
                <span className="truncate text-[13px] text-fg">
                  <span className="font-medium">{issue.provider || "—"}</span>
                  <span className="text-fg-subtle"> · </span>
                  <span className="font-mono text-xs text-fg-muted" dir="ltr">
                    {issue.model_group}
                  </span>
                </span>
                <span className="tabular shrink-0 text-[11px] text-fg-subtle">
                  {formatClock(issue.timestamp)}
                </span>
              </div>
              <div className="mt-0.5 truncate text-xs text-fg-muted">
                <span className={failed ? "text-danger" : "text-warning"}>
                  {failed ? t.issueFailure : t.issueFallback}
                </span>
                {issue.error_type && (
                  <>
                    <span className="text-fg-subtle"> · </span>
                    <bdi>{issue.error_type}</bdi>
                  </>
                )}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function ProvidersTable({
  t,
  stats,
  keys,
}: {
  t: Record<string, string>;
  stats: StatsResponse | null;
  keys: KeyInventoryResponse | null;
}) {
  const rows = useMemo(() => {
    const keyMap = new Map((keys?.providers ?? []).map((p) => [p.provider, p]));
    const seen = new Set<string>();
    const out: Array<{
      id: string;
      label: string;
      configured: boolean;
      keyCount: number;
      requests: number;
      successRate: number | null;
      latency: number | null;
    }> = [];
    for (const s of stats?.by_provider ?? []) {
      const k = keyMap.get(s.provider);
      seen.add(s.provider);
      out.push({
        id: s.provider,
        label: k?.label ?? s.provider,
        configured: k ? k.configured : true,
        keyCount: k?.key_count ?? 0,
        requests: s.requests,
        successRate: s.requests > 0 ? (s.successes / s.requests) * 100 : null,
        latency: s.requests > 0 ? s.avg_latency_ms : null,
      });
    }
    for (const k of keys?.providers ?? []) {
      if (seen.has(k.provider)) continue;
      out.push({
        id: k.provider,
        label: k.label,
        configured: k.configured,
        keyCount: k.configured ? k.key_count : 0,
        requests: 0,
        successRate: null,
        latency: null,
      });
    }
    return out.sort(
      (a, b) => Number(b.configured) - Number(a.configured) || b.requests - a.requests,
    );
  }, [stats, keys]);

  if (rows.length === 0) {
    return <EmptyState icon={KeyRound} title={t.noKeysWarn} />;
  }

  return (
    <div className="-mx-5 overflow-x-auto">
      <table className="w-full min-w-[520px] text-[13px]">
        <thead>
          <tr className="border-b border-line text-xs text-fg-subtle">
            <th className="px-5 pb-2 text-start font-medium">{t.colProvider}</th>
            <th className="px-3 pb-2 text-end font-medium">{t.colRequests}</th>
            <th className="px-3 pb-2 text-start font-medium">{t.colSuccess}</th>
            <th className="px-3 pb-2 text-end font-medium">{t.colLatency}</th>
            <th className="px-5 pb-2 text-end font-medium">{t.colKeys}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((r) => {
            const tone =
              r.successRate === null
                ? "bg-fg-subtle"
                : r.successRate >= 95
                  ? "bg-success"
                  : r.successRate >= 85
                    ? "bg-warning"
                    : "bg-danger";
            return (
              <tr key={r.id} className={r.configured ? "" : "text-fg-subtle"}>
                <td className="px-5 py-2.5">
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${r.configured ? tone : "bg-surface-3"}`}
                    />
                    <span className={r.configured ? "text-fg" : ""}>{r.label}</span>
                  </div>
                </td>
                <td className="tabular px-3 py-2.5 text-end text-fg-muted">
                  {r.requests ? nf.format(r.requests) : "—"}
                </td>
                <td className="px-3 py-2.5">
                  {r.successRate === null ? (
                    <span className="text-fg-subtle">{r.configured ? "—" : t.notConfigured}</span>
                  ) : (
                    <div className="flex items-center gap-2">
                      <div className="h-1 w-16 overflow-hidden rounded-full bg-surface-3">
                        <div
                          className={`h-full rounded-full ${tone}`}
                          style={{ width: `${r.successRate}%` }}
                        />
                      </div>
                      <span className="tabular text-xs text-fg-muted">
                        {r.successRate.toFixed(r.successRate === 100 ? 0 : 1)}%
                      </span>
                    </div>
                  )}
                </td>
                <td className="tabular px-3 py-2.5 text-end text-fg-muted">
                  {r.latency === null ? "—" : `${nf.format(Math.round(r.latency))} ms`}
                </td>
                <td className="tabular px-5 py-2.5 text-end text-fg-muted">{r.keyCount || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ModelGroupsCard({
  t,
  stats,
  total,
}: {
  t: Record<string, string>;
  stats: StatsResponse | null;
  total: number;
}) {
  return (
    <Card>
      <SectionTitle title={t.modelGroupsChartTitle} />
      {!stats || stats.by_model_group.length === 0 ? (
        <EmptyState title={t.noRequestsYet} />
      ) : (
        <ul className="space-y-3">
          {stats.by_model_group.slice(0, 8).map((mg) => {
            const pct = total > 0 ? (mg.requests / total) * 100 : 0;
            return (
              <li key={mg.model_group}>
                <div className="mb-1.5 flex items-baseline justify-between gap-3 text-[13px]">
                  <span className="truncate font-mono text-fg" dir="ltr">
                    {mg.model_group}
                  </span>
                  <span className="tabular shrink-0 text-xs text-fg-muted">
                    {mg.fallbacks > 0 && (
                      <span className="text-warning">
                        {mg.fallbacks} {t.fallbacksShort}
                        <span className="text-fg-subtle"> · </span>
                      </span>
                    )}
                    {nf.format(mg.requests)}
                  </span>
                </div>
                <div className="h-1 overflow-hidden rounded-full bg-surface-3">
                  <div
                    className="h-full rounded-full bg-fg-muted"
                    style={{ width: `${Math.max(2, pct)}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
