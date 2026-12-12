import type { KeyHealth, Language } from "../../types";

export function KeyDiagnostic({ report, t, lang }: {
  report: KeyHealth;
  t: Record<string, string>;
  lang: Language;
}) {
  const formatTime = (value: string) => new Intl.DateTimeFormat(lang, {
    month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
  }).format(new Date(value));
  const tone = report.status === "ok" ? "text-emerald-300"
    : report.status === "fail" ? "text-rose-300" : "text-amber-300";

  return (
    <div role="status" className="mt-2 space-y-2 border-t border-line pt-2 text-xs text-fg-muted">
      <p className={tone}>
        {t[`keyResult_${report.reason}`] ?? report.detail} {report.http_status && <bdi>(HTTP {report.http_status})</bdi>}
      </p>
      {report.credential_verified && !report.generation_verified && <p>{t.keyCatalogOnly}</p>}
      {report.test_model && <bdi className="block break-all font-mono">{report.test_model}</bdi>}
      {report.quota && <p>{t.freeRemaining} <bdi>{report.quota.remaining} / {report.quota.limit}</bdi></p>}
      {report.balances?.map(({ currency, amount }, index) => (
        <p key={`${currency}:${index}`}>{t.keyBalance} <bdi>{amount} {currency}</bdi></p>
      ))}
      {report.retry_at && <p>{t.keyRetryAt} <bdi>{formatTime(report.retry_at)}</bdi></p>}
      {report.models?.length > 0 && (
        <details>
          <summary className="cursor-pointer text-fg">{t.keyProviderModels} ({report.model_count ?? report.models.length})</summary>
          {report.studio_models.length === 0 && <p className="pt-1">{t.keyNoStudioModels}</p>}
          <ul className="mt-1 max-h-40 space-y-1 overflow-y-auto">
            {report.models.map(model => (
              <li key={model} className="flex flex-wrap items-center gap-x-2">
                <bdi className="break-all font-mono">{model}</bdi>
                {report.studio_models.includes(model) && <span className="text-accent">Studio</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
      {report.checked_at && <p className="text-fg-subtle">{t.keyCheckedAt} <bdi>{formatTime(report.checked_at)}</bdi></p>}
    </div>
  );
}
