import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, FileJson, Plus, PlugZap, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { McpServerStatus } from "../types";
import { Button, EmptyState, Panel, PanelHeader, Skeleton } from "./ui";
import { Modal } from "./Modal";
import { LaunchPreview } from "./mcp/LaunchPreview";
import { ServerEditor } from "./mcp/ServerEditor";
import { ServerRow } from "./mcp/ServerRow";
import { type Draft, EMPTY_DRAFT, draftFromServer, draftToConfig } from "./mcp/serverDraft";
import { FIELD } from "./mcp/styles";

export function McpServersPanel({ t }: { t: Record<string, string> }) {
  const [data, setData] = useState<{ available: boolean; config_path: string; servers: McpServerStatus[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [draft, setDraft] = useState<Draft | null>(null);
  const [importText, setImportText] = useState<string | null>(null);
  const [trusting, setTrusting] = useState<McpServerStatus | null>(null);

  const refresh = async () => {
    try {
      setData(await api.listMcpServers());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const replaceServer = (server: McpServerStatus) =>
    setData((prev) =>
      prev ? { ...prev, servers: prev.servers.map((s) => (s.name === server.name ? server : s)) } : prev
    );

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  };

  const connect = (name: string) =>
    run(`connect:${name}`, async () => {
      replaceServer({ ...(data?.servers.find((s) => s.name === name) as McpServerStatus), status: "connecting", error: "" });
      const status = await api.connectMcpServer(name);
      replaceServer(status);
      if (status.status === "connected") setExpanded((prev) => ({ ...prev, [name]: true }));
    });

  const saveDraft = async () => {
    if (!draft) return;
    await run("save", async () => {
      await api.saveMcpServer(draft.name.trim(), draftToConfig(draft), draft.previousName);
      setDraft(null);
      await refresh();
    });
  };

  const importPreview = useMemo(() => {
    if (!importText?.trim()) return null;
    try {
      const parsed = JSON.parse(importText) as Record<string, unknown>;
      const servers = (parsed.mcpServers ?? parsed.servers ?? parsed) as Record<string, Record<string, unknown>>;
      return Object.entries(servers).map(([name, cfg]) => ({
        name,
        line: cfg?.command
          ? [String(cfg.command), ...((cfg.args as unknown[]) ?? []).map(String)].join(" ")
          : String(cfg?.url ?? "?"),
      }));
    } catch {
      return "invalid" as const;
    }
  }, [importText]);

  const doImport = async () => {
    if (!importText) return;
    await run("import", async () => {
      const res = await api.importMcpServers(importText);
      const failed = Object.entries(res.errors);
      setImportText(null);
      await refresh();
      if (failed.length) setError(failed.map(([k, v]) => `${k}: ${v}`).join("\n"));
    });
  };

  return (
    <Panel className="space-y-4 p-5 sm:p-6">
      <PanelHeader
        icon={PlugZap}
        title={t.mcpTitle}
        description={t.mcpDescription}
        actions={
          <>
            <Button size="sm" variant="subtle" onClick={() => void refresh()} icon={<RefreshCw className="h-3.5 w-3.5" />} aria-label="refresh" />
            <Button size="sm" variant="secondary" onClick={() => setImportText("")} icon={<FileJson className="h-3.5 w-3.5" />}>
              {t.mcpImport}
            </Button>
            <Button size="sm" variant="primary" onClick={() => setDraft({ ...EMPTY_DRAFT })} icon={<Plus className="h-3.5 w-3.5" />}>
              {t.mcpAddServer}
            </Button>
          </>
        }
      />

      {data && !data.available && (
        <div className="flex items-start gap-2 rounded-lg border border-warning/25 bg-warning/10 px-3 py-2 text-xs text-warning">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span>{t.mcpNotInstalled}</span>
        </div>
      )}
      {error && (
        <pre dir="auto" className="whitespace-pre-wrap rounded-lg border border-danger/25 bg-danger/10 px-3 py-2 text-xs text-danger">
          {error}
        </pre>
      )}

      {!data ? (
        <div className="space-y-2">
          <Skeleton className="h-14" />
          <Skeleton className="h-14" />
        </div>
      ) : data.servers.length === 0 ? (
        <EmptyState icon={PlugZap} title={t.mcpEmpty} description={t.mcpEmptyHint} />
      ) : (
        <div className="space-y-2.5">
          {data.servers.map((server) => (
            <ServerRow
              key={server.name}
              server={server}
              t={t}
              busy={busy}
              expanded={Boolean(expanded[server.name])}
              onToggleExpand={() => setExpanded((prev) => ({ ...prev, [server.name]: !prev[server.name] }))}
              onConnect={() => void connect(server.name)}
              onDisconnect={() =>
                void run(`disconnect:${server.name}`, async () => replaceServer(await api.disconnectMcpServer(server.name)))
              }
              onToggleEnabled={() =>
                void run(`enable:${server.name}`, async () =>
                  replaceServer(await api.setMcpServerEnabled(server.name, server.disabled))
                )
              }
              onEdit={() => setDraft(draftFromServer(server))}
              onDelete={() => {
                if (!window.confirm(`${t.mcpDeleteConfirm}\n\n${server.name}`)) return;
                void run(`delete:${server.name}`, async () => {
                  await api.deleteMcpServer(server.name);
                  await refresh();
                });
              }}
              onTrust={() => setTrusting(server)}
              onAlwaysAllow={(tool, allow) =>
                void run(`allow:${server.name}`, async () =>
                  replaceServer(await api.setMcpToolAlwaysAllow(server.name, tool, allow))
                )
              }
            />
          ))}
        </div>
      )}

      {data && (
        <p className="text-[11px] text-fg-subtle">
          {t.mcpConfigPath}:{" "}
          <code dir="ltr" className="font-mono">
            {data.config_path}
          </code>
        </p>
      )}

      {trusting && (
        <Modal onClose={() => setTrusting(null)} closeLabel={t.mcpCancel} labelledBy="mcp-trust-dialog-title">
          <h3 id="mcp-trust-dialog-title" className="mb-2 pe-8 text-[15px] font-semibold text-fg">{t.mcpTrust}</h3>
          <p className="mb-3 text-[13px] text-fg-muted">{t.mcpTrustConfirm}</p>
          <LaunchPreview server={trusting} />
          <div className="mt-4 flex justify-end gap-2">
            <Button size="sm" variant="secondary" onClick={() => setTrusting(null)}>
              {t.mcpCancel}
            </Button>
            <Button
              size="sm"
              variant="primary"
              icon={<ShieldCheck className="h-3.5 w-3.5" />}
              onClick={() =>
                void run(`trust:${trusting.name}`, async () => {
                  replaceServer(await api.trustMcpServer(trusting.name));
                  const name = trusting.name;
                  setTrusting(null);
                  await connect(name);
                })
              }
            >
              {t.mcpTrust}
            </Button>
          </div>
        </Modal>
      )}

      {importText !== null && (
        <Modal onClose={() => setImportText(null)} closeLabel={t.mcpCancel} labelledBy="mcp-import-dialog-title" wide>
          <h3 id="mcp-import-dialog-title" className="mb-1 pe-8 text-[15px] font-semibold text-fg">{t.mcpImport}</h3>
          <p className="mb-3 text-xs text-fg-muted">{t.mcpImportHint}</p>
          <textarea
            dir="ltr"
            rows={10}
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
            placeholder={'{\n  "mcpServers": {\n    "filesystem": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/notes"] }\n  }\n}'}
            className={`${FIELD} resize-y font-mono text-[12px]`}
          />
          {importPreview === "invalid" && <p className="mt-2 text-xs text-danger">Invalid JSON</p>}
          {Array.isArray(importPreview) && importPreview.length > 0 && (
            <div className="mt-3 space-y-1.5">
              <p className="text-xs text-fg-muted">{t.mcpSaveConfirm}</p>
              {importPreview.map((item) => (
                <div key={item.name} className="rounded-lg border border-line bg-canvas px-3 py-1.5 text-xs">
                  <span className="font-semibold text-fg">{item.name}</span>{" "}
                  <code dir="ltr" className="break-all font-mono text-fg-muted">
                    {item.line}
                  </code>
                </div>
              ))}
            </div>
          )}
          <div className="mt-4 flex justify-end gap-2">
            <Button size="sm" variant="secondary" onClick={() => setImportText(null)}>
              {t.mcpCancel}
            </Button>
            <Button
              size="sm"
              variant="primary"
              disabled={!Array.isArray(importPreview) || importPreview.length === 0 || busy === "import"}
              onClick={() => void doImport()}
            >
              {t.mcpImportBtn}
            </Button>
          </div>
        </Modal>
      )}

      {draft && (
        <ServerEditor t={t} draft={draft} setDraft={setDraft} saving={busy === "save"} onSave={saveDraft} />
      )}
    </Panel>
  );
}
