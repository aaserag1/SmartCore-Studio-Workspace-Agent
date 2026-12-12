import { useEffect, useRef } from "react";
import { Check, PlugZap, ShieldAlert, Square, Terminal } from "lucide-react";
import type { WorkspaceAction } from "../../types";
import { Badge, Button } from "../ui";

export function ActionCard({
  act,
  t,
  busy,
  resumed,
  onApprove,
  onReject,
  onStop,
  liveText,
  stopping,
  onContinueWithResult,
}: {
  act: WorkspaceAction;
  t: Record<string, string>;
  busy: boolean;
  resumed: boolean;
  onApprove: (action: WorkspaceAction) => void;
  onReject: (id: string) => void;
  onStop: (id: string) => void;
  liveText?: string;
  stopping: boolean;
  onContinueWithResult: (act: WorkspaceAction) => void;
}) {
  const pending = act.status === "pending";
  const isShell = act.tool === "run_command" || act.tool === "run_terminal";
  const isMcp = act.tool === "mcp_call";
  const mcpLabel = isMcp ? `${String(act.args.server ?? "")} › ${String(act.args.name ?? "")}` : "";
  const runningShell = (isShell || isMcp) && act.status === "running";
  const finished = act.status === "executed" || act.status === "failed" || act.status === "cancelled";
  const statusBadge =
    act.status === "executed" ? (
      <Badge tone="success" dot>
        {t.actionExecuted}
      </Badge>
    ) : act.status === "rejected" ? (
      <Badge tone="neutral">{t.actionRejected}</Badge>
    ) : act.status === "running" ? (
      <Badge tone="info" dot>
        {t.actionRunning}
      </Badge>
    ) : act.status === "failed" ? (
      <Badge tone="danger" dot>
        {t.actionFailed}
      </Badge>
    ) : act.status === "cancelled" ? (
      <Badge tone="warning">{t.actionCancelled}</Badge>
    ) : null;

  return (
    <div className={`overflow-hidden rounded-lg border ${pending ? "border-warning/30" : "border-line"} bg-surface`}>
      <div className={`flex flex-wrap items-center gap-2 px-3 py-2 text-xs ${pending ? "bg-warning/[0.06]" : ""}`}>
        {isShell ? (
          <Terminal className={`h-3.5 w-3.5 ${pending ? "text-warning" : "text-fg-subtle"}`} />
        ) : isMcp ? (
          <PlugZap className={`h-3.5 w-3.5 ${pending ? "text-warning" : "text-fg-subtle"}`} />
        ) : (
          <ShieldAlert className={`h-3.5 w-3.5 ${pending ? "text-warning" : "text-fg-subtle"}`} />
        )}
        <span className={`font-medium ${pending ? "text-warning" : "text-fg"}`}>
          {pending ? t.pendingApprovalTitle : isMcp ? t.mcpActionTitle : act.tool}
        </span>
        <span className="ms-auto flex items-center gap-1.5">
          {act.risk_level === "high" && <Badge tone="danger">{t.highRiskBadge}</Badge>}
          {pending ? (
            <code dir="ltr" className="font-mono text-[11px] text-fg-subtle">
              {isMcp ? mcpLabel : act.tool}
            </code>
          ) : (
            statusBadge
          )}
        </span>
      </div>
      <pre dir="ltr" className="max-h-56 overflow-auto border-t border-line bg-canvas px-3 py-2.5 font-mono text-[11.5px] leading-relaxed text-fg-muted">
        {act.preview}
      </pre>

      {pending ? (
        <div className="flex flex-wrap gap-2 border-t border-line px-3 py-2.5">
          <Button size="sm" variant="primary" onClick={() => onApprove(act)} disabled={busy} icon={<Check className="h-3.5 w-3.5" />}>
            {t.approveActionBtn}
          </Button>
          <Button size="sm" variant="secondary" onClick={() => onReject(act.id)} disabled={busy}>
            {t.rejectActionBtn}
          </Button>
        </div>
      ) : runningShell ? (
        <div className="border-t border-line">
          <div className="flex items-center gap-2 px-3 py-1.5 text-[11px] text-fg-subtle">
            <span className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-accent" aria-hidden="true" />
            <span>{isMcp ? `${t.actionRunning} · ${mcpLabel}` : t.commandLiveOutput}</span>
            <Button
              size="sm"
              variant="secondary"
              className="ms-auto"
              onClick={() => onStop(act.id)}
              disabled={stopping}
              icon={<Square className="h-3 w-3" />}
            >
              {stopping ? t.stoppingCommand : t.stopCommandBtn}
            </Button>
          </div>
          {liveText !== undefined && <LiveCommandOutput text={liveText} placeholder={t.commandWaitingOutput} />}
        </div>
      ) : (
        (act.output || act.error || finished) && (
          <div className="border-t border-line">
            {(act.output || act.error) && (
              <pre
                dir={isMcp ? "auto" : "ltr"}
                className={`max-h-40 overflow-auto px-3 py-2.5 font-mono text-[11.5px] leading-relaxed ${isMcp ? "whitespace-pre-wrap break-words" : ""} ${act.error && !act.output ? "text-danger" : "text-fg-muted"}`}
              >
                {act.output || act.error}
              </pre>
            )}
            {!resumed && finished && (
              <div className="px-3 py-2">
                <Button size="sm" variant="subtle" disabled={busy} onClick={() => onContinueWithResult(act)}>
                  {t.continueWithResultBtn}
                </Button>
              </div>
            )}
          </div>
        )
      )}
    </div>
  );
}

function LiveCommandOutput({ text, placeholder }: { text: string; placeholder: string }) {
  const ref = useRef<HTMLPreElement | null>(null);
  // Follow new output while the user is at the bottom; leave them alone if they scrolled up.
  useEffect(() => {
    const el = ref.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 64) el.scrollTop = el.scrollHeight;
  }, [text]);
  return (
    <pre
      ref={ref}
      dir="ltr"
      aria-live="polite"
      className="max-h-72 overflow-auto whitespace-pre-wrap break-words border-t border-line bg-canvas px-3 py-2.5 font-mono text-[11.5px] leading-relaxed text-fg-muted"
    >
      {text || <span className="text-fg-subtle">{placeholder}</span>}
    </pre>
  );
}
