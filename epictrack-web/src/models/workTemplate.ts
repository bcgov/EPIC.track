export type WorkTemplateVersionStatus = "DRAFT" | "PUBLISHED" | "RETIRED";

export interface WorkTemplateVersionSummary {
  id: number;
  version: number;
  status: WorkTemplateVersionStatus;
  change_note: string | null;
  based_on_version_id: number | null;
  published_at: string | null;
  published_by: string | null;
}

export interface WorkTemplate {
  id: number;
  name: string;
  work_type_id: number;
  ea_act_id: number;
  ea_act_name: string;
  versions: WorkTemplateVersionSummary[];
}

/** A phase by its phase code, a milestone by its key. */
export interface TemplateEffect {
  kind: string;
  target_phase_code_id: number | null;
  target_event_key: string | null;
  params: Record<string, unknown>;
}

export interface TemplateOutcome {
  name: string;
  effects: TemplateEffect[];
}

export interface TemplateMilestone {
  key: string;
  name: string;
  event_type_id: number;
  event_category_id: number;
  visibility: string;
  event_position: string;
  role: string | null;
  /** Empty means the phase's START. */
  anchor_key: string | null;
  anchor_point: string;
  offset_days: number;
  number_of_days: number;
  multiple_days: boolean;
  repeatable: boolean;
  sets_work_start: boolean;
  sets_official_start: boolean;
  outcomes: TemplateOutcome[];
}

export interface TemplatePhase {
  phase_code_id: number;
  name: string;
  time_limit_kind: string;
  number_of_days: number;
  day_basis: string;
  start_usually_set_by: string;
  visibility: string;
  in_default_sequence: boolean;
  is_intake: boolean;
  requires_overage_responsibility: boolean;
  shares_previous_time_limit: boolean;
  starts_after_day_zero: boolean;
  /** Only a new phase's, taken when the draft is first saved. */
  color?: string;
  events: TemplateMilestone[];
}

/** A validator problem, and where it is. */
export interface TemplateProblem {
  message: string;
  phase_code_id: number | null;
  event_key: string | null;
  outcome_index: number | null;
  effect_index: number | null;
  field: string | null;
}

export interface WorkTemplateVersion extends WorkTemplateVersionSummary {
  work_template_id: number;
  work_template_name: string;
  ea_act_name: string;
  work_type_id: number;
  ea_act_id: number;
  rule_set: string;
  /** Sent back on a save, which is refused if the draft changed since. */
  updated_at: string | null;
  problems: TemplateProblem[];
  phases: TemplatePhase[];
}

export interface ParamChoice {
  value: number | string;
  label: string;
  is_active: boolean;
}

export interface EffectParam {
  name: string;
  types: string[];
  required: boolean;
  choices?: ParamChoice[];
}

export interface EffectKindOption {
  name: string;
  target: "phase" | "event" | null;
  target_required: boolean;
  params: EffectParam[];
}

export interface TemplateLookup {
  id: number;
  name: string;
  is_active: boolean;
}

/** What a template's versions can use. */
export interface WorkTemplateOptions {
  rule_set: string;
  roles: string[];
  effect_kinds: EffectKindOption[];
  event_types: TemplateLookup[];
  event_categories: TemplateLookup[];
}

/** A milestone a new work dates, and when. */
export interface PlannedMilestone {
  key: string;
  name: string;
  date: string;
}

/** A regular phase of a new work planned from a start date. */
export interface PlannedPhase {
  phase_code_id: number;
  name: string;
  start_date: string;
  end_date: string;
  milestones: PlannedMilestone[];
  /** Its milestones a new work leaves undated until they're added. */
  undated: number;
}

export interface TemplateFieldChange {
  field: string;
  old: unknown;
  new: unknown;
}

/** An item the draft added, removed, or changed from the version it's based on. */
export interface TemplateChange {
  action: "ADDED" | "REMOVED" | "CHANGED";
  item: "PHASE" | "MILESTONE" | "OUTCOME" | "EFFECT";
  label: string;
  phase_code_id: number | null;
  event_key: string | null;
  outcome_index: number | null;
  effect_index: number | null;
  moved: boolean;
  fields: TemplateFieldChange[];
}

/** What checking an unsaved draft gives. */
export interface TemplateCheck {
  problems: TemplateProblem[];
  /** Empty while an anchor problem stands, with the note saying why. */
  planned: PlannedPhase[] | null;
  planned_note: string | null;
  /** Empty for a version based on no other. */
  changes: TemplateChange[] | null;
}
