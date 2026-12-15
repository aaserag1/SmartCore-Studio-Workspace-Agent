import {
  Activity,
  AppWindow,
  Cpu,
  Folder,
  FolderOpen,
  HardDrive,
  Play,
  Terminal,
} from "lucide-react";
import type { ComputerDirResponse, ComputerStatusResponse } from "../../types";

const QUICK_COMMANDS = [
  { label: "Get-Date", cmd: "Get-Date" },
  { label: "WhoAmI / PWD", cmd: "whoami; Get-Location" },
  {
    label: "Top CPU Procs",
    cmd: "Get-Process | Sort-Object CPU -Descending | Select-Object -First 8 Name,Id,CPU | Format-Table -AutoSize",
  },
  { label: "Disk & IP", cmd: "ipconfig | Select-String IPv4" },
  { label: "Python / Node", cmd: "python --version; node --version" },
];

type SystemInfo = ComputerStatusResponse["system"];

export function ComputerTelemetryGrid({ sys }: { sys: SystemInfo }) {
  const ramUsedPct =
    sys.total_ram_mb && sys.available_ram_mb !== null
      ? Math.round(((sys.total_ram_mb - sys.available_ram_mb) / sys.total_ram_mb) * 100)
      : null;

  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      <div className="glass-card rounded-2xl p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>OS / Host</span>
          <Cpu className="h-4 w-4 text-emerald-400" />
        </div>
        <div dir="ltr" className="mt-2 text-sm font-bold text-white rtl:text-right">
          {sys.os} {sys.os_release}
        </div>
        <div dir="ltr" className="mt-0.5 truncate text-[11px] text-slate-400 rtl:text-right">
          {sys.hostname} · {sys.cpu_count} CPU · {sys.machine}
        </div>
      </div>

      <div className="glass-card rounded-2xl p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>RAM</span>
          <Activity className="h-4 w-4 text-cyan-400" />
        </div>
        <div dir="ltr" className="mt-2 text-sm font-bold text-white rtl:text-right">
          {ramUsedPct !== null ? `${ramUsedPct}% Used` : "Active"}
        </div>
        <div dir="ltr" className="mt-0.5 text-[11px] text-slate-400 rtl:text-right">
          {sys.available_ram_mb ?? "?"} MB free / {sys.total_ram_mb ?? "?"} MB
        </div>
      </div>

      <div className="glass-card rounded-2xl p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>Storage</span>
          <HardDrive className="h-4 w-4 text-amber-400" />
        </div>
        <div className="mt-2 flex flex-wrap gap-2 text-xs font-semibold text-white">
          {sys.drives.slice(0, 3).map((d) => (
            <span key={d.mount} dir="ltr" className="rounded bg-slate-900 px-2 py-0.5">
              {d.mount} {d.free_gb}G free
            </span>
          ))}
        </div>
      </div>

      <div className="glass-card rounded-2xl p-4">
        <div className="flex items-center justify-between text-xs text-slate-400">
          <span>CLI Tools</span>
          <Terminal className="h-4 w-4 text-indigo-400" />
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
          {sys.tools.map((tool) => (
            <span
              key={tool}
              className="rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 font-mono text-cyan-300"
            >
              {tool}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

interface TerminalConsolePanelProps {
  t: Record<string, string>;
  sys?: SystemInfo;
  cmdCwd: string;
  setCmdCwd: (value: string) => void;
  cmdInput: string;
  setCmdInput: (value: string) => void;
  terminalOutput: string;
  busy: boolean;
  onRunCommand: (overrideCmd?: string) => void;
}

export function TerminalConsolePanel({
  t,
  sys,
  cmdCwd,
  setCmdCwd,
  cmdInput,
  setCmdInput,
  terminalOutput,
  busy,
  onRunCommand,
}: TerminalConsolePanelProps) {
  return (
    <div className="glass-card flex flex-col rounded-2xl p-5 lg:col-span-7">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
          <Terminal className="h-4 w-4 text-emerald-400" />
          {t.terminalConsoleTitle}
        </h3>
        <div className="flex flex-wrap gap-1.5">
          {sys &&
            Object.entries(sys.user_dirs).map(([name, dir]) => (
              <button
                key={name}
                type="button"
                onClick={() => setCmdCwd(dir)}
                className={`rounded-md px-2 py-0.5 text-[10px] font-medium transition ${
                  cmdCwd === dir
                    ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/30"
                    : "bg-slate-900 text-slate-400 hover:text-white"
                }`}
              >
                {name}
              </button>
            ))}
        </div>
      </div>

      <div className="mb-2 flex items-center gap-2 text-xs">
        <span className="shrink-0 text-slate-500">cwd:</span>
        <input
          dir="ltr"
          value={cmdCwd}
          onChange={(e) => setCmdCwd(e.target.value)}
          className="flex-1 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 font-mono text-[11px] text-cyan-200 focus:border-emerald-500 focus:outline-none"
        />
      </div>

      <div className="flex gap-2">
        <input
          dir="ltr"
          value={cmdInput}
          onChange={(e) => setCmdInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") onRunCommand();
          }}
          placeholder="Get-ChildItem Desktop | Select-Object Name"
          className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
        />
        <button
          type="button"
          onClick={() => onRunCommand()}
          disabled={busy || !cmdInput.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" />
          {t.runTerminalBtn}
        </button>
      </div>

      <div className="mt-2.5 flex flex-wrap gap-1.5">
        {QUICK_COMMANDS.map((q) => (
          <button
            key={q.label}
            type="button"
            onClick={() => onRunCommand(q.cmd)}
            className="rounded-lg border border-slate-800 bg-slate-900/90 px-2.5 py-1 text-[11px] text-slate-300 hover:border-emerald-500/40 hover:text-emerald-200"
          >
            {q.label}
          </button>
        ))}
      </div>

      <pre
        dir="ltr"
        className="mt-3 h-56 flex-1 overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] leading-relaxed text-emerald-200"
      >
        {terminalOutput || "# Output from approved & console commands will appear here."}
      </pre>
    </div>
  );
}

interface QuickLauncherAndExplorerProps {
  t: Record<string, string>;
  quickApps: ComputerStatusResponse["quick_apps"];
  customTarget: string;
  setCustomTarget: (value: string) => void;
  dirView: ComputerDirResponse | null;
  busy: boolean;
  onLaunchApp: (appId: string) => void;
  onLaunchCustomTarget: () => void;
  onBrowseDir: (dirPath: string) => void;
  onOpenFile: (filePath: string) => void;
  onOpenFolderInChat?: (folderPath: string) => void;
}

export function QuickLauncherAndExplorer({
  t,
  quickApps,
  customTarget,
  setCustomTarget,
  dirView,
  busy,
  onLaunchApp,
  onLaunchCustomTarget,
  onBrowseDir,
  onOpenFile,
  onOpenFolderInChat,
}: QuickLauncherAndExplorerProps) {
  return (
    <div className="space-y-5 lg:col-span-5">
      <div className="glass-card rounded-2xl p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
          <AppWindow className="h-4 w-4 text-cyan-400" />
          {t.quickAppsTitle}
        </h3>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {quickApps.map((appItem) => (
            <button
              key={appItem.id}
              type="button"
              onClick={() => onLaunchApp(appItem.id)}
              disabled={busy}
              title={appItem.description}
              className="min-w-0 rounded-xl border border-slate-800 bg-slate-900/80 px-2.5 py-2 text-start transition hover:border-cyan-500/40 hover:bg-slate-800"
            >
              <div className="truncate text-xs font-semibold text-white">{appItem.name}</div>
              <div dir="ltr" className="truncate font-mono text-[10px] text-slate-400 rtl:text-right">{appItem.id}</div>
            </button>
          ))}
        </div>

        <div className="mt-3 flex gap-2">
          <input
            dir="ltr"
            value={customTarget}
            onChange={(e) => setCustomTarget(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") onLaunchCustomTarget();
            }}
            placeholder="C:\Users\...\file.txt or https://... or calc"
            className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={onLaunchCustomTarget}
            disabled={busy || !customTarget.trim()}
            className="rounded-xl border border-cyan-500/30 bg-cyan-500/15 px-3 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
          >
            Open
          </button>
        </div>
      </div>

      <div className="glass-card rounded-2xl p-5">
        <div className="mb-2.5 flex items-center justify-between gap-2">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
            <FolderOpen className="h-4 w-4 text-emerald-400" />
            {t.osFilesTitle}
          </h3>
          {dirView && onOpenFolderInChat && (
            <button
              type="button"
              onClick={() => onOpenFolderInChat(dirView.root)}
              className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/20"
            >
              {t.openFolderChat}
            </button>
          )}
        </div>
        {dirView ? (
          <>
            <div dir="ltr" className="mb-2 truncate font-mono text-[11px] text-cyan-300">
              {dirView.root}
            </div>
            <div className="max-h-44 space-y-1 overflow-y-auto rounded-xl border border-slate-800 bg-slate-950/70 p-2 text-xs">
              <button
                type="button"
                onClick={() => {
                  const sep = dirView.root.includes("\\") ? "\\" : "/";
                  const parts = dirView.root.replace(/[\\/]+$/, "").split(/[\\/]/);
                  let parent = parts.slice(0, -1).join(sep) || dirView.root;
                  if (/^[A-Za-z]:$/.test(parent)) {
                    parent = `${parent}\\`;
                  }
                  onBrowseDir(parent);
                }}
                className="flex w-full items-center gap-2 rounded px-2 py-1 font-mono text-[11px] text-slate-400 hover:bg-slate-800"
              >
                <Folder className="h-3 w-3" /> ..
              </button>
              {dirView.entries.length === 0 ? (
                <div dir="ltr" className="px-2 py-3 text-center text-[11px] text-slate-500">
                  No entries found in this folder.
                </div>
              ) : (
                dirView.entries.map((entry) => (
                  <div
                    key={entry.path}
                    className="flex items-center justify-between gap-2 rounded px-2 py-1 hover:bg-slate-900"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        if (entry.kind === "dir") {
                          onBrowseDir(entry.path);
                        } else {
                          onOpenFile(entry.path);
                        }
                      }}
                      className="flex min-w-0 flex-1 items-center gap-1.5 text-start text-slate-200 hover:text-cyan-300"
                    >
                      <Folder
                        className={`h-3 w-3 shrink-0 ${
                          entry.kind === "dir" ? "text-amber-300" : "text-slate-500"
                        }`}
                      />
                      <span dir="ltr" className="truncate font-mono text-[11px]">{entry.name}</span>
                    </button>
                    {entry.kind === "file" && (
                      <span dir="ltr" className="shrink-0 text-[10px] text-slate-500">
                        {Math.max(1, Math.round(entry.size / 1024))}KB
                      </span>
                    )}
                  </div>
                ))
              )}
            </div>
          </>
        ) : (
          <div dir="ltr" className="rounded-xl border border-dashed border-slate-800 p-4 text-center text-xs text-slate-500">
            No folder loaded yet.
          </div>
        )}
      </div>
    </div>
  );
}
