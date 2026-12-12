import { useState } from "react";
import { createRoot } from "react-dom/client";
import { api } from "../src/api";
import { ChatView } from "../src/components/ChatView";
import { KeyVaultView } from "../src/components/KeyVaultView";
import { STRINGS } from "../src/i18n";
import type { KeyInventoryResponse } from "../src/types";

const lang = document.dir === "rtl" ? "ar" : "en";
const t = STRINGS[lang];
const model = { id: "studio/deepseek/deepseek-chat", provider: "deepseek", model: "deepseek-chat" };
const provider = {
  provider: "deepseek", env_var: "DEEPSEEK_API_KEY", pool_var: "DEEPSEEK_API_KEYS",
  label: "DeepSeek", configured: false, key_count: 0, keys: [],
};
const initialInventory: KeyInventoryResponse = {
  env_exists: false, master_key: { value: "", masked: "", configured: false, valid: false },
  providers: [provider], available_models: [], chat_models: [],
};

Object.assign(window, { labels: t });
Object.assign(api, {
  freeStatus: async () => ({
    openrouter: true, council_ready: true, quota: { remaining: 42, limit: 50, used: 8 },
    models: ["one", "two", "three"].map(id => ({ id: "openrouter/test/" + id + ":free", available: true, cooldown: 0, features: [] })),
  }),
  createChat: async () => ({ id: "free-test", title: "Test", model: "smartcore-free" }),
  listWorkspaceActions: async () => ({ actions: [] }),
  listComputerActions: async () => ({ actions: [] }),
  listMcpActions: async () => ({ actions: [] }),
  getChat: async () => ({ id: "free-test", model: "smartcore-free", title: "Test", messages: [] }),
  streamMessage: async (_chat: string, payload: unknown) => Object.assign(window, { sent: payload }),
  addKeys: async () => ({
    ...initialInventory,
    providers: [{ ...provider, configured: true, key_count: 1, keys: [{ index: 1, masked: "fixture" }] }],
    chat_models: [model],
  }),
  probeKey: async (_provider: string, _envVar: string, _index: number, generate: boolean) => {
    Object.assign(window, { diagnosticGenerated: generate });
    return {
      status: "warn", reason: "no_balance", credential_verified: true,
      models: [model.model], studio_models: [model.model], balances: [{ currency: "USD", amount: "0.00" }],
    };
  },
  listChats: async () => ({ conversations: [] }),
  listSkills: async () => ({ skills: [] }),
  listMcpServers: async () => ({ servers: [] }),
});

function Fixture() {
  const [inventory, setInventory] = useState(initialInventory);
  const [selected, setSelected] = useState<string | null>(null);
  if (selected) {
    return <ChatView t={t} models={[]} initialModel={selected} initialConversationId={null}
      keyInventory={inventory} activeWorkspace={null} recentWorkspaces={[]}
      onAttachWorkspace={async () => {}} onClearWorkspace={() => {}} onStatsRefresh={() => {}} />;
  }
  return <KeyVaultView t={t} lang={lang} inventory={inventory} presets={[]} activePreset="default"
    onRefresh={() => {}} onInventoryChange={setInventory} onTryModel={setSelected} />;
}

createRoot(document.getElementById("root")!).render(<Fixture />);
