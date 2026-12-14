import { useEffect, useRef } from "react";
import type { SkillMode } from "../../types";
import { modeLabel } from "../skillHelpers";

export interface SlashItem {
  name: string;
  title: string;
  description: string;
  hint: string;
  mode?: SkillMode | null;
  builtin: boolean;
}

export function SlashMenu({
  t,
  items,
  activeIndex,
  onHover,
  onPick,
}: {
  t: Record<string, string>;
  items: SlashItem[];
  activeIndex: number;
  onHover: (index: number) => void;
  onPick: (item: SlashItem) => void;
}) {
  const listRef = useRef<HTMLUListElement | null>(null);
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>(`[data-index="${activeIndex}"]`)?.scrollIntoView({ block: "nearest" });
  }, [activeIndex]);
  return (
    <div className="absolute inset-x-4 bottom-full z-20 mb-2 overflow-hidden rounded-xl border border-line-strong bg-surface shadow-xl shadow-black/30 sm:inset-x-6">
      <ul ref={listRef} role="listbox" aria-label="Slash commands" className="max-h-72 overflow-auto py-1">
        {items.map((item, index) => (
          <li
            key={item.name}
            data-index={index}
            role="option"
            aria-selected={index === activeIndex}
            onMouseEnter={() => onHover(index)}
            onMouseDown={(e) => {
              // Keep focus in the composer.
              e.preventDefault();
              onPick(item);
            }}
            className={`flex cursor-pointer items-start gap-3 px-3 py-2 ${index === activeIndex ? "bg-surface-2" : ""}`}
          >
            <code dir="ltr" className="mt-0.5 shrink-0 font-mono text-[13px] font-semibold text-fg">
              /{item.name}
            </code>
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-1.5 text-[12.5px] text-fg">
                {item.title !== item.name && item.title}
                {!item.builtin && <span className="text-[10.5px] text-fg-subtle">· {modeLabel(item.mode ?? null, t)}</span>}
                {item.hint && (
                  <span dir="auto" className="text-[11px] text-fg-subtle">
                    {item.hint}
                  </span>
                )}
              </span>
              <span className="line-clamp-1 text-[11.5px] text-fg-muted">{item.description}</span>
            </span>
          </li>
        ))}
      </ul>
      <div className="border-t border-line px-3 py-1.5 text-[10.5px] text-fg-subtle">{t.slashMenuHint}</div>
    </div>
  );
}
