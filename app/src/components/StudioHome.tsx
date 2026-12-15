import { useEffect, useState } from "react";
import { ArrowUpRight, FolderOpen, LayoutDashboard, MessageSquare, Play, RotateCw, Square, SquarePen } from "lucide-react";
import { api } from "../api";
import type { ConversationSummary, GatewayStatus, Language, WorkspaceRecentFolder } from "../types";
import { Badge, Button, Skeleton, gatewayTone } from "./ui";

interface StudioHomeProps {
  t: Record<string, string>;
  lang: Language;
  recentWorkspaces: WorkspaceRecentFolder[];
  gateway?: GatewayStatus;
  activePreset?: string;
  gatewayStatusLabel?: string;
  busyGateway?: boolean;
  onGatewayAction?: (action: "start" | "stop" | "restart") => void;
  onOpenDashboard?: () => void;
  onNewChat: () => void;
  onSelectChat: (id: string) => void;
  onOpenProject: (path?: string) => void;
}

export function StudioHome({
  t,
  lang,
  recentWorkspaces,
  gateway,
  activePreset,
  gatewayStatusLabel,
  busyGateway = false,
  onGatewayAction,
  onOpenDashboard,
  onNewChat,
  onSelectChat,
  onOpenProject,
}: StudioHomeProps) {
  const [recentChats, setRecentChats] = useState<ConversationSummary[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const dateFormat = new Intl.DateTimeFormat(lang, { month: "short", day: "numeric" });

  const gatewayStatus = gateway?.status;
  const isStarting = gatewayStatus === "starting";
  const isStoppedOrError = gatewayStatus !== "running" && gatewayStatus !== "starting";
  const resolvedGatewayLabel =
    gatewayStatusLabel ??
    (gatewayStatus === "running"
      ? t.gatewayRunning
      : gatewayStatus === "starting"
        ? t.gatewayStarting
        : gatewayStatus === "error"
          ? t.gatewayError
          : t.gatewayStopped);

  useEffect(() => {
    let active = true;
    void api.listChats().then(
      ({ conversations }) => {
        if (active) setRecentChats(conversations.slice(0, 5));
      },
      () => {
        if (active) setLoadFailed(true);
      },
    );
    return () => { active = false; };
  }, []);

  return (
    <div className="mx-auto w-full max-w-5xl pb-8 pt-3 sm:pt-8">
      <section className="studio-welcome rounded-3xl border border-line-strong px-6 py-9 sm:px-12 sm:py-12">
        <div className="flex flex-col gap-8">
          <div className="max-w-xl">
            <h1 className="text-[2rem] font-semibold leading-[1.15] text-fg sm:text-5xl">{t.studioHomeTitle}</h1>
            <p className="mt-4 max-w-md text-[15px] leading-relaxed text-fg-muted sm:text-base">{t.studioHomeDescription}</p>
            <div className="mt-7 flex flex-wrap gap-2.5">
              <Button variant="primary" onClick={onNewChat} icon={<SquarePen className="h-4 w-4" />}>
                {t.newChat}
              </Button>
              <Button onClick={() => onOpenProject()} icon={<FolderOpen className="h-4 w-4" />}>
                {t.openProject}
              </Button>
            </div>
          </div>

          {gateway && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-canvas/55 px-4 py-3 backdrop-blur-sm">
              <div className="flex min-w-0 flex-wrap items-center gap-2.5">
                <Badge tone={gatewayTone(gateway.status)} dot>
                  {resolvedGatewayLabel}
                </Badge>
                <span className="tabular font-mono text-xs text-fg-muted" dir="ltr">
                  :{gateway.port}
                </span>
                {activePreset && (
                  <span className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-2 px-2 py-0.5 text-[11px] text-fg-muted">
                    <span className="text-fg-subtle">{t.dashboardPresetLabel}:</span>
                    <span className="font-medium text-fg" dir="auto">{activePreset}</span>
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {onGatewayAction && (
                  isStoppedOrError ? (
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={busyGateway}
                      aria-busy={busyGateway ? "true" : undefined}
                      onClick={() => onGatewayAction("start")}
                      icon={busyGateway ? <RotateCw className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
                    >
                      {t.startGateway}
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={busyGateway}
                      aria-busy={isStarting || busyGateway ? "true" : undefined}
                      onClick={() => onGatewayAction("stop")}
                      icon={isStarting || busyGateway ? <RotateCw className="h-3.5 w-3.5 animate-spin" /> : <Square className="h-3.5 w-3.5" />}
                    >
                      {t.stopGateway}
                    </Button>
                  )
                )}
                {onOpenDashboard && (
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={onOpenDashboard}
                    icon={<LayoutDashboard className="h-3.5 w-3.5" />}
                  >
                    {t.navDashboard}
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>
      </section>

      <div className={`mt-8 grid gap-8 sm:mt-10 ${recentWorkspaces.length > 0 ? "lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]" : ""}`}>
        <section aria-labelledby="recent-chats-heading" className="min-w-0">
          <h2 id="recent-chats-heading" className="mb-3 text-base font-semibold text-fg">{t.recentChats}</h2>
          <div className="overflow-hidden rounded-2xl border border-line bg-surface">
            {loadFailed ? (
              <p role="status" className="px-4 py-5 text-sm text-fg-muted">{t.recentChatsUnavailable}</p>
            ) : !recentChats ? (
              <div aria-busy="true" aria-label={t.recentChats} className="space-y-2 p-3">
                <Skeleton className="h-10" />
                <Skeleton className="h-10" />
              </div>
            ) : recentChats.length === 0 ? (
              <p className="px-4 py-5 text-sm text-fg-muted">{t.noRecentChats}</p>
            ) : (
              <ul className="divide-y divide-line">
                {recentChats.map((chat) => {
                  const timestamp = chat.updated_at || chat.created_at;
                  const date = new Date(timestamp);
                  return (
                    <li key={chat.id}>
                      <button type="button" onClick={() => onSelectChat(chat.id)} className="studio-recent-row">
                        <span className="studio-recent-icon"><MessageSquare className="h-4 w-4" /></span>
                        <span className="min-w-0 flex-1 truncate text-sm font-medium text-fg"><bdi>{chat.title}</bdi></span>
                        {Number.isFinite(date.getTime()) && (
                          <time dateTime={timestamp} className="shrink-0 text-xs text-fg-muted">{dateFormat.format(date)}</time>
                        )}
                        <ArrowUpRight aria-hidden="true" className="h-4 w-4 shrink-0 text-fg-subtle rtl:-scale-x-100" />
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </section>

        {recentWorkspaces.length > 0 && (
          <section aria-labelledby="recent-projects-heading" className="min-w-0">
            <h2 id="recent-projects-heading" className="mb-3 text-base font-semibold text-fg">{t.recentProjects}</h2>
            <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
              {recentWorkspaces.slice(0, 4).map((folder) => (
                <li key={folder.path}>
                  <button type="button" onClick={() => onOpenProject(folder.path)} title={folder.path} className="studio-recent-row">
                    <span className="studio-recent-icon"><FolderOpen className="h-4 w-4" /></span>
                    <span className="min-w-0 flex-1 text-start">
                      <span className="block truncate text-sm font-medium text-fg"><bdi>{folder.name}</bdi></span>
                      <span dir="ltr" className="block truncate font-mono text-[11px] text-fg-muted rtl:text-right">{folder.path}</span>
                    </span>
                    <ArrowUpRight aria-hidden="true" className="h-4 w-4 shrink-0 text-fg-subtle rtl:-scale-x-100" />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
