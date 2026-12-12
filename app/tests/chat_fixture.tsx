import { createRoot } from "react-dom/client";
import { api } from "../src/api";
import { ChatView } from "../src/components/ChatView";
import { STRINGS } from "../src/i18n";

import type { ActionOutputEvent } from "../src/types";

const t = STRINGS[document.dir === "rtl" ? "ar" : "en"];
const action = {
  id: "pc_fixture", conversation_id: "fixture", tool: "run_terminal",
  scope: "computer", status: "pending", preview: "Fixture command", output: "",
};
const chat = {
  id: "fixture", title: "Fixture chat", model: "bridge/auto", updated_at: new Date().toISOString(),
  messages: [{ id: "msg", role: "assistant", content: "Ready", meta: { pending_actions: [action], resumed_action_id: "" } }],
};
const calls: string[] = [];
Object.assign(window, { calls, labels: t });
Object.assign(api, {
  listChats: async () => ({ conversations: [chat] }),
  getChat: async () => structuredClone(chat),
  listSkills: async () => ({ skills: [] }),
  listMcpServers: async () => ({ servers: [] }),
  listWorkspaceActions: async () => ({ actions: [] }),
  listMcpActions: async () => ({ actions: [] }),
  listComputerActions: async () => ({ actions: [structuredClone(action)] }),
  streamActionOutput: async (_scope: string, _id: string, emit: (event: ActionOutputEvent) => void) => {
    emit({ type: "output", chunks: [{ stream: "stdout", text: "stdout-A" }, { stream: "stderr", text: "stderr-B" }] });
  },
  approveTerminalAction: async (id: string, actionId: string) => {
    calls.push(id + "/" + actionId);
    await new Promise<void>((resolve) => Object.assign(window, { finishApproval: resolve }));
    Object.assign(action, { status: "executed", output: "stdout-A stderr-B" });
    chat.messages.push({ id: "reply", role: "assistant", content: "Auto reply", meta: { pending_actions: [], resumed_action_id: actionId } });
    return { action };
  },
  streamMessage: async () => { calls.push("duplicate turn"); },
});

createRoot(document.getElementById("root")!).render(
  <ChatView t={t} models={["bridge/auto"]} keyInventory={null}
    activeWorkspace={{ name: "Fixture", root: "/fixture", truncated: false, entries: [{ kind: "file", name: "demo.ts", path: "demo.ts", size: 0, depth: 0 }] }}
    recentWorkspaces={[]} onAttachWorkspace={async () => {}} onClearWorkspace={() => {}} onStatsRefresh={() => {}} />
);
