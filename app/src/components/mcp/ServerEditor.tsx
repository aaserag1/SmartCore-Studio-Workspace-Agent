import type { McpTransport } from "../../types";
import { Button } from "../ui";
import { Modal } from "../Modal";
import type { Draft } from "./serverDraft";
import { LaunchPreview } from "./LaunchPreview";
import { FIELD } from "./styles";

const NAME_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$/;

export function ServerEditor({
  t, draft, setDraft, saving, onSave,
}: {
  t: Record<string, string>;
  draft: Draft;
  setDraft: (draft: Draft | null) => void;
  saving: boolean;
  onSave: () => Promise<void>;
}) {
  const draftValid =
    NAME_RE.test(draft.name.trim()) &&
    (draft.type === "stdio" ? draft.command.trim() !== "" : /^https?:\/\/\S+$/i.test(draft.url.trim()));

  return (
    <Modal onClose={() => setDraft(null)} closeLabel={t.mcpCancel} labelledBy="mcp-server-editor-title" wide>
      <h3 id="mcp-server-editor-title" className="mb-4 pe-8 text-[15px] font-semibold text-fg">
        {draft.previousName ? `${t.mcpEdit}: ${draft.previousName}` : t.mcpAddServer}
      </h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1.5 text-xs text-fg-muted">
          <span>{t.mcpFieldName}</span>
          <input
            dir="ltr"
            value={draft.name}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            placeholder="github"
            className={FIELD}
          />
        </label>
        <label className="space-y-1.5 text-xs text-fg-muted">
          <span>{t.mcpFieldTransport}</span>
          <select
            value={draft.type}
            onChange={(e) => setDraft({ ...draft, type: e.target.value as McpTransport })}
            className={FIELD}
          >
            <option value="stdio">{t.mcpTransportStdio}</option>
            <option value="http">{t.mcpTransportHttp}</option>
            <option value="sse">{t.mcpTransportSse}</option>
          </select>
        </label>
        {draft.type === "stdio" ? (
          <>
            <label className="space-y-1.5 text-xs text-fg-muted sm:col-span-2">
              <span>{t.mcpFieldCommand}</span>
              <input
                dir="ltr"
                value={draft.command}
                onChange={(e) => setDraft({ ...draft, command: e.target.value })}
                placeholder="npx"
                className={`${FIELD} font-mono`}
              />
            </label>
            <label className="space-y-1.5 text-xs text-fg-muted">
              <span>{t.mcpFieldArgs}</span>
              <textarea
                dir="ltr"
                rows={4}
                value={draft.args}
                onChange={(e) => setDraft({ ...draft, args: e.target.value })}
                placeholder={"-y\n@modelcontextprotocol/server-github"}
                className={`${FIELD} resize-y font-mono text-[12px]`}
              />
            </label>
            <label className="space-y-1.5 text-xs text-fg-muted">
              <span>{t.mcpFieldEnv}</span>
              <textarea
                dir="ltr"
                rows={4}
                value={draft.env}
                onChange={(e) => setDraft({ ...draft, env: e.target.value })}
                placeholder={"GITHUB_PERSONAL_ACCESS_TOKEN=${GITHUB_TOKEN}"}
                className={`${FIELD} resize-y font-mono text-[12px]`}
              />
            </label>
            <label className="space-y-1.5 text-xs text-fg-muted sm:col-span-2">
              <span>{t.mcpFieldCwd}</span>
              <input
                dir="ltr"
                value={draft.cwd}
                onChange={(e) => setDraft({ ...draft, cwd: e.target.value })}
                className={`${FIELD} font-mono`}
              />
            </label>
          </>
        ) : (
          <>
            <label className="space-y-1.5 text-xs text-fg-muted sm:col-span-2">
              <span>{t.mcpFieldUrl}</span>
              <input
                dir="ltr"
                value={draft.url}
                onChange={(e) => setDraft({ ...draft, url: e.target.value })}
                placeholder="https://example.com/mcp"
                className={`${FIELD} font-mono`}
              />
            </label>
            <label className="space-y-1.5 text-xs text-fg-muted sm:col-span-2">
              <span>{t.mcpFieldHeaders}</span>
              <textarea
                dir="ltr"
                rows={3}
                value={draft.headers}
                onChange={(e) => setDraft({ ...draft, headers: e.target.value })}
                placeholder={"Authorization: Bearer ${MY_MCP_TOKEN}"}
                className={`${FIELD} resize-y font-mono text-[12px]`}
              />
            </label>
          </>
        )}
        <p className="text-[11px] leading-relaxed text-fg-subtle sm:col-span-2">{t.mcpSecretsHint}</p>
        <label className="space-y-1.5 text-xs text-fg-muted">
          <span>{t.mcpFieldTimeout}</span>
          <input
            dir="ltr"
            inputMode="numeric"
            value={draft.timeout}
            onChange={(e) => setDraft({ ...draft, timeout: e.target.value })}
            placeholder="120"
            className={FIELD}
          />
        </label>
        <label className="space-y-1.5 text-xs text-fg-muted">
          <span>{t.mcpFieldDescription}</span>
          <input
            dir="auto"
            value={draft.description}
            onChange={(e) => setDraft({ ...draft, description: e.target.value })}
            className={FIELD}
          />
        </label>
      </div>
      {draftValid && (
        <div className="mt-4 space-y-1.5">
          <p className="text-xs text-fg-muted">{t.mcpSaveConfirm}</p>
          <LaunchPreview
            server={{
              type: draft.type,
              command: draft.command.trim(),
              args: draft.args.split("\n").map((a) => a.trim()).filter(Boolean),
              url: draft.url.trim(),
              cwd: draft.cwd.trim(),
            }}
          />
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <Button size="sm" variant="secondary" onClick={() => setDraft(null)}>
          {t.mcpCancel}
        </Button>
        <Button size="sm" variant="primary" disabled={!draftValid || saving} onClick={() => void onSave()}>
          {t.mcpSave}
        </Button>
      </div>
    </Modal>
  );
}
