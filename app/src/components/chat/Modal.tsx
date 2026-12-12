import { X } from "lucide-react";
import { IconButton } from "../ui";

export function Modal({
  children,
  onClose,
  labelledBy,
  label,
  wide = false,
  t,
}: {
  children: React.ReactNode;
  onClose: () => void;
  labelledBy?: string;
  label?: string;
  wide?: boolean;
  t: Record<string, string>;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button type="button" aria-label={t.closeMenu} onClick={onClose} className="absolute inset-0 bg-black/60" />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        aria-label={label}
        className={`relative w-full ${wide ? "max-w-3xl" : "max-w-lg"} rounded-xl border border-line-strong bg-surface p-5 shadow-2xl shadow-black/60`}
      >
        <IconButton label={t.closeMenu} onClick={onClose} className="absolute end-3 top-3">
          <X className="h-4 w-4" />
        </IconButton>
        {children}
      </div>
    </div>
  );
}
