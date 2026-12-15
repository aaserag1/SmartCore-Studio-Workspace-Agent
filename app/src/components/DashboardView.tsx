import { useEffect, useRef, useState } from "react";
import { KeyRound, RotateCcw } from "lucide-react";
import type {
  GatewayStatus,
  KeyInventoryResponse,
  PresetItem,
  StatsResponse,
  TabId,
} from "../types";
import { Button, Card, SectionTitle } from "./ui";
import { GatewayLogsCard } from "./dashboard/GatewayLogsCard";
import { GatewayKpiStrip, GatewayOverviewHeader } from "./dashboard/GatewayOverviewCard";
import {
  ModelGroupsCard,
  ProvidersTable,
  RecentIssues,
  TrafficChart,
} from "./dashboard/ModelStatsGrid";

interface DashboardViewProps {
  t: Record<string, string>;
  gateway: GatewayStatus;
  activePreset: string;
  presets: PresetItem[];
  keys: KeyInventoryResponse | null;
  stats: StatsResponse | null;
  logs: string[];
  busy: boolean;
  onStart: () => void;
  onStop: () => void;
  onRestart: () => void;
  onResetStats: () => void;
  onApplyPreset: (preset: string) => void;
  onNavigateTab: (tab: TabId) => void;
}

export function DashboardView({
  t,
  gateway,
  activePreset,
  presets,
  keys,
  stats,
  logs,
  busy,
  onStart,
  onStop,
  onRestart,
  onResetStats,
  onApplyPreset,
  onNavigateTab,
}: DashboardViewProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    };
  }, []);

  const total = stats?.total_requests ?? 0;

  const copyValue = async (id: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      if (!mountedRef.current) return;
      setCopiedId(id);
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => {
        if (mountedRef.current) setCopiedId(null);
      }, 1500);
    } catch {
      // Clipboard API may fail outside secure contexts.
    }
  };

  return (
    <div className="space-y-6">
      <GatewayOverviewHeader
        t={t}
        gateway={gateway}
        activePreset={activePreset}
        presets={presets}
        keys={keys}
        busy={busy}
        copiedId={copiedId}
        onCopy={copyValue}
        onStart={onStart}
        onStop={onStop}
        onRestart={onRestart}
        onApplyPreset={onApplyPreset}
      />

      <GatewayKpiStrip t={t} stats={stats} />

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="flex flex-col xl:col-span-2">
          <TrafficChart t={t} timeline={stats?.timeline ?? []} />
        </Card>
        <Card>
          <SectionTitle title={t.recentIssuesTitle} />
          <RecentIssues t={t} issues={(stats?.recent_issues ?? []).slice(0, 6)} />
        </Card>
      </div>

      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="min-w-0 xl:col-span-2">
          <SectionTitle
            title={t.providersTableTitle}
            actions={
              <>
                {total > 0 && (
                  <Button
                    size="sm"
                    variant="subtle"
                    onClick={onResetStats}
                    icon={<RotateCcw className="h-3.5 w-3.5" />}
                  >
                    {t.resetStats}
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="subtle"
                  onClick={() => onNavigateTab("keys")}
                  icon={<KeyRound className="h-3.5 w-3.5" />}
                >
                  {t.manageKeys}
                </Button>
              </>
            }
          />
          <ProvidersTable t={t} stats={stats} keys={keys} />
        </Card>
        <ModelGroupsCard t={t} stats={stats} total={total} />
      </div>

      <GatewayLogsCard
        t={t}
        logs={logs}
        defaultOpen={gateway.status === "error"}
        copiedId={copiedId}
        onCopy={copyValue}
      />
    </div>
  );
}
