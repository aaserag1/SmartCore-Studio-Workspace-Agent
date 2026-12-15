import { Play, RotateCw, Square } from "lucide-react";
import type { GatewayStatus } from "../../types";
import { StatusDot, gatewayTone } from "../ui";

interface GatewayControlPillProps {
  t: Record<string, string>;
  gateway: GatewayStatus;
  gatewayStatusLabel: string;
  busy: boolean;
  onAction: (action: "start" | "stop" | "restart") => void;
  onOpenDashboard: () => void;
}

export function GatewayControlPill({
  t,
  gateway,
  gatewayStatusLabel,
  busy,
  onAction,
  onOpenDashboard,
}: GatewayControlPillProps) {
  const { status, port } = gateway;
  const isRunning = status === "running";
  const isStarting = status === "starting";
  const isStoppedOrError = status !== "running" && status !== "starting";
  const isBusy = isStarting || busy;

  return (
    <div
      aria-busy={isBusy ? "true" : undefined}
      className="inline-flex h-8 shrink-0 items-center overflow-hidden rounded-lg border border-line-strong bg-surface shadow-[inset_0_1px_0_rgb(255_255_255/0.05)]"
    >
      <button
        type="button"
        title={t.navDashboard}
        onClick={onOpenDashboard}
        className="inline-flex h-full min-w-0 items-center gap-2 px-2.5 text-xs text-fg transition-colors hover:bg-surface-2"
      >
        <StatusDot tone={gatewayTone(status)} pulse={isBusy} />
        <span className="max-w-[92px] truncate font-medium sm:max-w-none">{gatewayStatusLabel}</span>
        <span className="tabular font-mono text-[11px] text-fg-subtle" dir="ltr">
          :{port}
        </span>
      </button>

      <span className="h-4 w-px shrink-0 bg-line" aria-hidden="true" />

      {isStoppedOrError ? (
        <button
          type="button"
          disabled={busy}
          aria-label={t.startGateway}
          title={t.startGateway}
          aria-busy={busy ? "true" : undefined}
          onClick={() => onAction("start")}
          className="inline-flex h-full items-center gap-1.5 bg-accent/12 px-2.5 text-xs font-medium text-accent transition-colors hover:bg-accent/20 disabled:cursor-not-allowed disabled:opacity-55"
        >
          {busy ? (
            <RotateCw className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
          ) : (
            <Play className="h-3 w-3 shrink-0 fill-current" aria-hidden="true" />
          )}
          <span className="hidden sm:inline">{t.startGateway}</span>
        </button>
      ) : isRunning ? (
        <div className="inline-flex h-full items-center">
          <button
            type="button"
            disabled={busy}
            aria-label={t.stopGateway}
            title={t.stopGateway}
            aria-busy={busy ? "true" : undefined}
            onClick={() => onAction("stop")}
            className="inline-flex h-full items-center justify-center px-2.5 text-fg-muted transition-colors hover:bg-danger/12 hover:text-danger disabled:cursor-not-allowed disabled:opacity-55"
          >
            {busy ? (
              <RotateCw className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
            ) : (
              <Square className="h-3 w-3 shrink-0 fill-current" aria-hidden="true" />
            )}
          </button>
          <span className="hidden h-4 w-px shrink-0 bg-line md:inline-block" aria-hidden="true" />
          <button
            type="button"
            disabled={busy}
            aria-label={t.restartGateway}
            title={t.restartGateway}
            aria-busy={busy ? "true" : undefined}
            onClick={() => onAction("restart")}
            className="hidden h-full items-center justify-center px-2.5 text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg disabled:cursor-not-allowed disabled:opacity-55 md:inline-flex"
          >
            <RotateCw className={`h-3.5 w-3.5 shrink-0 ${busy ? "animate-spin" : ""}`} aria-hidden="true" />
          </button>
        </div>
      ) : (
        <button
          type="button"
          disabled={busy}
          aria-label={t.stopGateway}
          title={t.stopGateway}
          aria-busy="true"
          onClick={() => onAction("stop")}
          className="inline-flex h-full items-center justify-center px-2.5 text-warning transition-colors hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-55"
        >
          <RotateCw className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
