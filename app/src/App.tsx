import { Suspense, lazy, useCallback, useEffect, useRef, useState, type ComponentType } from "react";
import {
  Cpu,
  FolderOpen,
  Globe,
  House,
  Image as ImageIcon,
  KeyRound,
  LayoutDashboard,
  Menu,
  MessageSquare,
  Monitor,
  Plug,
  Puzzle,
  Radio,
  Search,
  Settings,
  Sparkles,
  Video,
  X,
} from "lucide-react";
import { api } from "./api";
import { StudioHome } from "./components/StudioHome";
import { useEscapeLayer } from "./components/useEscapeLayer";
import { Badge, Button, IconButton, Skeleton, StatusDot, gatewayTone } from "./components/ui";
import { STRINGS } from "./i18n";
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
  TabId,
  WorkspaceRecentFolder,
  WorkspaceTreeResponse,
} from "./types";

const POLL_INTERVAL_MS = 3500;

function lazyNamed<TProps, TKey extends string>(
  loader: () => Promise<Record<TKey, ComponentType<TProps>>>,
  exportName: TKey,
) {
  return lazy(() => loader().then((mod) => ({ default: mod[exportName] })));
}

const BrowserView = lazyNamed(() => import("./components/BrowserView"), "BrowserView");
const ChatView = lazyNamed(() => import("./components/ChatView"), "ChatView");
const ComputerUseView = lazyNamed(() => import("./components/ComputerUseView"), "ComputerUseView");
const DashboardView = lazyNamed(() => import("./components/DashboardView"), "DashboardView");
const IntegrationsView = lazyNamed(() => import("./components/IntegrationsView"), "IntegrationsView");
const KeyVaultView = lazyNamed(() => import("./components/KeyVaultView"), "KeyVaultView");
const MediaStudioView = lazyNamed(() => import("./components/MediaStudioView"), "MediaStudioView");
const QuickExtensionDrawer = lazyNamed(() => import("./components/QuickExtensionDrawer"), "QuickExtensionDrawer");
const SettingsView = lazyNamed(() => import("./components/SettingsView"), "SettingsView");
const SkillsView = lazyNamed(() => import("./components/SkillsView"), "SkillsView");
const WebBridgeView = lazyNamed(() => import("./components/WebBridgeView"), "WebBridgeView");

function ViewSkeleton({ label }: { label: string }) {
  return (
    <div aria-busy="true" aria-label={label} className="space-y-4">
      <Skeleton className="h-20 w-full" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </div>
      <Skeleton className="h-64 w-full" />
    </div>
  );
}

function QuickDrawerSkeleton({ label }: { label: string }) {
  return (
    <div aria-busy="true" aria-label={label} className="fixed inset-0 z-50 flex justify-end bg-slate-950/60 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-md flex-col gap-4 border-s border-slate-800 bg-slate-950 p-5 shadow-2xl">
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-9 w-full" />
        <Skeleton className="w-full flex-1" />
        <Skeleton className="h-14 w-full" />
      </div>
    </div>
  );
}

export function App() {
  const [tab, setTab] = useState<TabId>("home");
  const [chatEntry, setChatEntry] = useState<{
    conversationId?: string | null;
    workspacePickerRequest: number;
    prefill?: string;
    model?: string;
  }>();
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
  const [cmdQuery, setCmdQuery] = useState("");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [busyGateway, setBusyGateway] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const tabRef = useRef<TabId>(tab);
  tabRef.current = tab;
  const prevTabRef = useRef<TabId>(tab);
  const mountedRef = useRef(true);
  const bootstrappedRef = useRef(false);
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

  useEscapeLayer(mobileNavOpen, () => setMobileNavOpen(false));
  useEscapeLayer(cmdOpen, () => setCmdOpen(false));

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
      reportError(err instanceof Error ? err.message : "Backend unavailable");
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

  const openQuickAddon = (nextTab: "companion" | "install") => {
    setQuickAddonTab(nextTab);
    setQuickAddonLoaded(true);
    setQuickAddonOpen(true);
  };

  const handleGatewayAction = async (action: "start" | "stop" | "restart") => {
    setBusyGateway(true);
    try {
      if (action === "start") {
        await api.startGateway({
          allow_partial_providers: health?.settings.allow_partial_providers ?? true,
        });
      } else if (action === "stop") {
        await api.stopGateway();
      } else {
        await api.restartGateway({
          allow_partial_providers: health?.settings.allow_partial_providers ?? true,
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
  };

  const handleAttachWorkspace = async (folderPath: string) => {
    const res = await api.openWorkspace(folderPath);
    setActiveWorkspace(res);
    if (res.recent_folders) setRecentWorkspaces(res.recent_folders);
  };

  const navigate = (next: TabId) => {
    if (next !== tab) setChatEntry(undefined);
    setTab(next);
    setMobileNavOpen(false);
  };

  const openChat = (conversationId?: string | null, pickWorkspace = false) => {
    setChatEntry((entry) => ({
      conversationId,
      workspacePickerRequest: pickWorkspace ? (entry?.workspacePickerRequest ?? 0) + 1 : 0,
    }));
    setTab("chat");
  };

  const handleOpenFolderInChat = async (folderPath?: string, startNew = false) => {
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
      reportError(null);
      openChat(conversationId);
    } catch (err) {
      reportError(err instanceof Error ? err.message : t.couldNotOpenFolder);
    }
  };

  const configuredKeyCount =
    keys?.providers.reduce((acc, p) => acc + (p.configured ? p.key_count : 0), 0) ?? 0;

  const navItems: Array<{
    id: TabId;
    label: string;
    icon: typeof LayoutDashboard;
    badge?: string;
  }> = [
    { id: "home", label: t.navHome, icon: House },
    {
      id: "chat",
      label: t.navChat,
      icon: MessageSquare,
      badge: activeWorkspace ? activeWorkspace.name : undefined,
    },
    { id: "computer", label: t.navComputer, icon: Monitor },
    { id: "browser", label: t.navBrowser, icon: Globe },
    {
      id: "bridge",
      label: t.navBridge,
      icon: Radio,
      badge:
        (bridgeStatus?.targets.length ?? 0) > 0
          ? String(bridgeStatus?.targets.length)
          : undefined,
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
  ];

  const navGroups = [
    { label: t.navGroupWorkspace, ids: ["home", "chat", "skills"] as TabId[] },
    { label: t.navGroupTools, ids: ["computer", "browser", "bridge"] as TabId[] },
    { label: t.navGroupStudio, ids: ["images", "videos"] as TabId[] },
    { label: t.navGroupManage, ids: ["dashboard", "keys", "integrations", "settings"] as TabId[] },
  ];

  const activeNav = navItems.find((n) => n.id === tab);
  const gatewayLabel = (status: string | undefined) =>
    status === "running"
      ? t.gatewayRunning
      : status === "starting"
        ? t.gatewayStarting
        : status === "error"
          ? t.gatewayError
          : t.gatewayStopped;

  const shortcutLabel =
    window.smartcoreDesktop?.platform === "darwin" || navigator.platform.toLowerCase().includes("mac")
      ? "⌘K"
      : "Ctrl K";

  return (
    <div className="bg-command-surface flex min-h-dvh bg-slate-950 text-slate-100">
      {mobileNavOpen && (
        <button
          type="button"
          aria-label={t.closeMenu}
          onClick={() => setMobileNavOpen(false)}
          className="fixed inset-0 z-40 bg-slate-950/70 backdrop-blur-sm lg:hidden"
        />
      )}

      <aside
        id="studio-navigation"
        aria-label={t.mobileMenu}
        className={`app-sidebar fixed inset-y-0 start-0 z-50 flex w-60 max-w-[86vw] shrink-0 flex-col border-e px-3 pb-3 pt-4 transition-transform duration-200 lg:visible lg:sticky lg:top-0 lg:h-dvh lg:max-w-none lg:translate-x-0 ${
          mobileNavOpen ? "translate-x-0" : "invisible -translate-x-full rtl:translate-x-full lg:rtl:translate-x-0"
        }`}
      >
        <div className="mb-6 flex items-center justify-between gap-2 px-2">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="grid h-7 w-7 shrink-0 place-items-center rounded-md border border-line-strong bg-surface-2 text-accent">
              <Cpu className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-[13px] font-semibold tracking-tight text-fg">SmartCore Studio</div>
              <p className="truncate text-[11px] leading-4 text-fg-subtle">{t.brandSubtitle}</p>
            </div>
          </div>
          <IconButton label={t.closeMenu} onClick={() => setMobileNavOpen(false)} className="lg:hidden">
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <nav aria-label={t.mobileMenu} className="min-h-0 flex-1 space-y-5 overflow-y-auto px-2">
          {navGroups.map((group) => (
            <section key={group.label}>
              <h2 className="mb-1 px-2 text-[11px] font-medium text-fg-subtle">{group.label}</h2>
              <div className="space-y-px">
                {navItems.filter((item) => group.ids.includes(item.id)).map((item) => {
                  const Icon = item.icon;
                  const active = tab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      aria-current={active ? "page" : undefined}
                      onClick={() => navigate(item.id)}
                      className={`nav-link flex w-full items-center justify-between rounded-md px-2 text-[13px] ${
                        active ? "nav-link-active font-medium" : "text-fg-muted hover:bg-surface hover:text-fg"
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <Icon className={`h-4 w-4 shrink-0 ${active ? "text-fg" : "text-fg-subtle"}`} />
                        <span className="truncate">{item.label}</span>
                      </span>
                      {item.badge && (
                        <span className="tabular ms-2 max-w-[72px] truncate text-[11px] text-fg-subtle">{item.badge}</span>
                      )}
                    </button>
                  );
                })}
              </div>
            </section>
          ))}
        </nav>

        <div className="mt-4 border-t border-line px-2 pt-3">
          <button
            type="button"
            onClick={() => navigate("dashboard")}
            className="flex w-full items-center gap-2 rounded-md py-1 text-start text-xs text-fg-muted hover:text-fg"
          >
            <StatusDot tone={gatewayTone(health?.gateway.status)} pulse={health?.gateway.status === "starting"} />
            <span className="truncate">{gatewayLabel(health?.gateway.status)}</span>
            <span className="tabular ms-auto font-mono text-[11px] text-fg-subtle" dir="ltr">
              :{health?.gateway.port ?? "—"}
            </span>
          </button>
          <div className="mt-1 flex items-center justify-between text-[11px] text-fg-subtle">
            <span>v{health?.version ?? "2.0.1"}</span>
            <span className="max-w-28 truncate">{health?.active_preset ?? "default"}</span>
          </div>
        </div>
      </aside>

      <div className="flex min-h-dvh min-w-0 flex-1 flex-col">
        <header className="app-topbar sticky top-0 z-30 flex h-[52px] items-center justify-between gap-3 border-b px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <IconButton label={t.mobileMenu} aria-expanded={mobileNavOpen} aria-controls="studio-navigation" onClick={() => setMobileNavOpen(true)} className="lg:hidden">
              <Menu className="h-4 w-4" />
            </IconButton>
            <span className="truncate text-[13px] font-medium text-fg">{activeNav?.label}</span>
            {activeWorkspace && (
              <>
                <span className="hidden text-fg-subtle md:inline">/</span>
                <button
                  type="button"
                  onClick={() => navigate("chat")}
                  title={activeWorkspace.name}
                  className="hidden max-w-48 items-center gap-1.5 truncate rounded-md px-1.5 py-1 text-[13px] text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg md:inline-flex"
                >
                  <FolderOpen className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">{activeWorkspace.name}</span>
                </button>
              </>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {health && (
              <div className="hidden sm:block lg:hidden">
                <Badge tone={gatewayTone(health.gateway.status)} dot>
                  {gatewayLabel(health.gateway.status)}
                </Badge>
              </div>
            )}
            <button
              type="button"
              aria-label={t.commandPaletteBtn}
              aria-keyshortcuts="Control+K Meta+K"
              onClick={() => setCmdOpen(true)}
              className="inline-flex h-8 items-center gap-2 rounded-lg border border-line bg-surface px-2.5 text-xs text-fg-muted transition-colors hover:border-line-strong hover:text-fg sm:min-w-52"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">{t.commandPaletteBtn}</span>
              <kbd className="ms-auto hidden rounded border border-line px-1 text-[10px] text-fg-subtle lg:inline">{shortcutLabel}</kbd>
            </button>
            <Button
              size="sm"
              variant="secondary"
              aria-label={t.quickAddonBtn}
              onClick={() => openQuickAddon("companion")}
              icon={<Puzzle className="h-3.5 w-3.5" />}
            >
              <span className="hidden sm:inline">{t.quickAddonBtn}</span>
            </Button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-8">
          {apiError && (
            <div role="alert" className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-danger/25 bg-danger/10 px-4 py-3 text-[13px] text-danger">
              <span className="min-w-0">{apiError}</span>
              <Button size="sm" variant="danger" onClick={() => void refreshAll()}>
                {t.retryConnection}
              </Button>
            </div>
          )}
          {!health ? (
            !apiError && <ViewSkeleton label={t.loadingStudio} />
          ) : tab === "home" ? (
            <StudioHome
              t={t}
              lang={lang}
              recentWorkspaces={recentWorkspaces}
              onNewChat={() => openChat(null)}
              onSelectChat={openChat}
              onOpenProject={(folderPath) => void handleOpenFolderInChat(folderPath, true)}
            />
          ) : (
            <Suspense fallback={<ViewSkeleton label={t.loadingStudio} />}>
              {tab === "dashboard" && (
                <DashboardView
                  t={t}
                  gateway={health.gateway}
                  activePreset={health.active_preset}
                  presets={presets}
                  keys={keys}
                  stats={stats}
                  logs={logs}
                  busy={busyGateway}
                  onStart={() => void handleGatewayAction("start")}
                  onStop={() => void handleGatewayAction("stop")}
                  onRestart={() => void handleGatewayAction("restart")}
                  onResetStats={() => {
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
                  }}
                  onApplyPreset={(presetName) =>
                    void api
                      .applyPreset(presetName)
                      .then(() => refreshAll())
                      .catch((err) => {
                        if (mountedRef.current) {
                          reportError(err instanceof Error ? err.message : "Failed to apply preset");
                        }
                      })
                  }
                  onNavigateTab={navigate}
                />
              )}

              {tab === "chat" && (
                <ChatView
                  t={t}
                  initialConversationId={chatEntry?.conversationId}
                  workspacePickerRequest={chatEntry?.workspacePickerRequest}
                  initialInput={chatEntry?.prefill}
                  initialModel={chatEntry?.model}
                  models={health.models}
                  keyInventory={keys}
                  activeWorkspace={activeWorkspace}
                  recentWorkspaces={recentWorkspaces}
                  onAttachWorkspace={handleAttachWorkspace}
                  onClearWorkspace={() => setActiveWorkspace(null)}
                  onStatsRefresh={() => void refreshStats()}
                  onManageMcp={() => navigate("integrations")}
                />
              )}

              {tab === "computer" && (
                <ComputerUseView
                  t={t}
                  onOpenFolderInChat={(p) => void handleOpenFolderInChat(p)}
                />
              )}

              {tab === "browser" && (
                <BrowserView t={t} models={health.models} />
              )}

              {tab === "bridge" && (
                <WebBridgeView
                  t={t}
                  onRefreshAll={() => void refreshAll()}
                  onStatusChange={(next) => {
                    seqRef.current.bridge += 1;
                    setBridgeStatus(next);
                  }}
                />
              )}

              {tab === "images" && (
                <MediaStudioView mode="image" t={t} />
              )}

              {tab === "videos" && (
                <MediaStudioView mode="video" t={t} />
              )}

              {tab === "keys" && (
                <KeyVaultView
                  t={t}
                  lang={lang}
                  inventory={keys}
                  presets={presets}
                  activePreset={health.active_preset}
                  onRefresh={() => void refreshAll()}
                  onInventoryChange={(nextKeys) => {
                    seqRef.current.bootstrap += 1;
                    setKeys(nextKeys);
                  }}
                  onTryModel={(model) => {
                    setChatEntry({ conversationId: null, workspacePickerRequest: 0, model });
                    setTab("chat");
                  }}
                />
              )}

              {tab === "skills" && (
                <SkillsView
                  t={t}
                  workspaceRoot={activeWorkspace?.root ?? null}
                  onUseSkill={(name) => {
                    // Start a fresh chat with the command typed in, ready for arguments.
                    setChatEntry({ conversationId: null, workspacePickerRequest: 0, prefill: `/${name} ` });
                    setTab("chat");
                  }}
                />
              )}

              {tab === "integrations" && (
                <IntegrationsView t={t} integrations={integrations} />
              )}

              {tab === "settings" && (
                <SettingsView
                  t={t}
                  settings={health.settings}
                  capabilities={capabilities}
                  onSaved={(next) => {
                    seqRef.current.health += 1;
                    setHealth((prev) => (prev ? { ...prev, settings: next } : prev));
                  }}
                />
              )}
            </Suspense>
          )}
        </main>
      </div>

      {/* In-App Quick Companion & Extension Add-on Drawer */}
      {quickAddonLoaded && (
        <Suspense fallback={quickAddonOpen ? <QuickDrawerSkeleton label={t.loadingStudio} /> : null}>
          <QuickExtensionDrawer
            open={quickAddonOpen}
            initialTab={quickAddonTab}
            t={t}
            models={health?.models ?? []}
            bridgeStatus={bridgeStatus}
            browserState={browserState}
            activeWorkspace={activeWorkspace}
            onClose={() => setQuickAddonOpen(false)}
            onRefreshBridge={() => void refreshQuickDrawer()}
          />
        </Suspense>
      )}

      {/* Command Palette (Ctrl+K) */}
      {cmdOpen && (
        <div className="fixed inset-0 z-[60] flex items-start justify-center overflow-y-auto bg-black/60 px-4 pb-8 pt-[12vh]">
          <button
            type="button"
            aria-label={t.closeMenu}
            onClick={() => setCmdOpen(false)}
            className="absolute inset-0 cursor-default"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={t.commandPaletteBtn}
            onClick={(e) => e.stopPropagation()}
            className="relative z-10 w-full max-w-xl overflow-hidden rounded-xl border border-line-strong bg-surface shadow-2xl shadow-black/60"
          >
            <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
              <Search className="h-4 w-4 text-fg-subtle" />
              <input
                autoFocus
                value={cmdQuery}
                onChange={(e) => setCmdQuery(e.target.value)}
                placeholder={t.palettePlaceholder}
                aria-label={t.palettePlaceholder}
                className="flex-1 bg-transparent text-sm text-fg placeholder:text-fg-subtle focus:outline-none"
              />
              <kbd className="rounded border border-line px-1.5 text-[10px] text-fg-subtle">Esc</kbd>
            </div>
            <div className="max-h-80 space-y-px overflow-y-auto p-1.5 text-[13px]">
              {navItems
                .filter((n) => n.label.toLowerCase().includes(cmdQuery.toLowerCase()) || n.id.includes(cmdQuery.toLowerCase()))
                .map((n) => {
                  const Icon = n.icon;
                  return (
                    <button
                      key={n.id}
                      onClick={() => {
                        navigate(n.id);
                        setCmdOpen(false);
                        setCmdQuery("");
                      }}
                      className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
                    >
                      <span className="flex items-center gap-2.5">
                        <Icon className="h-4 w-4 text-fg-subtle" />
                        <span>{n.label}</span>
                      </span>
                      <span className="font-mono text-[10px] text-fg-subtle">{n.id}</span>
                    </button>
                  );
                })}
              <div className="mx-2 my-1 border-t border-line" />
              <button
                onClick={() => {
                  setCmdOpen(false);
                  void handleOpenFolderInChat();
                }}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
              >
                <FolderOpen className="h-4 w-4 text-fg-subtle" />
                <span>{t.openFolderChat}</span>
              </button>
              <button
                onClick={() => {
                  setCmdOpen(false);
                  openQuickAddon("install");
                }}
                className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
              >
                <Puzzle className="h-4 w-4 text-fg-subtle" />
                <span>{t.quickExtensionTitle}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
