import { Check, ChevronDown, Copy, RefreshCw, Settings2, Webhook } from "lucide-react";
import type { BridgeAdapter, BridgeStatusResponse } from "../../types";

interface BridgePairingCardProps {
  t: Record<string, string>;
  status: BridgeStatusResponse | null;
  copiedId: string | null;
  onCopy: (id: string, value: string) => void;
  onRotateToken: () => void;
}

export function BridgePairingCard({
  t,
  status,
  copiedId,
  onCopy,
  onRotateToken,
}: BridgePairingCardProps) {
  const studioUrl =
    status?.ws_url.replace(/^ws/, "http").replace(/\/api\/bridge\/ws$/, "") ||
    "http://127.0.0.1:4010";

  return (
    <div className="space-y-4 rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-white">{t.bridgePairingTitle}</h3>
        <button
          type="button"
          onClick={onRotateToken}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {t.bridgeRotateToken}
        </button>
      </div>

      <div className="space-y-2.5 text-xs">
        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="mb-1 text-slate-400">Studio / Side Panel URL</div>
          <div className="flex items-center justify-between gap-2">
            <code dir="ltr" className="truncate font-mono text-cyan-300">
              {studioUrl}
            </code>
            <button
              type="button"
              aria-label={copiedId === "studio-url" ? t.copied : t.copy}
              onClick={() => onCopy("studio-url", studioUrl)}
              className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
            >
              {copiedId === "studio-url" ? (
                <Check className="h-3 w-3 text-emerald-400" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
            </button>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="mb-1 text-slate-400">Local Pairing Token</div>
          <div className="flex items-center justify-between gap-2">
            <code dir="ltr" className="truncate font-mono text-emerald-300">
              {status?.pairing_token || "—"}
            </code>
            <button
              type="button"
              aria-label={copiedId === "token" ? t.copied : t.copy}
              onClick={() => status?.pairing_token && onCopy("token", status.pairing_token)}
              className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
            >
              {copiedId === "token" ? (
                <Check className="h-3 w-3 text-emerald-400" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
            </button>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-950 p-3">
          <div className="mb-1 text-slate-400">Chrome / Edge Extension Folder (Load Unpacked)</div>
          <div className="flex items-center justify-between gap-2">
            <code dir="ltr" className="truncate font-mono text-slate-200">
              {status?.extension_dir || "extension/"}
            </code>
            <button
              type="button"
              aria-label={copiedId === "ext-dir" ? t.copied : t.copy}
              onClick={() => status?.extension_dir && onCopy("ext-dir", status.extension_dir)}
              className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
            >
              {copiedId === "ext-dir" ? (
                <Check className="h-3 w-3 text-emerald-400" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
            </button>
          </div>
          <p dir="ltr" className="mt-2 text-left text-[11px] leading-relaxed text-slate-400">
            1) Open <code>chrome://extensions</code> or{" "}
            <code>edge://extensions</code> &amp; enable Developer Mode.
            2) Click <strong>Load unpacked</strong> and select this folder.
            3) Open the Side Panel icon to summarize any tab or attach an AI chat tab.
          </p>
        </div>
      </div>
    </div>
  );
}

interface BridgeWebhookCardProps {
  t: Record<string, string>;
  webhookUrl: string;
  setWebhookUrl: (value: string) => void;
  webhookSecret: string;
  setWebhookSecret: (value: string) => void;
  webhookSecretConfigured: boolean;
  rateLimitMs: number;
  setRateLimitMs: (value: number) => void;
  sendHistory: boolean;
  setSendHistory: (value: boolean) => void;
  busy: boolean;
  onSaveSettings: () => void;
}

export function BridgeWebhookCard({
  t,
  webhookUrl,
  setWebhookUrl,
  webhookSecret,
  setWebhookSecret,
  webhookSecretConfigured,
  rateLimitMs,
  setRateLimitMs,
  sendHistory,
  setSendHistory,
  busy,
  onSaveSettings,
}: BridgeWebhookCardProps) {
  return (
    <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-5 text-xs">
      <div className="flex items-center gap-2">
        <Webhook className="h-4 w-4 text-cyan-400" />
        <h3 className="text-sm font-semibold text-white">{t.bridgeWebhookTitle}</h3>
      </div>
      <label className="block space-y-1">
        <span className="text-slate-400">Outbound Webhook URL (optional, http/https)</span>
        <input
          dir="ltr"
          value={webhookUrl}
          onChange={(e) => setWebhookUrl(e.target.value)}
          placeholder="http://127.0.0.1:5678/webhook/smartcore"
          className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
        />
      </label>
      <div className="grid grid-cols-2 gap-3">
        <label className="block space-y-1">
          <span className="text-slate-400">HMAC Secret (optional)</span>
          <input
            dir="ltr"
            type="password"
            value={webhookSecret}
            onChange={(e) => setWebhookSecret(e.target.value)}
            placeholder={
              webhookSecretConfigured ? "Configured (leave empty to keep)" : "whsec_..."
            }
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-slate-400">Min Pacing (ms)</span>
          <input
            dir="ltr"
            type="number"
            value={rateLimitMs}
            onChange={(e) => setRateLimitMs(Number(e.target.value) || 1500)}
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          />
        </label>
      </div>
      <label className="flex items-center gap-2 text-slate-200">
        <input
          type="checkbox"
          checked={sendHistory}
          onChange={(e) => setSendHistory(e.target.checked)}
          className="accent-emerald-500"
        />
        Send condensed chat history context to web chat tabs
      </label>
      <button
        type="button"
        onClick={onSaveSettings}
        disabled={busy}
        className="rounded-xl bg-emerald-500 px-4 py-2 font-medium text-slate-950 hover:bg-emerald-400"
      >
        {t.bridgeSaveSettings}
      </button>
    </div>
  );
}

interface BridgeAdapterEditorCardProps {
  t: Record<string, string>;
  adapters: BridgeAdapter[];
  selectedAdapterId: string;
  onSelectAdapter: (id: string) => void;
  adapterForm: BridgeAdapter | null;
  setAdapterForm: (next: BridgeAdapter) => void;
  busy: boolean;
  onSaveAdapter: () => void;
}

export function BridgeAdapterEditorCard({
  t,
  adapters,
  selectedAdapterId,
  onSelectAdapter,
  adapterForm,
  setAdapterForm,
  busy,
  onSaveAdapter,
}: BridgeAdapterEditorCardProps) {
  return (
    <div className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900/70 p-5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Settings2 className="h-4 w-4 text-emerald-400" />
          <h3 className="text-sm font-semibold text-white">{t.bridgeAdaptersTitle}</h3>
        </div>
        <div className="relative flex min-w-0 items-center">
          <select
            aria-label={t.bridgeAdaptersTitle}
            value={selectedAdapterId}
            onChange={(e) => onSelectAdapter(e.target.value)}
            className="min-w-0 appearance-none rounded-lg border border-slate-700 bg-slate-950 pe-7 ps-2.5 py-1 text-slate-200 focus:border-emerald-500 focus:outline-none"
          >
            {adapters.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.id})
              </option>
            ))}
          </select>
          <ChevronDown className="pointer-events-none absolute end-2 h-3.5 w-3.5 text-slate-400" />
        </div>
      </div>

      {adapterForm && (
        <div className="space-y-2">
          <input
            dir="ltr"
            value={adapterForm.url}
            onChange={(e) => setAdapterForm({ ...adapterForm, url: e.target.value })}
            placeholder="Site URL"
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 text-slate-100"
          />
          <input
            dir="ltr"
            value={adapterForm.input_selectors.join(", ")}
            onChange={(e) =>
              setAdapterForm({
                ...adapterForm,
                input_selectors: e.target.value
                  .split(",")
                  .map((s) => s.trim())
                  .filter(Boolean),
              })
            }
            placeholder="Input CSS Selectors (comma-separated)"
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-[11px] text-slate-200"
          />
          <input
            dir="ltr"
            value={adapterForm.response_selectors.join(", ")}
            onChange={(e) =>
              setAdapterForm({
                ...adapterForm,
                response_selectors: e.target.value
                  .split(",")
                  .map((s) => s.trim())
                  .filter(Boolean),
              })
            }
            placeholder="Response CSS Selectors (comma-separated)"
            className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-[11px] text-slate-200"
          />
          {(
            [
              ["attachment_button_selectors", t.bridgeAttachmentButton],
              ["attachment_input_selectors", t.bridgeAttachmentInput],
              ["attachment_ready_selectors", t.bridgeAttachmentReady],
            ] as const
          ).map(([field, label]) => (
            <label key={field} className="block space-y-1">
              <span className="text-slate-300">{label}</span>
              <input
                dir="ltr"
                aria-label={label}
                value={(adapterForm[field] ?? []).join(", ")}
                onChange={(e) =>
                  setAdapterForm({
                    ...adapterForm,
                    [field]: e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="w-full rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 font-mono text-[11px] text-slate-200"
              />
            </label>
          ))}
          <button
            type="button"
            onClick={onSaveAdapter}
            disabled={busy}
            className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-2 font-medium text-slate-100 hover:bg-slate-700"
          >
            {t.bridgeSaveAdapter}
          </button>
        </div>
      )}
    </div>
  );
}
