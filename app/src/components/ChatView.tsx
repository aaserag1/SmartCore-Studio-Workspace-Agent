import { useState, type KeyboardEvent } from "react";
import { ArrowDown, ArrowUp, FolderOpen, Globe, Monitor, PanelLeft, Square, SquarePen, X } from "lucide-react";
import type { KeyInventoryResponse, WorkspaceRecentFolder, WorkspaceTreeResponse } from "../types";
import { ChatWelcome } from "./chat/ChatWelcome";
import { ConversationHistory } from "./chat/ConversationHistory";
import { FreePanel } from "./chat/FreePanel";
import { LocalModelPanel } from "./chat/LocalModelPanel";
import { McpPicker } from "./chat/McpPicker";
import { Message } from "./chat/Message";
import { ModelRouting } from "./chat/ModelRouting";
import { SlashMenu, type SlashItem } from "./chat/SlashMenu";
import { ToolChip } from "./chat/ToolChip";
import { WorkspaceFolder } from "./chat/WorkspaceFolder";
import { WorkspaceModals, useWorkspaceModals } from "./chat/WorkspaceModals";
import { useChatSession } from "./chat/useChatSession";
import { useSlashCommands } from "./chat/useSlashCommands";
import { Button, IconButton } from "./ui";
import { useEscapeLayer } from "./useEscapeLayer";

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
  const [showExplorer, setShowExplorer] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [desktopHistoryOpen, setDesktopHistoryOpen] = useState(true);
  const [routingOpen, setRoutingOpen] = useState(false);

  const session = useChatSession({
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
    onResetUiOnNewChat: () => setHistoryOpen(false),
    onBeforeSelectChat: () => setHistoryOpen(false),
  });

  const workspaceModals = useWorkspaceModals({
    t,
    activeWorkspace,
    recentWorkspaces,
    workspacePickerRequest,
    onAttachWorkspace,
    onAttached: () => setShowExplorer(true),
    setError: session.setError,
  });

  const { slashOpen, slashItems, slashIndex, setSlashIndex, setSlashDismissed } = useSlashCommands(
    t,
    session.input,
    session.sending,
    activeWorkspace?.root,
  );

  const pickSlash = (item: SlashItem) => {
    session.setInput(`/${item.name} `);
    setSlashDismissed(true);
    session.textareaRef.current?.focus();
  };

  useEscapeLayer(historyOpen, () => setHistoryOpen(false));
  useEscapeLayer(routingOpen, () => setRoutingOpen(false));

  const handleComposerKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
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
      void session.handleSend();
    }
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
        conversations={session.conversations}
        activeId={session.activeChat?.id}
        historyOpen={historyOpen}
        desktopHistoryOpen={desktopHistoryOpen}
        sending={session.sending}
        setHistoryOpen={setHistoryOpen}
        setDesktopHistoryOpen={setDesktopHistoryOpen}
        handleNewChat={session.handleNewChat}
        handleSelectChat={session.handleSelectChat}
        handleDeleteChat={session.handleDeleteChat}
      >
        <WorkspaceFolder
          t={t}
          activeWorkspace={activeWorkspace}
          allowMutations={session.allowMutations}
          setAllowMutations={session.setAllowMutations}
          showExplorer={showExplorer}
          setShowExplorer={setShowExplorer}
          handlePickFolder={workspaceModals.handlePickFolder}
          onClearWorkspace={onClearWorkspace}
          onInsertFile={session.insertFileMention}
          setPreviewFile={workspaceModals.setPreviewFile}
          setError={session.setError}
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
          <IconButton label={t.newChat} onClick={session.handleNewChat} disabled={session.sending} className={`shrink-0 ${desktopHistoryOpen ? "lg:hidden" : ""}`}>
            <SquarePen className="h-4 w-4" />
          </IconButton>
          <h2 className="min-w-0 flex-1 truncate text-[14px] font-semibold text-fg"><bdi>{session.activeChat?.title || t.newChat}</bdi></h2>

          <ModelRouting
            t={t}
            bridgeModels={session.bridgeModels}
            apiModels={session.apiModels}
            studioModels={keyInventory?.chat_models ?? []}
            configuredProviders={session.configuredProviders}
            selectedModel={session.selectedModel}
            setSelectedModel={session.setSelectedModel}
            routingOpen={routingOpen}
            setRoutingOpen={setRoutingOpen}
            preferredProvider={session.preferredProvider}
            setPreferredProvider={session.setPreferredProvider}
            preferredKeyIndex={session.preferredKeyIndex}
            setPreferredKeyIndex={session.setPreferredKeyIndex}
          />
        </header>

        {session.free && (
          <FreePanel
            t={t}
            sending={session.sending}
            plainChat={session.plainChat}
            council={session.council}
            setCouncil={session.setCouncil}
            publicProviders={session.publicProviders}
            setPublicProviders={session.setPublicProviders}
          />
        )}
        {(session.local || session.free) && (
          <LocalModelPanel t={t} onUse={session.free ? () => session.setSelectedModel("studio/local/qwen3-1.7b") : undefined} />
        )}

        {/* Messages */}
        <div
          ref={session.scrollRef}
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          onScroll={(e) => session.handlePaneScroll(e.currentTarget)}
          className={`min-h-0 overflow-y-auto ${session.isEmpty && !session.openingChat ? "mt-auto" : "flex-1"}`}
        >
          {session.openingChat ? (
            <div role="status" className="px-6 py-10 text-center text-sm text-fg-muted">{t.loadingStudio}</div>
          ) : session.isEmpty ? (
            <ChatWelcome t={t} onPickPrompt={session.pickPrompt} />
          ) : (
            <div className="mx-auto max-w-3xl space-y-8 px-4 py-7 sm:px-6 sm:py-9">
              {session.activeChat?.messages.map((msg) => (
                <Message key={msg.id} message={msg} {...session.messageProps} />
              ))}
              {session.streamingMessage && (
                <>
                  {session.workspacePhase && !session.streamingText && (
                    <p role="status" className="mb-2 text-xs text-fg-muted">
                      {t[`workspacePhase_${session.workspacePhase.phase}`]}
                      {session.workspacePhase.step > 0 && <bdi> · {session.workspacePhase.step}</bdi>}
                    </p>
                  )}
                  <Message streaming message={session.streamingMessage} {...session.messageProps} />
                </>
              )}
            </div>
          )}
        </div>

        <div className={`relative shrink-0 px-4 pb-4 sm:px-6 ${session.isEmpty && !session.openingChat ? "mb-auto" : "pt-2"}`}>
          <div className="relative mx-auto max-w-3xl">
            {!slashOpen && !session.atBottom && !session.isEmpty && !session.openingChat && (
              <div className="pointer-events-none absolute inset-x-0 bottom-full z-10 mb-2 flex justify-center">
                <button
                  type="button"
                  onClick={() => {
                    session.setAtBottom(true);
                    session.scrollToBottom(false);
                  }}
                  aria-label={t.jumpToLatest}
                  title={t.jumpToLatest}
                  className="pointer-events-auto grid h-9 w-9 place-items-center rounded-full border border-line-strong bg-surface-2 text-fg-muted shadow-lg shadow-black/40 hover:text-fg"
                >
                  <ArrowDown className="h-4 w-4" />
                </button>
              </div>
            )}
            {session.error && (
              <div role="alert" className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-danger/25 bg-danger/10 px-3 py-2 text-xs text-danger">
                <span className="min-w-0 break-words">{session.error}</span>
                <div className="flex items-center gap-1">
                  {!session.local && session.bridgeModels.length > 0 && !session.selectedModel.startsWith("bridge/") && (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        session.setSelectedModel(session.bridgeModels[0]);
                        session.setError(null);
                      }}
                    >
                      {t.useBridgeModel} ({session.bridgeModels[0]})
                    </Button>
                  )}
                  <IconButton label={t.closeMenu} onClick={() => session.setError(null)} className="h-6 w-6 text-danger">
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
                ref={session.textareaRef}
                rows={1}
                aria-label={t.chatPlaceholder}
                dir={session.input.trim() ? "auto" : undefined}
                value={session.input}
                onChange={(e) => session.setInput(e.target.value)}
                onKeyDown={handleComposerKeyDown}
                placeholder={activeWorkspace ? `${t.chatPlaceholder}  @file` : t.chatPlaceholder}
                className="block max-h-56 min-h-[60px] w-full resize-none bg-transparent px-4 pb-2 pt-4 text-[15px] leading-relaxed text-fg placeholder:text-fg-muted focus:outline-none"
              />
              <div className="flex items-center gap-1 border-t border-line px-2 py-2 sm:gap-1.5 sm:px-2.5">
                <ToolChip
                  active={Boolean(activeWorkspace)}
                  icon={<FolderOpen className="h-3.5 w-3.5" />}
                  label={activeWorkspace ? activeWorkspace.name : t.workspaceFolder}
                  text={activeWorkspace?.name ?? t.chatProject}
                  onClick={() => void workspaceModals.handlePickFolder()}
                />
                <ToolChip
                  active={session.useComputer}
                  icon={<Monitor className="h-3.5 w-3.5" />}
                  label={t.useComputerTool}
                  text={t.chatComputer}
                  onClick={() => session.setUseComputer((v) => !v)}
                  pressed
                />
                <ToolChip
                  active={session.useBrowser}
                  icon={<Globe className="h-3.5 w-3.5" />}
                  label={t.useBrowserTool}
                  text={t.chatWeb}
                  onClick={() => session.setUseBrowser((v) => !v)}
                  pressed
                />
                <McpPicker
                  t={t}
                  servers={session.mcp.mcpServers}
                  selected={session.mcp.activeMcp}
                  open={session.mcp.mcpMenuOpen}
                  onOpenChange={session.mcp.setMcpMenuOpen}
                  onToggle={session.mcp.toggleMcpServer}
                  onManage={onManageMcp}
                />
                {session.sending ? (
                  <button
                    type="button"
                    aria-label={t.stopGeneration}
                    title={t.stopGeneration}
                    onClick={session.stopGeneration}
                    className="ms-auto grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-fg text-canvas transition-opacity hover:opacity-85"
                  >
                    <Square className="h-3 w-3 fill-current" />
                  </button>
                ) : (
                  <button
                    type="button"
                    aria-label={t.send}
                    title={t.send}
                    disabled={!session.input.trim() || session.openingChat || Boolean(session.busyActionId)}
                    onClick={() => void session.handleSend()}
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

      <WorkspaceModals {...workspaceModals.modalProps} />
    </div>
  );
}
