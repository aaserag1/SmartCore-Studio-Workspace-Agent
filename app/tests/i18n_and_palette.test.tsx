import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { House, KeyRound, MessageSquare } from "lucide-react";
import { STRINGS } from "../src/i18n";
import { CommandPalette } from "../src/components/layout/CommandPalette";
import type { StudioNavItem } from "../src/components/layout/useStudioController";
import { useEscapeLayer } from "../src/components/useEscapeLayer";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const SAMPLE_NAV_ITEMS: StudioNavItem[] = [
  { id: "home", label: "Home", icon: House },
  { id: "chat", label: "Chat Studio", icon: MessageSquare },
  { id: "keys", label: "Key Vault", icon: KeyRound },
];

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

describe("i18n STRINGS parity", () => {
  it("matches en and ar keys 1-to-1 with zero missing, extra, or empty values", () => {
    const enKeys = Object.keys(STRINGS.en).sort();
    const arKeys = Object.keys(STRINGS.ar).sort();

    expect(enKeys).toEqual(arKeys);
    expect(enKeys.length).toBeGreaterThan(0);

    for (const key of enKeys) {
      expect(typeof STRINGS.en[key]).toBe("string");
      expect(typeof STRINGS.ar[key]).toBe("string");
      expect(STRINGS.en[key].trim().length, `STRINGS.en.${key} is empty`).toBeGreaterThan(0);
      expect(STRINGS.ar[key].trim().length, `STRINGS.ar.${key} is empty`).toBeGreaterThan(0);
    }
  });
});

describe("CommandPalette", () => {
  it("filters navItems case-insensitively by label and id, and navigates on click", () => {
    const onClose = vi.fn();
    const onNavigate = vi.fn();
    const onOpenFolder = vi.fn();
    const onOpenQuickAddon = vi.fn();

    render(
      <CommandPalette
        open={true}
        t={STRINGS.en}
        navItems={SAMPLE_NAV_ITEMS}
        onClose={onClose}
        onNavigate={onNavigate}
        onOpenFolder={onOpenFolder}
        onOpenQuickAddon={onOpenQuickAddon}
      />,
    );

    const input = screen.getByLabelText(STRINGS.en.palettePlaceholder) as HTMLInputElement;

    // Match by label case-insensitively
    fireEvent.change(input, { target: { value: "CHAT STUDIO" } });
    expect(screen.getByRole("button", { name: /Chat Studio/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Key Vault/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Home/ })).toBeNull();

    // Match by id case-insensitively ("KEYS" -> "keys")
    fireEvent.change(input, { target: { value: "KEYS" } });
    const keysBtn = screen.getByRole("button", { name: /Key Vault/ });
    expect(screen.queryByRole("button", { name: /Chat Studio/ })).toBeNull();

    fireEvent.click(keysBtn);
    expect(onNavigate).toHaveBeenCalledWith("keys");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(input.value).toBe("");
  });

  it("triggers onOpenFolder and onOpenQuickAddon, closes, and resets query", () => {
    const onOpenFolder = vi.fn();
    const onOpenQuickAddon = vi.fn();

    function PaletteHarness() {
      const [open, setOpen] = useState(true);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            reopen
          </button>
          <CommandPalette
            open={open}
            t={STRINGS.en}
            navItems={SAMPLE_NAV_ITEMS}
            onClose={() => setOpen(false)}
            onNavigate={vi.fn()}
            onOpenFolder={onOpenFolder}
            onOpenQuickAddon={onOpenQuickAddon}
          />
        </>
      );
    }

    render(<PaletteHarness />);

    const input = screen.getByLabelText(STRINGS.en.palettePlaceholder) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "filter-text" } });
    fireEvent.click(screen.getByRole("button", { name: STRINGS.en.openFolderChat }));

    expect(onOpenFolder).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();

    // Reopen and verify query was reset
    fireEvent.click(screen.getByRole("button", { name: "reopen" }));
    expect((screen.getByLabelText(STRINGS.en.palettePlaceholder) as HTMLInputElement).value).toBe("");

    fireEvent.change(screen.getByLabelText(STRINGS.en.palettePlaceholder), { target: { value: "addon" } });
    fireEvent.click(screen.getByRole("button", { name: STRINGS.en.quickExtensionTitle }));

    expect(onOpenQuickAddon).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "reopen" }));
    expect((screen.getByLabelText(STRINGS.en.palettePlaceholder) as HTMLInputElement).value).toBe("");
  });

  it("resets query on backdrop click and Escape, and respects LIFO useEscapeLayer order", () => {
    const onOuterEscape = vi.fn();

    function StackedPaletteHarness() {
      const [open, setOpen] = useState(true);
      useEscapeLayer(true, onOuterEscape);
      return (
        <>
          <button type="button" onClick={() => setOpen(true)}>
            reopen
          </button>
          <CommandPalette
            open={open}
            t={STRINGS.en}
            navItems={SAMPLE_NAV_ITEMS}
            onClose={() => setOpen(false)}
            onNavigate={vi.fn()}
            onOpenFolder={vi.fn()}
            onOpenQuickAddon={vi.fn()}
          />
        </>
      );
    }

    render(<StackedPaletteHarness />);

    // Backdrop dismissal resets query
    fireEvent.change(screen.getByLabelText(STRINGS.en.palettePlaceholder), { target: { value: "stale" } });
    fireEvent.click(screen.getByRole("button", { name: STRINGS.en.closeMenu }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onOuterEscape).not.toHaveBeenCalled();

    // Reopen, type query, press Escape -> closes CommandPalette first (LIFO) without firing outer layer
    fireEvent.click(screen.getByRole("button", { name: "reopen" }));
    expect((screen.getByLabelText(STRINGS.en.palettePlaceholder) as HTMLInputElement).value).toBe("");
    fireEvent.change(screen.getByLabelText(STRINGS.en.palettePlaceholder), { target: { value: "esc-query" } });

    const ev1 = dispatchEscape();
    expect(ev1.defaultPrevented).toBe(true);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onOuterEscape).not.toHaveBeenCalled();

    // Reopen verifies query was cleared on Escape
    fireEvent.click(screen.getByRole("button", { name: "reopen" }));
    expect((screen.getByLabelText(STRINGS.en.palettePlaceholder) as HTMLInputElement).value).toBe("");

    // Close palette via Escape, then next Escape reaches outer layer
    dispatchEscape();
    expect(onOuterEscape).not.toHaveBeenCalled();
    dispatchEscape();
    expect(onOuterEscape).toHaveBeenCalledTimes(1);
  });
});
