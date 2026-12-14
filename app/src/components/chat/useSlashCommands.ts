import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import type { SkillSummary } from "../../types";
import { skillDescription, skillTitle } from "../skillHelpers";
import { type SlashItem } from "./SlashMenu";

export function useSlashCommands(
  t: Record<string, string>,
  input: string,
  sending: boolean,
  workspaceRoot?: string,
) {
  const [skills, setSkills] = useState<SkillSummary[]>([]);
  const [slashIndex, setSlashIndex] = useState(0);
  const [slashDismissed, setSlashDismissed] = useState(false);

  // Skills for the "/" command menu (project skills depend on the attached folder).
  useEffect(() => {
    let active = true;
    api
      .listSkills(workspaceRoot ?? null)
      .then((res) => {
        if (active) setSkills(res.skills.filter((skill) => skill.enabled));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [workspaceRoot]);

  const slashQuery = /^\/([a-z0-9-]*)$/i.exec(input)?.[1]?.toLowerCase() ?? null;
  const slashItems = useMemo(() => {
    if (slashQuery === null) return [];
    const builtins: SlashItem[] = [
      { name: "pc", title: t.chatComputer, description: t.slashPcDesc, hint: "<task>", builtin: true },
      { name: "web", title: t.chatWeb, description: t.slashWebDesc, hint: "<task>", builtin: true },
      { name: "image", title: "Image", description: t.slashImageDesc, hint: "<prompt>", builtin: true },
    ];
    const fromSkills: SlashItem[] = skills.map((skill) => ({
      name: skill.name,
      title: skillTitle(skill, t),
      description: skillDescription(skill, t),
      hint: skill.argument_hint,
      mode: skill.mode,
      builtin: false,
    }));
    const all = [...fromSkills, ...builtins];
    const starts = all.filter((item) => item.name.startsWith(slashQuery));
    const contains = all.filter((item) => !item.name.startsWith(slashQuery) && item.name.includes(slashQuery));
    return [...starts, ...contains].slice(0, 12);
  }, [slashQuery, skills, t]);
  const slashOpen = slashItems.length > 0 && !slashDismissed && !sending;

  useEffect(() => {
    setSlashIndex(0);
    if (slashQuery === null) setSlashDismissed(false);
  }, [slashQuery]);

  return { slashOpen, slashItems, slashIndex, setSlashIndex, setSlashDismissed };
}
