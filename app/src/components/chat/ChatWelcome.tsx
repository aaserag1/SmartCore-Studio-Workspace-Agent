import { ChevronRight, Sparkles } from "lucide-react";

interface ChatWelcomeProps {
  t: Record<string, string>;
  onPickPrompt: (prompt: string) => void;
}

export function ChatWelcome({ t, onPickPrompt }: ChatWelcomeProps) {
  return (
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
            onClick={() => onPickPrompt(prompt)}
            className="flex items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3 py-2.5 text-start text-[13px] leading-snug text-fg-muted transition-colors hover:border-line-strong hover:bg-surface-2 hover:text-fg"
          >
            <span>{prompt}</span>
            <ChevronRight aria-hidden="true" className="h-4 w-4 shrink-0 text-fg-subtle rtl:rotate-180" />
          </button>
        ))}
      </div>
    </div>
  );
}
