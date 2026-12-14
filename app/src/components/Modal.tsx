import type { ReactNode } from "react";
import { X } from "lucide-react";
import { IconButton } from "./ui";
import { useEscapeLayer } from "./useEscapeLayer";

type AccessibleName =
  | { labelledBy: string; label?: string }
  | { labelledBy?: string; label: string };

type ModalProps = AccessibleName & {
  children: ReactNode;
  onClose: () => void;
  closeLabel: string;
  wide?: boolean;
  size?: "md" | "lg";
};

export function Modal({
  children,
  onClose,
  closeLabel,
  labelledBy,
  label,
  wide = false,
  size = "lg",
}: ModalProps) {
  useEscapeLayer(true, onClose);
  const widthClass = wide ? "max-w-3xl" : size === "md" ? "max-w-lg" : "max-w-2xl";

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button
        type="button"
        tabIndex={-1}
        aria-label={closeLabel}
        onClick={onClose}
        className="absolute inset-0 bg-black/60"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        aria-label={label}
        className={`relative z-10 max-h-[92vh] w-full overflow-auto rounded-xl border border-line-strong bg-surface p-5 shadow-2xl shadow-black/60 ${widthClass}`}
      >
        <IconButton label={closeLabel} onClick={onClose} className="absolute end-3 top-3">
          <X className="h-4 w-4" />
        </IconButton>
        {children}
      </div>
    </div>
  );
}
