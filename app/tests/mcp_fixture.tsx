import { createRoot } from "react-dom/client";
import { api } from "../src/api";
import { McpServersPanel } from "../src/components/McpServersPanel";
import { STRINGS } from "../src/i18n";
import type { McpServerStatus } from "../src/types";

const t = STRINGS[document.dir === "rtl" ? "ar" : "en"];
const server: McpServerStatus = {
  name: "fixture", type: "stdio", command: "demo", args: ["two words"], cwd: "",
  env: { TEST: "a=b" }, url: "", headers: {}, timeout: 20, description: "",
  trusted: true, disabled: false, always_allow: [], status: "connected", error: "", server_info: {},
  tools: [{
    name: "echo", title: "Echo", description: "", read_only: true, destructive: false, always_allow: false,
    input_schema: { properties: { message: { type: "string", default: "example" } } },
  }],
};

Object.assign(window, { labels: t });
Object.assign(api, {
  listMcpServers: async () => ({ available: true, config_path: "fixture.json", servers: [server] }),
  saveMcpServer: async (name: string, config: unknown, previous: string | null) => {
    Object.assign(window, { saved: { name, config, previous } });
  },
  callMcpTool: async (name: string, tool: string, args: { message: string }) => ({
    server: name, tool, text: [name, tool, args.message].join("/"), is_error: false, duration_s: 0.1,
  }),
});

createRoot(document.getElementById("root")!).render(<McpServersPanel t={t} />);
