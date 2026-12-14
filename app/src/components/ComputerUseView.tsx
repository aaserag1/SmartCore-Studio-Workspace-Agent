import { Camera, Monitor, RefreshCw } from "lucide-react";
import { Panel, PanelHeader } from "./ui";
import { ActionsAndProcessesPanel, ScreenInputPanel } from "./computer/ComputerActionsPanel";
import {
  ComputerTelemetryGrid,
  QuickLauncherAndExplorer,
  TerminalConsolePanel,
} from "./computer/ComputerSystemPanels";
import { useComputerController } from "./computer/useComputerController";

interface ComputerUseViewProps {
  t: Record<string, string>;
  onOpenFolderInChat?: (folderPath: string) => void;
}

export function ComputerUseView({ t, onOpenFolderInChat }: ComputerUseViewProps) {
  const c = useComputerController();
  const sys = c.status?.system;
  const activeSnapUrl = c.screenshot?.file_url || c.status?.last_screenshot_url || "";

  return (
    <div className="space-y-6">
      <Panel className="p-5 sm:p-6">
        <PanelHeader
          icon={Monitor}
          tone="emerald"
          title={t.computerTitle}
          description={t.computerSubtitle}
          actions={
            <>
              <button
                type="button"
                onClick={() => void c.handleCaptureScreen()}
                disabled={c.busy}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-400 to-teal-300 px-3.5 py-2 text-xs font-semibold text-slate-950 transition hover:brightness-110 disabled:opacity-50"
              >
                <Camera className="h-3.5 w-3.5" />
                {t.captureScreenBtn}
              </button>
              <button
                type="button"
                aria-label={t.refresh}
                title={t.refresh}
                onClick={() => void c.loadAll()}
                disabled={c.busy}
                className="grid h-9 w-9 place-items-center rounded-xl border border-white/[0.08] bg-white/[0.025] text-slate-300 transition hover:bg-white/[0.07] disabled:opacity-50"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${c.busy ? "animate-spin" : ""}`} />
              </button>
            </>
          }
        />
      </Panel>

      {c.error && (
        <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {c.error}
        </div>
      )}

      {sys && <ComputerTelemetryGrid sys={sys} />}

      <div className="grid gap-6 lg:grid-cols-12">
        <TerminalConsolePanel
          t={t}
          sys={sys}
          cmdCwd={c.cmdCwd}
          setCmdCwd={c.setCmdCwd}
          cmdInput={c.cmdInput}
          setCmdInput={c.setCmdInput}
          terminalOutput={c.terminalOutput}
          busy={c.busy}
          onRunCommand={(overrideCmd) => void c.handleRunCommand(overrideCmd)}
        />

        <QuickLauncherAndExplorer
          t={t}
          quickApps={c.status?.quick_apps ?? []}
          customTarget={c.customTarget}
          setCustomTarget={c.setCustomTarget}
          dirView={c.dirView}
          busy={c.busy}
          onLaunchApp={(appId) => void c.handleLaunchApp(appId)}
          onLaunchCustomTarget={() => void c.handleLaunchCustomTarget()}
          onBrowseDir={(dirPath) => void c.handleBrowseDir(dirPath)}
          onOpenFile={(filePath) => void c.handleOpenFile(filePath)}
          onOpenFolderInChat={onOpenFolderInChat}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <ScreenInputPanel
          t={t}
          screenshot={c.screenshot}
          activeSnapUrl={activeSnapUrl}
          mouseAction={c.mouseAction}
          setMouseAction={c.setMouseAction}
          mouseX={c.mouseX}
          setMouseX={c.setMouseX}
          mouseY={c.mouseY}
          setMouseY={c.setMouseY}
          keyText={c.keyText}
          setKeyText={c.setKeyText}
          keyCombo={c.keyCombo}
          setKeyCombo={c.setKeyCombo}
          busy={c.busy}
          onScreenClickPick={c.handleScreenClickPick}
          onRunMouse={() => void c.handleRunMouse()}
          onRunKeyboard={() => void c.handleRunKeyboard()}
        />

        <ActionsAndProcessesPanel
          t={t}
          busy={c.busy}
          actions={c.status?.actions ?? []}
          processes={c.status?.processes ?? []}
          onActionDecision={(act, approve) => void c.handleActionDecision(act, approve)}
        />
      </div>
    </div>
  );
}
