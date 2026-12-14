import { useState } from "react";
import { FolderOpen, Puzzle, Search } from "lucide-react";
import type { TabId } from "../../types";
import { useEscapeLayer } from "../useEscapeLayer";
import type { StudioNavItem } from "./useStudioController";

interface CommandPaletteProps {
  open: boolean;
  t: Record<string, string>;
  navItems: StudioNavItem[];
  onClose: () => void;
  onNavigate: (next: TabId) => void;
  onOpenFolder: () => void;
  onOpenQuickAddon: () => void;
}

export function CommandPalette({
  open,
  t,
  navItems,
  onClose,
  onNavigate,
  onOpenFolder,
  onOpenQuickAddon,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const closePalette = () => {
    setQuery("");
    onClose();
  };
  useEscapeLayer(open, closePalette);

  if (!open) return null;

  const normalizedQuery = query.toLowerCase();
  const matchingItems = navItems.filter(
    (item) => item.label.toLowerCase().includes(normalizedQuery) || item.id.includes(normalizedQuery),
  );

  return (
    <div className="fixed inset-0 z-[60] flex items-start justify-center overflow-y-auto bg-black/60 px-4 pb-8 pt-[12vh]">
      <button
        type="button"
        tabIndex={-1}
        aria-label={t.closeMenu}
        onClick={closePalette}
        className="absolute inset-0 cursor-default"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={t.commandPaletteBtn}
        onClick={(e) => e.stopPropagation()}
        className="relative z-10 w-full max-w-xl overflow-hidden rounded-xl border border-line-strong bg-surface shadow-2xl shadow-black/60"
      >
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
          <Search className="h-4 w-4 text-fg-subtle" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={t.palettePlaceholder}
            aria-label={t.palettePlaceholder}
            className="flex-1 bg-transparent text-sm text-fg placeholder:text-fg-subtle focus:outline-none"
          />
          <kbd className="rounded border border-line px-1.5 text-[10px] text-fg-subtle">Esc</kbd>
        </div>
        <div className="max-h-80 space-y-px overflow-y-auto p-1.5 text-[13px]">
          {matchingItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  onNavigate(item.id);
                  closePalette();
                }}
                className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4 text-fg-subtle" />
                  <span>{item.label}</span>
                </span>
                <span className="font-mono text-[10px] text-fg-subtle">{item.id}</span>
              </button>
            );
          })}
          <div className="mx-2 my-1 border-t border-line" />
          <button
            type="button"
            onClick={() => {
              closePalette();
              onOpenFolder();
            }}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
          >
            <FolderOpen className="h-4 w-4 text-fg-subtle" />
            <span>{t.openFolderChat}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              closePalette();
              onOpenQuickAddon();
            }}
            className="flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
          >
            <Puzzle className="h-4 w-4 text-fg-subtle" />
            <span>{t.quickExtensionTitle}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
