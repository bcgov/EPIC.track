import {
  TemplateCheck,
  TemplateMilestone,
  TemplatePhase,
  WorkTemplate,
  WorkTemplateOptions,
  WorkTemplateVersion,
  WorkTemplateVersionSummary,
} from "models/workTemplate";
import {
  TrackTemplateCheckDto,
  TrackTemplateEventDto,
  TrackTemplatePhaseDto,
  TrackWorkTemplateDto,
  TrackWorkTemplateOptionsDto,
  TrackWorkTemplateVersionDto,
  TrackWorkTemplateVersionSummaryDto,
} from "./dto";

const toVersionSummary = (
  dto: TrackWorkTemplateVersionSummaryDto,
): WorkTemplateVersionSummary => ({
  id: dto.id,
  version: dto.version,
  status: dto.status,
  change_note: dto.change_note,
  based_on_version_id: dto.based_on_version_id,
  published_at: dto.published_at,
  published_by: dto.published_by,
});

export const toWorkTemplate = (dto: TrackWorkTemplateDto): WorkTemplate => ({
  id: dto.id,
  name: dto.name,
  work_type_id: dto.work_type_id,
  ea_act_id: dto.ea_act_id,
  ea_act_name: dto.ea_act_name,
  versions: dto.versions.map(toVersionSummary),
});

// The legacy template id is version 1's link to the xlsx tables, which an edited version doesn't keep.
const toMilestone = ({
  legacy_event_template_id: _legacy,
  ...milestone
}: TrackTemplateEventDto): TemplateMilestone => milestone;

const toPhase = (dto: TrackTemplatePhaseDto): TemplatePhase => ({
  ...dto,
  events: dto.events.map(toMilestone),
});

export const toWorkTemplateVersion = (
  dto: TrackWorkTemplateVersionDto,
): WorkTemplateVersion => ({
  ...toVersionSummary(dto),
  work_template_id: dto.work_template_id,
  work_template_name: dto.work_template_name,
  ea_act_name: dto.ea_act_name,
  work_type_id: dto.work_type_id,
  ea_act_id: dto.ea_act_id,
  rule_set: dto.rule_set,
  updated_at: dto.updated_at,
  problems: dto.problems,
  phases: dto.phases.map(toPhase),
});

export const toWorkTemplateOptions = (
  dto: TrackWorkTemplateOptionsDto,
): WorkTemplateOptions => dto;

export const toTemplateCheck = (dto: TrackTemplateCheckDto): TemplateCheck =>
  dto;
