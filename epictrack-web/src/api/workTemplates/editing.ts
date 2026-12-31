import {
  TemplateEffect,
  TemplateMilestone,
  TemplateOutcome,
  TemplatePhase,
  TemplateProblem,
} from "models/workTemplate";

/** The values the API accepts (workplan/core/template.py). */
export const TIME_LIMIT_KINDS = ["FREE", "SET", "LEGISLATED"];
export const DAY_BASES = ["ZERO", "ONE"];
export const BOUNDARY_SIDES = ["PREVIOUS_END", "OWN_START"];
export const PHASE_VISIBILITIES = ["REGULAR", "HIDDEN"];
export const EVENT_POSITIONS = ["START", "INTERMEDIATE", "END"];
export const EVENT_VISIBILITIES = [
  "MANDATORY",
  "SUGGESTED",
  "OPTIONAL",
  "HIDDEN",
];
export const ANCHOR_POINTS = ["START", "END"];

export type Step = -1 | 1;

/** Milestones go by key, which is unique across the version. */
export type DraftAction =
  | { type: "setPhase"; phaseCode: number; changes: Partial<TemplatePhase> }
  | { type: "addPhase"; phase: TemplatePhase; after?: number }
  | { type: "removePhase"; phaseCode: number }
  | { type: "movePhase"; phaseCode: number; by: Step }
  | { type: "setMilestone"; key: string; changes: Partial<TemplateMilestone> }
  | { type: "addMilestone"; phaseCode: number; milestone: TemplateMilestone }
  | { type: "removeMilestone"; key: string }
  | { type: "moveMilestone"; key: string; by: Step }
  | { type: "addOutcome"; key: string; outcome: TemplateOutcome }
  | { type: "setOutcome"; key: string; index: number; name: string }
  | { type: "removeOutcome"; key: string; index: number }
  | { type: "moveOutcome"; key: string; index: number; by: Step }
  | { type: "addEffect"; key: string; outcome: number; effect: TemplateEffect }
  | {
      type: "setEffect";
      key: string;
      outcome: number;
      index: number;
      effect: TemplateEffect;
    }
  | { type: "removeEffect"; key: string; outcome: number; index: number }
  | {
      type: "moveEffect";
      key: string;
      outcome: number;
      index: number;
      by: Step;
    };

/** A milestone's type and category when there's none to copy. */
export interface MilestoneLookups {
  event_type_id: number;
  event_category_id: number;
}

const move = <T>(items: T[], index: number, by: Step): T[] => {
  const to = index + by;
  if (index < 0 || to < 0 || to >= items.length) return items;
  const moved = [...items];
  [moved[index], moved[to]] = [moved[to], moved[index]];
  return moved;
};

const without = <T>(items: T[], index: number) =>
  items.filter((_, position) => position !== index);

const mapMilestones = (
  phases: TemplatePhase[],
  change: (milestone: TemplateMilestone) => TemplateMilestone,
) => phases.map((phase) => ({ ...phase, events: phase.events.map(change) }));

const mapEffects = (
  phases: TemplatePhase[],
  change: (effect: TemplateEffect) => TemplateEffect,
) =>
  mapMilestones(phases, (milestone) => ({
    ...milestone,
    outcomes: milestone.outcomes.map((outcome) => ({
      ...outcome,
      effects: outcome.effects.map(change),
    })),
  }));

// The API saves these as none too, and the problems name them.
const clearTargets = (
  phases: TemplatePhase[],
  phaseCode: number | null,
  keys: string[],
) =>
  mapEffects(phases, (effect) => ({
    ...effect,
    target_phase_code_id:
      effect.target_phase_code_id === phaseCode
        ? null
        : effect.target_phase_code_id,
    target_event_key:
      effect.target_event_key && keys.includes(effect.target_event_key)
        ? null
        : effect.target_event_key,
  }));

const changeMilestone = (
  phases: TemplatePhase[],
  key: string,
  change: (milestone: TemplateMilestone) => TemplateMilestone,
) =>
  phases.map((phase) =>
    phase.events.some((event) => event.key === key)
      ? {
          ...phase,
          events: phase.events.map((event) =>
            event.key === key ? change(event) : event,
          ),
        }
      : phase,
  );

const changeOutcomes = (
  phases: TemplatePhase[],
  key: string,
  change: (outcomes: TemplateOutcome[]) => TemplateOutcome[],
) =>
  changeMilestone(phases, key, (milestone) => ({
    ...milestone,
    outcomes: change(milestone.outcomes),
  }));

const changeEffects = (
  phases: TemplatePhase[],
  key: string,
  outcome: number,
  change: (effects: TemplateEffect[]) => TemplateEffect[],
) =>
  changeOutcomes(phases, key, (outcomes) =>
    outcomes.map((each, index) =>
      index === outcome ? { ...each, effects: change(each.effects) } : each,
    ),
  );

const phaseIndex = (phases: TemplatePhase[], code: number) =>
  phases.findIndex((phase) => phase.phase_code_id === code);

export const editPhases = (
  phases: TemplatePhase[],
  action: DraftAction,
): TemplatePhase[] => {
  switch (action.type) {
    case "setPhase":
      return phases.map((phase) =>
        phase.phase_code_id === action.phaseCode
          ? { ...phase, ...action.changes }
          : phase,
      );
    case "addPhase": {
      const after =
        action.after === undefined
          ? phases.length
          : phaseIndex(phases, action.after) + 1;
      return [...phases.slice(0, after), action.phase, ...phases.slice(after)];
    }
    case "removePhase": {
      const removed = phases[phaseIndex(phases, action.phaseCode)];
      if (!removed) return phases;
      return clearTargets(
        phases.filter((phase) => phase !== removed),
        action.phaseCode,
        removed.events.map((event) => event.key),
      );
    }
    case "movePhase":
      return move(phases, phaseIndex(phases, action.phaseCode), action.by);
    case "setMilestone":
      return changeMilestone(phases, action.key, (milestone) => {
        const changed = { ...milestone, ...action.changes };
        // The planner puts these on the phase's start and end.
        return changed.event_position === "INTERMEDIATE"
          ? changed
          : { ...changed, anchor_key: null };
      });
    case "addMilestone":
      return phases.map((phase) => {
        if (phase.phase_code_id !== action.phaseCode) return phase;
        const end = phase.events.findIndex(
          (event) => event.event_position === "END",
        );
        const at = end === -1 ? phase.events.length : end;
        return {
          ...phase,
          events: [
            ...phase.events.slice(0, at),
            action.milestone,
            ...phase.events.slice(at),
          ],
        };
      });
    case "removeMilestone":
      return clearTargets(
        phases.map((phase) => ({
          ...phase,
          events: phase.events.filter((event) => event.key !== action.key),
        })),
        null,
        [action.key],
      );
    case "moveMilestone": {
      const phase = phases.find((each) =>
        each.events.some((event) => event.key === action.key),
      );
      if (!phase) return phases;
      const index = phase.events.findIndex((event) => event.key === action.key);
      const events = move(phase.events, index, action.by);
      return events === phase.events
        ? phases
        : phases.map((each) => (each === phase ? { ...each, events } : each));
    }
    case "addOutcome":
      return changeOutcomes(phases, action.key, (outcomes) => [
        ...outcomes,
        action.outcome,
      ]);
    case "setOutcome":
      return changeOutcomes(phases, action.key, (outcomes) =>
        outcomes.map((outcome, index) =>
          index === action.index ? { ...outcome, name: action.name } : outcome,
        ),
      );
    case "removeOutcome":
      return changeOutcomes(phases, action.key, (outcomes) =>
        without(outcomes, action.index),
      );
    case "moveOutcome":
      return changeOutcomes(phases, action.key, (outcomes) =>
        move(outcomes, action.index, action.by),
      );
    case "addEffect":
      return changeEffects(phases, action.key, action.outcome, (effects) => [
        ...effects,
        action.effect,
      ]);
    case "setEffect":
      return changeEffects(phases, action.key, action.outcome, (effects) =>
        effects.map((effect, index) =>
          index === action.index ? action.effect : effect,
        ),
      );
    case "removeEffect":
      return changeEffects(phases, action.key, action.outcome, (effects) =>
        without(effects, action.index),
      );
    case "moveEffect":
      return changeEffects(phases, action.key, action.outcome, (effects) =>
        move(effects, action.index, action.by),
      );
  }
};

const lookupsOf = (
  milestone: TemplateMilestone | undefined,
  fallback: MilestoneLookups,
): MilestoneLookups =>
  milestone
    ? {
        event_type_id: milestone.event_type_id,
        event_category_id: milestone.event_category_id,
      }
    : fallback;

const milestoneWith = (
  key: string,
  name: string,
  lookups: MilestoneLookups,
  event_position: string,
): TemplateMilestone => ({
  key,
  name,
  ...lookups,
  visibility: "MANDATORY",
  event_position,
  role: null,
  anchor_key: null,
  anchor_point: "START",
  offset_days: 0,
  number_of_days: 0,
  multiple_days: false,
  repeatable: false,
  sets_work_start: false,
  sets_official_start: false,
  outcomes: [],
});

/** A new phase; its negative code stands in until the save makes one. */
export const newPhase = (
  phases: TemplatePhase[],
  [startKey, endKey]: [string, string],
  fallback: MilestoneLookups,
): TemplatePhase => {
  const milestones = phases.flatMap((phase) => phase.events);
  const like = (position: string) =>
    lookupsOf(
      milestones.find((event) => event.event_position === position),
      fallback,
    );
  const name = "New phase";
  return {
    phase_code_id:
      Math.min(0, ...phases.map((phase) => phase.phase_code_id)) - 1,
    name,
    time_limit_kind: "FREE",
    number_of_days: 0,
    day_basis: "ONE",
    start_usually_set_by: "PREVIOUS_END",
    visibility: "REGULAR",
    in_default_sequence: true,
    is_intake: false,
    requires_overage_responsibility: false,
    shares_previous_time_limit: false,
    starts_after_day_zero: false,
    events: [
      milestoneWith(startKey, `Start of ${name}`, like("START"), "START"),
      milestoneWith(endKey, `End of ${name}`, like("END"), "END"),
    ],
  };
};

export const newMilestone = (
  phase: TemplatePhase,
  key: string,
  fallback: MilestoneLookups,
): TemplateMilestone =>
  milestoneWith(
    key,
    "New milestone",
    lookupsOf(phase.events[0], fallback),
    "INTERMEDIATE",
  );

/** Milestones outside `keys` dated from one of them, which removing them would quietly re-date. */
export const datedFrom = (phases: TemplatePhase[], keys: string[]) =>
  phases
    .flatMap((phase) => phase.events)
    .filter(
      (milestone) =>
        !keys.includes(milestone.key) &&
        milestone.anchor_key !== null &&
        keys.includes(milestone.anchor_key),
    );

/** The API refuses a blank phase, milestone or outcome name. */
export const hasBlankName = (phases: TemplatePhase[]) =>
  phases.some(
    (phase) =>
      !phase.name.trim() ||
      phase.events.some(
        (milestone) =>
          !milestone.name.trim() ||
          milestone.outcomes.some((outcome) => !outcome.name.trim()),
      ),
  );

export const versionProblems = (problems: TemplateProblem[]) =>
  problems.filter(
    (problem) => problem.phase_code_id === null && problem.event_key === null,
  );

export const phaseProblems = (problems: TemplateProblem[], code: number) =>
  problems.filter(
    (problem) => problem.phase_code_id === code && problem.event_key === null,
  );

/** Its own, its outcomes' and its effects'. */
export const milestoneProblems = (problems: TemplateProblem[], key: string) =>
  problems.filter((problem) => problem.event_key === key);
