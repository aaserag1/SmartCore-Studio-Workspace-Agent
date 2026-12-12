import type { McpServerConfigPayload, McpServerStatus, McpTransport } from "../../types";

export interface Draft {
  name: string;
  previousName: string | null;
  type: McpTransport;
  command: string;
  args: string;
  cwd: string;
  env: string;
  url: string;
  headers: string;
  timeout: string;
  description: string;
  alwaysAllow: string[];
  disabled: boolean;
}

export const EMPTY_DRAFT: Draft = {
  name: "",
  previousName: null,
  type: "stdio",
  command: "",
  args: "",
  cwd: "",
  env: "",
  url: "",
  headers: "",
  timeout: "",
  description: "",
  alwaysAllow: [],
  disabled: false,
};

function mapToLines(map: Record<string, string>, sep: string): string {
  return Object.entries(map)
    .map(([k, v]) => `${k}${sep}${v}`)
    .join("\n");
}

function linesToMap(text: string, sep: "=" | ":"): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of text.split("\n")) {
    const idx = line.indexOf(sep);
    if (idx <= 0) continue;
    out[line.slice(0, idx).trim()] = line.slice(idx + 1).trim();
  }
  return out;
}

export function draftFromServer(server: McpServerStatus): Draft {
  return {
    name: server.name,
    previousName: server.name,
    type: server.type === "invalid" ? "stdio" : server.type,
    command: server.command,
    args: server.args.join("\n"),
    cwd: server.cwd,
    env: mapToLines(server.env, "="),
    url: server.url,
    headers: mapToLines(server.headers, ": "),
    timeout: server.timeout ? String(server.timeout) : "",
    description: server.description,
    alwaysAllow: server.always_allow,
    disabled: server.disabled,
  };
}

export function draftToConfig(draft: Draft): McpServerConfigPayload {
  const config: McpServerConfigPayload = {
    type: draft.type,
    description: draft.description.trim() || undefined,
    disabled: draft.disabled || undefined,
    alwaysAllow: draft.alwaysAllow.length ? draft.alwaysAllow : undefined,
  };
  const timeout = Number(draft.timeout);
  if (draft.timeout.trim() && Number.isFinite(timeout)) config.timeout = timeout;
  if (draft.type === "stdio") {
    config.command = draft.command.trim();
    config.args = draft.args.split("\n").map((a) => a.trim()).filter(Boolean);
    config.env = linesToMap(draft.env, "=");
    if (draft.cwd.trim()) config.cwd = draft.cwd.trim();
  } else {
    config.url = draft.url.trim();
    config.headers = linesToMap(draft.headers, ":");
  }
  return config;
}
