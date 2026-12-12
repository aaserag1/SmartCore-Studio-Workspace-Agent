import { ChevronDown, Pencil, RefreshCw, ShieldCheck, Trash2, Unplug } from "lucide-react";
import type { McpServerState, McpServerStatus } from "../../types";
import { Badge, Button, type StatusTone } from "../ui";
import { launchLine } from "./LaunchPreview";
import { ToolRow } from "./ToolRow";

const STATE_TONE: Record<McpServerState, StatusTone> = {
  idle: "neutral",
  connecting: "warning",
  connected: "success",
  disconnected: "neutral",
  error: "danger",
  disabled: "neutral",
  untrusted: "warning",
  invalid: "danger",
};

function stateLabel(state: McpServerState, t: Record<string, string>): string {
  const key = `mcpStatus${state.charAt(0).toUpperCase()}${state.slice(1)}`;
  return t[key] ?? state;
}

export function ServerRow({
  server,
  t,
  busy,
  expanded,
  onToggleExpand,
  onConnect,
  onDisconnect,
  onToggleEnabled,
  onEdit,
  onDelete,
  onTrust,
  onAlwaysAllow,
}: {
  server: McpServerStatus;
  t: Record<string, string>;
  busy: string | null;
  expanded: boolean;
  onToggleExpand: () => void;
  onConnect: () => void;
  onDisconnect: () => void;
  onToggleEnabled: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onTrust: () => void;
  onAlwaysAllow: (tool: string, allow: boolean) => void;
}) {
  const connecting = busy === `connect:${server.name}` || server.status === "connecting";
  const usable = !server.disabled && server.trusted;
  return (
    <div className={`rounded-lg border border-line bg-surface ${server.disabled ? "opacity-70" : ""}`}>
      <div className="flex flex-wrap items-start gap-3 p-3.5">
        <button
          type="button"
          onClick={onToggleExpand}
          aria-expanded={expanded}
          className="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-md text-fg-muted hover:bg-surface-2"
        >
          <ChevronDown className={`h-4 w-4 transition-transform ${expanded ? "" : "-rotate-90 rtl:rotate-90"}`} />
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span dir="ltr" className="font-mono text-[13px] font-semibold text-fg">
              {server.name}
            </span>
            <Badge tone={STATE_TONE[server.status]} dot>
              {stateLabel(server.status, t)}
            </Badge>
            <Badge tone="neutral">{server.type}</Badge>
            {server.tools.length > 0 && (
              <Badge tone="info">
                {server.tools.length} {t.mcpTools}
              </Badge>
            )}
            {server.server_info?.name && (
              <span dir="ltr" className="text-[11px] text-fg-subtle">
                {server.server_info.name} {server.server_info.version}
              </span>
            )}
          </div>
          {server.description && <p className="mt-1 text-xs text-fg-muted" dir="auto">{server.description}</p>}
          <code dir="ltr" className="mt-1 block truncate font-mono text-[11.5px] text-fg-subtle">
            {launchLine(server)}
          </code>
          {server.status === "untrusted" && <p className="mt-1.5 text-xs text-warning">{t.mcpUntrustedHint}</p>}
          {server.error && (
            <pre dir="ltr" className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded-md border border-danger/20 bg-danger/5 px-2.5 py-1.5 font-mono text-[11px] text-danger">
              {server.error}
            </pre>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {server.status === "untrusted" ? (
            <Button size="sm" variant="primary" onClick={onTrust} icon={<ShieldCheck className="h-3.5 w-3.5" />}>
              {t.mcpTrust}
            </Button>
          ) : (
            usable && (
              <Button
                size="sm"
                variant="secondary"
                disabled={connecting}
                onClick={onConnect}
                icon={<RefreshCw className={`h-3.5 w-3.5 ${connecting ? "animate-spin" : ""}`} />}
              >
                {t.mcpConnect}
              </Button>
            )
          )}
          {server.status === "connected" && (
            <Button size="sm" variant="subtle" onClick={onDisconnect} icon={<Unplug className="h-3.5 w-3.5" />}>
              {t.mcpDisconnect}
            </Button>
          )}
          {server.status !== "invalid" && (
            <Button size="sm" variant="subtle" onClick={onToggleEnabled}>
              {server.disabled ? t.mcpEnable : t.mcpDisable}
            </Button>
          )}
          <Button size="sm" variant="subtle" onClick={onEdit} icon={<Pencil className="h-3.5 w-3.5" />}>
            {t.mcpEdit}
          </Button>
          <Button size="sm" variant="subtle" onClick={onDelete} className="text-danger" icon={<Trash2 className="h-3.5 w-3.5" />}>
            {t.mcpDelete}
          </Button>
        </div>
      </div>
      {expanded && (
        <div className="space-y-2 border-t border-line px-3.5 py-3">
          {server.tools.length === 0 ? (
            <p className="text-xs text-fg-subtle">{t.mcpNoTools}</p>
          ) : (
            server.tools.map((tool) => (
              <ToolRow
                key={tool.name}
                server={server.name}
                tool={tool}
                t={t}
                onAlwaysAllow={(allow) => onAlwaysAllow(tool.name, allow)}
              />
            ))
          )}
        </div>
      )}
    </div>
  );
}
