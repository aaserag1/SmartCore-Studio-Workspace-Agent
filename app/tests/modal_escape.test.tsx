import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { Modal } from "../src/components/Modal";
import { useEscapeLayer } from "../src/components/useEscapeLayer";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function dispatchEscape(): KeyboardEvent {
  let event!: KeyboardEvent;
  act(() => {
    event = new KeyboardEvent("keydown", {
      key: "Escape",
      bubbles: true,
      cancelable: true,
    });
    window.dispatchEvent(event);
  });
  return event;
}

function LayerHarness({
  outerActive = true,
  initialInnerActive = true,
  onOuterClose,
  onInnerClose,
}: {
  outerActive?: boolean;
  initialInnerActive?: boolean;
  onOuterClose: () => void;
  onInnerClose: () => void;
}) {
  const [innerActive, setInnerActive] = useState(initialInnerActive);
  useEscapeLayer(outerActive, onOuterClose);
  useEscapeLayer(innerActive, () => {
    onInnerClose();
    setInnerActive(false);
  });
  return (
    <div>
      <button type="button" onClick={() => setInnerActive((prev) => !prev)}>
        toggle-inner
      </button>
      <span data-testid="inner-state">{innerActive ? "open" : "closed"}</span>
    </div>
  );
}

describe("useEscapeLayer", () => {
  it("closes overlays in strict LIFO order and prevents default", () => {
    const onOuterClose = vi.fn();
    const onInnerClose = vi.fn();
    render(<LayerHarness onOuterClose={onOuterClose} onInnerClose={onInnerClose} />);

    const firstEscape = dispatchEscape();
    expect(firstEscape.defaultPrevented).toBe(true);
    expect(onInnerClose).toHaveBeenCalledTimes(1);
    expect(onOuterClose).not.toHaveBeenCalled();
    expect(screen.getByTestId("inner-state").textContent).toBe("closed");

    const secondEscape = dispatchEscape();
    expect(secondEscape.defaultPrevented).toBe(true);
    expect(onOuterClose).toHaveBeenCalledTimes(1);
    expect(onInnerClose).toHaveBeenCalledTimes(1);
  });

  it("ignores inactive layers, non-Escape keys, and already prevented events", () => {
    const onOuterClose = vi.fn();
    const onInnerClose = vi.fn();
    render(
      <LayerHarness
        outerActive={true}
        initialInnerActive={false}
        onOuterClose={onOuterClose}
        onInnerClose={onInnerClose}
      />,
    );

    fireEvent.keyDown(window, { key: "Enter" });
    expect(onOuterClose).not.toHaveBeenCalled();
    expect(onInnerClose).not.toHaveBeenCalled();

    const preventedEscape = new KeyboardEvent("keydown", {
      key: "Escape",
      bubbles: true,
      cancelable: true,
    });
    preventedEscape.preventDefault();
    window.dispatchEvent(preventedEscape);
    expect(onOuterClose).not.toHaveBeenCalled();

    dispatchEscape();
    expect(onOuterClose).toHaveBeenCalledTimes(1);
    expect(onInnerClose).not.toHaveBeenCalled();
  });

  it("keeps latest onClose ref without reordering stack and cleans up listeners on unmount", () => {
    const firstOuter = vi.fn();
    const secondOuter = vi.fn();
    const onInner = vi.fn();

    function ReorderHarness({ outerFn }: { outerFn: () => void }) {
      useEscapeLayer(true, outerFn);
      useEscapeLayer(true, onInner);
      return null;
    }

    const addSpy = vi.spyOn(window, "addEventListener");
    const removeSpy = vi.spyOn(window, "removeEventListener");

    const { rerender, unmount } = render(<ReorderHarness outerFn={firstOuter} />);
    rerender(<ReorderHarness outerFn={secondOuter} />);

    // Inner must remain on top of the stack even after outer re-rendered with a new callback.
    dispatchEscape();
    expect(onInner).toHaveBeenCalledTimes(1);
    expect(firstOuter).not.toHaveBeenCalled();
    expect(secondOuter).not.toHaveBeenCalled();

    const keydownAdds = addSpy.mock.calls.filter(([type]) => type === "keydown").length;
    expect(keydownAdds).toBe(1);

    unmount();
    const keydownRemoves = removeSpy.mock.calls.filter(([type]) => type === "keydown").length;
    expect(keydownRemoves).toBe(1);

    dispatchEscape();
    expect(secondOuter).not.toHaveBeenCalled();
  });
});

describe("Modal", () => {
  it("renders accessible dialog attributes and supports close button and backdrop dismissal", () => {
    const onClose = vi.fn();
    render(
      <Modal labelledBy="modal-title" closeLabel="Close settings" onClose={onClose} size="md">
        <h2 id="modal-title">Routing Settings</h2>
        <p>Configure model routes</p>
      </Modal>,
    );

    const dialog = screen.getByRole("dialog");
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.getAttribute("aria-labelledby")).toBe("modal-title");
    expect(dialog.className).toContain("max-w-lg");

    const closeButtons = screen.getAllByRole("button", { name: "Close settings" });
    expect(closeButtons).toHaveLength(2);

    const dialogCloseBtn = within(dialog).getByRole("button", { name: "Close settings" });
    const backdropBtn = closeButtons.find((btn) => btn !== dialogCloseBtn);
    expect(backdropBtn).toBeTruthy();
    expect(backdropBtn?.getAttribute("tabindex")).toBe("-1");

    fireEvent.click(dialogCloseBtn);
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.click(backdropBtn!);
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("supports label, wide sizing, and stacked Modal LIFO Escape dismissal", () => {
    const onOuterClose = vi.fn();
    const onInnerClose = vi.fn();

    function StackedModals() {
      const [showInner, setShowInner] = useState(false);
      return (
        <>
          <Modal label="Outer dialog" closeLabel="Close outer" onClose={onOuterClose} wide>
            <p>Outer body</p>
            <button type="button" onClick={() => setShowInner(true)}>
              Open inner
            </button>
          </Modal>
          {showInner && (
            <Modal
              label="Inner dialog"
              closeLabel="Close inner"
              onClose={() => {
                onInnerClose();
                setShowInner(false);
              }}
            >
              <p>Inner body</p>
            </Modal>
          )}
        </>
      );
    }

    render(<StackedModals />);
    fireEvent.click(screen.getByRole("button", { name: "Open inner" }));

    const dialogs = screen.getAllByRole("dialog");
    expect(dialogs).toHaveLength(2);
    expect(dialogs[0].getAttribute("aria-label")).toBe("Outer dialog");
    expect(dialogs[0].className).toContain("max-w-3xl");
    expect(dialogs[1].getAttribute("aria-label")).toBe("Inner dialog");
    expect(dialogs[1].className).toContain("max-w-2xl");

    dispatchEscape();
    expect(onInnerClose).toHaveBeenCalledTimes(1);
    expect(onOuterClose).not.toHaveBeenCalled();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);

    dispatchEscape();
    expect(onOuterClose).toHaveBeenCalledTimes(1);
  });
});
