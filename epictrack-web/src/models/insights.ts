export type PieChartData = {
  name: string;
  value: number;
};

export type WorkByType = {
  count: number;
  work_type: string;
  work_type_id: number;
};

export type WorkByYear = {
  id: number;
  count: number;
  year: string;
};

export type WorkStateByYear = {
  count: number;
  year: string;
  work_state: string;
};

export type AssessmentByPhase = {
  count: number;
  phase: string;
  phase_id: number;
};

export type WorkByTeam = {
  count: number;
  eao_team: string;
  eao_team_id: number;
};

export type WorkByLead = {
  count: number;
  work_lead: string;
  work_lead_id: number;
};

export type WorkByMinistry = {
  count: number;
  ministry: string;
  ministry_id: number;
};

export type WorkByFederalInvolvement = {
  count: number;
  federal_involvement: string;
  federal_involvement_id: number;
};

export type WorkByNation = {
  count: number;
  first_nation: string;
  first_nation_id: number;
};

export type WorkByStaff = {
  count: number;
  staff: string;
  staff_id: number;
};

export type WorkByRel = {
  count: number;
  rel_staff: string;
  rel_staff_id: number;
};

export type ProjectByType = {
  count: number;
  type: string;
  type_id: number;
};

export type ProjectBySubtype = {
  count: number;
  sub_type: string;
  sub_type_id: number;
};

export type TimeLimitStatus =
  "WITHIN" | "EXTENDED" | "AWAITING_APPROVAL" | "NOT_COVERED";

export type TimeLimitExtension = {
  days: number;
  actual_date: string | null;
  act_section: string | null;
  reason: string | null;
};

// One completed time limit: a phase, or the phases sharing one.
export type PhaseTimeLimitInsight = {
  work_id: number;
  work_title: string;
  work_type_name: string | null;
  ea_act_name: string | null;
  work_lead_name: string | null;
  eao_team_name: string | null;
  work_is_active: boolean;
  work_phase_ids: number[];
  phase_name: string;
  legislated: boolean;
  start_date: string | null;
  end_date: string | null;
  year_closed: number | null;
  time_limit: number;
  extension_days: number;
  awaiting_extension_days: number;
  suspended_days: number;
  time_allowed: number;
  days_taken: number;
  days_over_limit: number;
  days_over_allowed: number;
  status: TimeLimitStatus;
  responsibilities: string[];
  responsibility_notes: string[];
  extensions: TimeLimitExtension[];
};
