import { useEffect, useRef } from "react";

const escapeStack: symbol[] = [];
const escapeHandlers = new Map<symbol, () => void>();

function handleEscapeKeyDown(event: KeyboardEvent) {
  if (event.key !== "Escape" || event.defaultPrevented || escapeStack.length === 0) return;
  const topToken = escapeStack[escapeStack.length - 1];
  const closeTop = escapeHandlers.get(topToken);
  if (!closeTop) return;
  event.preventDefault();
  closeTop();
}

/**
 * Registers an Escape-key dismissal handler on a LIFO overlay stack so pressing
 * Escape only closes the topmost active overlay and never churns window listeners
 * while inputs re-render.
 */
export function useEscapeLayer(active: boolean, onClose: () => void): void {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!active) return;
    const token = Symbol("escape-layer");
    const wasEmpty = escapeStack.length === 0;
    escapeStack.push(token);
    escapeHandlers.set(token, () => onCloseRef.current());
    if (wasEmpty) {
      window.addEventListener("keydown", handleEscapeKeyDown);
    }
    return () => {
      escapeHandlers.delete(token);
      const index = escapeStack.lastIndexOf(token);
      if (index !== -1) escapeStack.splice(index, 1);
      if (escapeStack.length === 0) {
        window.removeEventListener("keydown", handleEscapeKeyDown);
      }
    };
  }, [active]);
}
