import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { api } from "../src/api";
import { STRINGS } from "../src/i18n";
import { modeLabel, skillDescription, skillTitle } from "../src/components/skillHelpers";
import { useSlashCommands } from "../src/components/chat/useSlashCommands";
import type { SkillSummary } from "../src/types";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function makeSkill(overrides: Partial<SkillSummary>): SkillSummary {
  return {
    name: "review-pr",
    description: "Review pull requests for regressions",
    description_ar: "مراجعة طلبات الدمج",
    title_ar: "مراجعة الكود",
    mode: "workspace",
    allow_mutations: false,
    argument_hint: "<pr>",
    source: "project",
    editable: true,
    enabled: true,
    path: "skills/review-pr/SKILL.md",
    ...overrides,
  };
}

describe("skillHelpers", () => {
  it("selects localized title and description for Arabic with fallback to English/name", () => {
    const full = makeSkill({});
    const partial = makeSkill({ name: "plain-skill", title_ar: "", description_ar: "" });

    expect(skillTitle(full, STRINGS.ar)).toBe("مراجعة الكود");
    expect(skillTitle(full, STRINGS.en)).toBe("review-pr");
    expect(skillTitle(partial, STRINGS.ar)).toBe("plain-skill");

    expect(skillDescription(full, STRINGS.ar)).toBe("مراجعة طلبات الدمج");
    expect(skillDescription(full, STRINGS.en)).toBe("Review pull requests for regressions");
    expect(skillDescription(partial, STRINGS.ar)).toBe("Review pull requests for regressions");
  });

  it("maps every SkillMode and empty/null mode to localized labels", () => {
    expect(modeLabel("workspace", STRINGS.en)).toBe(STRINGS.en.skillsModeWorkspace);
    expect(modeLabel("computer", STRINGS.en)).toBe(STRINGS.en.skillsModeComputer);
    expect(modeLabel("browser", STRINGS.en)).toBe(STRINGS.en.skillsModeBrowser);
    expect(modeLabel("chat", STRINGS.en)).toBe(STRINGS.en.skillsModeChat);
    expect(modeLabel(null, STRINGS.en)).toBe(STRINGS.en.skillsModeAuto);
    expect(modeLabel("", STRINGS.en)).toBe(STRINGS.en.skillsModeAuto);

    expect(modeLabel("workspace", STRINGS.ar)).toBe(STRINGS.ar.skillsModeWorkspace);
    expect(modeLabel(null, STRINGS.ar)).toBe(STRINGS.ar.skillsModeAuto);
  });
});

describe("useSlashCommands", () => {
  it("loads skills with null or workspaceRoot, filters disabled skills, and ranks prefix matches before substring matches", async () => {
    const listSkillsSpy = vi.spyOn(api, "listSkills").mockImplementation(async (workspaceRoot) => {
      if (workspaceRoot === "/repo/project-a") {
        return {
          skills: [
            makeSkill({ name: "my-coder", title_ar: "", description_ar: "", mode: "chat", enabled: true }),
            makeSkill({ name: "coder", title_ar: "", description_ar: "", mode: "workspace", enabled: true }),
            makeSkill({ name: "disabled-coder", enabled: false }),
          ],
          errors: [],
        };
      }
      return {
        skills: [
          makeSkill({ name: "global-helper", mode: "browser", enabled: true }),
          makeSkill({ name: "hidden-global", enabled: false }),
        ],
        errors: [],
      };
    });

    const { result, rerender } = renderHook(
      ({ input, sending, workspaceRoot }: { input: string; sending: boolean; workspaceRoot?: string }) =>
        useSlashCommands(STRINGS.en, input, sending, workspaceRoot),
      { initialProps: { input: "/", sending: false, workspaceRoot: undefined as string | undefined } },
    );

    await waitFor(() => {
      expect(listSkillsSpy).toHaveBeenCalledWith(null);
      expect(result.current.slashItems.some((item) => item.name === "global-helper")).toBe(true);
    });
    expect(result.current.slashItems.some((item) => item.name === "hidden-global")).toBe(false);
    expect(result.current.slashItems.map((item) => item.name)).toEqual([
      "global-helper",
      "pc",
      "web",
      "image",
    ]);
    expect(result.current.slashOpen).toBe(true);

    rerender({ input: "/co", sending: false, workspaceRoot: "/repo/project-a" });
    await waitFor(() => {
      expect(listSkillsSpy).toHaveBeenCalledWith("/repo/project-a");
      expect(result.current.slashItems.map((item) => item.name)).toEqual(["coder", "my-coder"]);
    });
    expect(result.current.slashItems[0]).toMatchObject({
      name: "coder",
      mode: "workspace",
      builtin: false,
      hint: "<pr>",
    });
    expect(result.current.slashOpen).toBe(true);
  });

  it("closes on sending, non-slash input, or dismissal, resets on query change, and caps results at 12", async () => {
    const manySkills = Array.from({ length: 15 }, (_, idx) =>
      makeSkill({ name: `skill-${String(idx).padStart(2, "0")}`, enabled: true }),
    );
    vi.spyOn(api, "listSkills").mockResolvedValue({ skills: manySkills, errors: [] });

    const { result, rerender } = renderHook(
      ({ input, sending }: { input: string; sending: boolean }) => useSlashCommands(STRINGS.ar, input, sending),
      { initialProps: { input: "/", sending: false } },
    );

    await waitFor(() => {
      expect(result.current.slashItems).toHaveLength(12);
    });
    expect(result.current.slashItems[0].title).toBe("مراجعة الكود");
    expect(result.current.slashOpen).toBe(true);

    act(() => {
      result.current.setSlashIndex(4);
      result.current.setSlashDismissed(true);
    });
    expect(result.current.slashOpen).toBe(false);

    // Leaving slash query clears slashDismissed and resets slashIndex.
    rerender({ input: "plain message", sending: false });
    expect(result.current.slashItems).toEqual([]);
    expect(result.current.slashOpen).toBe(false);
    expect(result.current.slashIndex).toBe(0);

    rerender({ input: "/im", sending: false });
    expect(result.current.slashOpen).toBe(true);
    expect(result.current.slashItems.map((item) => item.name)).toEqual(["image"]);
    expect(result.current.slashItems[0].builtin).toBe(true);

    // Sending suppresses the menu even with a valid slash query.
    rerender({ input: "/im", sending: true });
    expect(result.current.slashOpen).toBe(false);

    // Arguments after a space do not keep the command menu open.
    rerender({ input: "/pc ls -la", sending: false });
    expect(result.current.slashItems).toEqual([]);
    expect(result.current.slashOpen).toBe(false);
  });
});
