import { Cpu, X } from "lucide-react";
import type { HealthResponse, TabId } from "../../types";
import { IconButton, StatusDot, gatewayTone } from "../ui";
import { useEscapeLayer } from "../useEscapeLayer";
import type { StudioNavGroup, StudioNavItem } from "./useStudioController";

interface StudioSidebarProps {
  t: Record<string, string>;
  tab: TabId;
  navItems: StudioNavItem[];
  navGroups: StudioNavGroup[];
  health: HealthResponse | null;
  gatewayStatusLabel: string;
  open: boolean;
  onClose: () => void;
  onNavigate: (next: TabId) => void;
}

export function StudioSidebar({
  t,
  tab,
  navItems,
  navGroups,
  health,
  gatewayStatusLabel,
  open,
  onClose,
  onNavigate,
}: StudioSidebarProps) {
  useEscapeLayer(open, onClose);

  return (
    <>
      {open && (
        <button
          type="button"
          aria-label={t.closeMenu}
          onClick={onClose}
          className="fixed inset-0 z-40 bg-slate-950/70 backdrop-blur-sm lg:hidden"
        />
      )}

      <aside
        id="studio-navigation"
        className={`app-sidebar fixed inset-y-0 start-0 z-50 flex w-60 max-w-[86vw] shrink-0 flex-col border-e px-3 pb-3 pt-4 transition-transform duration-200 lg:visible lg:sticky lg:top-0 lg:h-dvh lg:max-w-none lg:translate-x-0 ${
          open ? "translate-x-0" : "invisible -translate-x-full rtl:translate-x-full lg:rtl:translate-x-0"
        }`}
      >
        <div className="mb-6 flex items-center justify-between gap-2 px-2">
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="grid h-7 w-7 shrink-0 place-items-center rounded-md border border-line-strong bg-surface-2 text-accent">
              <Cpu className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <div className="truncate text-[13px] font-semibold tracking-tight text-fg">SmartCore Studio</div>
              <p className="truncate text-[11px] leading-4 text-fg-subtle">{t.brandSubtitle}</p>
            </div>
          </div>
          <IconButton label={t.closeMenu} onClick={onClose} className="lg:hidden">
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <nav aria-label={t.mobileMenu} className="min-h-0 flex-1 space-y-5 overflow-y-auto px-2">
          {navGroups.map((group) => (
            <section key={group.label}>
              <h2 className="mb-1 px-2 text-[11px] font-medium text-fg-subtle">{group.label}</h2>
              <div className="space-y-px">
                {navItems.filter((item) => group.ids.includes(item.id)).map((item) => {
                  const Icon = item.icon;
                  const active = tab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      aria-current={active ? "page" : undefined}
                      onClick={() => onNavigate(item.id)}
                      className={`nav-link flex w-full items-center justify-between rounded-md px-2 text-[13px] ${
                        active ? "nav-link-active font-medium" : "text-fg-muted hover:bg-surface hover:text-fg"
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <Icon className={`h-4 w-4 shrink-0 ${active ? "text-fg" : "text-fg-subtle"}`} />
                        <span className="truncate">{item.label}</span>
                      </span>
                      {item.badge && (
                        <span className="tabular ms-2 max-w-[72px] truncate text-[11px] text-fg-subtle">{item.badge}</span>
                      )}
                    </button>
                  );
                })}
              </div>
            </section>
          ))}
        </nav>

        <div className="mt-4 border-t border-line px-2 pt-3">
          <button
            type="button"
            onClick={() => onNavigate("dashboard")}
            className="flex w-full items-center gap-2 rounded-md py-1 text-start text-xs text-fg-muted hover:text-fg"
          >
            <StatusDot tone={gatewayTone(health?.gateway.status)} pulse={health?.gateway.status === "starting"} />
            <span className="truncate">{gatewayStatusLabel}</span>
            <span className="tabular ms-auto font-mono text-[11px] text-fg-subtle" dir="ltr">
              :{health?.gateway.port ?? "—"}
            </span>
          </button>
          <div className="mt-1 flex items-center justify-between text-[11px] text-fg-subtle">
            <span>v{health?.version ?? "2.0.1"}</span>
            <span className="max-w-28 truncate">{health?.active_preset ?? "default"}</span>
          </div>
        </div>
      </aside>
    </>
  );
}
