const SITES = new Map([
  ["chat.deepseek.com", "deepseek"],
  ["gemini.google.com", "gemini"],
  ["chatgpt.com", "chatgpt"],
  ["chat.openai.com", "chatgpt"],
  ["claude.ai", "claude"],
  ["chat.qwen.ai", "qwen"],
  ["qianwen.aliyun.com", "qwen"],
]);

export function detectSiteId(url) {
  try {
    const parsed = new URL(url);
    if (!["http:", "https:"].includes(parsed.protocol)) return "custom";
    if (parsed.hostname === "huggingface.co"
        && (parsed.pathname === "/chat" || parsed.pathname.startsWith("/chat/"))) return "huggingchat";
    for (const [host, id] of SITES) {
      if (parsed.hostname === host || parsed.hostname.endsWith("." + host)) return id;
    }
  } catch {}
  return "custom";
}
