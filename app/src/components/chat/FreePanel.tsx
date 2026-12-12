import { useEffect, useState } from "react";
import { ChevronDown, RefreshCw, ShieldCheck, Users } from "lucide-react";
import { api } from "../../api";
import type { FreeStatus, PublicFreeProvider } from "../../types";

interface Props {
  t: Record<string, string>;
  sending: boolean;
  plainChat: boolean;
  council: boolean;
  setCouncil: (value: boolean) => void;
  publicProviders: PublicFreeProvider[];
  setPublicProviders: (providers: PublicFreeProvider[]) => void;
}

export function FreePanel({ t, sending, plainChat, council, setCouncil, publicProviders, setPublicProviders }: Props) {
  const [status, setStatus] = useState<FreeStatus>();
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    if (sending) return;
    let active = true;
    const load = async () => {
      setLoading(true);
      try {
        const data = await api.freeStatus();
        if (active) {
          setStatus(data);
          setFailed(false);
        }
      } catch {
        if (active) setFailed(true);
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 60_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [sending, refresh]);

  const quota = status?.quota;
  const local = status?.models.filter(m => m.available && m.id.startsWith("ollama/")).length ?? 0;
  const eligible = plainChat && !failed && status?.council_ready;
  useEffect(() => { if (!eligible) setCouncil(false); }, [eligible, setCouncil]);

  return (
    <aside className="shrink-0 border-b border-line bg-surface/60 px-3 py-1.5 text-xs text-fg-muted sm:px-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
          className="inline-flex items-center gap-1.5 py-1 font-medium text-accent">
          <ShieldCheck className="h-4 w-4" />{t.freeOnly}<ChevronDown className="h-3 w-3" />
        </button>
        {failed ? <span role="alert">{t.freeLoadError}</span> : !status ? "…" :
          !status.models.length ? <span>{t.freeSetup}</span> : <>
            <span>{status.models.filter(m => m.available).length} {t.freeAvailable}</span>
            {status.openrouter && <span className="inline-flex items-center gap-1.5">
              OpenRouter · {quota ? <>
                <bdi className="tabular text-fg">{quota.remaining}/{quota.limit}</bdi> {t.freeRemaining}
                <progress className="h-1 w-14 accent-current" value={quota.remaining} max={quota.limit || 1} />
              </> : t.freeUnknown}
            </span>}
            {local > 0 && <span dir="ltr">Ollama · {local}</span>}
          </>}
        <button type="button" onClick={() => setRefresh(v => v + 1)} disabled={loading || sending}
          aria-label={t.skillsRefresh} title={t.skillsRefresh} className="p-1 hover:text-fg">
          <RefreshCw className={loading && !sending ? "h-3 w-3 animate-spin" : "h-3 w-3"} />
        </button>
        <button type="button" disabled={sending} aria-expanded={open} onClick={() => setOpen(!open)}
          className={`ms-auto inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 ${council ? "border-accent text-accent" : "border-line hover:text-fg"}`}>
          <Users className="h-3.5 w-3.5" />{t.freeCouncil}{council && " ✓"}
        </button>
      </div>
      {open && <div className="max-h-[28vh] space-y-2 overflow-y-auto py-2">
        <p>{t.freeSources}</p>
        <fieldset disabled={!plainChat || sending || council} className="space-y-1 disabled:opacity-60">
          <legend className="font-medium text-fg">{t.freePublicTitle}</legend>
          <p>{plainChat && !council ? t.freePublicNotice : t.freePublicPlainOnly}</p>
          <div className="flex flex-wrap gap-x-4 gap-y-1">
            {([["kilo", "Kilo"], ["horde", "AI Horde"]] as const).map(([id, name]) => (
              <label key={id} className="flex items-center gap-1.5 text-fg">
                <input type="checkbox" checked={publicProviders.includes(id)}
                  onChange={(e) => setPublicProviders(e.target.checked ? [...publicProviders, id] : publicProviders.filter(p => p !== id))} />
                {name}
              </label>
            ))}
          </div>
        </fieldset>
        {eligible ? <label className="flex items-center gap-2 text-fg">
          <input type="checkbox" checked={council} disabled={sending} onChange={e => setCouncil(e.target.checked)} />
          {t.freeConsent}
        </label> : <p>{t.freeCouncilHelp}</p>}
        {status?.models.map(model => (
          <div key={model.id} className="flex items-center justify-between gap-2 border-t border-line pt-1.5">
            <bdi dir="ltr" className="truncate font-mono">{model.id}</bdi>
            <span className={model.available ? "shrink-0 text-accent" : "shrink-0 text-fg-muted"}>
              {model.available ? t.freeAvailable : t.freeWait} {model.cooldown > 0 && <bdi>{model.cooldown}s</bdi>}
            </span>
          </div>
        ))}
      </div>}
    </aside>
  );
}
