import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { api } from "../src/api";
import { StudioHome } from "../src/components/StudioHome";
import { Message } from "../src/components/chat/Message";
import { GatewayControlPill } from "../src/components/layout/GatewayControlPill";
import { StudioSidebar } from "../src/components/layout/StudioSidebar";
import { en } from "../src/i18n/en";
import type { ChatMessage, GatewayStatus, HealthResponse } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function makeGateway(status: GatewayStatus["status"] = "stopped"): GatewayStatus {
  return {
    status,
    pid: status === "running" ? 1234 : null,
    host: "127.0.0.1",
    port: 4000,
    url: "http://127.0.0.1:4000",
    allow_partial_providers: false,
    uptime_seconds: status === "running" ? 42 : 0,
    last_error: null,
  };
}

function makeMessage(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: "m1",
    conversation_id: "c1",
    role: "assistant",
    content: "Done.",
    model_requested: "smart-core",
    model_used: "smart-core",
    provider: "gateway",
    key_label: "gateway",
    is_fallback: 0,
    latency_ms: 1200,
    total_tokens: 42,
    created_at: "2026-12-15T00:00:00Z",
    ...overrides,
  };
}

describe("GatewayControlPill", () => {
  it("starts the gateway from stopped/error state and navigates to dashboard", () => {
    const onAction = vi.fn();
    const onOpenDashboard = vi.fn();
    render(
      <GatewayControlPill
        t={en}
        gateway={makeGateway("stopped")}
        gatewayStatusLabel={en.gatewayStopped}
        busy={false}
        onAction={onAction}
        onOpenDashboard={onOpenDashboard}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: en.startGateway }));
    expect(onAction).toHaveBeenCalledWith("start");

    fireEvent.click(screen.getByTitle(en.navDashboard));
    expect(onOpenDashboard).toHaveBeenCalledTimes(1);
  });

  it("shows stop and restart controls when running", () => {
    const onAction = vi.fn();
    render(
      <GatewayControlPill
        t={en}
        gateway={makeGateway("running")}
        gatewayStatusLabel={en.gatewayRunning}
        busy={false}
        onAction={onAction}
        onOpenDashboard={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: en.stopGateway }));
    fireEvent.click(screen.getByRole("button", { name: en.restartGateway }));
    expect(onAction).toHaveBeenNthCalledWith(1, "stop");
    expect(onAction).toHaveBeenNthCalledWith(2, "restart");
  });

  it("exposes stop action during starting and disables controls while busy", () => {
    const onAction = vi.fn();
    const { rerender } = render(
      <GatewayControlPill
        t={en}
        gateway={makeGateway("starting")}
        gatewayStatusLabel={en.gatewayStarting}
        busy={false}
        onAction={onAction}
        onOpenDashboard={vi.fn()}
      />,
    );

    const stopBtn = screen.getByRole("button", { name: en.stopGateway });
    expect(stopBtn.getAttribute("aria-busy")).toBe("true");
    fireEvent.click(stopBtn);
    expect(onAction).toHaveBeenCalledWith("stop");

    rerender(
      <GatewayControlPill
        t={en}
        gateway={makeGateway("stopped")}
        gatewayStatusLabel={en.gatewayStopped}
        busy={true}
        onAction={onAction}
        onOpenDashboard={vi.fn()}
      />,
    );

    const busyStartBtn = screen.getByRole("button", { name: en.startGateway }) as HTMLButtonElement;
    expect(busyStartBtn.disabled).toBe(true);
    expect(busyStartBtn.getAttribute("aria-busy")).toBe("true");
  });
});

describe("StudioSidebar & StudioHome gateway controls", () => {
  it("labels the sidebar gateway button as stop while starting", () => {
    const onGatewayAction = vi.fn();
    const health: HealthResponse = {
      ok: true,
      version: "2.0.2",
      gateway: makeGateway("starting"),
      active_preset: "default",
      settings: {
        language: "en",
        auto_start_gateway: false,
        allow_partial_providers: false,
        host: "127.0.0.1",
        port: 4000,
      },
      models: ["smart-core"],
    };

    render(
      <StudioSidebar
        t={en}
        tab="home"
        navItems={[]}
        navGroups={[]}
        health={health}
        gatewayStatusLabel={en.gatewayStarting}
        onGatewayAction={onGatewayAction}
        open={false}
        onClose={vi.fn()}
        onNavigate={vi.fn()}
      />,
    );

    const btn = screen.getByRole("button", { name: en.stopGateway });
    fireEvent.click(btn);
    expect(onGatewayAction).toHaveBeenCalledWith("stop");
  });

  it("renders prominent home gateway controls and aligned recent project links", async () => {
    vi.spyOn(api, "listChats").mockResolvedValue({ conversations: [] });
    const onGatewayAction = vi.fn();
    const onOpenDashboard = vi.fn();
    const onOpenProject = vi.fn();

    render(
      <StudioHome
        t={en}
        lang="ar"
        recentWorkspaces={[{ path: "D:\\Projects\\Demo", name: "Demo", exists: true }]}
        gateway={makeGateway("stopped")}
        activePreset="free-max"
        gatewayStatusLabel={en.gatewayStopped}
        onGatewayAction={onGatewayAction}
        onOpenDashboard={onOpenDashboard}
        onNewChat={vi.fn()}
        onSelectChat={vi.fn()}
        onOpenProject={onOpenProject}
      />,
    );

    expect(screen.getByText(":4000")).toBeTruthy();
    expect(screen.getByText("free-max")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: en.startGateway }));
    expect(onGatewayAction).toHaveBeenCalledWith("start");

    fireEvent.click(screen.getByRole("button", { name: en.navDashboard }));
    expect(onOpenDashboard).toHaveBeenCalledTimes(1);

    const projectBtn = screen.getByRole("button", { name: /Demo/ });
    fireEvent.click(projectBtn);
    expect(onOpenProject).toHaveBeenCalledWith("D:\\Projects\\Demo");
  });
});

describe("Message footer key_label deduplication", () => {
  const baseProps = {
    t: en,
    actionsMap: {},
    actionsDisabled: false,
    resumedActions: new Set<string>(),
    onApprove: vi.fn(),
    onReject: vi.fn(),
    onStop: vi.fn(),
    liveOutput: {},
    stoppingIds: {},
    onContinueWithResult: vi.fn(),
  };

  it("suppresses redundant key_label matching provider or model_used, while keeping distinct slots", () => {
    const { rerender } = render(
      <Message {...baseProps} message={makeMessage({ provider: "gateway", model_used: "smart-core", key_label: "gateway" })} />,
    );
    expect(screen.queryByText("gateway")).toBeNull();
    expect(screen.getByText("gateway / smart-core")).toBeTruthy();

    rerender(
      <Message
        {...baseProps}
        message={makeMessage({ provider: "extension", model_used: "bridge/ext:gemini-2.5-pro", key_label: "ext:gemini-2.5-pro" })}
      />,
    );
    expect(screen.queryByText("ext:gemini-2.5-pro")).toBeNull();

    rerender(
      <Message {...baseProps} message={makeMessage({ provider: "gemini", model_used: "gemini-2.5-pro", key_label: "gemini#1" })} />,
    );
    expect(screen.getByText("gemini#1")).toBeTruthy();
  });
});
