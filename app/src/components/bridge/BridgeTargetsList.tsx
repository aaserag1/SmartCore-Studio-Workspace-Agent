import { ChevronDown, ExternalLink, Eye, PowerOff, Send } from "lucide-react";
import type { BridgeEvent, BridgeStatusResponse, BridgeTarget } from "../../types";

const QUICK_LAUNCH_SITES = [
  { id: "deepseek", label: "DeepSeek Web" },
  { id: "gemini", label: "Gemini Web" },
  { id: "chatgpt", label: "ChatGPT Web" },
  { id: "claude", label: "Claude Web" },
  { id: "qwen", label: "Qwen Chat" },
  { id: "huggingchat", label: "HuggingChat" },
];

interface BridgePlaywrightCardProps {
  t: Record<string, string>;
  playwright: BridgeStatusResponse["playwright"] | undefined;
  selectedPwSite: string;
  setSelectedPwSite: (siteId: string) => void;
  customUrl: string;
  setCustomUrl: (url: string) => void;
  busy: boolean;
  onOpenPlaywright: (adapterId: string, urlOverride?: string) => void;
  onClosePlaywright: () => void;
}

export function BridgePlaywrightCard({
  t,
  playwright,
  selectedPwSite,
  setSelectedPwSite,
  customUrl,
  setCustomUrl,
  busy,
  onOpenPlaywright,
  onClosePlaywright,
}: BridgePlaywrightCardProps) {
  return (
    <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-white">{t.bridgePwTitle}</h3>
        {playwright?.active && (
          <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-[11px] text-emerald-300">
            Active • bridge/pw:{playwright.adapter_id}
          </span>
        )}
      </div>

      <div className="flex flex-wrap gap-2">
        {QUICK_LAUNCH_SITES.map((site) => (
          <button
            key={site.id}
            type="button"
            onClick={() => {
              setSelectedPwSite(site.id);
              onOpenPlaywright(site.id);
            }}
            disabled={busy}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs transition ${
              selectedPwSite === site.id && playwright?.active
                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                : "border-slate-700 bg-slate-950 text-slate-200 hover:border-cyan-500/40 hover:text-cyan-300"
            }`}
          >
            <ExternalLink className="h-3 w-3" />
            {site.label}
          </button>
        ))}
      </div>

      <div className="flex gap-2">
        <input
          dir="ltr"
          value={customUrl}
          onChange={(e) => setCustomUrl(e.target.value)}
          placeholder="Custom AI Web Chat URL (https://...)"
          className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        />
        <button
          type="button"
          onClick={() => onOpenPlaywright("custom", customUrl)}
          disabled={busy || !customUrl.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-500 px-3 py-2 text-xs font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
        >
          <Eye className="h-3.5 w-3.5" />
          {t.bridgeOpenPw}
        </button>
      </div>

      <div className="space-y-1.5 rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs text-slate-400">
        <div>
          Status:{" "}
          <strong className="text-slate-200">
            {playwright?.active
              ? `${playwright.bridge_status} (${playwright.engine})`
              : "Closed"}
          </strong>
        </div>
        {playwright?.url && (
          <div dir="ltr" className="truncate text-cyan-300">
            {playwright.url}
          </div>
        )}
        <div dir="ltr" className="truncate text-[11px] text-slate-500">
          Profile dir: {playwright?.profile_dir}
        </div>
        {playwright?.active && (
          <button
            type="button"
            onClick={onClosePlaywright}
            disabled={busy}
            className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-rose-500/15 px-3 py-1.5 text-xs text-rose-300 ring-1 ring-rose-500/30 hover:bg-rose-500/25"
          >
            <PowerOff className="h-3.5 w-3.5" />
            {t.bridgeClosePw}
          </button>
        )}
      </div>
    </div>
  );
}

export function BridgeTabsCard({
  t,
  targets,
  onToggleTab,
}: {
  t: Record<string, string>;
  targets: BridgeTarget[];
  onToggleTab: (targetId: string, enabled: boolean) => void;
}) {
  return (
    <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <h3 className="text-sm font-semibold text-white">{t.bridgeTabsTitle}</h3>
      {targets.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-800 p-4 text-xs text-slate-500">
          {t.bridgeNoTabs}
        </p>
      ) : (
        <div className="space-y-2">
          {targets.map((target) => (
            <div
              key={target.id}
              className="flex items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-950 p-3 text-xs"
            >
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium text-slate-100">{target.title}</div>
                <div dir="ltr" className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-400">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-cyan-300">
                    {target.model_id}
                  </span>
                  <span>{target.adapter_id}</span>
                  <span
                    className={
                      target.status === "needs_human_action"
                        ? "text-amber-300"
                        : target.status === "error"
                          ? "text-rose-300"
                          : "text-emerald-300"
                    }
                  >
                    {target.status}
                  </span>
                </div>
                {target.last_error && (
                  <div
                    dir="auto"
                    className={`mt-1.5 break-words rounded-lg border px-2 py-1 text-[11px] ${
                      target.status === "needs_human_action"
                        ? "border-amber-500/30 bg-amber-500/10 text-amber-200"
                        : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                    }`}
                  >
                    {target.last_error}
                  </div>
                )}
              </div>
              {target.source === "extension" && (
                <button
                  type="button"
                  onClick={() => onToggleTab(target.id, !target.enabled)}
                  className={`rounded-lg px-2.5 py-1 text-[11px] ${
                    target.enabled
                      ? "bg-emerald-500/15 text-emerald-300"
                      : "bg-slate-800 text-slate-400"
                  }`}
                >
                  {target.enabled ? "Active" : "Paused"}
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface BridgeTestCardProps {
  t: Record<string, string>;
  models: string[];
  testModel: string;
  setTestModel: (model: string) => void;
  testPrompt: string;
  setTestPrompt: (prompt: string) => void;
  testReply: string | null;
  busy: boolean;
  onRunTest: () => void;
}

export function BridgeTestCard({
  t,
  models,
  testModel,
  setTestModel,
  testPrompt,
  setTestPrompt,
  testReply,
  busy,
  onRunTest,
}: BridgeTestCardProps) {
  const modelOptions = models.length ? models : ["bridge/auto"];
  return (
    <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <h3 className="text-sm font-semibold text-white">{t.bridgeTestTitle}</h3>
      <div className="flex flex-wrap gap-2">
        <div className="relative flex min-w-0 items-center">
          <select
            aria-label={t.bridgeTestTitle}
            value={testModel}
            onChange={(e) => setTestModel(e.target.value)}
            className="min-w-0 appearance-none rounded-xl border border-slate-700 bg-slate-950 pe-7 ps-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
          >
            {modelOptions.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
          <ChevronDown className="pointer-events-none absolute end-2.5 h-3.5 w-3.5 text-slate-400" />
        </div>
        <input
          value={testPrompt}
          onChange={(e) => setTestPrompt(e.target.value)}
          className="min-w-[140px] flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
        />
        <button
          type="button"
          onClick={onRunTest}
          disabled={busy || !testPrompt.trim()}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-medium text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          Test
        </button>
      </div>
      {testReply && (
        <div dir="auto" className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-xl border border-emerald-500/20 bg-slate-950 p-3 text-xs leading-relaxed text-slate-200">
          {testReply}
        </div>
      )}
    </div>
  );
}

export function BridgeEventsCard({ events }: { events: BridgeEvent[] }) {
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <h3 className="mb-3 text-sm font-semibold text-white">Bridge Activity</h3>
      {events.length === 0 ? (
        <div dir="ltr" className="text-xs text-slate-500 rtl:text-right">
          No bridge events recorded yet.
        </div>
      ) : (
        <div className="max-h-48 space-y-1.5 overflow-y-auto text-xs">
          {events.map((ev) => (
            <div
              key={ev.id}
              className="flex items-center justify-between gap-3 rounded-lg border border-slate-800/80 bg-slate-950 px-3 py-2"
            >
              <span className={ev.ok ? "text-emerald-300" : "text-amber-300"}>{ev.summary}</span>
              <span className="shrink-0 font-mono text-[10px] text-slate-500">{ev.type}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
