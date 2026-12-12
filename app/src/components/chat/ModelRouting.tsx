import { ChevronDown, SlidersHorizontal } from "lucide-react";
import type { KeyInventoryResponse } from "../../types";

const selectClass =
  "h-8 min-w-0 appearance-none rounded-lg border border-line bg-surface-2 pe-7 ps-2.5 text-xs text-fg transition-colors hover:border-line-strong focus:border-line-strong focus:outline-none";

interface ModelRoutingProps {
  t: Record<string, string>;
  bridgeModels: string[];
  apiModels: string[];
  studioModels: NonNullable<KeyInventoryResponse["chat_models"]>;
  configuredProviders: KeyInventoryResponse["providers"];
  selectedModel: string;
  setSelectedModel: (model: string) => void;
  routingOpen: boolean;
  setRoutingOpen: React.Dispatch<React.SetStateAction<boolean>>;
  preferredProvider: string;
  setPreferredProvider: (provider: string) => void;
  preferredKeyIndex: number | null;
  setPreferredKeyIndex: (index: number | null) => void;
}

export function ModelRouting({
  t, bridgeModels, apiModels, studioModels, configuredProviders, selectedModel, setSelectedModel,
  routingOpen, setRoutingOpen, preferredProvider, setPreferredProvider, preferredKeyIndex, setPreferredKeyIndex,
}: ModelRoutingProps) {
  const selectedProviderEntry = configuredProviders.find((p) => p.provider === preferredProvider);
  const routingOverridden = Boolean(preferredProvider) || preferredKeyIndex !== null;
  const hasStudioAuto = studioModels.some(({ provider }) => provider === "gemini" || provider === "deepseek");
  const freeModels = studioModels.filter(({ access }) => access === "free");
  const accountModels = studioModels.filter(({ access }) => access !== "free");

  return (
    <>
      <label className="relative inline-flex items-center">
        <span className="sr-only">{t.modelGroup}</span>
        <select
          aria-label={t.modelGroup}
          value={selectedModel}
          onChange={(e) => setSelectedModel(e.target.value)}
          className={`${selectClass} max-w-[35vw] font-medium sm:max-w-56`}
        >
          <option value="smartcore-free">SmartCore Free</option>
          <option value="studio/local/qwen3-1.7b">{t.localTitle} · Qwen3 1.7B</option>
          {freeModels.length > 0 && (
            <optgroup label={t.studioFreeModels}>
              {freeModels.map(({ id, model }) => (
                <option key={id} value={id}>{model === "openrouter/free" ? t.openRouterFreeAuto : model}</option>
              ))}
            </optgroup>
          )}
          {accountModels.length > 0 && (
            <optgroup label={t.studioModelsGroup}>
              {hasStudioAuto && <option value="studio/auto">{t.studioAutoModel}</option>}
              {accountModels.map(({ id, provider, model }) => (
                <option key={id} value={id}>{provider} · {model}</option>
              ))}
            </optgroup>
          )}
          {selectedModel.startsWith("studio/") &&
            selectedModel !== "studio/local/qwen3-1.7b" &&
            !studioModels.some(({ id }) => id === selectedModel) &&
            !(hasStudioAuto && selectedModel === "studio/auto") && (
              <option value={selectedModel} disabled>{selectedModel} · {t.studioModelUnavailable}</option>
            )}
          {bridgeModels.length > 0 && (
            <optgroup label={t.bridgeModelsGroup}>
              {bridgeModels.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </optgroup>
          )}
          <optgroup label={t.apiModelsGroup}>
            {(apiModels.length > 0 ? apiModels : ["smart-core", "smart-reasoning"]).map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </optgroup>
        </select>
        <ChevronDown className="pointer-events-none absolute end-2 h-3.5 w-3.5 text-fg-subtle" />
      </label>

      {selectedModel !== "smartcore-free" && !selectedModel.startsWith("studio/") && <div className="relative">
        <button
          type="button"
          aria-expanded={routingOpen}
          aria-haspopup="dialog"
          onClick={() => setRoutingOpen((v) => !v)}
          title={t.routingTitle}
          className={`relative grid h-8 w-8 place-items-center rounded-lg border transition-colors ${
            routingOpen || routingOverridden
              ? "border-line-strong bg-surface-2 text-fg"
              : "border-transparent text-fg-muted hover:border-line hover:bg-surface-2 hover:text-fg"
          }`}
        >
          <SlidersHorizontal className="h-4 w-4" />
          {routingOverridden && <span className="absolute -end-0.5 -top-0.5 h-2 w-2 rounded-full bg-accent ring-2 ring-canvas" />}
        </button>
        {routingOpen && (
          <>
            <button type="button" aria-label={t.closeMenu} className="fixed inset-0 z-30 cursor-default" onClick={() => setRoutingOpen(false)} />
            <div
              role="dialog"
              aria-label={t.routingTitle}
              className="absolute end-0 top-10 z-40 w-72 space-y-3 rounded-xl border border-line-strong bg-surface p-3 shadow-2xl shadow-black/50"
            >
              <div className="text-xs font-semibold text-fg">{t.routingTitle}</div>
              <label className="block space-y-1">
                <span className="text-[11px] text-fg-muted">{t.providerOverride}</span>
                <span className="relative flex items-center">
                  <select
                    value={preferredProvider}
                    onChange={(e) => {
                      setPreferredProvider(e.target.value);
                      setPreferredKeyIndex(null);
                    }}
                    className={`${selectClass} w-full`}
                  >
                    <option value="">{t.autoFallback}</option>
                    <option value="web_bridge">{t.webBridgeProvider}</option>
                    {configuredProviders.map((p) => (
                      <option key={p.provider} value={p.provider}>
                        {p.label} ({p.key_count})
                      </option>
                    ))}
                  </select>
                  <ChevronDown className="pointer-events-none absolute end-2 h-3.5 w-3.5 text-fg-subtle" />
                </span>
              </label>
              {selectedProviderEntry && selectedProviderEntry.keys.length > 0 && (
                <label className="block space-y-1">
                  <span className="text-[11px] text-fg-muted">{t.keySlot}</span>
                  <span className="relative flex items-center">
                    <select
                      value={preferredKeyIndex ?? ""}
                      onChange={(e) => setPreferredKeyIndex(e.target.value ? Number(e.target.value) : null)}
                      className={`${selectClass} w-full`}
                    >
                      <option value="">{t.autoKey}</option>
                      {selectedProviderEntry.keys.map((k) => (
                        <option key={k.index} value={k.index}>
                          #{k.index} ({k.masked})
                        </option>
                      ))}
                    </select>
                    <ChevronDown className="pointer-events-none absolute end-2 h-3.5 w-3.5 text-fg-subtle" />
                  </span>
                </label>
              )}
            </div>
          </>
        )}
      </div>}
    </>
  );
}
