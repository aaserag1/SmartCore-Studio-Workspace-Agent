import type { SkillMode, SkillSummary } from "../types";

export function skillTitle(skill: Pick<SkillSummary, "name" | "title_ar">, t: Record<string, string>): string {
  return t.skillsLocale === "ar" && skill.title_ar ? skill.title_ar : skill.name;
}

export function skillDescription(
  skill: Pick<SkillSummary, "description" | "description_ar">,
  t: Record<string, string>,
): string {
  return t.skillsLocale === "ar" && skill.description_ar ? skill.description_ar : skill.description;
}

export function modeLabel(mode: SkillMode | null | "", t: Record<string, string>): string {
  switch (mode) {
    case "workspace":
      return t.skillsModeWorkspace;
    case "computer":
      return t.skillsModeComputer;
    case "browser":
      return t.skillsModeBrowser;
    case "chat":
      return t.skillsModeChat;
    default:
      return t.skillsModeAuto;
  }
}
