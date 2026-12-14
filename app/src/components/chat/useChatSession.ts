import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../../api";
import type {
  ChatMessage,
  ConversationDetail,
  ConversationSummary,
  KeyInventoryResponse,
  PublicFreeProvider,
  WorkspaceAction,
  WorkspaceTreeResponse,
} from "../../types";
import { useChatActions } from "./useChatActions";
import { useMcpSelection } from "./useMcpSelection";

interface UseChatSessionOptions {
  t: Record<string, string>;
  initialConversationId?: string | null;
  workspacePickerRequest: number;
  initialInput?: string;
  initialModel?: string;
  models: string[];
  keyInventory: KeyInventoryResponse | null;
  activeWorkspace: WorkspaceTreeResponse | null;
  onAttachWorkspace: (path: string) => Promise<void>;
  onStatsRefresh: () => void;
  onResetUiOnNewChat: () => void;
  onBeforeSelectChat: () => void;
}

function isNearBottom(pane: HTMLDivElement): boolean {
  return pane.scrollHeight - pane.scrollTop - pane.clientHeight < 80;
}

export function useChatSession({
  t,
  initialConversationId,
  workspacePickerRequest,
  initialInput,
  initialModel,
  models,
  keyInventory,
  activeWorkspace,
  onAttachWorkspace,
  onStatsRefresh,
  onResetUiOnNewChat,
  onBeforeSelectChat,
}: UseChatSessionOptions) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeChat, setActiveChat] = useState<ConversationDetail | null>(null);
  const [selectedModel, setSelectedModel] = useState<string>(() => {
    const catalog = keyInventory?.chat_models ?? [];
    if (initialModel) return initialModel;
    if (catalog.some(({ provider }) => provider === "gemini" || provider === "deepseek")) return "studio/auto";
    return catalog[0]?.id || models[0] || "smart-core";
  });
  const [preferredProvider, setPreferredProvider] = useState<string>("");
  const [preferredKeyIndex, setPreferredKeyIndex] = useState<number | null>(null);
  const [useBrowser, setUseBrowser] = useState(false);
  const [useComputer, setUseComputer] = useState(false);
  const [allowMutations, setAllowMutations] = useState(true);
  const [input, setInput] = useState(initialInput ?? "");
  const [streamingText, setStreamingText] = useState("");
  const [streamingTrace, setStreamingTrace] = useState<Array<{ step: number; tool: string; summary: string }>>([]);
  const [workspacePhase, setWorkspacePhase] = useState<{ phase: string; step: number } | null>(null);
  const [streamingPending, setStreamingPending] = useState<WorkspaceAction[]>([]);
  const [streamMeta, setStreamMeta] = useState<Record<string, unknown> | null>(null);
  const [sending, setSending] = useState(false);
  const [council, setCouncil] = useState(false);
  const [publicProviders, setPublicProviders] = useState<PublicFreeProvider[]>([]);
  const [openingChat, setOpeningChat] = useState(initialConversationId !== null);
  const [error, setError] = useState<string | null>(null);
  const [atBottom, setAtBottom] = useState(true);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const selectionRef = useRef(0);
  const turnInFlight = useRef(false);
  const handleSendRef = useRef<(resume?: WorkspaceAction, autoContinue?: boolean) => Promise<void>>(
    async () => undefined,
  );

  const mcp = useMcpSelection();
  const free = selectedModel === "smartcore-free";
  const local = selectedModel === "studio/local/qwen3-1.7b";
  const plainChat =
    !useBrowser && !useComputer && !activeWorkspace && !mcp.activeMcp.length && !input.trimStart().startsWith("/");

  useEffect(() => setCouncil(false), [selectedModel, activeChat?.id, plainChat]);
  useEffect(() => setPublicProviders([]), [selectedModel, activeChat?.id, plainChat, council]);

  // Follow new output only while the user is already at the bottom, and
  // scroll the message pane itself (never the whole page).
  const scrollToBottom = (smooth = true) => {
    const el = scrollRef.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  };
  useEffect(() => {
    if (atBottom) scrollToBottom(false);
  }, [activeChat?.messages.length, streamingText, streamingTrace.length, streamingPending.length]);
  useEffect(() => {
    setAtBottom(true);
    requestAnimationFrame(() => scrollToBottom(false));
  }, [activeChat?.id]);

  // Auto-grow the composer up to ~8 lines.
  useLayoutEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    const pane = scrollRef.current;
    const previousHeight = pane?.clientHeight;
    const shouldFollow = pane && isNearBottom(pane);
    ta.style.height = "auto";
    ta.style.height = `${Math.min(ta.scrollHeight, 220)}px`;
    if (pane && shouldFollow && pane.clientHeight !== previousHeight) {
      pane.scrollTop = pane.scrollHeight;
    }
  }, [input]);

  const triggerResumeSend = useCallback(
    (action: WorkspaceAction, autoContinue: boolean) => handleSendRef.current(action, autoContinue),
    [],
  );

  const {
    loadActions,
    actionsMap,
    setActionsMap,
    approvalInFlight,
    busyActionId,
    liveOutput,
    stoppingIds,
    handleApproveAction,
    handleRejectAction,
    handleStopAction,
  } = useChatActions({
    t,
    activeChat,
    setActiveChat,
    setError,
    workspaceRoot: activeWorkspace?.root,
    onAttachWorkspace,
    onStatsRefresh,
    turnInFlight,
    selectionRef,
    handleSend: triggerResumeSend,
  });

  useEffect(() => {
    let active = true;
    const selection = selectionRef.current;
    const loadInitialChat = async () => {
      try {
        const { conversations: list } = await api.listChats();
        if (!active) return;
        setConversations((current) => [...current.filter((chat) => !list.some((item) => item.id === chat.id)), ...list]);
        if (initialConversationId === null || selectionRef.current !== selection) return;
        const conversationId = initialConversationId ?? list[0]?.id;
        if (!conversationId) return;
        const detail = await api.getChat(conversationId);
        if (!active || selectionRef.current !== selection) return;
        setActiveChat(detail);
        const bridgeModel = models.find((model) => model.startsWith("bridge/"));
        const hasKeys = keyInventory?.providers.some((provider) => provider.configured);
        setSelectedModel(
          detail.model !== "smartcore-free" && !hasKeys && bridgeModel && !initialConversationId
            ? bridgeModel
            : detail.model || models[0] || "smart-core",
        );
        void loadActions(detail.id);
      } catch (err) {
        if (active && selectionRef.current === selection) {
          setError(err instanceof Error ? err.message : t.failedToSend);
        }
      } finally {
        if (active && selectionRef.current === selection) setOpeningChat(false);
      }
    };
    void loadInitialChat();
    if (initialConversationId === null && !workspacePickerRequest) textareaRef.current?.focus();
    return () => {
      active = false;
      selectionRef.current += 1;
      abortRef.current?.abort();
    };
  }, []);

  const bridgeModels = models.filter((m) => m.startsWith("bridge/"));
  const apiModels = models.filter((m) => !m.startsWith("bridge/") && m !== "smartcore-free");
  const configuredProviders = keyInventory?.providers.filter((p) => p.configured) ?? [];

  useEffect(() => {
    if (
      bridgeModels.length > 0 &&
      configuredProviders.length === 0 &&
      !free &&
      !selectedModel.startsWith("bridge/") &&
      !selectedModel.startsWith("studio/") &&
      !sending
    ) {
      setSelectedModel(bridgeModels[0]);
      setError((prev) => (prev && prev.includes("API keys") ? null : prev));
    }
  }, [bridgeModels.length, configuredProviders.length]);

  const handleNewChat = () => {
    if (sending) return;
    selectionRef.current += 1;
    setOpeningChat(false);
    setError(null);
    setActiveChat(null);
    setActionsMap({});
    setInput("");
    onResetUiOnNewChat();
    textareaRef.current?.focus();
  };

  const handleSelectChat = async (id: string) => {
    if (sending) return;
    const selection = ++selectionRef.current;
    setError(null);
    onBeforeSelectChat();
    setOpeningChat(true);
    try {
      const detail = await api.getChat(id);
      if (selectionRef.current !== selection) return;
      setActiveChat(detail);
      if (detail.model) setSelectedModel(detail.model);
      void loadActions(id);
    } catch (err) {
      if (selectionRef.current === selection) setError(err instanceof Error ? err.message : t.failedToSend);
    } finally {
      if (selectionRef.current === selection) setOpeningChat(false);
    }
  };

  const handleDeleteChat = async (id: string) => {
    if (sending) return;
    setError(null);
    try {
      await api.deleteChat(id);
      const remaining = conversations.filter((c) => c.id !== id);
      setConversations(remaining);
      if (activeChat?.id === id) {
        if (remaining.length > 0) {
          const selection = ++selectionRef.current;
          const nextDetail = await api.getChat(remaining[0].id);
          if (selectionRef.current !== selection) return;
          setActiveChat(nextDetail);
          void loadActions(nextDetail.id);
        } else {
          selectionRef.current += 1;
          setActiveChat(null);
          setActionsMap({});
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t.failedToSend);
    }
  };

  async function handleSend(resume?: WorkspaceAction, autoContinue = false): Promise<void> {
    const text = resume
      ? autoContinue
        ? `${t.autoContinueLabel} ${resume.tool} (${resume.status})`
        : `${t.continueWithResultBtn} · ${resume.tool}`
      : input.trim();
    if (turnInFlight.current || openingChat || !text) return;
    if (resume ? activeChat?.id !== resume.conversation_id : approvalInFlight.current) return;
    turnInFlight.current = true;
    const selection = selectionRef.current;
    setCouncil(false);
    setPublicProviders([]);

    setError(null);
    setSending(true);
    setAtBottom(true);
    setStreamingText("");
    setStreamingTrace([]);
    setWorkspacePhase(null);
    setStreamingPending([]);
    setStreamMeta(null);

    let targetId = activeChat?.id;
    try {
      if (!targetId) {
        const created = await api.createChat(t.newChat, selectedModel);
        if (selectionRef.current !== selection) return;
        const detail = await api.getChat(created.id);
        if (selectionRef.current !== selection) return;
        setConversations((prev) => [created, ...prev]);
        setActiveChat(detail);
        targetId = created.id;
      }

      const optimisticUser: ChatMessage = {
        id: `temp-${Date.now()}`,
        conversation_id: targetId,
        role: "user",
        content: text,
        model_requested: selectedModel,
        model_used: "",
        provider: "",
        key_label: "",
        is_fallback: 0,
        latency_ms: 0,
        total_tokens: 0,
        created_at: new Date().toISOString(),
      };
      if (!resume) setInput("");
      setActiveChat((prev) => (prev ? { ...prev, messages: [...prev.messages, optimisticUser] } : prev));

      let accumulated = "";
      const controller = new AbortController();
      abortRef.current = controller;
      await api.streamMessage(
        targetId,
        {
          content: text,
          resume_action_id: resume?.id,
          model: selectedModel,
          free_council: free && council && plainChat && !resume,
          free_public_providers: free && plainChat && !council && !resume ? publicProviders : [],
          preferred_provider: free || selectedModel.startsWith("studio/") ? null : preferredProvider || null,
          preferred_key_index: free || selectedModel.startsWith("studio/") ? null : preferredKeyIndex,
          use_browser: useBrowser,
          use_computer: useComputer,
          workspace_root: activeWorkspace?.root || null,
          allow_workspace_mutations: allowMutations,
          mcp_servers: mcp.activeMcp.length ? mcp.activeMcp : undefined,
        },
        (ev) => {
          if (selectionRef.current !== selection) return;
          if (ev.type === "meta") {
            setStreamMeta(ev);
          } else if (ev.type === "workspace_status" && typeof ev.phase === "string") {
            setWorkspacePhase({ phase: ev.phase, step: Number(ev.step ?? 0) });
          } else if (ev.type === "tool_log") {
            setStreamingTrace((prev) => [
              ...prev,
              {
                step: Number(ev.step || prev.length + 1),
                tool: String(ev.tool || "tool"),
                summary: String(ev.summary || ""),
              },
            ]);
          } else if (ev.type === "pending_action" && ev.action) {
            const act = ev.action as WorkspaceAction;
            setStreamingPending((prev) => [...prev, act]);
            setActionsMap((prev) => ({ ...prev, [act.id]: act }));
          } else if (ev.type === "delta" && typeof ev.content === "string") {
            accumulated += ev.content;
            setStreamingText(accumulated);
          } else if (ev.type === "replace" && typeof ev.content === "string") {
            accumulated = ev.content;
            setStreamingText(accumulated);
          } else if (ev.type === "error" && typeof ev.message === "string") {
            setError(ev.message);
          }
        },
        controller.signal,
      );

      if (selectionRef.current !== selection) return;
      const refreshed = await api.getChat(targetId);
      if (selectionRef.current !== selection) return;
      setActiveChat(refreshed);
      await loadActions(targetId);
      if (selectionRef.current !== selection) return;
      const listRes = await api.listChats();
      if (selectionRef.current !== selection) return;
      setConversations(listRes.conversations);
      onStatsRefresh();
    } catch (err) {
      if (selectionRef.current !== selection) return;
      if (err instanceof DOMException && err.name === "AbortError") {
        setError(t.generationStopped);
        if (targetId) {
          void api.getChat(targetId).then((chat) => {
            if (selectionRef.current === selection) setActiveChat(chat);
          }).catch(() => undefined);
        }
      } else {
        setError(err instanceof Error ? err.message : t.failedToSend);
      }
    } finally {
      turnInFlight.current = false;
      abortRef.current = null;
      setStreamingText("");
      setStreamingTrace([]);
      setWorkspacePhase(null);
      setStreamingPending([]);
      setStreamMeta(null);
      setSending(false);
    }
  }

  handleSendRef.current = handleSend;

  const isEmpty =
    !activeChat || (activeChat.messages.length === 0 && !sending && !streamingText && streamingTrace.length === 0);

  const streamingMessage: ChatMessage | null =
    sending && activeChat
      ? {
          id: "streaming",
          conversation_id: activeChat.id,
          role: "assistant",
          content: streamingText,
          model_requested: selectedModel,
          model_used: String(streamMeta?.model_used ?? ""),
          provider: String(streamMeta?.provider ?? ""),
          key_label: String(streamMeta?.key_label ?? ""),
          is_fallback: streamMeta?.is_fallback ? 1 : 0,
          latency_ms: 0,
          total_tokens: 0,
          meta: { tool_trace: streamingTrace, pending_actions: streamingPending },
          created_at: "",
        }
      : null;

  const resumedActions = new Set(
    activeChat?.messages
      .filter((message) => message.role === "assistant" && message.meta?.resumed_action_id)
      .map((message) => message.meta?.resumed_action_id),
  );

  const messageProps = {
    t,
    actionsMap,
    resumedActions,
    liveOutput,
    stoppingIds,
    actionsDisabled: sending || Boolean(busyActionId),
    onApprove: handleApproveAction,
    onReject: handleRejectAction,
    onStop: handleStopAction,
    onContinueWithResult: (act: WorkspaceAction) => void handleSend(act),
  };

  return {
    conversations,
    activeChat,
    selectedModel,
    setSelectedModel,
    preferredProvider,
    setPreferredProvider,
    preferredKeyIndex,
    setPreferredKeyIndex,
    useBrowser,
    setUseBrowser,
    useComputer,
    setUseComputer,
    allowMutations,
    setAllowMutations,
    input,
    setInput,
    textareaRef,
    mcp,
    streamingText,
    streamingTrace,
    workspacePhase,
    streamingPending,
    streamingMessage,
    sending,
    council,
    setCouncil,
    publicProviders,
    setPublicProviders,
    free,
    local,
    plainChat,
    openingChat,
    error,
    setError,
    abortRef,
    selectionRef,
    turnInFlight,
    bridgeModels,
    apiModels,
    configuredProviders,
    busyActionId,
    isEmpty,
    messageProps,
    handleNewChat,
    handleSelectChat,
    handleDeleteChat,
    handleSend,
    scrollRef,
    atBottom,
    setAtBottom,
    scrollToBottom,
    handlePaneScroll: (pane: HTMLDivElement) => setAtBottom(isNearBottom(pane)),
    insertFileMention: (path: string) => {
      const mention = /[\s"]/u.test(path) ? `@${JSON.stringify(path)}` : `@${path}`;
      setInput((prev) => (prev ? `${prev} ${mention} ` : `${mention} `));
      textareaRef.current?.focus();
    },
    pickPrompt: (prompt: string) => {
      setInput(prompt);
      textareaRef.current?.focus();
    },
    stopGeneration: () => abortRef.current?.abort(),
  };
}
