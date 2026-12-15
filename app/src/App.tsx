import { Suspense, lazy, type ComponentType } from "react";
import { FolderOpen, Menu, Puzzle, Search } from "lucide-react";
import { StudioHome } from "./components/StudioHome";
import { CommandPalette } from "./components/layout/CommandPalette";
import { GatewayControlPill } from "./components/layout/GatewayControlPill";
import { StudioSidebar } from "./components/layout/StudioSidebar";
import { useStudioController } from "./components/layout/useStudioController";
import { Button, IconButton, Skeleton } from "./components/ui";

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
  const {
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
  } = useStudioController();

  const shortcutLabel =
    window.smartcoreDesktop?.platform === "darwin" || navigator.platform.toLowerCase().includes("mac")
      ? "⌘K"
      : "Ctrl K";

  return (
    <div className="bg-command-surface flex min-h-dvh bg-slate-950 text-slate-100">
      <StudioSidebar
        t={t}
        tab={tab}
        navItems={navItems}
        navGroups={navGroups}
        health={health}
        gatewayStatusLabel={gatewayStatusLabel}
        busyGateway={busyGateway}
        onGatewayAction={(action) => void handleGatewayAction(action)}
        open={mobileNavOpen}
        onClose={() => setMobileNavOpen(false)}
        onNavigate={navigate}
      />

      <div className="flex min-h-dvh min-w-0 flex-1 flex-col">
        <header className="app-topbar sticky top-0 z-30 flex h-[52px] items-center justify-between gap-3 border-b px-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-2">
            <IconButton
              label={t.mobileMenu}
              aria-expanded={mobileNavOpen}
              aria-controls="studio-navigation"
              onClick={() => setMobileNavOpen(true)}
              className="lg:hidden"
            >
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
              <GatewayControlPill
                t={t}
                gateway={health.gateway}
                gatewayStatusLabel={gatewayStatusLabel}
                busy={busyGateway}
                onAction={(action) => void handleGatewayAction(action)}
                onOpenDashboard={() => navigate("dashboard")}
              />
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
              gateway={health.gateway}
              activePreset={health.active_preset}
              gatewayStatusLabel={gatewayStatusLabel}
              busyGateway={busyGateway}
              onGatewayAction={(action) => void handleGatewayAction(action)}
              onOpenDashboard={() => navigate("dashboard")}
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
                  onResetStats={handleResetStats}
                  onApplyPreset={handleApplyPreset}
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
                  onClearWorkspace={clearWorkspace}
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
                  onStatusChange={handleBridgeStatusChange}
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
                  onInventoryChange={handleKeysInventoryChange}
                  onTryModel={(model) => openChat(null, false, { model })}
                />
              )}

              {tab === "skills" && (
                <SkillsView
                  t={t}
                  workspaceRoot={activeWorkspace?.root ?? null}
                  onUseSkill={(name) => openChat(null, false, { prefill: `/${name} ` })}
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
                  onSaved={handleSettingsSaved}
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
      <CommandPalette
        open={cmdOpen}
        t={t}
        navItems={navItems}
        onClose={() => setCmdOpen(false)}
        onNavigate={navigate}
        onOpenFolder={() => void handleOpenFolderInChat()}
        onOpenQuickAddon={() => openQuickAddon("install")}
      />
    </div>
  );
}

export default App;
