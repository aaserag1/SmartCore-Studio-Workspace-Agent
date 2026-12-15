import type { ReactNode } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  Copy,
  KeyRound,
  Play,
  RefreshCw,
  Square,
} from "lucide-react";
import type {
  GatewayStatus,
  KeyInventoryResponse,
  PresetItem,
  StatsResponse,
} from "../../types";
import { Badge, Button, Stat, gatewayTone } from "../ui";

export const nf = new Intl.NumberFormat("en-US");
export const compact = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatUptime(seconds: number): string {
  if (!seconds) return "—";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m`;
  return `${Math.floor(seconds)}s`;
}

export function formatClock(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

function CopyChip({
  id,
  copiedId,
  value,
  display,
  icon,
  onCopy,
}: {
  id: string;
  copiedId: string | null;
  value: string;
  display: string;
  icon?: ReactNode;
  onCopy: (id: string, value: string) => Promise<void>;
}) {
  const copied = copiedId === id;
  return (
    <button
      type="button"
      onClick={() => void onCopy(id, value)}
      className="group inline-flex items-center gap-1.5 rounded-md font-mono text-xs text-fg-muted transition-colors hover:text-fg"
    >
      {icon}
      <span dir="ltr">{display}</span>
      {copied ? (
        <Check className="h-3 w-3 text-success" />
      ) : (
        <Copy className="h-3 w-3 text-fg-subtle opacity-60 group-hover:opacity-100" />
      )}
    </button>
  );
}

interface GatewayOverviewHeaderProps {
  t: Record<string, string>;
  gateway: GatewayStatus;
  activePreset: string;
  presets: PresetItem[];
  keys: KeyInventoryResponse | null;
  busy: boolean;
  copiedId: string | null;
  onCopy: (id: string, value: string) => Promise<void>;
  onStart: () => void;
  onStop: () => void;
  onRestart: () => void;
  onApplyPreset: (preset: string) => void;
}

export function GatewayOverviewHeader({
  t,
  gateway,
  activePreset,
  presets,
  keys,
  busy,
  copiedId,
  onCopy,
  onStart,
  onStop,
  onRestart,
  onApplyPreset,
}: GatewayOverviewHeaderProps) {
  const isRunning = gateway.status === "running";
  const isStarting = gateway.status === "starting";
  const statusLabel =
    gateway.status === "running"
      ? t.gatewayRunning
      : gateway.status === "starting"
        ? t.gatewayStarting
        : gateway.status === "error"
          ? t.gatewayError
          : t.gatewayStopped;

  return (
    <>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-semibold tracking-tight text-fg">{t.navGatewayStats}</h1>
            <Badge tone={gatewayTone(gateway.status)} dot>
              {statusLabel}
            </Badge>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-fg-muted">
            <CopyChip
              id="gw-url"
              copiedId={copiedId}
              value={gateway.url}
              display={gateway.url}
              onCopy={onCopy}
            />
            {keys?.master_key.value && (
              <CopyChip
                id="master-key"
                copiedId={copiedId}
                value={keys.master_key.value}
                display={keys.master_key.masked}
                icon={<KeyRound className="h-3 w-3" />}
                onCopy={onCopy}
              />
            )}
            {isRunning && (
              <span>
                {t.uptimeLabel}{" "}
                <span className="tabular text-fg">{formatUptime(gateway.uptime_seconds)}</span>
              </span>
            )}
            {gateway.pid && (
              <span className="tabular font-mono text-fg-subtle">PID {gateway.pid}</span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {presets.length > 0 && (
            <label className="relative inline-flex items-center">
              <span className="sr-only">{t.dashboardPresetLabel}</span>
              <select
                value={activePreset}
                onChange={(e) => onApplyPreset(e.target.value)}
                disabled={busy}
                className="h-9 appearance-none rounded-lg border border-line-strong bg-surface-2 pe-8 ps-3 text-[13px] text-fg hover:bg-surface-3 focus:outline-none disabled:opacity-45"
              >
                {presets.map((p) => (
                  <option key={p.name} value={p.name}>
                    {t.dashboardPresetLabel}: {p.name}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute end-2.5 h-3.5 w-3.5 text-fg-subtle" />
            </label>
          )}
          {!isRunning && !isStarting ? (
            <Button
              variant="primary"
              onClick={onStart}
              disabled={busy}
              icon={<Play className="h-3.5 w-3.5" />}
            >
              {t.startGateway}
            </Button>
          ) : (
            <>
              <Button
                onClick={onRestart}
                disabled={busy}
                icon={<RefreshCw className="h-3.5 w-3.5" />}
              >
                {t.restartGateway}
              </Button>
              <Button
                variant="danger"
                onClick={onStop}
                disabled={busy}
                icon={<Square className="h-3.5 w-3.5" />}
              >
                {t.stopGateway}
              </Button>
            </>
          )}
        </div>
      </header>

      {gateway.last_error && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-lg border border-danger/25 bg-danger/10 px-4 py-3 text-[13px] text-danger"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span dir="auto" className="min-w-0 break-words">{gateway.last_error}</span>
        </div>
      )}
    </>
  );
}

export function GatewayKpiStrip({
  t,
  stats,
}: {
  t: Record<string, string>;
  stats: StatsResponse | null;
}) {
  const total = stats?.total_requests ?? 0;
  const successes = stats?.successful_requests ?? 0;
  const fallbacks = stats?.fallback_requests ?? 0;
  const failures = stats?.failed_requests ?? 0;
  const successRate = total > 0 ? (successes / total) * 100 : null;

  return (
    <div className="overflow-hidden rounded-[var(--radius-card)] border border-line bg-line">
      <div className="grid grid-cols-2 gap-px md:grid-cols-5 [&>div]:bg-surface [&>div]:p-5">
        <div>
          <Stat label={t.totalRequests} value={nf.format(total)} />
        </div>
        <div>
          <Stat
            label={t.successRate}
            value={
              successRate === null
                ? "—"
                : successRate.toFixed(successRate >= 99.95 || successRate === 0 ? 0 : 1)
            }
            unit={successRate === null ? undefined : "%"}
            tone={successRate !== null && successRate < 90 ? "danger" : undefined}
            hint={failures > 0 ? `${nf.format(failures)} ${t.failedShort}` : undefined}
          />
        </div>
        <div>
          <Stat
            label={t.avgLatency}
            value={total > 0 ? nf.format(Math.round(stats?.avg_latency_ms ?? 0)) : "—"}
            unit={total > 0 ? "ms" : undefined}
          />
        </div>
        <div>
          <Stat
            label={t.fallbacksSaved}
            value={nf.format(fallbacks)}
            tone={fallbacks > 0 ? "warning" : undefined}
          />
        </div>
        <div className="col-span-2 md:col-span-1">
          <Stat label={t.totalTokens} value={compact.format(stats?.total_tokens ?? 0)} />
        </div>
      </div>
    </div>
  );
}
