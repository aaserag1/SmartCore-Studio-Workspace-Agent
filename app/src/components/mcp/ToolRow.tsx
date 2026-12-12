import { useState } from "react";
import { Play } from "lucide-react";
import { api } from "../../api";
import type { McpToolCallResult, McpToolInfo } from "../../types";
import { Badge, Button } from "../ui";
import { FIELD } from "./styles";

function exampleArgs(schema: Record<string, unknown>): string {
  const props = (schema?.properties ?? {}) as Record<string, { type?: string; default?: unknown }>;
  const sample: Record<string, unknown> = {};
  for (const [key, spec] of Object.entries(props)) {
    if (spec?.default !== undefined) sample[key] = spec.default;
    else if (spec?.type === "number" || spec?.type === "integer") sample[key] = 0;
    else if (spec?.type === "boolean") sample[key] = false;
    else if (spec?.type === "array") sample[key] = [];
    else if (spec?.type === "object") sample[key] = {};
    else sample[key] = "";
  }
  return JSON.stringify(sample, null, 2);
}

export function ToolRow({
  server,
  tool,
  t,
  onAlwaysAllow,
}: {
  server: string;
  tool: McpToolInfo;
  t: Record<string, string>;
  onAlwaysAllow: (allow: boolean) => void;
}) {
  const [trying, setTrying] = useState(false);
  const [args, setArgs] = useState(() => exampleArgs(tool.input_schema));
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<McpToolCallResult | null>(null);
  const [callError, setCallError] = useState<string | null>(null);

  const runTool = async () => {
    setRunning(true);
    setCallError(null);
    setResult(null);
    try {
      const parsed = args.trim() ? (JSON.parse(args) as Record<string, unknown>) : {};
      setResult(await api.callMcpTool(server, tool.name, parsed));
    } catch (err) {
      setCallError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="rounded-md border border-line bg-canvas/60 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <code dir="ltr" className="font-mono text-[12.5px] font-semibold text-fg">
          {tool.name}
        </code>
        {tool.read_only ? (
          <Badge tone="success">{t.mcpReadOnly}</Badge>
        ) : (
          <Badge tone={tool.always_allow ? "info" : "warning"}>{tool.always_allow ? t.mcpAlwaysAllow : t.mcpNeedsApproval}</Badge>
        )}
        <div className="ms-auto flex items-center gap-2">
          {!tool.read_only && (
            <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-fg-muted">
              <input type="checkbox" checked={tool.always_allow} onChange={(e) => onAlwaysAllow(e.target.checked)} />
              {t.mcpAlwaysAllow}
            </label>
          )}
          <Button size="sm" variant="subtle" onClick={() => setTrying((v) => !v)} icon={<Play className="h-3 w-3" />}>
            {t.mcpTryTool}
          </Button>
        </div>
      </div>
      {tool.description && (
        <p dir="auto" className="mt-1 line-clamp-3 text-xs leading-relaxed text-fg-muted">
          {tool.description}
        </p>
      )}
      {trying && (
        <div className="mt-2 space-y-2">
          <label className="block space-y-1 text-[11px] text-fg-muted">
            <span>{t.mcpArguments}</span>
            <textarea
              dir="ltr"
              rows={Math.min(10, Math.max(3, args.split("\n").length))}
              value={args}
              onChange={(e) => setArgs(e.target.value)}
              className={`${FIELD} resize-y font-mono text-[12px]`}
            />
          </label>
          <Button size="sm" variant="primary" disabled={running} onClick={() => void runTool()}>
            {t.mcpRun}
          </Button>
          {callError && <pre className="whitespace-pre-wrap text-xs text-danger">{callError}</pre>}
          {result && (
            <div>
              <p className="mb-1 text-[11px] text-fg-muted">
                {t.mcpResult} · {result.duration_s}s
              </p>
              <pre
                dir="auto"
                className={`max-h-64 overflow-auto whitespace-pre-wrap rounded-md border px-2.5 py-1.5 font-mono text-[11.5px] ${
                  result.is_error ? "border-danger/25 text-danger" : "border-line text-fg"
                }`}
              >
                {result.text}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
