import { useRef, useState } from "react";
import { api } from "../../api";
import type { ConversationDetail, WorkspaceAction } from "../../types";

interface ChatActionOptions {
  t: Record<string, string>;
  activeChat: ConversationDetail | null;
  setActiveChat: (chat: ConversationDetail) => void;
  setError: (error: string | null) => void;
  workspaceRoot?: string;
  onAttachWorkspace: (path: string) => Promise<void>;
  onStatsRefresh: () => void;
  turnInFlight: React.RefObject<boolean>;
  selectionRef: React.RefObject<number>;
  handleSend: (action: WorkspaceAction, autoContinue: boolean) => Promise<void>;
}

export function useChatActions({
  t, activeChat, setActiveChat, setError, workspaceRoot, onAttachWorkspace,
  onStatsRefresh, turnInFlight, selectionRef, handleSend,
}: ChatActionOptions) {
  const [actionsMap, setActionsMap] = useState<Record<string, WorkspaceAction>>({});
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  // Live stdout/stderr of approved shell commands while they run, keyed by action id.
  const [liveOutput, setLiveOutput] = useState<Record<string, string>>({});
  const [stoppingIds, setStoppingIds] = useState<Record<string, boolean>>({});
  const approvalInFlight = useRef(false);

  const loadActions = async (convId?: string) => {
    if (!convId) return;
    const selection = selectionRef.current;
    try {
      const [wsRes, pcRes, mcpRes] = await Promise.all([
        api.listWorkspaceActions(convId).catch(() => ({ actions: [] })),
        api.listComputerActions(convId).catch(() => ({ actions: [] })),
        api.listMcpActions(convId).catch(() => ({ actions: [] })),
      ]);
      const next: Record<string, WorkspaceAction> = {};
      for (const act of [...wsRes.actions, ...pcRes.actions, ...mcpRes.actions]) {
        next[act.id] = act;
      }
      if (selectionRef.current === selection) setActionsMap(next);
    } catch {
      // ignore
    }
  };

  const actionScope = (actionId: string): "workspace" | "computer" | "mcp" => {
    const act = actionsMap[actionId];
    if (act?.scope === "mcp" || actionId.startsWith("mcp_")) return "mcp";
    if (act?.scope === "computer" || actionId.startsWith("pc_")) return "computer";
    return "workspace";
  };

  const handleApproveAction = async (proposed: WorkspaceAction) => {
    if (turnInFlight.current || approvalInFlight.current || activeChat?.id !== proposed.conversation_id) return;
    approvalInFlight.current = true;
    const actionId = proposed.id;
    const selection = selectionRef.current;
    const chatId = activeChat.id;
    const scope = actionScope(actionId);
    const computer = scope === "computer";
    const isShell = proposed.tool === "run_command" || proposed.tool === "run_terminal";
    setBusyActionId(actionId);
    setError(null);
    if (scope === "mcp" || isShell) {
      setActionsMap((prev) => ({ ...prev, [actionId]: { ...proposed, status: "running" } }));
    }

    // Shell commands: show the card as running and stream stdout/stderr into it
    // while the (long-lived) approve request executes the command.
    let stream: { controller: AbortController; finished: Promise<void> } | null = null;
    if (isShell) {
      setLiveOutput((prev) => ({ ...prev, [actionId]: "" }));
      const controller = new AbortController();
      const finished = api
        .streamActionOutput(
          computer ? "computer" : "workspace",
          actionId,
          (ev) => {
            if (ev.type !== "output") return;
            const text = ev.chunks.map((chunk) => chunk.text).join("");
            setLiveOutput((prev) => {
              const next = (prev[actionId] ?? "") + text;
              return {
                ...prev,
                [actionId]: next.length > LIVE_OUTPUT_LIMIT ? next.slice(-LIVE_OUTPUT_LIMIT) : next,
              };
            });
          },
          controller.signal
        )
        .catch(() => undefined);
      stream = { controller, finished };
    }

    let updated: WorkspaceAction | null = null;
    try {
      if (isShell) {
        const approval = await api.approveTerminalAction(chatId, actionId);
        updated = approval.action;
        if (selectionRef.current === selection) {
          const refreshed = await api.getChat(chatId);
          if (selectionRef.current === selection) {
            setActiveChat(refreshed);
            setError(approval.continuation_error || null);
          }
        }
        onStatsRefresh();
      } else {
        updated = scope === "mcp"
          ? await api.approveMcpAction(actionId)
          : computer
          ? await api.approveComputerAction(actionId)
          : await api.approveWorkspaceAction(actionId);
      }
      if (selectionRef.current === selection) {
        const result = updated;
        setActionsMap((prev) => ({ ...prev, [result.id]: result }));
        if (workspaceRoot) {
          void onAttachWorkspace(workspaceRoot).catch(() => undefined);
        }
      }
    } catch (err) {
      if (selectionRef.current === selection) {
        setError(err instanceof Error ? err.message : t.approveActionFailed);
        void loadActions(chatId);
      }
    } finally {
      if (stream) {
        // Let the last chunks arrive, then close the output stream.
        await Promise.race([stream.finished, new Promise((resolve) => window.setTimeout(resolve, 1500))]);
        stream.controller.abort();
        setLiveOutput((prev) => omitKey(prev, actionId));
      }
      setStoppingIds((prev) => omitKey(prev, actionId));
      approvalInFlight.current = false;
      setBusyActionId(null);
    }

    // Studio already continued the terminal action before responding.
    if (
      !isShell &&
      updated &&
      (updated.status === "executed" || updated.status === "failed") &&
      selection === selectionRef.current &&
      updated.conversation_id === chatId
    ) {
      await handleSend(updated, true);
    }
  };

  const handleStopAction = async (actionId: string) => {
    if (stoppingIds[actionId]) return;
    setStoppingIds((prev) => ({ ...prev, [actionId]: true }));
    try {
      const scope = actionScope(actionId);
      await (scope === "mcp"
        ? api.cancelMcpAction(actionId)
        : scope === "computer"
        ? api.cancelComputerAction(actionId)
        : api.cancelWorkspaceAction(actionId));
    } catch (err) {
      setStoppingIds((prev) => omitKey(prev, actionId));
      setError(err instanceof Error ? err.message : t.cancelActionFailed);
    }
  };

  const handleRejectAction = async (actionId: string) => {
    if (turnInFlight.current || approvalInFlight.current) return;
    approvalInFlight.current = true;
    setBusyActionId(actionId);
    setError(null);
    try {
      const scope = actionScope(actionId);
      const updated =
        scope === "mcp"
          ? await api.rejectMcpAction(actionId)
          : scope === "computer"
          ? await api.rejectComputerAction(actionId)
          : await api.rejectWorkspaceAction(actionId);
      setActionsMap((prev) => ({ ...prev, [updated.id]: updated }));
    } catch (err) {
      setError(err instanceof Error ? err.message : t.rejectActionFailed);
    } finally {
      approvalInFlight.current = false;
      setBusyActionId(null);
    }
  };

  return {
    loadActions, actionsMap, setActionsMap, approvalInFlight, busyActionId,
    liveOutput, stoppingIds, handleApproveAction, handleRejectAction, handleStopAction,
  };
}

const LIVE_OUTPUT_LIMIT = 60_000;

function omitKey<T>(record: Record<string, T>, key: string): Record<string, T> {
  if (!(key in record)) return record;
  const next = { ...record };
  delete next[key];
  return next;
}
