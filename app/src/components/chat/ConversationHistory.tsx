import { useMemo, useState } from "react";
import { PanelLeftClose, Search, SquarePen, Trash2 } from "lucide-react";
import type { ConversationSummary } from "../../types";
import { Button, IconButton } from "../ui";

interface ConversationHistoryProps {
  t: Record<string, string>;
  conversations: ConversationSummary[];
  activeId?: string;
  historyOpen: boolean;
  desktopHistoryOpen: boolean;
  sending: boolean;
  setHistoryOpen: (open: boolean) => void;
  setDesktopHistoryOpen: (open: boolean) => void;
  handleNewChat: () => void;
  handleSelectChat: (id: string) => Promise<void>;
  handleDeleteChat: (id: string) => Promise<void>;
  children: React.ReactNode;
}

export function ConversationHistory({
  t, conversations, activeId, historyOpen, desktopHistoryOpen, sending,
  setHistoryOpen, setDesktopHistoryOpen, handleNewChat, handleSelectChat, handleDeleteChat, children,
}: ConversationHistoryProps) {
  const [conversationQuery, setConversationQuery] = useState("");
  const groupedConversations = useMemo(() => {
    const q = conversationQuery.trim().toLowerCase();
    const list = conversations.filter((c) => c.title.toLowerCase().includes(q));
    const startOfToday = new Date();
    startOfToday.setHours(0, 0, 0, 0);
    const startOfYesterday = new Date(startOfToday.getTime() - 86_400_000);
    const groups: Array<{ label: string; items: ConversationSummary[] }> = [
      { label: t.chatToday, items: [] },
      { label: t.chatYesterday, items: [] },
      { label: t.chatEarlier, items: [] },
    ];
    for (const c of list) {
      const d = new Date(c.updated_at || c.created_at);
      const idx = d >= startOfToday ? 0 : d >= startOfYesterday ? 1 : 2;
      groups[idx].items.push(c);
    }
    return groups.filter((g) => g.items.length > 0);
  }, [conversations, conversationQuery, t]);

  return (
    <aside
      id="conversation-history"
      aria-label={t.chatHistory}
      className={`w-60 shrink-0 flex-col border-e border-line bg-surface ${
        historyOpen ? "fixed inset-y-0 start-0 z-50 flex w-[min(86vw,18rem)]" : "hidden"
      } lg:relative lg:z-auto ${desktopHistoryOpen ? "lg:flex" : "lg:hidden"}`}
    >
      <div className="space-y-3 p-3.5">
        <div className="flex items-center gap-1.5">
          <Button
            variant="primary"
            className="flex-1 justify-start"
            icon={<SquarePen className="h-4 w-4" />}
            onClick={handleNewChat}
            disabled={sending}
          >
            {t.newChat}
          </Button>
          <IconButton label={t.closeMenu} onClick={() => setHistoryOpen(false)} className="lg:hidden">
            <PanelLeftClose className="h-4 w-4 rtl:-scale-x-100" />
          </IconButton>
          <IconButton label={t.closeMenu} onClick={() => setDesktopHistoryOpen(false)} className="hidden lg:inline-flex">
            <PanelLeftClose className="h-4 w-4 rtl:-scale-x-100" />
          </IconButton>
        </div>
        <label className="flex h-9 items-center gap-2 rounded-lg border border-line bg-canvas px-2.5 text-fg-muted focus-within:border-line-strong">
          <Search className="h-3.5 w-3.5 shrink-0" />
          <input
            type="search"
            aria-label={t.chatSearchPlaceholder}
            value={conversationQuery}
            onChange={(event) => setConversationQuery(event.target.value)}
            placeholder={t.chatSearchPlaceholder}
            className="min-w-0 flex-1 bg-transparent text-xs text-fg placeholder:text-fg-subtle focus:outline-none"
          />
        </label>
      </div>

      <nav aria-label={t.chatHistory} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-2 pb-3">
        {groupedConversations.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-fg-muted">{conversationQuery ? t.noConversationsMatch : t.noRecentChats}</p>
        ) : (
          groupedConversations.map((group) => (
            <section key={group.label}>
              <h3 className="mb-1 px-2.5 text-[11px] font-medium text-fg-subtle">{group.label}</h3>
              <ul className="space-y-px">
                {group.items.map((conv) => {
                  const active = conv.id === activeId;
                  return (
                    <li
                      key={conv.id}
                      className={`group relative flex items-center rounded-md transition-colors ${
                        active ? "bg-surface-2 text-fg" : "text-fg-muted hover:bg-surface hover:text-fg"
                      }`}
                    >
                      <button
                        type="button"
                        aria-current={active ? "page" : undefined}
                        onClick={() => void handleSelectChat(conv.id)}
                        className="min-w-0 flex-1 truncate px-2.5 py-1.5 text-start text-[13px]"
                      >
                        {conv.title}
                      </button>
                      <button
                        type="button"
                        aria-label={`${t.deleteChat}: ${conv.title}`}
                        title={t.deleteChat}
                        onClick={() => void handleDeleteChat(conv.id)}
                        className="me-1 grid h-6 w-6 shrink-0 place-items-center rounded text-fg-subtle transition hover:bg-danger/10 hover:text-danger sm:opacity-0 sm:group-hover:opacity-100 sm:focus:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))
        )}
      </nav>

      {children}
    </aside>
  );
}
