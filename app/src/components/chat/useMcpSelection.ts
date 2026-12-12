import { useEffect, useState } from "react";
import { api } from "../../api";
import type { McpServerStatus } from "../../types";

const MCP_SELECTION_KEY = "smartcore.chat.mcpServers";

function loadMcpSelection(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(MCP_SELECTION_KEY) || "[]");
    return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
}

export function useMcpSelection() {
  // MCP servers whose tools this chat may use (remembered across sessions).
  const [mcpServers, setMcpServers] = useState<McpServerStatus[]>([]);
  const [selectedMcp, setSelectedMcp] = useState<string[]>(loadMcpSelection);
  const [mcpMenuOpen, setMcpMenuOpen] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .listMcpServers()
      .then((res) => {
        if (active) setMcpServers(res.servers.filter((server) => !server.disabled && server.trusted));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [mcpMenuOpen]);

  const activeMcp = selectedMcp.filter((name) => mcpServers.some((server) => server.name === name));

  const toggleMcpServer = (name: string) => {
    setSelectedMcp((prev) => {
      const next = prev.includes(name) ? prev.filter((n) => n !== name) : [...prev, name];
      try {
        localStorage.setItem(MCP_SELECTION_KEY, JSON.stringify(next));
      } catch {
        // storage may be unavailable; the selection still applies to this session
      }
      return next;
    });
  };

  return { mcpServers, activeMcp, mcpMenuOpen, setMcpMenuOpen, toggleMcpServer };
}
