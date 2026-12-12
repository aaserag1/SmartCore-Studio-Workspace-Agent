import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronRight,
  FileCode2,
  FolderOpen,
  Globe,
  Monitor,
  PanelLeft,
  Sparkles,
  Square,
  SquarePen,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  ChatMessage,
  ConversationDetail,
  ConversationSummary,
  KeyInventoryResponse,
  WorkspaceAction,
  WorkspaceFileReadResponse,
  WorkspaceRecentFolder,
  WorkspaceTreeResponse,
} from "../types";
import { ModelRouting } from "./chat/ModelRouting";
import { FreePanel } from "./chat/FreePanel";
import type { PublicFreeProvider } from "../types";
import { LocalModelPanel } from "./chat/LocalModelPanel";
import { Button, IconButton } from "./ui";
import { McpPicker } from "./chat/McpPicker";
import { Message } from "./chat/Message";
import { Modal } from "./chat/Modal";
import { SlashMenu, type SlashItem } from "./chat/SlashMenu";
import { ToolChip } from "./chat/ToolChip";
import { useMcpSelection } from "./chat/useMcpSelection";
import { ConversationHistory } from "./chat/ConversationHistory";
import { WorkspaceFolder } from "./chat/WorkspaceFolder";
import { useChatActions } from "./chat/useChatActions";
import { useSlashCommands } from "./chat/useSlashCommands";

interface ChatViewProps {
  t: Record<string, string>;
  initialConversationId?: string | null;
  workspacePickerRequest?: number;
  initialInput?: string;
  initialModel?: string;
  models: string[];
  keyInventory: KeyInventoryResponse | null;
  activeWorkspace: WorkspaceTreeResponse | null;
  recentWorkspaces: WorkspaceRecentFolder[];
  onAttachWorkspace: (path: string) => Promise<void>;
  onClearWorkspace: () => void;
  onStatsRefresh: () => void;
  onManageMcp?: () => void;
}

function isNearBottom(pane: HTMLDivElement): boolean {
  return pane.scrollHeight - pane.scrollTop - pane.clientHeight < 80;
}

export function ChatView({
  t,
  initialConversationId,
  workspacePickerRequest = 0,
  initialInput,
  initialModel,
  models,
  keyInventory,
  activeWorkspace,
  recentWorkspaces,
  onAttachWorkspace,
  onClearWorkspace,
  onStatsRefresh,
  onManageMcp,
}: ChatViewProps) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeChat, setActiveChat] = useState<ConversationDetail | null>(null);
  const [selectedModel, setSelectedModel] = useState<string>(
    () => {
      const catalog = keyInventory?.chat_models ?? [];
      if (initialModel) return initialModel;
      if (catalog.some(({ provider }) => provider === "gemini" || provider === "deepseek")) return "studio/auto";
      return catalog[0]?.id || models[0] || "smart-core";
    },
  );
  const [preferredProvider, setPreferredProvider] = useState<string>("");
  const [preferredKeyIndex, setPreferredKeyIndex] = useState<number | null>(null);
  const [useBrowser, setUseBrowser] = useState(false);
  const [useComputer, setUseComputer] = useState(false);
  const [allowMutations, setAllowMutations] = useState(true);
  const [showExplorer, setShowExplorer] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [desktopHistoryOpen, setDesktopHistoryOpen] = useState(true);
  const [routingOpen, setRoutingOpen] = useState(false);
  const [showPathModal, setShowPathModal] = useState(false);
  const [manualPath, setManualPath] = useState("");
  const [previewFile, setPreviewFile] = useState<WorkspaceFileReadResponse | null>(null);
  const [input, setInput] = useState(initialInput ?? "");
  const { mcpServers, activeMcp, mcpMenuOpen, setMcpMenuOpen, toggleMcpServer } = useMcpSelection();
  const [streamingText, setStreamingText] = useState("");
  const [streamingTrace, setStreamingTrace] = useState<Array<{ step: number; tool: string; summary: string }>>([]);
  const [workspacePhase, setWorkspacePhase] = useState<{ phase: string; step: number } | null>(null);
  const [streamingPending, setStreamingPending] = useState<WorkspaceAction[]>([]);
  const [streamMeta, setStreamMeta] = useState<Record<string, unknown> | null>(null);
  const [sending, setSending] = useState(false);
  const [council, setCouncil] = useState(false);
  const free = selectedModel === "smartcore-free";
  const [publicProviders, setPublicProviders] = useState<PublicFreeProvider[]>([]);
  const local = selectedModel === "studio/local/qwen3-1.7b";
  const plainChat = !useBrowser && !useComputer && !activeWorkspace && !activeMcp.length && !input.trimStart().startsWith("/");
  useEffect(() => setCouncil(false), [selectedModel, activeChat?.id, plainChat]);
  useEffect(() => setPublicProviders([]), [selectedModel, activeChat?.id, plainChat, council]);
  const [openingChat, setOpeningChat] = useState(initialConversationId !== null);
  const [error, setError] = useState<string | null>(null);
  const [atBottom, setAtBottom] = useState(true);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const selectionRef = useRef(0);
  const turnInFlight = useRef(false);

  const {
    loadActions, actionsMap, setActionsMap, approvalInFlight, busyActionId,
    liveOutput, stoppingIds, handleApproveAction, handleRejectAction, handleStopAction,
  } = useChatActions({
    t, activeChat, setActiveChat, setError, workspaceRoot: activeWorkspace?.root,
    onAttachWorkspace, onStatsRefresh, turnInFlight, selectionRef, handleSend,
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
        setSelectedModel(detail.model !== "smartcore-free" && !hasKeys && bridgeModel && !initialConversationId
          ? bridgeModel
          : detail.model || models[0] || "smart-core");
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

  useEffect(() => {
    if (workspacePickerRequest) setShowPathModal(true);
  }, [workspacePickerRequest]);

  const { slashOpen, slashItems, slashIndex, setSlashIndex, setSlashDismissed } =
    useSlashCommands(t, input, sending, activeWorkspace?.root);

  const pickSlash = (item: SlashItem) => {
    setInput(`/${item.name} `);
    setSlashDismissed(true);
    textareaRef.current?.focus();
  };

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

  useEffect(() => {
    if (!historyOpen) return;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setHistoryOpen(false);
    };
    window.addEventListener("keydown", onEscape);
    return () => window.removeEventListener("keydown", onEscape);
  }, [historyOpen]);

  useEffect(() => {
    if (!showPathModal && !previewFile && !routingOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setShowPathModal(false);
        setPreviewFile(null);
        setRoutingOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [showPathModal, previewFile, routingOpen]);

  const handleNewChat = () => {
    if (sending) return;
    selectionRef.current += 1;
    setOpeningChat(false);
    setError(null);
    setActiveChat(null);
    setActionsMap({});
    setInput("");
    setHistoryOpen(false);
    textareaRef.current?.focus();
  };

  const handleSelectChat = async (id: string) => {
    if (sending) return;
    const selection = ++selectionRef.current;
    setError(null);
    setHistoryOpen(false);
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
          const nextDetail = await api.getChat(remaining[0].id);
          setActiveChat(nextDetail);
          void loadActions(nextDetail.id);
        } else {
          setActiveChat(null);
          setActionsMap({});
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : t.failedToSend);
    }
  };

  const handlePickFolder = async () => {
    setError(null);
    if (window.smartcoreDesktop?.selectFolder) {
      const picked = await window.smartcoreDesktop.selectFolder();
      if (picked) {
        try {
          await onAttachWorkspace(picked);
          setShowExplorer(true);
        } catch (err) {
          setError(err instanceof Error ? err.message : t.couldNotOpenFolder);
        }
      }
      return;
    }
    setManualPath(activeWorkspace?.root || recentWorkspaces[0]?.path || "");
    setShowPathModal(true);
  };

  const handleAttachManual = async (pathToOpen: string) => {
    setError(null);
    try {
      await onAttachWorkspace(pathToOpen);
      setShowPathModal(false);
      setShowExplorer(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : t.invalidFolderPath);
    }
  };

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

  async function handleSend(resume?: WorkspaceAction, autoContinue = false): Promise<void> {
    const text = resume
      ? autoContinue
        ? `${t.autoContinueLabel} ${resume.tool} (${resume.status})`
        : `${t.continueWithResultBtn} · ${resume.tool}`
      : input.trim();
    if (turnInFlight.current || openingChat || !text) return;
    if (resume ? activeChat?.id !== resume.conversation_id : approvalInFlight.current) return;
    turnInFlight.current = true;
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

    try {
      let targetId = activeChat?.id;
      if (!targetId) {
        const created = await api.createChat(t.newChat, selectedModel);
        const detail = await api.getChat(created.id);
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
          mcp_servers: activeMcp.length ? activeMcp : undefined,
        },
        (ev) => {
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
        controller.signal
      );

      const refreshed = await api.getChat(targetId);
      setActiveChat(refreshed);
      await loadActions(targetId);
      const listRes = await api.listChats();
      setConversations(listRes.conversations);
      onStatsRefresh();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setError(t.generationStopped);
        if (activeChat?.id) {
          void api.getChat(activeChat.id).then(setActiveChat).catch(() => undefined);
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

  const continueWithResult = (act: WorkspaceAction) => {
    void handleSend(act);
  };

  const isEmpty =
    !activeChat || (activeChat.messages.length === 0 && !sending && !streamingText && streamingTrace.length === 0);
  const showStreaming = sending && activeChat;
  const resumedActions = new Set(activeChat?.messages
    .filter((message) => message.role === "assistant" && message.meta?.resumed_action_id)
    .map((message) => message.meta?.resumed_action_id));

  const messageProps = {
    t, actionsMap, resumedActions, liveOutput, stoppingIds,
    actionsDisabled: sending || Boolean(busyActionId),
    onApprove: handleApproveAction,
    onReject: handleRejectAction,
    onStop: handleStopAction,
    onContinueWithResult: continueWithResult,
  };

  return (
    <div className="relative -mx-4 -my-6 flex h-[calc(100dvh-52px)] min-h-[440px] sm:-mx-6 lg:-mx-8">
      {historyOpen && (
        <button
          type="button"
          aria-label={t.closeMenu}
          onClick={() => setHistoryOpen(false)}
          className="fixed inset-0 z-40 bg-black/60 lg:hidden"
        />
      )}

      <ConversationHistory
        t={t}
        conversations={conversations}
        activeId={activeChat?.id}
        historyOpen={historyOpen}
        desktopHistoryOpen={desktopHistoryOpen}
        sending={sending}
        setHistoryOpen={setHistoryOpen}
        setDesktopHistoryOpen={setDesktopHistoryOpen}
        handleNewChat={handleNewChat}
        handleSelectChat={handleSelectChat}
        handleDeleteChat={handleDeleteChat}
      >
        <WorkspaceFolder
          t={t}
          activeWorkspace={activeWorkspace}
          allowMutations={allowMutations}
          setAllowMutations={setAllowMutations}
          showExplorer={showExplorer}
          setShowExplorer={setShowExplorer}
          handlePickFolder={handlePickFolder}
          onClearWorkspace={onClearWorkspace}
          onInsertFile={(path) => {
            const mention = /[\s"]/u.test(path) ? `@${JSON.stringify(path)}` : `@${path}`;
            setInput((prev) => (prev ? `${prev} ${mention} ` : `${mention} `));
            textareaRef.current?.focus();
          }}
          setPreviewFile={setPreviewFile}
          setError={setError}
        />
      </ConversationHistory>

      {/* ── Conversation ──────────────────────────────────────────────── */}
      <section className="relative flex min-w-0 flex-1 flex-col bg-canvas">
        <header className="flex h-13 shrink-0 items-center gap-1.5 border-b border-line px-2.5 sm:gap-2.5 sm:px-5">
          <IconButton label={t.chatHistory} aria-expanded={historyOpen} aria-controls="conversation-history" onClick={() => setHistoryOpen(true)} className="shrink-0 lg:hidden">
            <PanelLeft className="h-4 w-4 rtl:-scale-x-100" />
          </IconButton>
          {!desktopHistoryOpen && (
            <IconButton label={t.chatHistory} aria-expanded={desktopHistoryOpen} aria-controls="conversation-history" onClick={() => setDesktopHistoryOpen(true)} className="hidden shrink-0 lg:inline-flex">
              <PanelLeft className="h-4 w-4 rtl:-scale-x-100" />
            </IconButton>
          )}
          <IconButton label={t.newChat} onClick={handleNewChat} disabled={sending} className={`shrink-0 ${desktopHistoryOpen ? "lg:hidden" : ""}`}>
            <SquarePen className="h-4 w-4" />
          </IconButton>
          <h2 className="min-w-0 flex-1 truncate text-[14px] font-semibold text-fg"><bdi>{activeChat?.title || t.newChat}</bdi></h2>

          <ModelRouting
            t={t}
            bridgeModels={bridgeModels}
            apiModels={apiModels}
            studioModels={keyInventory?.chat_models ?? []}
            configuredProviders={configuredProviders}
            selectedModel={selectedModel}
            setSelectedModel={setSelectedModel}
            routingOpen={routingOpen}
            setRoutingOpen={setRoutingOpen}
            preferredProvider={preferredProvider}
            setPreferredProvider={setPreferredProvider}
            preferredKeyIndex={preferredKeyIndex}
            setPreferredKeyIndex={setPreferredKeyIndex}
          />
        </header>

        {free && <FreePanel t={t} sending={sending} plainChat={plainChat} council={council} setCouncil={setCouncil}
          publicProviders={publicProviders} setPublicProviders={setPublicProviders} />}
        {(local || free) && <LocalModelPanel t={t} onUse={free ? () => setSelectedModel("studio/local/qwen3-1.7b") : undefined} />}

        {/* Messages */}
        <div
          ref={scrollRef}
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          onScroll={(e) => setAtBottom(isNearBottom(e.currentTarget))}
          className={`min-h-0 overflow-y-auto ${isEmpty && !openingChat ? "mt-auto" : "flex-1"}`}
        >
          {openingChat ? (
            <div role="status" className="px-6 py-10 text-center text-sm text-fg-muted">{t.loadingStudio}</div>
          ) : isEmpty ? (
            <div className="mx-auto max-w-3xl px-4 pb-5 pt-8 sm:px-6 sm:pb-7">
              <div className="chat-welcome-icon mb-4 grid h-11 w-11 place-items-center rounded-2xl text-accent">
                <Sparkles className="h-5 w-5" />
              </div>
              <h3 className="text-[1.85rem] font-semibold leading-tight text-fg sm:text-4xl">{t.chatWelcome}</h3>
              <p className="mt-2 max-w-md text-sm leading-relaxed text-fg-muted">{t.chatWelcomeHint}</p>
              <div className="mt-5 grid gap-2 sm:grid-cols-3">
                {[t.starterExplain, t.starterSummarize, t.starterPlan].map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => {
                      setInput(prompt);
                      textareaRef.current?.focus();
                    }}
                    className="flex items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3 py-2.5 text-start text-[13px] leading-snug text-fg-muted transition-colors hover:border-line-strong hover:bg-surface-2 hover:text-fg"
                  >
                    <span>{prompt}</span>
                    <ChevronRight aria-hidden="true" className="h-4 w-4 shrink-0 text-fg-subtle rtl:rotate-180" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-8 px-4 py-7 sm:px-6 sm:py-9">
              {activeChat?.messages.map((msg) => (
                <Message key={msg.id} message={msg} {...messageProps} />
              ))}
              {showStreaming && (
                <>
                {workspacePhase && !streamingText && (
                  <p role="status" className="mb-2 text-xs text-fg-muted">
                    {t[`workspacePhase_${workspacePhase.phase}`]}
                    {workspacePhase.step > 0 && <bdi> · {workspacePhase.step}</bdi>}
                  </p>
                )}
                <Message
                  streaming
                  message={{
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
                  }}
                  {...messageProps}
                />
                </>
              )}
            </div>
          )}
        </div>

        <div className={`relative shrink-0 px-4 pb-4 sm:px-6 ${isEmpty && !openingChat ? "mb-auto" : "pt-2"}`}>
          {!atBottom && !isEmpty && !openingChat && (
            <button
              type="button"
              onClick={() => {
                setAtBottom(true);
                scrollToBottom();
              }}
              aria-label={t.jumpToLatest}
              title={t.jumpToLatest}
              className="absolute -top-10 left-1/2 z-10 grid h-9 w-9 -translate-x-1/2 place-items-center rounded-full border border-line-strong bg-surface-2 text-fg-muted shadow-lg shadow-black/40 hover:text-fg"
            >
              <ArrowDown className="h-4 w-4" />
            </button>
          )}
          <div className="mx-auto max-w-3xl">
            {error && (
              <div role="alert" className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-danger/25 bg-danger/10 px-3 py-2 text-xs text-danger">
                <span className="min-w-0 break-words">{error}</span>
                <div className="flex items-center gap-1">
                  {!local && bridgeModels.length > 0 && !selectedModel.startsWith("bridge/") && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        setSelectedModel(bridgeModels[0]);
                        setError(null);
                      }}
                    >
                      {t.useBridgeModel} ({bridgeModels[0]})
                    </Button>
                  )}
                  <IconButton label={t.closeMenu} onClick={() => setError(null)} className="h-6 w-6 text-danger">
                    <X className="h-3.5 w-3.5" />
                  </IconButton>
                </div>
              </div>
            )}

            {slashOpen && (
              <SlashMenu
                t={t}
                items={slashItems}
                activeIndex={Math.min(slashIndex, slashItems.length - 1)}
                onHover={setSlashIndex}
                onPick={pickSlash}
              />
            )}
            <div className="chat-composer rounded-2xl border border-line-strong bg-surface shadow-lg shadow-black/25 transition-colors">
              <textarea
                ref={textareaRef}
                rows={1}
                aria-label={t.chatPlaceholder}
                dir={input.trim() ? "auto" : undefined}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (slashOpen && !e.nativeEvent.isComposing) {
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      const step = e.key === "ArrowDown" ? 1 : -1;
                      setSlashIndex((i) => (i + step + slashItems.length) % slashItems.length);
                      return;
                    }
                    if ((e.key === "Enter" && !e.shiftKey) || e.key === "Tab") {
                      e.preventDefault();
                      pickSlash(slashItems[Math.min(slashIndex, slashItems.length - 1)]);
                      return;
                    }
                    if (e.key === "Escape") {
                      e.preventDefault();
                      setSlashDismissed(true);
                      return;
                    }
                  }
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    void handleSend();
                  }
                }}
                placeholder={activeWorkspace ? `${t.chatPlaceholder}  @file` : t.chatPlaceholder}
                className="block max-h-56 min-h-[60px] w-full resize-none bg-transparent px-4 pb-2 pt-4 text-[15px] leading-relaxed text-fg placeholder:text-fg-muted focus:outline-none"
              />
              <div className="flex items-center gap-1 border-t border-line px-2 py-2 sm:gap-1.5 sm:px-2.5">
                <ToolChip
                  active={Boolean(activeWorkspace)}
                  icon={<FolderOpen className="h-3.5 w-3.5" />}
                  label={activeWorkspace ? activeWorkspace.name : t.workspaceFolder}
                  text={activeWorkspace?.name ?? t.chatProject}
                  onClick={() => void handlePickFolder()}
                />
                <ToolChip
                  active={useComputer}
                  icon={<Monitor className="h-3.5 w-3.5" />}
                  label={t.useComputerTool}
                  text={t.chatComputer}
                  onClick={() => {
                    setUseComputer((v) => !v);
                    if (!useComputer) setUseBrowser(false);
                  }}
                  pressed
                />
                <ToolChip
                  active={useBrowser}
                  icon={<Globe className="h-3.5 w-3.5" />}
                  label={t.useBrowserTool}
                  text={t.chatWeb}
                  onClick={() => {
                    setUseBrowser((v) => !v);
                    if (!useBrowser) setUseComputer(false);
                  }}
                  pressed
                />
                <McpPicker
                  t={t}
                  servers={mcpServers}
                  selected={activeMcp}
                  open={mcpMenuOpen}
                  onOpenChange={setMcpMenuOpen}
                  onToggle={toggleMcpServer}
                  onManage={onManageMcp}
                />
                {sending ? (
                  <button
                    type="button"
                    aria-label={t.stopGeneration}
                    title={t.stopGeneration}
                    onClick={() => abortRef.current?.abort()}
                    className="ms-auto grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-fg text-canvas transition-opacity hover:opacity-85"
                  >
                    <Square className="h-3 w-3 fill-current" />
                  </button>
                ) : (
                  <button
                    type="button"
                    aria-label={t.send}
                    title={t.send}
                    disabled={!input.trim() || openingChat || Boolean(busyActionId)}
                    onClick={() => void handleSend()}
                    className="ms-auto grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-accent text-accent-fg transition-colors hover:bg-accent-hover disabled:bg-surface-3 disabled:text-fg-subtle"
                  >
                    <ArrowUp className="h-4 w-4" />
                  </button>
                )}
              </div>
            </div>
            <p className="mt-2 hidden text-center text-xs text-fg-muted sm:block">{t.composerHint}</p>
          </div>
        </div>
      </section>

      {/* Folder path dialog (browser fallback when there is no native picker) */}
      {showPathModal && (
        <Modal onClose={() => setShowPathModal(false)} labelledBy="workspace-path-dialog-title" t={t}>
          <h3 id="workspace-path-dialog-title" className="mb-4 text-sm font-semibold text-fg">
            {t.selectFolder}
          </h3>
          <div className="flex gap-2">
            <input
              dir="ltr"
              autoFocus
              value={manualPath}
              onChange={(e) => setManualPath(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && void handleAttachManual(manualPath)}
              placeholder={t.workspacePathPlaceholder}
              className="h-9 flex-1 rounded-lg border border-line-strong bg-canvas px-3 font-mono text-xs text-fg placeholder:text-fg-subtle focus:outline-none"
            />
            <Button variant="primary" onClick={() => void handleAttachManual(manualPath)}>
              {t.open}
            </Button>
          </div>
          {recentWorkspaces.length > 0 && (
            <div className="mt-4 space-y-1">
              <div className="mb-1.5 text-[11px] text-fg-subtle">{t.recentFolders}</div>
              {recentWorkspaces.map((w) => (
                <button
                  key={w.path}
                  type="button"
                  onClick={() => void handleAttachManual(w.path)}
                  className="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-start hover:bg-surface-2"
                >
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
                  <span className="truncate text-[13px] text-fg">{w.name}</span>
                  <span dir="ltr" className="ms-auto truncate font-mono text-[10px] text-fg-subtle">
                    {w.path}
                  </span>
                </button>
              ))}
            </div>
          )}
        </Modal>
      )}

      {previewFile && (
        <Modal onClose={() => setPreviewFile(null)} label={previewFile.path} wide t={t}>
          <div className="mb-3 flex items-center gap-2">
            <FileCode2 className="h-4 w-4 text-fg-subtle" />
            <code dir="ltr" className="truncate text-xs font-medium text-fg">
              {previewFile.path}
            </code>
            <span className="tabular text-[11px] text-fg-subtle">{previewFile.total_lines} lines</span>
          </div>
          <pre dir="ltr" className="max-h-[65vh] overflow-auto rounded-lg border border-line bg-canvas p-3 font-mono text-xs leading-relaxed text-fg-muted">
            {previewFile.content}
          </pre>
        </Modal>
      )}
    </div>
  );
}
