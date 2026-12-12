import type { McpServerStatus } from "../../types";

/** Exact launch line shown before saving / trusting a server. */
export function launchLine(server: Pick<McpServerStatus, "type" | "command" | "args" | "url">): string {
  if (server.type === "stdio") {
    return [server.command, ...server.args.map((a) => (/\s/.test(a) ? JSON.stringify(a) : a))].join(" ");
  }
  return server.url;
}

export function LaunchPreview({
  server,
}: {
  server: Pick<McpServerStatus, "type" | "command" | "args" | "url" | "cwd">;
}) {
  return (
    <pre dir="ltr" className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg border border-line bg-canvas px-3 py-2 font-mono text-[12px] text-fg">
      {server.type === "stdio" ? "$ " : ""}
      {launchLine(server)}
      {server.type === "stdio" && server.cwd ? `\n# cwd: ${server.cwd}` : ""}
    </pre>
  );
}
