import { useEffect } from "react";
import { PlugZap } from "lucide-react";
import type { McpServerStatus } from "../../types";
import { ToolChip } from "./ToolChip";

export function McpPicker({
  t,
  servers,
  selected,
  open,
  onOpenChange,
  onToggle,
  onManage,
}: {
  t: Record<string, string>;
  servers: McpServerStatus[];
  selected: string[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onToggle: (name: string) => void;
  onManage?: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onOpenChange(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  return (
    <div className="relative">
      <ToolChip
        active={selected.length > 0}
        icon={<PlugZap className="h-3.5 w-3.5" />}
        label={t.mcpPickerHint}
        text={selected.length ? `MCP · ${selected.length}` : "MCP"}
        onClick={() => onOpenChange(!open)}
      />
      {open && (
        <>
          <div className="fixed inset-0 z-30" aria-hidden="true" onClick={() => onOpenChange(false)} />
          <div
            role="menu"
            className="absolute bottom-full start-0 z-40 mb-2 w-72 rounded-xl border border-line-strong bg-surface p-2 shadow-xl shadow-black/30"
          >
            <div className="px-2 pb-1.5 pt-1">
              <div className="text-xs font-semibold text-fg">{t.mcpPickerLabel}</div>
              <div className="text-[11px] text-fg-subtle">{t.mcpPickerHint}</div>
            </div>
            {servers.length === 0 ? (
              <p className="px-2 py-2 text-xs text-fg-muted">{t.mcpPickerEmpty}</p>
            ) : (
              <div className="max-h-64 overflow-y-auto">
                {servers.map((server) => (
                  <label
                    key={server.name}
                    role="menuitemcheckbox"
                    aria-checked={selected.includes(server.name)}
                    className="flex cursor-pointer items-start gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-surface-2"
                  >
                    <input
                      type="checkbox"
                      className="mt-0.5"
                      checked={selected.includes(server.name)}
                      onChange={() => onToggle(server.name)}
                    />
                    <span className="min-w-0 flex-1">
                      <span dir="ltr" className="block truncate font-mono font-medium text-fg">
                        {server.name}
                      </span>
                      {(server.description || server.tools.length > 0) && (
                        <span dir="auto" className="block truncate text-[11px] text-fg-subtle">
                          {server.description || `${server.tools.length} ${t.mcpTools}`}
                        </span>
                      )}
                    </span>
                    {server.status === "error" && <span className="h-2 w-2 shrink-0 rounded-full bg-danger" />}
                    {server.status === "connected" && <span className="h-2 w-2 shrink-0 rounded-full bg-success" />}
                  </label>
                ))}
              </div>
            )}
            {onManage && (
              <button
                type="button"
                onClick={() => {
                  onOpenChange(false);
                  onManage();
                }}
                className="mt-1 w-full rounded-lg border-t border-line px-2 pt-2 text-start text-xs text-accent hover:underline"
              >
                {t.mcpPickerManage}
              </button>
            )}
          </div>
        </>
      )}
    </div>
  );
}
