import { useEffect, useState } from "react";
import { Cpu, Download } from "lucide-react";
import { api } from "../../api";
import type { LocalModelStatus } from "../../types";

export function LocalModelPanel({ t, onUse }: {
  t: Record<string, string>;
  onUse?: () => void;
}) {
  const [status, setStatus] = useState<LocalModelStatus>();
  const [requesting, setRequesting] = useState(false);
  const [failed, setFailed] = useState(false);

  const working = status?.working;
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const refresh = async () => {
      try {
        const next = await api.localModel();
        if (active) { setStatus(next); setFailed(false); }
      } catch {
        if (active) setFailed(true);
      } finally {
        if (active) timer = window.setTimeout(refresh, working ? 1000 : 5000);
      }
    };
    void refresh();
    return () => { active = false; window.clearTimeout(timer); };
  }, [working]);

  const install = async () => {
    setRequesting(true);
    try {
      setStatus(await api.installLocalModel());
      setFailed(false);
    } catch {
      setFailed(true);
    } finally {
      setRequesting(false);
    }
  };

  const progress = status?.size ? Math.min(100, Math.floor(100 * status.bytes / status.size)) : 0;
  return (
    <aside className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line bg-surface/60 px-3 py-2 text-xs sm:px-5">
      <Cpu className="h-4 w-4 text-accent" aria-hidden />
      <span className="font-medium text-fg">{t.localTitle}</span>
      <bdi className="text-fg-muted">Qwen3 1.7B</bdi>
      <div role="status" className="text-fg-muted">
        {failed ? t.localError : status?.error ? t["localError_" + status.error] :
          !status ? t.loadingStudio : status.working ? t.localTransfer + " " + progress + "%" :
          status.ready ? t.localReady : status.available ? t.localSetup : t.localUnavailable}
      </div>
      {status?.working && <progress aria-label={t.localTransfer} value={progress} max={100} />}
      {status?.ready && onUse && <button type="button" className="ms-auto text-accent hover:underline" onClick={onUse}>{t.localUse}</button>}
      {status?.available && !status.ready && !status.working && (
        <button type="button" disabled={requesting} onClick={() => void install()}
          className="ms-auto inline-flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-accent disabled:opacity-50">
          <Download className="h-3.5 w-3.5" aria-hidden />
          {status.can_import ? t.localImport : t.localDownload + " (" + (status.size / 1000 ** 3).toFixed(2) + " GB)"}
        </button>
      )}
    </aside>
  );
}
