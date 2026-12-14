import { useCallback, useEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { api } from "../../api";
import type {
  ComputerDirResponse,
  ComputerScreenshotResponse,
  ComputerStatusResponse,
  WorkspaceAction,
} from "../../types";

export type MouseActionKind = "click" | "double_click" | "right_click" | "move";

export function useComputerController() {
  const [status, setStatus] = useState<ComputerStatusResponse | null>(null);
  const [screenshot, setScreenshot] = useState<ComputerScreenshotResponse | null>(null);
  const [dirView, setDirView] = useState<ComputerDirResponse | null>(null);

  const [cmdInput, setCmdInput] = useState("");
  const [cmdCwd, setCmdCwd] = useState("");
  const [terminalOutput, setTerminalOutput] = useState<string>("");

  const [customTarget, setCustomTarget] = useState("");
  const [mouseX, setMouseX] = useState(400);
  const [mouseY, setMouseY] = useState(300);
  const [mouseAction, setMouseAction] = useState<MouseActionKind>("click");
  const [keyText, setKeyText] = useState("");
  const [keyCombo, setKeyCombo] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const cmdCwdRef = useRef(cmdCwd);
  cmdCwdRef.current = cmdCwd;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refreshStatusOnly = useCallback(async () => {
    const st = await api.computerStatus();
    if (mountedRef.current) {
      setStatus(st);
    }
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [st, dir] = await Promise.all([
        api.computerStatus(),
        api.computerDir().catch(() => null),
      ]);
      if (!mountedRef.current) return;
      setStatus(st);
      if (!cmdCwdRef.current && st.system.user_dirs.home) {
        setCmdCwd(st.system.user_dirs.home);
      }
      if (dir) setDirView(dir);
      setError(null);
    } catch (err) {
      if (!mountedRef.current) return;
      setError(err instanceof Error ? err.message : "Could not inspect PC state.");
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const runBusyAction = useCallback(
    async (task: () => Promise<void>, fallbackMessage: string) => {
      setBusy(true);
      setError(null);
      try {
        await task();
      } catch (err) {
        if (mountedRef.current) {
          setError(err instanceof Error ? err.message : fallbackMessage);
        }
      } finally {
        if (mountedRef.current) {
          setBusy(false);
        }
      }
    },
    [],
  );

  const handleRunCommand = useCallback(
    async (overrideCmd?: string) => {
      const cmd = (overrideCmd ?? cmdInput).trim();
      if (!cmd || busy) return;
      await runBusyAction(async () => {
        const res = await api.runComputerTerminal({
          command: cmd,
          cwd: cmdCwdRef.current.trim() || null,
        });
        if (!mountedRef.current) return;
        if (!overrideCmd) setCmdInput("");
        setTerminalOutput(res.output || res.error || "(done)");
        await refreshStatusOnly();
      }, "Terminal command failed.");
    },
    [busy, cmdInput, refreshStatusOnly, runBusyAction],
  );

  const handleLaunchApp = useCallback(
    async (appId: string) => {
      await runBusyAction(async () => {
        await api.launchComputerTarget({ app: appId });
        await refreshStatusOnly();
      }, "Launch failed.");
    },
    [refreshStatusOnly, runBusyAction],
  );

  const handleLaunchCustomTarget = useCallback(async () => {
    const raw = customTarget.trim();
    if (!raw || busy) return;
    await runBusyAction(async () => {
      if (/^https?:\/\//i.test(raw)) {
        await api.launchComputerTarget({ url: raw });
      } else if (raw.includes("\\") || raw.includes("/") || raw.includes(":")) {
        await api.launchComputerTarget({ path: raw });
      } else {
        await api.launchComputerTarget({ app: raw });
      }
      await refreshStatusOnly();
    }, "Target launch failed.");
  }, [busy, customTarget, refreshStatusOnly, runBusyAction]);

  const handleCaptureScreen = useCallback(async () => {
    await runBusyAction(async () => {
      const snap = await api.captureScreen();
      if (!mountedRef.current) return;
      setScreenshot(snap);
      await refreshStatusOnly();
    }, "Screen capture failed.");
  }, [refreshStatusOnly, runBusyAction]);

  const handleScreenClickPick = useCallback(
    (ev: MouseEvent<HTMLImageElement>) => {
      const img = ev.currentTarget;
      const rect = img.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const naturalW = img.naturalWidth || screenshot?.width || rect.width;
      const naturalH = img.naturalHeight || screenshot?.height || rect.height;
      const ox = screenshot?.origin_x ?? 0;
      const oy = screenshot?.origin_y ?? 0;
      const scaledX = Math.round(ox + ((ev.clientX - rect.left) / rect.width) * naturalW);
      const scaledY = Math.round(oy + ((ev.clientY - rect.top) / rect.height) * naturalH);
      setMouseX(scaledX);
      setMouseY(scaledY);
    },
    [screenshot],
  );

  const handleRunMouse = useCallback(async () => {
    await runBusyAction(async () => {
      await api.computerMouse({ action: mouseAction, x: mouseX, y: mouseY, button: "left" });
      await refreshStatusOnly();
    }, "Mouse control failed.");
  }, [mouseAction, mouseX, mouseY, refreshStatusOnly, runBusyAction]);

  const handleRunKeyboard = useCallback(async () => {
    if (!keyText.trim() && !keyCombo.trim()) return;
    await runBusyAction(async () => {
      await api.computerKeyboard({
        text: keyText || null,
        keys: keyCombo.trim() || null,
      });
      if (!mountedRef.current) return;
      setKeyText("");
      setKeyCombo("");
      await refreshStatusOnly();
    }, "Keyboard input failed.");
  }, [keyCombo, keyText, refreshStatusOnly, runBusyAction]);

  const handleActionDecision = useCallback(
    async (act: WorkspaceAction, approve: boolean) => {
      if (busy) return;
      await runBusyAction(async () => {
        const updated = approve
          ? await api.approveComputerAction(act.id)
          : await api.rejectComputerAction(act.id);
        if (!mountedRef.current) return;
        if (updated.output || updated.error) {
          setTerminalOutput(updated.output || updated.error);
        }
        await refreshStatusOnly();
      }, "Action update failed.");
    },
    [busy, refreshStatusOnly, runBusyAction],
  );

  const handleBrowseDir = useCallback(async (dirPath: string) => {
    try {
      const next = await api.computerDir(dirPath);
      if (!mountedRef.current) return;
      setDirView(next);
      setCmdCwd(next.root);
    } catch (err) {
      if (mountedRef.current) {
        setError(err instanceof Error ? err.message : "Could not read directory.");
      }
    }
  }, []);

  const handleOpenFile = useCallback(
    async (filePath: string) => {
      try {
        await api.launchComputerTarget({ path: filePath });
        await refreshStatusOnly();
      } catch (err) {
        if (mountedRef.current) {
          setError(err instanceof Error ? err.message : "Could not open file.");
        }
      }
    },
    [refreshStatusOnly],
  );

  return {
    status,
    screenshot,
    dirView,
    cmdInput,
    setCmdInput,
    cmdCwd,
    setCmdCwd,
    terminalOutput,
    customTarget,
    setCustomTarget,
    mouseX,
    setMouseX,
    mouseY,
    setMouseY,
    mouseAction,
    setMouseAction,
    keyText,
    setKeyText,
    keyCombo,
    setKeyCombo,
    busy,
    error,
    loadAll,
    handleRunCommand,
    handleLaunchApp,
    handleLaunchCustomTarget,
    handleCaptureScreen,
    handleScreenClickPick,
    handleRunMouse,
    handleRunKeyboard,
    handleActionDecision,
    handleBrowseDir,
    handleOpenFile,
  };
}
