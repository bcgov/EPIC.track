import {
  TemplateChange,
  TemplateFieldChange,
  TemplateLookup,
  WorkTemplateOptions,
} from "models/workTemplate";
import {
  boundarySideLabel,
  dayBasisLabel,
  effectKindLabel,
  humanize,
  paramLabel,
  roleLabel,
  yesNo,
} from "./rules";

type Setting = { label: string; value?: (value: unknown) => string };

const valueOf = (value: unknown) => {
  if (value === null || value === undefined) return "None";
  if (typeof value === "boolean") return yesNo(value);
  return String(value);
};

const coded = (label: (code: string) => string) => (value: unknown) =>
  typeof value === "string" ? label(value) : valueOf(value);

const lookedUp = (lookups: TemplateLookup[]) => (value: unknown) =>
  lookups.find((lookup) => lookup.id === value)?.name ?? valueOf(value);

/** As the phase and milestone panels label them. */
const settings = (
  options: WorkTemplateOptions,
): Record<string, Record<string, Setting>> => ({
  PHASE: {
    name: { label: "Name" },
    time_limit_kind: { label: "Time limit kind", value: coded(humanize) },
    number_of_days: { label: "Time limit (days)" },
    day_basis: { label: "Counts from", value: coded(dayBasisLabel) },
    start_usually_set_by: {
      label: "Start usually set by",
      value: coded(boundarySideLabel),
    },
    visibility: { label: "Visibility", value: coded(humanize) },
    in_default_sequence: { label: "In the default sequence" },
    is_intake: { label: "Intake phase" },
    requires_overage_responsibility: {
      label: "Needs an overage responsibility",
    },
    shares_previous_time_limit: {
      label: "Shares the earlier legislated phase's time limit",
    },
    starts_after_day_zero: { label: "Starts the day after its Day Zero" },
  },
  MILESTONE: {
    phase: { label: "Phase" },
    name: { label: "Name" },
    event_type_id: { label: "Type", value: lookedUp(options.event_types) },
    event_category_id: {
      label: "Category",
      value: lookedUp(options.event_categories),
    },
    visibility: { label: "Visibility", value: coded(humanize) },
    event_position: { label: "Position", value: coded(humanize) },
    role: { label: "Role", value: coded(roleLabel) },
    anchor_key: {
      label: "Dated from",
      value: (value) => (value === null ? "The phase's start" : valueOf(value)),
    },
    anchor_point: { label: "From its", value: coded(humanize) },
    offset_days: { label: "Days after" },
    number_of_days: { label: "Number of days" },
    multiple_days: { label: "Multiple days" },
    repeatable: { label: "Repeatable" },
    sets_work_start: { label: "Sets the work's start" },
    sets_official_start: { label: "Sets the official start" },
  },
  EFFECT: {
    kind: { label: "Kind", value: coded(effectKindLabel) },
    target_phase_code_id: { label: "Target" },
    target_event_key: { label: "Target" },
  },
});

/** A param's name is its own across kinds, so its choices are found by name. */
const paramSetting = (name: string, options: WorkTemplateOptions): Setting => {
  const choices = options.effect_kinds
    .flatMap((kind) => kind.params)
    .find((param) => param.name === name && param.choices)?.choices;
  return {
    label: paramLabel(name),
    value: (value) =>
      choices?.find((choice) => choice.value === value)?.label ??
      valueOf(value),
  };
};

const detail = (
  item: string,
  change: TemplateFieldChange,
  options: WorkTemplateOptions,
) => {
  const setting = change.field.startsWith("params.")
    ? paramSetting(change.field.slice("params.".length), options)
    : (settings(options)[item]?.[change.field] ?? {
        label: humanize(change.field),
      });
  const show = setting.value ?? valueOf;
  return `${setting.label}: ${show(change.old)} → ${show(change.new)}`;
};

const ITEMS: Record<TemplateChange["item"], string> = {
  PHASE: "phase ",
  MILESTONE: "milestone ",
  OUTCOME: "outcome ",
  // Its label already says "effect N".
  EFFECT: "",
};

/** A change as a line naming the item, and one line per changed setting. */
export const describeChange = (
  change: TemplateChange,
  options: WorkTemplateOptions,
): { title: string; details: string[] } => {
  let verb = "Added";
  if (change.action === "REMOVED") verb = "Removed";
  if (change.action === "CHANGED")
    verb = change.fields.length ? "Changed" : "Moved";
  const moved = change.moved && change.fields.length ? ["Moved"] : [];
  return {
    title: `${verb} ${ITEMS[change.item]}${change.label}`,
    details: [
      ...moved,
      ...change.fields.map((field) => detail(change.item, field, options)),
    ],
  };
};

export const undatedLine = (count: number) =>
  count === 1
    ? "1 more milestone isn't dated until it's added."
    : `${count} more milestones aren't dated until they're added.`;

/** The problems shown are the last save's or the last check's, whichever came later. */
export const problemsLine = (
  count: number,
  from: "save" | "check",
  stale: boolean,
) => {
  let line = "No problems";
  if (count) line = `${count} ${count === 1 ? "problem" : "problems"}`;
  return stale
    ? `${line} as of the last ${from}. Check the draft to update them.`
    : line;
};
