import {
  EffectKindOption,
  EffectParam,
  TemplateEffect,
  TemplateMilestone,
  TemplatePhase,
  WorkTemplate,
  WorkTemplateVersion,
  WorkTemplateVersionSummary,
} from "models/workTemplate";

/** "TIME_LIMIT_EXTENSION" reads "Time limit extension". */
export const humanize = (code: string): string => {
  const words = code.toLowerCase().replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
};

export const yesNo = (value: boolean) => (value ? "Yes" : "No");

export const days = (count: number) =>
  `${count} ${Math.abs(count) === 1 ? "day" : "days"}`;

const DAY_BASIS_LABELS: Record<string, string> = {
  ZERO: "Day Zero",
  ONE: "Day One",
};

const BOUNDARY_SIDE_LABELS: Record<string, string> = {
  PREVIOUS_END: "The previous phase's end",
  OWN_START: "Its own start",
};

const EFFECT_KIND_LABELS: Record<string, string> = {
  SET_WORK_STATE: "Set the work state",
  END_PHASE_HERE: "End the phase here",
  SKIP_PHASES: "Skip phases",
  SKIP_EVENTS: "Skip milestones",
  ADD_PHASES: "Add a phase",
  ADD_OCCURRENCE: "Add another occurrence",
  ANCHOR_EVENT: "Date a milestone from this one",
  SET_DECISION_MAKER: "Set the decision maker",
  SET_WORK_START: "Set the work's start",
  CREATE_LINKED_WORK: "Create a linked work",
  SET_FEDERAL_INVOLVEMENT: "Set federal involvement",
  SET_PROJECT_STATUS: "Set the project's status",
  SET_PROJECT_STATE: "Set the project's state",
};

export const dayBasisLabel = (basis: string) =>
  DAY_BASIS_LABELS[basis] ?? humanize(basis);

export const boundarySideLabel = (side: string) =>
  BOUNDARY_SIDE_LABELS[side] ?? humanize(side);

/** A rule set can add kinds this list doesn't name. */
export const effectKindLabel = (kind: string) =>
  EFFECT_KIND_LABELS[kind] ?? humanize(kind);

export const roleLabel = (role: string) => humanize(role);

export const latestPublished = (
  template: WorkTemplate,
): WorkTemplateVersionSummary | undefined =>
  template.versions
    .filter((version) => version.status === "PUBLISHED")
    .reduce<WorkTemplateVersionSummary | undefined>(
      (latest, version) =>
        !latest || version.version > latest.version ? version : latest,
      undefined,
    );

export const draftOf = (
  template: WorkTemplate,
): WorkTemplateVersionSummary | undefined =>
  template.versions.find((version) => version.status === "DRAFT");

const findMilestone = (
  version: WorkTemplateVersion,
  key: string,
): { phase: TemplatePhase; milestone: TemplateMilestone } | undefined => {
  for (const phase of version.phases) {
    const milestone = phase.events.find((event) => event.key === key);
    if (milestone) return { phase, milestone };
  }
  return undefined;
};

export const anchorDescription = (
  milestone: TemplateMilestone,
  version: WorkTemplateVersion,
): string => {
  // The planner puts these on the phase's start and end, whatever their offset.
  if (milestone.event_position === "START") return "On the phase's start";
  if (milestone.event_position === "END") return "On the phase's end";
  let from = "the phase's start";
  if (milestone.anchor_key) {
    const anchor = findMilestone(version, milestone.anchor_key);
    const point = milestone.anchor_point === "END" ? "end" : "start";
    from = anchor
      ? `${anchor.milestone.name}'s ${point}`
      : "a milestone that isn't in this version";
  }
  const offset = milestone.offset_days;
  if (offset === 0) return `On ${from}`;
  return `${days(Math.abs(offset))} ${offset > 0 ? "after" : "before"} ${from}`;
};

export const NOT_IN_VERSION = "Not in this version";

export const effectTargetName = (
  effect: TemplateEffect,
  version: WorkTemplateVersion,
): string | undefined => {
  if (effect.target_phase_code_id !== null) {
    const phase = version.phases.find(
      (candidate) => candidate.phase_code_id === effect.target_phase_code_id,
    );
    return phase?.name ?? NOT_IN_VERSION;
  }
  if (effect.target_event_key !== null) {
    const found = findMilestone(version, effect.target_event_key);
    return found
      ? `${found.milestone.name} (${found.phase.name})`
      : NOT_IN_VERSION;
  }
  return undefined;
};

export const paramLabel = (name: string) =>
  humanize(name.endsWith("_id") ? name.slice(0, -3) : name);

const paramValue = (value: unknown, param?: EffectParam) => {
  if (value === null) return "None";
  if (typeof value === "boolean") return yesNo(value);
  const choice = param?.choices?.find((option) => option.value === value);
  return choice ? choice.label : String(value);
};

/** The effect's params in its kind's order, then any the kind doesn't name. */
export const effectParams = (
  effect: TemplateEffect,
  kind?: EffectKindOption,
): { label: string; value: string }[] => {
  const known = kind?.params ?? [];
  const names = [
    ...known.map((param) => param.name).filter((name) => name in effect.params),
    ...Object.keys(effect.params).filter(
      (name) => !known.some((param) => param.name === name),
    ),
  ];
  return names.map((name) => ({
    label: paramLabel(name),
    value: paramValue(
      effect.params[name],
      known.find((param) => param.name === name),
    ),
  }));
};
