import { useState } from "react";
import {
  ArrowUp,
  Check,
  Copy,
  Eye,
  EyeOff,
  KeyRound,
  Layers,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import type { KeyHealth, KeyInventoryResponse, Language, PresetItem, ProviderKeys } from "../types";
import { KeyDiagnostic } from "./keyVault/KeyDiagnostic";
import { Panel } from "./ui";

interface KeyVaultViewProps {
  t: Record<string, string>;
  lang: Language;
  inventory: KeyInventoryResponse | null;
  presets: PresetItem[];
  activePreset: string;
  onRefresh: () => void;
  onInventoryChange: (inventory: KeyInventoryResponse) => void;
  onTryModel: (model: string) => void;
}

export function KeyVaultView({
  t,
  lang,
  inventory,
  presets,
  activePreset,
  onRefresh,
  onInventoryChange,
  onTryModel,
}: KeyVaultViewProps) {
  const [showMaster, setShowMaster] = useState(false);
  const [copiedMaster, setCopiedMaster] = useState(false);
  const [draftInputs, setDraftInputs] = useState<Record<string, string>>({});
  const [probeResults, setProbeResults] = useState<Record<string, KeyHealth>>({});
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleCopyMaster = async () => {
    const val = inventory?.master_key.value;
    if (!val) return;
    await navigator.clipboard.writeText(val);
    setCopiedMaster(true);
    setTimeout(() => setCopiedMaster(false), 1500);
  };

  const handleRotateMaster = async () => {
    setBusyKey("master");
    setError(null);
    try {
      await api.rotateMasterKey();
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to rotate master key.");
    } finally {
      setBusyKey(null);
    }
  };

  const handleAddKey = async (envVar: string) => {
    const raw = (draftInputs[envVar] ?? "").trim();
    if (!raw) return;
    setBusyKey(envVar);
    setError(null);
    try {
      const previousCount = inventory?.providers.find((p) => p.env_var === envVar)?.key_count ?? 0;
      const updated = await api.addKeys(envVar, raw);
      onInventoryChange(updated);
      setDraftInputs((prev) => ({ ...prev, [envVar]: "" }));
      onRefresh();
      const provider = updated.providers.find((p) => p.env_var === envVar);
      if (provider) {
        for (const key of provider.keys.slice(previousCount)) await probeSlot(provider, key.index);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add API key.");
    } finally {
      setBusyKey(null);
    }
  };

  const probeSlot = async ({ provider, env_var }: ProviderKeys, index: number, generate = false) => {
    const id = `${env_var}:${index}`;
    try {
      const result = await api.probeKey(provider, env_var, index, generate);
      setProbeResults((prev) => ({ ...prev, [id]: result }));
    } catch {
      setProbeResults((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
      setError(t.keyScanError);
    }
  };

  const handleProbe = async (provider: ProviderKeys, index: number, generate = false) => {
    setBusyKey(`${provider.env_var}:${index}`);
    setError(null);
    try {
      await probeSlot(provider, index, generate);
    } finally {
      setBusyKey(null);
    }
  };

  const handleScanAll = async () => {
    setBusyKey("scan");
    setError(null);
    try {
      for (const provider of inventory?.providers ?? []) {
        for (const key of provider.keys) await probeSlot(provider, key.index);
      }
    } finally {
      setBusyKey(null);
    }
  };

  const handlePromoteKey = async (envVar: string, index: number) => {
    setBusyKey(`${envVar}:promote:${index}`);
    setError(null);
    try {
      onInventoryChange(await api.promoteKey(envVar, index));
      setProbeResults({});
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to promote key.");
    } finally {
      setBusyKey(null);
    }
  };

  const handleRemoveKey = async (envVar: string, index: number) => {
    setBusyKey(`${envVar}:remove:${index}`);
    setError(null);
    try {
      onInventoryChange(await api.removeKey(envVar, index));
      setProbeResults({});
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove key.");
    } finally {
      setBusyKey(null);
    }
  };

  const handleApplyPreset = async (presetName: string) => {
    setBusyKey(`preset:${presetName}`);
    setError(null);
    try {
      await api.applyPreset(presetName);
      onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to apply preset.");
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-6">
      {error && (
        <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}
      <Panel className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-emerald-400" />
              <h2 className="text-base font-semibold text-white">{t.masterKeyTitle}</h2>
            </div>
            <div dir="ltr" className="font-mono text-sm text-slate-300">
              {inventory?.master_key.configured
                ? showMaster
                  ? inventory.master_key.value
                  : inventory.master_key.masked
                : "Not generated"}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => setShowMaster((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
            >
              {showMaster ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
            </button>
            <button
              onClick={() => void handleCopyMaster()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
            >
              {copiedMaster ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedMaster ? t.copied : t.copy}
            </button>
            <button
              onClick={() => void handleRotateMaster()}
              disabled={busyKey !== null}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-800 px-3 py-2 text-xs font-medium text-amber-300 ring-1 ring-amber-500/30 hover:bg-slate-700"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              {t.rotateMaster}
            </button>
          </div>
        </div>
      </Panel>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-fg">{t.keyDiagnosticsTitle}</h2>
        <button type="button" onClick={() => void handleScanAll()}
          disabled={busyKey !== null || !inventory?.providers.some((provider) => provider.configured)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-2 text-xs text-fg hover:bg-surface-2 disabled:opacity-50">
          <RefreshCw className={`h-3.5 w-3.5 ${busyKey === "scan" ? "animate-spin" : ""}`} />
          {busyKey === "scan" ? t.keyScanning : t.keyScanAll}
        </button>
      </div>
      <div className="grid gap-4 md:grid-cols-2" aria-busy={busyKey === "scan"}>
        {(inventory?.providers ?? []).map((provider) => (
          <div
            key={provider.env_var}
            className="flex flex-col justify-between rounded-2xl border border-slate-800 bg-slate-900/70 p-5"
          >
            <div>
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <KeyRound className="h-4 w-4 text-cyan-400" />
                  <div>
                    <h3 className="text-sm font-semibold text-white">{provider.label}</h3>
                    <p dir="ltr" className="font-mono text-[11px] text-slate-400">
                      {provider.env_var} / {provider.pool_var}
                    </p>
                  </div>
                </div>
                <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs font-medium text-slate-300">
                  {provider.key_count} {t.keySaved}
                </span>
              </div>

              {inventory?.chat_models?.some(({ provider: id }) => id === provider.provider) && (
                <div className="mb-3 space-y-2">
                  <p className="text-xs text-fg-muted">
                    {provider.provider === "openrouter" ? t.studioFreeModels : t.studioModelsGroup}
                  </p>
                  {provider.provider === "groq" && <p className="text-xs text-fg-muted">{t.groqPlanNotice}</p>}
                  <div className="max-h-64 space-y-2 overflow-y-auto">
                    {inventory.chat_models.filter(({ provider: id }) => id === provider.provider).map(({ id, model }) => (
                      <div key={id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line px-3 py-2">
                        <bdi className="font-mono text-xs">{model === "openrouter/free" ? t.openRouterFreeAuto : model}</bdi>
                        <button type="button" className="text-xs font-semibold text-accent hover:underline" onClick={() => onTryModel(id)}>
                          {t.studioTryModel}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {provider.keys.length === 0 ? (
                <p className="mb-3 rounded-xl border border-dashed border-slate-800 py-4 text-center text-xs text-slate-500">
                  {t.noKeysWarn}
                </p>
              ) : (
                <div className="mb-3 space-y-2">
                  {provider.keys.map((slot) => {
                    const probe = probeResults[`${provider.env_var}:${slot.index}`];
                    return (
                      <div
                        key={slot.index}
                        className="rounded-xl border border-slate-800 bg-slate-950/80 px-3 py-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="text-xs text-slate-400">#{slot.index}</span>
                            <code className="text-xs text-slate-200">{slot.masked}</code>
                            {slot.index === 1 && (
                              <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                {t.activePrimary}
                              </span>
                            )}
                          </div>
                          <div className="flex flex-wrap items-center gap-1">
                            <button
                              onClick={() => void handleProbe(provider, slot.index)}
                              disabled={busyKey !== null}
                              className="rounded-lg border border-slate-700 px-2 py-1 text-[11px] text-cyan-300 hover:bg-slate-800"
                            >
                              {busyKey === `${provider.env_var}:${slot.index}` ? t.keyScanning : t.testKey}
                            </button>
                            {provider.provider === "openrouter" && (
                              <button type="button" onClick={() => void handleProbe(provider, slot.index, true)}
                                disabled={busyKey !== null}
                                title={t.keyTestReplyHint}
                                className="rounded-lg border border-slate-700 px-2 py-1 text-[11px] text-accent hover:bg-slate-800 disabled:opacity-50">
                                {t.keyTestReply}
                              </button>
                            )}
                            {slot.index > 1 && (
                              <button
                                onClick={() => void handlePromoteKey(provider.env_var, slot.index)}
                                title={t.promoteKey}
                                disabled={busyKey !== null}
                                className="rounded-lg border border-slate-700 p-1 text-slate-300 hover:bg-slate-800"
                              >
                                <ArrowUp className="h-3.5 w-3.5" />
                              </button>
                            )}
                            <button
                              onClick={() => void handleRemoveKey(provider.env_var, slot.index)}
                              title={t.removeKey}
                              disabled={busyKey !== null}
                              className="rounded-lg border border-slate-700 p-1 text-rose-400 hover:bg-rose-500/10"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                        {probe && <KeyDiagnostic report={probe} t={t} lang={lang} />}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex gap-2">
              <input
                type="password"
                value={draftInputs[provider.env_var] ?? ""}
                onChange={(e) =>
                  setDraftInputs((prev) => ({
                    ...prev,
                    [provider.env_var]: e.target.value,
                  }))
                }
                placeholder={t.addKeyPlaceholder}
                className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
              />
              <button
                onClick={() => void handleAddKey(provider.env_var)}
                disabled={busyKey !== null || !(draftInputs[provider.env_var] ?? "").trim()}
                className="inline-flex items-center gap-1 rounded-xl bg-emerald-500 px-3 py-2 text-xs font-medium text-slate-950 hover:bg-emerald-400"
              >
                <Plus className="h-3.5 w-3.5" />
                {t.addKey}
              </button>
            </div>
          </div>
        ))}
      </div>

      <Panel className="p-5 sm:p-6">
        <div className="mb-4 flex items-center gap-2">
          <Layers className="h-5 w-5 text-emerald-400" />
          <h2 className="text-base font-semibold text-white">{t.routingPresets}</h2>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          {presets.map((preset) => {
            const isActive = preset.name === activePreset;
            return (
              <div
                key={preset.name}
                className={`flex flex-col justify-between rounded-2xl border p-4 ${
                  isActive
                    ? "border-emerald-500/50 bg-emerald-500/10"
                    : "border-slate-800 bg-slate-950/60"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-white">{preset.name}</span>
                    {isActive && (
                      <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[11px] text-emerald-300">
                        {t.activePreset}
                      </span>
                    )}
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-slate-400">
                    {lang === "ar" ? preset.summary_ar : preset.summary}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1">
                    {preset.models.map((m) => (
                      <span
                        key={m}
                        className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300"
                      >
                        {m}
                      </span>
                    ))}
                  </div>
                </div>
                <button
                  onClick={() => void handleApplyPreset(preset.name)}
                  disabled={isActive || busyKey !== null}
                  className="mt-4 w-full rounded-xl border border-slate-700 bg-slate-900 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                >
                  {isActive ? t.activePreset : t.applyPreset}
                </button>
              </div>
            );
          })}
        </div>
      </Panel>
    </div>
  );
}
