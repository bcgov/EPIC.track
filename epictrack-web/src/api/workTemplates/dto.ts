/** WorkTemplateResponseSchema, WorkTemplateVersionSchema plus version_tree, and the options and check endpoints. */
import {
  TemplateCheck,
  TemplateOutcome,
  TemplateProblem,
  WorkTemplateOptions,
  WorkTemplateVersionStatus,
} from "models/workTemplate";

export interface TrackWorkTemplateVersionSummaryDto {
  id: number;
  work_template_id: number;
  version: number;
  status: WorkTemplateVersionStatus;
  change_note: string | null;
  based_on_version_id: number | null;
  published_at: string | null;
  published_by: string | null;
}

export interface TrackWorkTemplateDto {
  id: number;
  work_type_id: number;
  ea_act_id: number;
  ea_act_name: string;
  name: string;
  versions: TrackWorkTemplateVersionSummaryDto[];
}

export interface TrackTemplateEventDto {
  key: string;
  name: string;
  event_type_id: number;
  event_category_id: number;
  visibility: string;
  event_position: string;
  role: string | null;
  anchor_key: string | null;
  anchor_point: string;
  offset_days: number;
  number_of_days: number;
  multiple_days: boolean;
  repeatable: boolean;
  sets_work_start: boolean;
  sets_official_start: boolean;
  legacy_event_template_id: number | null;
  outcomes: TemplateOutcome[];
}

export interface TrackTemplatePhaseDto {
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
  events: TrackTemplateEventDto[];
}

export interface TrackWorkTemplateVersionDto extends TrackWorkTemplateVersionSummaryDto {
  work_template_name: string;
  ea_act_name: string;
  work_type_id: number;
  ea_act_id: number;
  rule_set: string;
  updated_at: string | null;
  problems: TemplateProblem[];
  phases: TrackTemplatePhaseDto[];
}

export type TrackWorkTemplateOptionsDto = WorkTemplateOptions;

export type TrackTemplateCheckDto = TemplateCheck;
