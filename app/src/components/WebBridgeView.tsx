import { Radio } from "lucide-react";
import type { BridgeStatusResponse } from "../types";
import { Panel, PanelHeader } from "./ui";
import {
  BridgeAdapterEditorCard,
  BridgePairingCard,
  BridgeWebhookCard,
} from "./bridge/BridgeConfigPanel";
import {
  BridgeEventsCard,
  BridgePlaywrightCard,
  BridgeTabsCard,
  BridgeTestCard,
} from "./bridge/BridgeTargetsList";
import { useWebBridgeController } from "./bridge/useWebBridgeController";

interface WebBridgeViewProps {
  t: Record<string, string>;
  onRefreshAll: () => void;
  onStatusChange?: (status: BridgeStatusResponse) => void;
}

export function WebBridgeView({ t, onRefreshAll, onStatusChange }: WebBridgeViewProps) {
  const c = useWebBridgeController({ t, onRefreshAll, onStatusChange });

  return (
    <div className="space-y-6">
      <Panel className="space-y-4 p-5 sm:p-6">
        <PanelHeader
          icon={Radio}
          title={t.bridgeTitle}
          description={t.bridgeSubtitle}
          actions={
            <>
              <span className="rounded-xl border border-white/[0.07] bg-white/[0.025] px-3 py-2 text-[11px] text-slate-300">
                {t.bridgeExtensionsLabel}:{" "}
                <strong className="text-emerald-300">
                  {c.status?.connected_extensions ?? 0}
                </strong>
              </span>
              <span className="rounded-xl border border-white/[0.07] bg-white/[0.025] px-3 py-2 text-[11px] text-slate-300">
                {t.bridgeTargetsLabel}:{" "}
                <strong className="text-cyan-300">{c.status?.targets.length ?? 0}</strong>
              </span>
            </>
          }
        />

        {c.error && (
          <div className="mt-4 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-300">
            {c.error}
          </div>
        )}
        {c.savedNotice && (
          <div className="mt-4 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2 text-xs text-emerald-300">
            {c.savedNotice}
          </div>
        )}
      </Panel>

      <div className="grid gap-6 lg:grid-cols-2">
        <BridgePairingCard
          t={t}
          status={c.status}
          copiedId={c.copiedId}
          onCopy={(id, value) => void c.copyText(id, value)}
          onRotateToken={() => void c.handleRotateToken()}
        />

        <BridgePlaywrightCard
          t={t}
          playwright={c.status?.playwright}
          selectedPwSite={c.selectedPwSite}
          setSelectedPwSite={c.setSelectedPwSite}
          customUrl={c.customUrl}
          setCustomUrl={c.setCustomUrl}
          busy={c.busy}
          onOpenPlaywright={(adapterId, urlOverride) =>
            void c.handleOpenPlaywright(adapterId, urlOverride)
          }
          onClosePlaywright={() => void c.handleClosePlaywright()}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <BridgeTabsCard
          t={t}
          targets={c.status?.targets ?? []}
          onToggleTab={(targetId, enabled) => void c.handleToggleTab(targetId, enabled)}
        />

        <BridgeTestCard
          t={t}
          models={c.status?.bridge_models ?? []}
          testModel={c.testModel}
          setTestModel={c.setTestModel}
          testPrompt={c.testPrompt}
          setTestPrompt={c.setTestPrompt}
          testReply={c.testReply}
          busy={c.busy}
          onRunTest={() => void c.handleRunTest()}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <BridgeWebhookCard
          t={t}
          webhookUrl={c.webhookUrl}
          setWebhookUrl={c.setWebhookUrl}
          webhookSecret={c.webhookSecret}
          setWebhookSecret={c.setWebhookSecret}
          webhookSecretConfigured={Boolean(c.status?.webhook_secret_configured)}
          rateLimitMs={c.rateLimitMs}
          setRateLimitMs={c.setRateLimitMs}
          sendHistory={c.sendHistory}
          setSendHistory={c.setSendHistory}
          busy={c.busy}
          onSaveSettings={() => void c.handleSaveSettings()}
        />

        <BridgeAdapterEditorCard
          t={t}
          adapters={c.status?.adapters ?? []}
          selectedAdapterId={c.selectedAdapterId}
          onSelectAdapter={c.handleSelectAdapter}
          adapterForm={c.adapterForm}
          setAdapterForm={c.setAdapterForm}
          busy={c.busy}
          onSaveAdapter={() => void c.handleSaveAdapter()}
        />
      </div>

      <BridgeEventsCard events={c.status?.recent_events ?? []} />
    </div>
  );
}
