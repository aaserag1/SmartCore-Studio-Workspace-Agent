import type { MouseEvent } from "react";
import {
  Activity,
  Camera,
  Check,
  ChevronDown,
  Keyboard,
  MousePointerClick,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { getApiBase } from "../../api";
import type {
  ComputerScreenshotResponse,
  ComputerStatusResponse,
  WorkspaceAction,
} from "../../types";
import type { MouseActionKind } from "./useComputerController";

interface ScreenInputPanelProps {
  t: Record<string, string>;
  screenshot: ComputerScreenshotResponse | null;
  activeSnapUrl: string;
  mouseAction: MouseActionKind;
  setMouseAction: (value: MouseActionKind) => void;
  mouseX: number;
  setMouseX: (value: number) => void;
  mouseY: number;
  setMouseY: (value: number) => void;
  keyText: string;
  setKeyText: (value: string) => void;
  keyCombo: string;
  setKeyCombo: (value: string) => void;
  busy: boolean;
  onScreenClickPick: (ev: MouseEvent<HTMLImageElement>) => void;
  onRunMouse: () => void;
  onRunKeyboard: () => void;
}

export function ScreenInputPanel({
  t,
  screenshot,
  activeSnapUrl,
  mouseAction,
  setMouseAction,
  mouseX,
  setMouseX,
  mouseY,
  setMouseY,
  keyText,
  setKeyText,
  keyCombo,
  setKeyCombo,
  busy,
  onScreenClickPick,
  onRunMouse,
  onRunKeyboard,
}: ScreenInputPanelProps) {
  return (
    <div className="glass-card rounded-2xl p-5 lg:col-span-7">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-white">
          <Camera className="h-4 w-4 text-emerald-400" />
          {t.screenViewTitle}
        </h3>
        {screenshot && (
          <span className="font-mono text-[11px] text-slate-400">
            {screenshot.width}x{screenshot.height}
          </span>
        )}
      </div>
      {activeSnapUrl ? (
        <div className="space-y-2">
          <p className="text-[11px] text-slate-400">
            Click anywhere on the screenshot to target `(x, y)` coordinates below:
          </p>
          <img
            src={`${getApiBase()}${activeSnapUrl}?t=${encodeURIComponent(screenshot?.created_at || "")}`}
            alt="Desktop Screen"
            onClick={onScreenClickPick}
            className="max-h-80 w-full cursor-crosshair rounded-xl border border-slate-700 bg-slate-950 object-contain"
          />
        </div>
      ) : (
        <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
          Click "{t.captureScreenBtn}" to view live display coordinates.
        </div>
      )}

      <div className="mt-4 grid gap-3 xl:grid-cols-2">
        <div className="min-w-0 rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <MousePointerClick className="h-3.5 w-3.5 text-cyan-400" />
            Pointer Control
          </div>
          <div className="flex min-w-0 flex-wrap items-center gap-2 text-xs">
            <div className="relative inline-flex min-w-0 items-center">
              <select
                aria-label="Pointer action"
                value={mouseAction}
                onChange={(e) => setMouseAction(e.target.value as MouseActionKind)}
                className="min-w-0 appearance-none rounded-lg border border-slate-700 bg-slate-900 pe-7 ps-2 py-1 text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                <option value="click">Click</option>
                <option value="double_click">Double Click</option>
                <option value="right_click">Right Click</option>
                <option value="move">Move Only</option>
              </select>
              <ChevronDown className="pointer-events-none absolute end-2 h-3.5 w-3.5 text-slate-400" />
            </div>
            <input
              dir="ltr"
              type="number"
              aria-label="X"
              value={mouseX}
              onChange={(e) => setMouseX(Number(e.target.value))}
              className="w-20 min-w-0 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 font-mono text-white"
              placeholder="X"
            />
            <input
              dir="ltr"
              type="number"
              aria-label="Y"
              value={mouseY}
              onChange={(e) => setMouseY(Number(e.target.value))}
              className="w-20 min-w-0 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 font-mono text-white"
              placeholder="Y"
            />
            <button
              type="button"
              onClick={onRunMouse}
              disabled={busy}
              className="shrink-0 rounded-lg bg-cyan-500/20 px-3 py-1 font-semibold text-cyan-200 hover:bg-cyan-500/30"
            >
              Send
            </button>
          </div>
        </div>

        <div className="min-w-0 rounded-xl border border-slate-800 bg-slate-950/70 p-3">
          <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Keyboard className="h-3.5 w-3.5 text-emerald-400" />
            Keyboard & Hotkeys
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <input
                dir="auto"
                value={keyText}
                onChange={(e) => setKeyText(e.target.value)}
                placeholder="Text to type (supports Arabic & English)..."
                className="min-w-[140px] flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 text-white"
              />
              <input
                dir="ltr"
                value={keyCombo}
                onChange={(e) => setKeyCombo(e.target.value)}
                placeholder="ctrl+c / enter"
                className="w-28 min-w-0 rounded-lg border border-slate-700 bg-slate-900 px-2 py-1 font-mono text-white"
              />
              <button
                type="button"
                onClick={onRunKeyboard}
                disabled={busy || (!keyText.trim() && !keyCombo.trim())}
                className="shrink-0 rounded-lg bg-emerald-500/20 px-3 py-1 font-semibold text-emerald-200 hover:bg-emerald-500/30 disabled:opacity-40"
              >
                Send
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

interface ActionsAndProcessesPanelProps {
  t: Record<string, string>;
  busy: boolean;
  actions: WorkspaceAction[];
  processes: ComputerStatusResponse["processes"];
  onActionDecision: (act: WorkspaceAction, approve: boolean) => void;
}

export function ActionsAndProcessesPanel({
  t,
  busy,
  actions,
  processes,
  onActionDecision,
}: ActionsAndProcessesPanelProps) {
  return (
    <div className="space-y-5 lg:col-span-5">
      <div className="glass-card rounded-2xl p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
          <ShieldAlert className="h-4 w-4 text-amber-400" />
          Pending & Recent PC Actions
        </h3>
        <div className="max-h-56 space-y-2 overflow-y-auto text-xs">
          {actions.length === 0 ? (
            <p className="text-slate-500">No PC actions recorded yet.</p>
          ) : (
            actions.map((act) => (
              <div
                key={act.id}
                className={`rounded-xl border p-2.5 ${
                  act.risk_level === "high"
                    ? "border-rose-500/40 bg-rose-950/20"
                    : "border-slate-800 bg-slate-950/70"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-cyan-300">{act.tool}</span>
                  <div className="flex items-center gap-1.5">
                    {act.risk_level === "high" && (
                      <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-300">
                        {t.highRiskBadge}
                      </span>
                    )}
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                      {act.status}
                    </span>
                  </div>
                </div>
                <pre dir="ltr" className="mt-1 truncate font-mono text-[10px] text-slate-300">
                  {act.preview}
                </pre>
                {act.status === "pending" && (
                  <div className="mt-2 flex gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onActionDecision(act, true)}
                      className="inline-flex items-center gap-1 rounded bg-emerald-500 px-2 py-1 text-[11px] font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                    >
                      <Check className="h-3 w-3" /> {t.approveActionBtn}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onActionDecision(act, false)}
                      className="inline-flex items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800 disabled:opacity-50"
                    >
                      <XCircle className="h-3 w-3 text-rose-400" /> {t.rejectActionBtn}
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      <div className="glass-card rounded-2xl p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
          <Activity className="h-4 w-4 text-sky-400" />
          {t.processesTitle}
        </h3>
        <div className="max-h-52 overflow-y-auto rounded-xl border border-slate-800 bg-slate-950/70">
          <table dir="ltr" className="w-full text-left font-mono text-[11px]">
            <thead className="sticky top-0 bg-slate-900 text-slate-400">
              <tr>
                <th className="px-2.5 py-1.5">Name</th>
                <th className="px-2.5 py-1.5">PID</th>
                <th className="px-2.5 py-1.5 text-right">Mem</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 text-slate-300">
              {processes.map((p) => (
                <tr key={`${p.pid}-${p.name}`} className="hover:bg-slate-900/70">
                  <td className="max-w-[140px] truncate px-2.5 py-1">{p.name}</td>
                  <td className="px-2.5 py-1 text-slate-400">{p.pid}</td>
                  <td className="px-2.5 py-1 text-right text-cyan-300">{p.memory_mb} MB</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
