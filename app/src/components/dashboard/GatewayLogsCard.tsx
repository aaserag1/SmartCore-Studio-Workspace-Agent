import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Copy, Pause, Play, Search, Terminal } from "lucide-react";
import { Card, IconButton } from "../ui";

export function GatewayLogsCard({
  t,
  logs,
  defaultOpen,
  copiedId,
  onCopy,
}: {
  t: Record<string, string>;
  logs: string[];
  defaultOpen: boolean;
  copiedId: string | null;
  onCopy: (id: string, value: string) => Promise<void>;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const [filter, setFilter] = useState("");
  const [pauseScroll, setPauseScroll] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (defaultOpen) setOpen(true);
  }, [defaultOpen]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return q ? logs.filter((line) => line.toLowerCase().includes(q)) : logs;
  }, [logs, filter]);

  useEffect(() => {
    const el = scrollRef.current;
    if (open && !pauseScroll && el) el.scrollTop = el.scrollHeight;
  }, [filtered.length, pauseScroll, open]);

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          className="inline-flex items-center gap-2 text-[13px] font-semibold text-fg"
        >
          <Terminal className="h-4 w-4 text-fg-subtle" />
          {t.gatewayLogs}
          <span className="tabular text-xs font-normal text-fg-subtle">{logs.length}</span>
          <ChevronDown
            className={`h-3.5 w-3.5 text-fg-subtle transition-transform ${open ? "rotate-180" : ""}`}
          />
        </button>
        {open && (
          <div className="flex flex-wrap items-center gap-1.5">
            <div className="relative">
              <Search className="pointer-events-none absolute start-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-fg-subtle" />
              <input
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder={t.filterLogsPlaceholder}
                className="h-8 w-52 rounded-lg border border-line bg-canvas pe-3 ps-8 text-xs text-fg placeholder:text-fg-subtle focus:border-line-strong focus:outline-none"
              />
            </div>
            <IconButton
              label={pauseScroll ? t.resumeScroll : t.pauseScroll}
              onClick={() => setPauseScroll((v) => !v)}
            >
              {pauseScroll ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            </IconButton>
            <IconButton
              label={copiedId === "logs" ? t.copied : t.copy}
              onClick={() => void onCopy("logs", filtered.join("\n"))}
            >
              {copiedId === "logs" ? (
                <Check className="h-3.5 w-3.5 text-success" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
            </IconButton>
          </div>
        )}
      </div>

      {open && (
        <div
          ref={scrollRef}
          dir="ltr"
          className="mt-4 h-64 overflow-y-auto rounded-lg border border-line bg-canvas p-3 font-mono text-xs leading-relaxed"
        >
          {filtered.length === 0 ? (
            <span className="text-fg-subtle">{t.noMatchingLogs}</span>
          ) : (
            filtered.map((line, i) => {
              const lower = line.toLowerCase();
              const color =
                lower.includes("error") || lower.includes("fail") || lower.includes("traceback")
                  ? "text-danger"
                  : lower.includes("warn") || lower.includes("429")
                    ? "text-warning"
                    : "text-fg-muted";
              return (
                <div key={i} className={`whitespace-pre-wrap break-all ${color}`}>
                  {line}
                </div>
              );
            })
          )}
        </div>
      )}
    </Card>
  );
}
