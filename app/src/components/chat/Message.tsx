import { useEffect, useState } from "react";
import { Check, ChevronDown, Copy, Cpu, Sparkles, ThumbsDown, ThumbsUp, Wrench } from "lucide-react";
import { api } from "../../api";
import type { ChatMessage, WorkspaceAction } from "../../types";
import { Markdown } from "../Markdown";
import { Badge } from "../ui";
import { ActionCard } from "./ActionCard";

export function Message({
  message,
  t,
  actionsMap,
  actionsDisabled,
  resumedActions,
  onApprove,
  onReject,
  onStop,
  liveOutput,
  stoppingIds,
  onContinueWithResult,
  streaming = false,
}: {
  message: ChatMessage;
  t: Record<string, string>;
  actionsMap: Record<string, WorkspaceAction>;
  actionsDisabled: boolean;
  resumedActions: ReadonlySet<string | undefined>;
  onApprove: (action: WorkspaceAction) => void;
  onReject: (id: string) => void;
  onStop: (id: string) => void;
  liveOutput: Record<string, string>;
  stoppingIds: Record<string, boolean>;
  onContinueWithResult: (act: WorkspaceAction) => void;
  streaming?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [rating, setRating] = useState(message.meta?.rating ?? 0);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  async function rate(value: number) {
    setSaving(true);
    setFailed(false);
    try {
      const result = await api.rateAnswer(message.conversation_id, message.id, value === rating ? 0 : value);
      setRating(result.rating);
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  }
  const toolTrace = message.meta?.tool_trace ?? [];
  const rawActions = message.meta?.pending_actions ?? [];

  const copyMessage = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      // Clipboard access can be disabled by the host browser.
    }
  };

  if (message.role === "user") {
    const skillName = message.meta?.skill;
    return (
      <div className="flex flex-col items-end gap-1">
        {skillName && (
          <span className="inline-flex items-center gap-1 text-[11px] text-fg-subtle">
            <Sparkles className="h-3 w-3 text-accent" aria-hidden="true" />
            {t.skillUsedBadge}
            <code dir="ltr" className="font-mono">/{skillName}</code>
          </span>
        )}
        <div dir="auto" className="chat-user-bubble max-w-[90%] whitespace-pre-wrap break-words rounded-2xl px-4 py-3 text-[15px] leading-relaxed text-fg sm:max-w-[82%]">
          {message.content}
        </div>
      </div>
    );
  }

  const modelLabel = [message.provider, message.model_used].filter(Boolean).join(" / ");

  return (
    <article className="group min-w-0">
      <div className="mb-2.5 flex items-center gap-2.5">
        <div className="chat-welcome-icon grid h-8 w-8 shrink-0 place-items-center rounded-xl text-accent" aria-hidden="true">
          <Cpu className="h-4 w-4" />
        </div>
        <span className="text-[14px] font-semibold text-fg">SmartCore</span>
      </div>
      <div className="min-w-0 sm:ps-[42px]">
        {toolTrace.length > 0 && <ToolTrace t={t} steps={toolTrace} live={streaming} />}

        {message.content ? (
          <Markdown content={message.content} copyLabel={t.copy} copiedLabel={t.copied} />
        ) : streaming && rawActions.length === 0 ? (
          <div className="flex h-7 items-center gap-2 text-[13px] text-fg-subtle">
            <span className="flex gap-1">
              <span className="typing-dot" />
              <span className="typing-dot" />
              <span className="typing-dot" />
            </span>
            {toolTrace.length === 0 && t.thinkingLabel}
          </div>
        ) : null}
        {streaming && message.content && <span className="stream-caret" aria-hidden />}

        {rawActions.length > 0 && (
          <div className="mt-3 space-y-3">
            {rawActions.map((orig) => {
              const act = actionsMap[orig.id] ?? orig;
              return (
                <ActionCard
                  key={act.id}
                  act={act}
                  t={t}
                  busy={actionsDisabled}
                  resumed={resumedActions.has(act.id)}
                  onApprove={onApprove}
                  onReject={onReject}
                  onStop={onStop}
                  liveText={liveOutput[act.id]}
                  stopping={Boolean(stoppingIds[act.id])}
                  onContinueWithResult={onContinueWithResult}
                />
              );
            })}
          </div>
        )}

        {!streaming && (
          <div className="mt-3 flex min-h-8 flex-wrap items-center gap-x-2.5 gap-y-1 border-t border-line pt-2 text-xs text-fg-muted">
            <button
              type="button"
              aria-label={copied ? t.copied : t.copy}
              title={copied ? t.copied : t.copy}
              onClick={() => void copyMessage()}
              className="grid h-8 w-8 place-items-center rounded-lg border border-line bg-surface transition hover:bg-surface-2 hover:text-fg"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
            </button>
            {message.meta?.council ? (
              <details className="min-w-0">
                <summary className="cursor-pointer text-accent">{t.freeCouncil}</summary>
                {message.meta.council.map((name, i) => <div key={i} dir="ltr" className="break-all">{i + 1}. {name}</div>)}
              </details>
            ) : message.meta?.free_route && <>
              {[1, -1].map(value => (
                <button key={value} type="button" disabled={saving} onClick={() => void rate(value)}
                  aria-pressed={rating === value} aria-label={value > 0 ? t.freeHelpful : t.freeUnhelpful}
                  title={value > 0 ? t.freeHelpful : t.freeUnhelpful}
                  className="rounded-lg p-2 hover:bg-surface-2 aria-pressed:text-accent">
                  {value > 0 ? <ThumbsUp size={14} /> : <ThumbsDown size={14} />}
                </button>
              ))}
              {failed && <span role="alert">{t.freeRateError}</span>}
            </>}
            {modelLabel && (
              <span dir="ltr" className="font-mono">
                {modelLabel}
              </span>
            )}
            {message.is_fallback === 1 && (
              <Badge tone="warning" className="!py-0">
                {t.fallbackBadge}
              </Badge>
            )}
            {message.key_label &&
              message.key_label !== message.provider &&
              !(message.model_used || "").includes(message.key_label) && (
              <span dir="ltr" className="font-mono">
                {message.key_label}
              </span>
            )}
            {message.latency_ms > 0 && (
              <span className="tabular">{(message.latency_ms / 1000).toFixed(1)}s</span>
            )}
            {message.total_tokens > 0 && (
              <span className="tabular">{message.total_tokens.toLocaleString("en-US")} tok</span>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

function ToolTrace({
  t,
  steps,
  live,
}: {
  t: Record<string, string>;
  steps: Array<{ step: number; tool: string; summary: string }>;
  live: boolean;
}) {
  // Open while the agent is working; collapsed afterwards to keep focus on the answer.
  const [open, setOpen] = useState(live);
  useEffect(() => {
    if (live) setOpen(true);
  }, [live]);
  const last = steps[steps.length - 1];
  return (
    <div className="mb-3 rounded-lg border border-line bg-surface">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-start text-xs text-fg-muted hover:text-fg"
      >
        <Wrench className="h-3.5 w-3.5 shrink-0 text-fg-subtle" />
        <span className="tabular shrink-0">
          {steps.length} {t.stepsLabel}
        </span>
        {!open && last && <span className="min-w-0 truncate text-fg-subtle">· {last.summary}</span>}
        <ChevronDown className={`ms-auto h-3.5 w-3.5 shrink-0 text-fg-subtle transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <ol className="space-y-1.5 border-t border-line px-3 py-2.5">
          {steps.map((s, i) => (
            <li key={`${s.step}-${i}`} className="flex items-start gap-2 text-xs">
              <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${live && i === steps.length - 1 ? "animate-pulse bg-accent" : "bg-fg-subtle"}`} />
              <span className="shrink-0 font-mono text-[11px] text-fg-subtle" dir="ltr">
                {s.tool}
              </span>
              <span dir="auto" className="min-w-0 text-fg-muted">{s.summary}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
