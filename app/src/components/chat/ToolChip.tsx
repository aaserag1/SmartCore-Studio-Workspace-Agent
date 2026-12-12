

export function ToolChip({
  active,
  icon,
  label,
  text,
  onClick,
  pressed = false,
}: {
  active: boolean;
  icon: React.ReactNode;
  label: string;
  text: string;
  onClick: () => void;
  pressed?: boolean;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={pressed ? active : undefined}
      onClick={onClick}
      title={label}
      className={`inline-flex h-8 min-w-0 max-w-28 items-center gap-1.5 rounded-lg border px-2 text-xs font-medium transition-colors sm:max-w-40 ${
        active
          ? "border-accent/30 bg-accent-soft text-accent"
          : "border-line bg-canvas text-fg-muted hover:bg-surface-2 hover:text-fg"
      }`}
    >
      {icon}
      <span className="truncate">{text}</span>
    </button>
  );
}
