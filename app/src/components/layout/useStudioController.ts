import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Globe,
  House,
  Image as ImageIcon,
  KeyRound,
  LayoutDashboard,
  MessageSquare,
  Monitor,
  Plug,
  Radio,
  Settings,
  Sparkles,
  Video,
  type LucideIcon,
} from "lucide-react";
import { api } from "../../api";
import { STRINGS } from "../../i18n";
import type {
  BridgeStatusResponse,
  BrowserState,
  CapabilityModule,
  HealthResponse,
  IntegrationsResponse,
  KeyInventoryResponse,
  Language,
  PresetItem,
  StatsResponse,
  StudioSettings,
  TabId,
  WorkspaceRecentFolder,
  WorkspaceTreeResponse,
} from "../../types";

const POLL_INTERVAL_MS = 3500;

export interface ChatEntryState {
  conversationId?: string | null;
  workspacePickerRequest: number;
  prefill?: string;
  model?: string;
}

export interface StudioNavItem {
  id: TabId;
  label: string;
  icon: LucideIcon;
  badge?: string;
}

export interface StudioNavGroup {
  label: string;
  ids: TabId[];
}

export function formatGatewayStatus(t: Record<string, string>, status: string | undefined): string {
  if (status === "running") return t.gatewayRunning;
  if (status === "starting") return t.gatewayStarting;
  if (status === "error") return t.gatewayError;
  return t.gatewayStopped;
}

export function useStudioController() {
  const [tab, setTab] = useState<TabId>("home");
  const [chatEntry, setChatEntry] = useState<ChatEntryState>();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [keys, setKeys] = useState<KeyInventoryResponse | null>(null);
  const [presets, setPresets] = useState<PresetItem[]>([]);
  const [integrations, setIntegrations] = useState<IntegrationsResponse | null>(null);
  const [capabilities, setCapabilities] = useState<CapabilityModule[]>([]);
  const [bridgeStatus, setBridgeStatus] = useState<BridgeStatusResponse | null>(null);
  const [browserState, setBrowserState] = useState<BrowserState | null>(null);
  const [recentWorkspaces, setRecentWorkspaces] = useState<WorkspaceRecentFolder[]>([]);
  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceTreeResponse | null>(null);
  const [quickAddonOpen, setQuickAddonOpen] = useState(false);
  const [quickAddonLoaded, setQuickAddonLoaded] = useState(false);
  const [quickAddonTab, setQuickAddonTab] = useState<"companion" | "install">("companion");
  const [cmdOpen, setCmdOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [busyGateway, setBusyGateway] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);

  const tabRef = useRef<TabId>(tab);
  tabRef.current = tab;
  const prevTabRef = useRef<TabId>(tab);
  const mountedRef = useRef(true);
  const bootstrappedRef = useRef(false);
  const allowPartialRef = useRef(true);
  allowPartialRef.current = health?.settings.allow_partial_providers ?? true;
  const seqRef = useRef({
    health: 0,
    stats: 0,
    logs: 0,
    bridge: 0,
    browser: 0,
    bootstrap: 0,
  });

  const reportError = useCallback((message: string | null) => {
    setApiError(message);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const lang: Language = health?.settings.language === "en" ? "en" : "ar";
  const t = STRINGS[lang];

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }, [lang]);

  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        setCmdOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const refreshAll = useCallback(async (isCancelled?: () => boolean) => {
    const healthSeq = ++seqRef.current.health;
    const statsSeq = ++seqRef.current.stats;
    const logsSeq = ++seqRef.current.logs;
    const bridgeSeq = ++seqRef.current.bridge;
    const browserSeq = ++seqRef.current.browser;
    const bootstrapSeq = ++seqRef.current.bootstrap;
    try {
      const [h, s, l, k, p, i, c, b, br, rw] = await Promise.all([
        api.health(),
        api.getStats(),
        api.gatewayLogs(),
        api.getKeys(),
        api.getPresets(),
        api.getIntegrations(),
        api.capabilities(),
        api.getBridgeStatus().catch(() => null),
        api.browserStatus().catch(() => null),
        api.recentWorkspaces().catch(() => ({ recent_folders: [] })),
      ]);
      if (isCancelled?.() || !mountedRef.current) return;
      if (seqRef.current.health === healthSeq) setHealth(h);
      if (seqRef.current.stats === statsSeq) setStats(s);
      if (seqRef.current.logs === logsSeq) setLogs(l.lines);
      if (seqRef.current.bootstrap === bootstrapSeq) {
        setKeys(k);
        setPresets(p.presets);
        setIntegrations(i);
        setCapabilities(c.modules);
        setRecentWorkspaces(rw.recent_folders);
      }
      if (b && seqRef.current.bridge === bridgeSeq) setBridgeStatus(b);
      if (br && seqRef.current.browser === browserSeq) setBrowserState(br);
      bootstrappedRef.current = true;
      reportError(null);
    } catch (err) {
      if (isCancelled?.() || !mountedRef.current) return;
      if (seqRef.current.bootstrap === bootstrapSeq) {
        reportError(err instanceof Error ? err.message : "Backend unavailable");
      }
    }
  }, [reportError]);

  const pollTick = useCallback(async (isCancelled: () => boolean) => {
    const activeTab = tabRef.current;
    const healthSeq = ++seqRef.current.health;
    const logsSeq = activeTab === "dashboard" ? ++seqRef.current.logs : 0;
    const statsSeq = activeTab === "dashboard" ? ++seqRef.current.stats : 0;
    const bridgeSeq = activeTab !== "bridge" ? ++seqRef.current.bridge : 0;

    const [nextHealth, nextLogs, nextStats, nextBridge] = await Promise.all([
      api.health().catch(() => null),
      activeTab === "dashboard" ? api.gatewayLogs().catch(() => null) : Promise.resolve(null),
      activeTab === "dashboard" ? api.getStats().catch(() => null) : Promise.resolve(null),
      activeTab !== "bridge" ? api.getBridgeStatus().catch(() => null) : Promise.resolve(null),
    ]);
    if (isCancelled() || !mountedRef.current) return;
    if (nextHealth && seqRef.current.health === healthSeq) setHealth(nextHealth);
    if (nextLogs && seqRef.current.logs === logsSeq) setLogs(nextLogs.lines);
    if (nextStats && seqRef.current.stats === statsSeq) setStats(nextStats);
    if (nextBridge && seqRef.current.bridge === bridgeSeq) setBridgeStatus(nextBridge);
  }, []);

  const refreshStats = useCallback(async () => {
    const statsSeq = ++seqRef.current.stats;
    try {
      const nextStats = await api.getStats();
      if (mountedRef.current && seqRef.current.stats === statsSeq) {
        setStats(nextStats);
      }
    } catch {
      // Ignore transient stats refresh errors.
    }
  }, []);

  const refreshQuickDrawer = useCallback(async (isCancelled?: () => boolean) => {
    const bridgeSeq = ++seqRef.current.bridge;
    const browserSeq = ++seqRef.current.browser;
    const [b, br] = await Promise.all([
      api.getBridgeStatus().catch(() => null),
      api.browserStatus().catch(() => null),
    ]);
    if (isCancelled?.() || !mountedRef.current) return;
    if (b && seqRef.current.bridge === bridgeSeq) setBridgeStatus(b);
    if (br && seqRef.current.browser === browserSeq) setBrowserState(br);
  }, []);

  useEffect(() => {
    let disposed = false;
    let timerId: number | undefined;
    let inFlight = false;
    let catchUpPending = false;

    const clearTimer = () => {
      if (timerId !== undefined) {
        window.clearTimeout(timerId);
        timerId = undefined;
      }
    };

    const scheduleNext = () => {
      clearTimer();
      if (disposed || document.visibilityState === "hidden") return;
      timerId = window.setTimeout(() => {
        timerId = undefined;
        void runCycle();
      }, POLL_INTERVAL_MS);
    };

    const runTask = async (task: () => Promise<void>) => {
      if (disposed) return;
      if (inFlight) {
        catchUpPending = true;
        return;
      }
      inFlight = true;
      clearTimer();
      try {
        await task();
      } finally {
        inFlight = false;
        if (!disposed && document.visibilityState !== "hidden") {
          if (catchUpPending) {
            catchUpPending = false;
            void runCycle();
          } else {
            scheduleNext();
          }
        } else {
          catchUpPending = false;
        }
      }
    };

    const runCycle = () => {
      if (disposed || document.visibilityState === "hidden") return Promise.resolve();
      if (!bootstrappedRef.current) {
        return runTask(() => refreshAll(() => disposed));
      }
      return runTask(() => pollTick(() => disposed));
    };

    const onVisibilityChange = () => {
      if (disposed) return;
      if (document.visibilityState === "hidden") {
        clearTimer();
        return;
      }
      void runCycle();
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    void runTask(() => refreshAll(() => disposed));

    return () => {
      disposed = true;
      clearTimer();
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [pollTick, refreshAll]);

  useEffect(() => {
    const prev = prevTabRef.current;
    prevTabRef.current = tab;
    let cancelled = false;

    if (tab === "dashboard") {
      const logsSeq = ++seqRef.current.logs;
      const statsSeq = ++seqRef.current.stats;
      void Promise.all([
        api.gatewayLogs().catch(() => null),
        api.getStats().catch(() => null),
      ]).then(([l, s]) => {
        if (cancelled || !mountedRef.current) return;
        if (l && seqRef.current.logs === logsSeq) setLogs(l.lines);
        if (s && seqRef.current.stats === statsSeq) setStats(s);
      });
    }

    if (prev === "bridge" && tab !== "bridge") {
      const bridgeSeq = ++seqRef.current.bridge;
      void api.getBridgeStatus().catch(() => null).then((b) => {
        if (!cancelled && mountedRef.current && b && seqRef.current.bridge === bridgeSeq) {
          setBridgeStatus(b);
        }
      });
    }

    return () => {
      cancelled = true;
    };
  }, [tab]);

  useEffect(() => {
    if (!quickAddonOpen) return;
    let cancelled = false;
    void refreshQuickDrawer(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [quickAddonOpen, refreshQuickDrawer]);

  const openQuickAddon = useCallback((nextTab: "companion" | "install") => {
    setMobileNavOpen(false);
    setQuickAddonTab(nextTab);
    setQuickAddonLoaded(true);
    setQuickAddonOpen(true);
  }, []);

  const handleGatewayAction = useCallback(async (action: "start" | "stop" | "restart") => {
    setBusyGateway(true);
    try {
      if (action === "start") {
        await api.startGateway({
          allow_partial_providers: allowPartialRef.current,
        });
      } else if (action === "stop") {
        await api.stopGateway();
      } else {
        await api.restartGateway({
          allow_partial_providers: allowPartialRef.current,
        });
      }
      await refreshAll();
    } catch (err) {
      if (mountedRef.current) {
        reportError(err instanceof Error ? err.message : "Gateway action failed");
      }
    } finally {
      if (mountedRef.current) setBusyGateway(false);
    }
  }, [refreshAll, reportError]);

  const handleResetStats = useCallback(() => {
    const statsSeq = ++seqRef.current.stats;
    void api
      .resetStats()
      .then((nextStats) => {
        if (mountedRef.current && seqRef.current.stats === statsSeq) {
          setStats(nextStats);
        }
      })
      .catch((err) => {
        if (mountedRef.current) {
          reportError(err instanceof Error ? err.message : "Failed to reset stats");
        }
      });
  }, [reportError]);

  const handleApplyPreset = useCallback((presetName: string) => {
    void api
      .applyPreset(presetName)
      .then(() => refreshAll())
      .catch((err) => {
        if (mountedRef.current) {
          reportError(err instanceof Error ? err.message : "Failed to apply preset");
        }
      });
  }, [refreshAll, reportError]);

  const handleAttachWorkspace = useCallback(async (folderPath: string) => {
    const res = await api.openWorkspace(folderPath);
    if (!mountedRef.current) return;
    setActiveWorkspace(res);
    if (res.recent_folders) setRecentWorkspaces(res.recent_folders);
  }, []);

  const clearWorkspace = useCallback(() => {
    setActiveWorkspace(null);
  }, []);

  const navigate = useCallback((next: TabId) => {
    if (next !== tabRef.current) setChatEntry(undefined);
    setTab(next);
    setMobileNavOpen(false);
  }, []);

  const openChat = useCallback((
    conversationId?: string | null,
    pickWorkspace = false,
    options?: { prefill?: string; model?: string },
  ) => {
    setChatEntry((entry) => ({
      conversationId,
      workspacePickerRequest: pickWorkspace ? (entry?.workspacePickerRequest ?? 0) + 1 : 0,
      prefill: options?.prefill,
      model: options?.model,
    }));
    setTab("chat");
    setMobileNavOpen(false);
  }, []);

  const handleOpenFolderInChat = useCallback(async (folderPath?: string, startNew = false) => {
    const pickFolder = window.smartcoreDesktop?.selectFolder;
    const conversationId = startNew ? null : undefined;
    if (!folderPath && !pickFolder) {
      openChat(conversationId, true);
      return;
    }
    try {
      const picked = folderPath ?? await pickFolder?.();
      if (!picked) return;
      await handleAttachWorkspace(picked);
      if (!mountedRef.current) return;
      reportError(null);
      openChat(conversationId);
    } catch (err) {
      if (mountedRef.current) {
        reportError(err instanceof Error ? err.message : t.couldNotOpenFolder);
      }
    }
  }, [handleAttachWorkspace, openChat, reportError, t.couldNotOpenFolder]);

  const handleBridgeStatusChange = useCallback((next: BridgeStatusResponse) => {
    seqRef.current.bridge += 1;
    setBridgeStatus(next);
  }, []);

  const handleKeysInventoryChange = useCallback((nextKeys: KeyInventoryResponse) => {
    seqRef.current.bootstrap += 1;
    setKeys(nextKeys);
  }, []);

  const handleSettingsSaved = useCallback((next: StudioSettings) => {
    seqRef.current.health += 1;
    setHealth((prev) => (prev ? { ...prev, settings: next } : prev));
  }, []);

  const configuredKeyCount =
    keys?.providers.reduce((acc, p) => acc + (p.configured ? p.key_count : 0), 0) ?? 0;
  const bridgeTargetCount = bridgeStatus?.targets.length ?? 0;
  const activeWorkspaceName = activeWorkspace?.name;

  const navItems: StudioNavItem[] = useMemo(() => [
    { id: "home", label: t.navHome, icon: House },
    {
      id: "chat",
      label: t.navChat,
      icon: MessageSquare,
      badge: activeWorkspaceName || undefined,
    },
    { id: "computer", label: t.navComputer, icon: Monitor },
    { id: "browser", label: t.navBrowser, icon: Globe },
    {
      id: "bridge",
      label: t.navBridge,
      icon: Radio,
      badge: bridgeTargetCount > 0 ? String(bridgeTargetCount) : undefined,
    },
    { id: "images", label: t.navImages, icon: ImageIcon },
    { id: "videos", label: t.navVideos, icon: Video },
    { id: "dashboard", label: t.navGatewayStats, icon: LayoutDashboard },
    {
      id: "keys",
      label: t.navKeys,
      icon: KeyRound,
      badge: configuredKeyCount > 0 ? String(configuredKeyCount) : undefined,
    },
    { id: "skills", label: t.navSkills, icon: Sparkles },
    { id: "integrations", label: t.navIntegrations, icon: Plug },
    { id: "settings", label: t.navSettings, icon: Settings },
  ], [t, activeWorkspaceName, bridgeTargetCount, configuredKeyCount]);

  const navGroups: StudioNavGroup[] = useMemo(() => [
    { label: t.navGroupWorkspace, ids: ["home", "chat", "skills"] },
    { label: t.navGroupTools, ids: ["computer", "browser", "bridge"] },
    { label: t.navGroupStudio, ids: ["images", "videos"] },
    { label: t.navGroupManage, ids: ["dashboard", "keys", "integrations", "settings"] },
  ], [t]);

  const activeNav = navItems.find((n) => n.id === tab);
  const gatewayStatusLabel = formatGatewayStatus(t, health?.gateway.status);

  return {
    tab,
    chatEntry,
    health,
    stats,
    logs,
    keys,
    presets,
    integrations,
    capabilities,
    bridgeStatus,
    browserState,
    recentWorkspaces,
    activeWorkspace,
    quickAddonOpen,
    setQuickAddonOpen,
    quickAddonLoaded,
    quickAddonTab,
    cmdOpen,
    setCmdOpen,
    mobileNavOpen,
    setMobileNavOpen,
    busyGateway,
    apiError,
    lang,
    t,
    navItems,
    navGroups,
    activeNav,
    gatewayStatusLabel,
    refreshAll,
    refreshStats,
    refreshQuickDrawer,
    openQuickAddon,
    handleGatewayAction,
    handleResetStats,
    handleApplyPreset,
    handleAttachWorkspace,
    clearWorkspace,
    navigate,
    openChat,
    handleOpenFolderInChat,
    handleBridgeStatusChange,
    handleKeysInventoryChange,
    handleSettingsSaved,
  };
}
