import {
  TemplateCheck,
  TemplateMilestone,
  TemplatePhase,
  WorkTemplateOptions,
  WorkTemplateVersion,
} from "models/workTemplate";

const milestone = (
  key: string,
  name: string,
  overrides: Partial<TemplateMilestone> = {},
): TemplateMilestone => ({
  key,
  name,
  event_type_id: 1,
  event_category_id: 1,
  visibility: "MANDATORY",
  event_position: "INTERMEDIATE",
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
  ...overrides,
});

const phase = (
  phase_code_id: number,
  name: string,
  events: TemplateMilestone[],
  overrides: Partial<TemplatePhase> = {},
): TemplatePhase => ({
  phase_code_id,
  name,
  time_limit_kind: "LEGISLATED",
  number_of_days: 56,
  day_basis: "ZERO",
  start_usually_set_by: "PREVIOUS_END",
  visibility: "REGULAR",
  in_default_sequence: true,
  is_intake: false,
  requires_overage_responsibility: true,
  shares_previous_time_limit: false,
  starts_after_day_zero: false,
  events,
  ...overrides,
});

export const versionFixture: WorkTemplateVersion = {
  id: 21,
  work_template_id: 1,
  work_template_name: "Project Notification",
  ea_act_name: "EA Act (2018)",
  work_type_id: 1,
  ea_act_id: 3,
  rule_set: "EAO",
  version: 2,
  status: "PUBLISHED",
  change_note: "Shorter review",
  based_on_version_id: 20,
  published_at: "2026-12-29T18:00:00+00:00",
  published_by: "jdoe@idir",
  updated_at: null,
  problems: [],
  phases: [
    phase(
      10,
      "Notification Intake",
      [
        milestone("k-start-1", "Start of Notification Intake", {
          event_position: "START",
        }),
        milestone("k-deleg", "Delegation of PN Decision", {
          event_type_id: 2,
          visibility: "OPTIONAL",
          offset_days: 5,
          outcomes: [
            {
              name: "CEAO's Decision",
              effects: [
                {
                  kind: "SET_DECISION_MAKER",
                  target_phase_code_id: null,
                  target_event_key: null,
                  params: { position_id: 3 },
                },
                {
                  kind: "SKIP_PHASES",
                  target_phase_code_id: 12,
                  target_event_key: null,
                  params: {},
                },
                {
                  kind: "ADD_OCCURRENCE",
                  target_phase_code_id: null,
                  target_event_key: "k-decision",
                  params: {
                    offset_days: 60,
                    visibility: "MANDATORY",
                    from_phase_start: true,
                  },
                },
              ],
            },
          ],
        }),
        milestone("k-end-1", "Last Day of Intake Phase", {
          event_position: "END",
        }),
      ],
      {
        time_limit_kind: "FREE",
        number_of_days: 21,
        day_basis: "ONE",
        is_intake: true,
        requires_overage_responsibility: false,
      },
    ),
    phase(11, "Notification Review", [
      milestone("k-start-2", "Start of Notification Review", {
        event_position: "START",
      }),
      milestone("k-comment", "Comment Period", {
        event_category_id: 2,
        number_of_days: 30,
        multiple_days: true,
        anchor_key: "k-start-2",
        offset_days: 7,
      }),
      milestone("k-close", "Comment Period Closes", {
        anchor_key: "k-comment",
        anchor_point: "END",
        offset_days: -1,
      }),
      milestone("k-decision", "Decision: Project Notification", {
        event_type_id: 2,
        visibility: "HIDDEN",
        repeatable: true,
        outcomes: [
          {
            name: "No Further Review Required",
            effects: [
              {
                kind: "SET_WORK_STATE",
                target_phase_code_id: null,
                target_event_key: null,
                params: { work_state: "COMPLETED" },
              },
            ],
          },
        ],
      }),
      milestone("k-end-2", "Project Notification Report referred", {
        event_position: "END",
        role: "TIME_LIMIT_EXTENSION",
      }),
    ]),
    phase(
      12,
      "Notification Decision",
      [
        milestone("k-start-3", "Start of Notification Decision", {
          event_position: "START",
        }),
        milestone("k-end-3", "Notification Decision", {
          event_position: "END",
        }),
      ],
      {
        number_of_days: 4,
        day_basis: "ONE",
        shares_previous_time_limit: true,
      },
    ),
    phase(
      13,
      "Revised Project Notification Development",
      [
        milestone("k-start-4", "Start of Revised Development", {
          event_position: "START",
        }),
        milestone("k-end-4", "Revised Project Notification Submitted", {
          event_position: "END",
        }),
      ],
      {
        time_limit_kind: "FREE",
        number_of_days: 21,
        day_basis: "ONE",
        visibility: "HIDDEN",
        in_default_sequence: false,
        requires_overage_responsibility: false,
      },
    ),
  ],
};

export const draftFixture: WorkTemplateVersion = {
  ...versionFixture,
  id: 22,
  version: 3,
  status: "DRAFT",
  change_note: null,
  based_on_version_id: 21,
  published_at: null,
  published_by: null,
  updated_at: "2026-12-30T20:00:00.123456+00:00",
  problems: [
    {
      message: "Notification Review: number_of_days is negative",
      phase_code_id: 11,
      event_key: null,
      outcome_index: null,
      effect_index: null,
      field: "number_of_days",
    },
    {
      message:
        "Notification Intake / Delegation of PN Decision / CEAO's Decision: SET_DECISION_MAKER needs param 'position_id'",
      phase_code_id: 10,
      event_key: "k-deleg",
      outcome_index: 0,
      effect_index: 0,
      field: "params.position_id",
    },
    {
      message:
        "More than one milestone has sets_work_start: Start of Notification Intake, Delegation of PN Decision",
      phase_code_id: null,
      event_key: null,
      outcome_index: null,
      effect_index: null,
      field: "sets_work_start",
    },
  ],
};

export const optionsFixture: WorkTemplateOptions = {
  rule_set: "EAO",
  roles: ["TIME_LIMIT_EXTENSION", "TIME_LIMIT_RESUMPTION"],
  effect_kinds: [
    {
      name: "SET_WORK_STATE",
      target: null,
      target_required: true,
      params: [
        {
          name: "work_state",
          types: ["str"],
          required: true,
          choices: [
            { value: "IN_PROGRESS", label: "In progress", is_active: true },
            { value: "COMPLETED", label: "Completed", is_active: true },
          ],
        },
      ],
    },
    {
      name: "SKIP_PHASES",
      target: "phase",
      target_required: false,
      params: [{ name: "all_later", types: ["bool"], required: false }],
    },
    {
      name: "ADD_OCCURRENCE",
      target: "event",
      target_required: true,
      params: [
        { name: "offset_days", types: ["int"], required: true },
        {
          name: "visibility",
          types: ["str"],
          required: true,
          choices: [
            { value: "MANDATORY", label: "Mandatory", is_active: true },
            { value: "HIDDEN", label: "Hidden", is_active: true },
          ],
        },
        { name: "from_phase_start", types: ["bool"], required: false },
        { name: "name", types: ["str"], required: false },
      ],
    },
    {
      name: "SET_DECISION_MAKER",
      target: null,
      target_required: true,
      params: [
        {
          name: "position_id",
          types: ["int"],
          required: true,
          choices: [
            { value: 3, label: "CEAO", is_active: true },
            { value: 4, label: "Minister", is_active: false },
          ],
        },
      ],
    },
  ],
  event_types: [
    { id: 1, name: "Milestone", is_active: true },
    { id: 2, name: "Decision", is_active: true },
  ],
  event_categories: [
    { id: 1, name: "Milestone", is_active: true },
    { id: 2, name: "Calendar", is_active: true },
  ],
};

/** What checking draftFixture's tree gives, as the check endpoint sends it. */
export const checkFixture: TemplateCheck = {
  problems: [
    {
      message: "Notification Review / Comment Period: its anchors form a cycle",
      phase_code_id: 11,
      event_key: "k-comment",
      outcome_index: null,
      effect_index: null,
      field: "anchor_key",
    },
  ],
  planned: [
    {
      phase_code_id: 10,
      name: "Notification Intake",
      start_date: "2027-03-01",
      end_date: "2027-03-21",
      milestones: [
        {
          key: "k-start-1",
          name: "Start of Notification Intake",
          date: "2027-03-01",
        },
        {
          key: "k-end-1",
          name: "Last Day of Intake Phase",
          date: "2027-03-21",
        },
      ],
      undated: 1,
    },
    {
      phase_code_id: 11,
      name: "Notification Review",
      start_date: "2027-03-22",
      end_date: "2027-05-17",
      milestones: [
        {
          key: "k-start-2",
          name: "Start of Notification Review",
          date: "2027-03-22",
        },
      ],
      undated: 0,
    },
  ],
  planned_note: null,
  changes: [
    {
      action: "CHANGED",
      item: "PHASE",
      label: "Notification Review",
      phase_code_id: 11,
      event_key: null,
      outcome_index: null,
      effect_index: null,
      moved: false,
      fields: [{ field: "number_of_days", old: 60, new: 56 }],
    },
    {
      action: "ADDED",
      item: "MILESTONE",
      label: "Notification Review / Site visit",
      phase_code_id: 11,
      event_key: "k-visit",
      outcome_index: null,
      effect_index: null,
      moved: false,
      fields: [],
    },
  ],
};
