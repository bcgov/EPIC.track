// The 30-60-90 as the API sends it: top-level dates as RFC 1123 strings, issue dates as ISO.
const gmt = (isoDate: string) => new Date(isoDate).toUTCString();

type ThirtySixtyNinetyWork = {
  workId: number;
  projectName: string;
  eventTitle: string;
  eventType: "decision_referral" | "work_issue" | "pcp" | "other";
  eventTypeId: number | null;
  eventDate: string;
  issues?: object[];
  // Fields that differ from the defaults below
  fields?: Record<string, unknown>;
};

function thirtySixtyNinetyGroup(work: ThirtySixtyNinetyWork) {
  const isIssue = work.eventType === "work_issue";
  return {
    group: work.workId,
    items: [
      {
        actual_date: null,
        anticipated_decision_date: isIssue ? null : gmt(work.eventDate),
        decision_information: null,
        event_configuration_id: isIssue ? null : work.workId * 10,
        event_date: gmt(work.eventDate),
        event_description: null,
        event_id: isIssue ? null : work.workId * 100,
        event_title: work.eventTitle,
        event_type: work.eventType,
        event_type_id: work.eventTypeId,
        milestone_id: isIssue ? null : 1,
        oldest_update: gmt("2026-11-25T08:00:00Z"),
        pecp_explanation: null,
        project_id: work.workId,
        project_name: work.projectName,
        sl_no: 1,
        status_date_updated: gmt("2026-11-25T08:00:00Z"),
        status_staleness: "GOOD",
        work_id: work.workId,
        work_issues: work.issues ?? [],
        work_report_title: "Project Notification",
        work_short_description: `${work.projectName} description`,
        work_status_text: `${work.projectName} status`,
        ...work.fields,
      },
    ],
  };
}

function issue(
  id: number,
  title: string,
  latestUpdate: object,
  fields: Record<string, unknown> = {},
) {
  return {
    expected_resolution_date: "2027-03-01T08:00:00+00:00",
    id,
    is_active: true,
    is_high_priority: true,
    is_resolved: false,
    latest_update: latestUpdate,
    start_date: "2026-06-18T07:00:00+00:00",
    title,
    work_id: 103,
    ...fields,
  };
}

const approvedUpdate = (
  id: number,
  postedDate: string,
  description: string,
) => ({
  description,
  id: id * 10,
  is_active: true,
  is_approved: true,
  posted_date: postedDate,
  staleness: "GOOD",
  work_issue_id: id,
});

export const MOCK_306090_WORKS = {
  referral: {
    workId: 101,
    projectName: "Cedar Ridge Mine",
    eventTitle: "Project Notification Report referred to Decision Maker",
    eventType: "decision_referral",
    eventTypeId: 5,
    eventDate: "2026-12-04T08:00:00Z",
    fields: { decision_information: "Referral notes" },
  },
  decision: {
    workId: 102,
    projectName: "Harbour Expansion",
    eventTitle: "Amendment Decision",
    eventType: "decision_referral",
    eventTypeId: 15,
    // Made before the report date, so it has an actual date and isn't overdue
    eventDate: "2026-12-08T08:00:00Z",
    fields: { actual_date: gmt("2026-12-08T08:00:00Z") },
  },
  issue: {
    workId: 103,
    projectName: "Valley Pipeline",
    eventTitle: "Dispute Resolution",
    eventType: "work_issue",
    eventTypeId: null,
    eventDate: "2026-11-20T08:00:00Z",
    fields: {
      next_decision_referral_date: gmt("2027-04-15T07:00:00Z"),
      next_decision_referral_type_id: 15,
    },
    // The API sends every active high-profile issue; the PDF lists only some
    issues: [
      issue(
        1,
        "Dispute Resolution",
        approvedUpdate(1, "2026-11-20T08:00:00+00:00", "Approved update"),
      ),
      issue(
        3,
        "Fresh Update",
        approvedUpdate(3, "2026-12-08T08:00:00+00:00", "Recent update"),
      ),
      // Not listed: all its updates are unapproved
      issue(2, "Awaiting Approval", { staleness: null }),
      // Listed, however old its latest approved update
      issue(
        4,
        "Old Concern",
        approvedUpdate(4, "2026-10-01T07:00:00+00:00", "Old update"),
      ),
      // Not listed: resolved
      issue(
        5,
        "Resolved Matter",
        approvedUpdate(5, "2026-12-01T08:00:00+00:00", "Resolved update"),
        { is_resolved: true },
      ),
      // On a back-dated report, the card lists updates after the report date
      // up to calendar day 93 (13 Mar 2027), and not past it
      issue(
        6,
        "Last Report Day",
        approvedUpdate(6, "2027-03-13T12:00:00+00:00", "Last day update"),
      ),
      issue(
        7,
        "After Report",
        approvedUpdate(7, "2027-03-14T12:00:00+00:00", "Too late update"),
      ),
    ],
  },
  commentPeriod: {
    workId: 104,
    projectName: "Lakeshore Quarry",
    eventTitle: "Public Comment Period",
    eventType: "pcp",
    eventTypeId: 22,
    eventDate: "2027-01-20T08:00:00Z",
    fields: { pecp_explanation: "Comment period topic" },
  },
  milestone: {
    workId: 105,
    projectName: "North Wind Farm",
    eventTitle: "Order",
    eventType: "other",
    eventTypeId: 4,
    eventDate: "2027-02-25T08:00:00Z",
    fields: {
      oldest_update: null,
      status_date_updated: null,
      status_staleness: "CRITICAL",
      work_status_text: null,
    },
  },
} satisfies Record<string, ThirtySixtyNinetyWork>;

export function generateMock306090ReportData() {
  const works = MOCK_306090_WORKS;
  return {
    data: {
      "30": [works.referral, works.decision, works.issue].map(
        thirtySixtyNinetyGroup,
      ),
      "60": [works.commentPeriod].map(thirtySixtyNinetyGroup),
      "90": [works.milestone].map(thirtySixtyNinetyGroup),
    },
  };
}

// The referral schedule as the API sends it: top-level dates as RFC 1123 strings
type ReferralWork = {
  workId: number;
  group: string;
  projectName: string;
  referralDate: string;
  // Fields that differ from the defaults below
  fields?: Record<string, unknown>;
};

const referralIssue = (
  id: number,
  title: string,
  description: string | null,
  isHighPriority = true,
) => ({
  id,
  title,
  description,
  is_high_priority: isHighPriority,
  created_at: "2026-06-18 07:00:00",
  updated_at: "2026-11-20 07:00:00",
});

function referralItem(work: ReferralWork, slNo: number) {
  return {
    actual_date: null,
    additional_info: `${work.projectName} status`,
    amendment_title: work.projectName,
    anticipated_date_label: "Decision Date",
    anticipated_date_title: "Anticipated Exemption Order Decision",
    anticipated_decision_date: gmt(work.referralDate),
    category_type: 4,
    date_updated: gmt("2026-11-30T08:00:00Z"),
    decision_by: "Alex Lee",
    ea_act: "Environmental Assessment Act (2018)",
    ea_type: "Exemption Order",
    event_id: work.workId * 10,
    event_name: "Minister Decision",
    group: work.group,
    location: `${work.projectName} location`,
    milestone_type: 14,
    minister: null,
    next_event_name: "Decision Package",
    next_pecp_date: null,
    next_pecp_number_of_days: 0,
    next_pecp_phase_name: null,
    next_pecp_short_description: null,
    next_pecp_title: null,
    notes: "",
    project_description: `${work.projectName} project description`,
    project_name: work.projectName,
    proponent: `${work.projectName} Ltd.`,
    referral_date: gmt(work.referralDate),
    region: "Thompson-Nicola",
    report_description: null,
    sl_no: slNo,
    staleness: "GOOD",
    substitution_act: "None",
    work_id: work.workId,
    work_issues: [],
    work_type: "Exemption Order Decision",
    work_type_id: 6,
    ...work.fields,
  };
}

export const MOCK_AS_WORKS = {
  referral: {
    workId: 201,
    group: "EA Certificate Referrals",
    projectName: "Cedar Ridge Mine",
    referralDate: "2027-01-15T08:00:00Z",
    fields: {
      anticipated_date_label: "Referral Date",
      anticipated_date_title: "Anticipated EA Certificate Package",
      category_type: 1,
      decision_by: "Jordan Park - Associate Deputy Minister",
      ea_type: "Assessment",
      milestone_type: 5,
      minister: "Pat Morgan",
      next_event_name: "Referral to Ministers",
      next_pecp_date: gmt("2027-02-01T08:00:00Z"),
      next_pecp_number_of_days: 30,
      next_pecp_phase_name: "Effects Assessment",
      next_pecp_short_description: "Not printed",
      next_pecp_title: "Not printed",
      report_description: "Cedar Ridge Mine work description",
      work_issues: [
        referralIssue(1, "Water quality", "Water quality update"),
        referralIssue(2, "Road access", null),
        referralIssue(3, "Ordinary issue", "Ordinary update", false),
      ],
      work_type: "Assessment",
      work_type_id: 1,
    },
  },
  overdue: {
    workId: 202,
    group: "EA Certificate Referrals",
    projectName: "Pine Valley Pipeline",
    referralDate: "2026-11-30T08:00:00Z",
    fields: {
      additional_info: null,
      anticipated_date_label: "Referral Date",
      anticipated_date_title: "Anticipated EA Certificate Package",
      category_type: 1,
      date_updated: null,
      location: null,
      milestone_type: 5,
      proponent: null,
      staleness: "CRITICAL",
      work_type_id: 1,
    },
  },
  amendment: {
    workId: 203,
    group: "Amendment Decisions",
    projectName: "Harbour Terminal",
    referralDate: "2027-02-10T08:00:00Z",
    fields: {
      amendment_title: "Harbour Terminal - Berth Expansion",
      anticipated_date_title: "Anticipated s.32(5) Amendment Decision",
      date_updated: gmt("2026-11-26T08:00:00Z"),
      ea_type: "s.32(5) Amendment",
      minister: "Sam Rivera",
      staleness: "WARN",
      work_type: "s.32(5) Amendment Decision",
      work_type_id: 7,
    },
  },
  exemption: {
    workId: 204,
    group: "Exemption Order Decisions",
    projectName: "Ridgeback Quarry",
    referralDate: "2027-03-01T08:00:00Z",
  },
} satisfies Record<string, ReferralWork>;

export const AS_GROUP_HEADERS = [
  "EA Certificate Referrals",
  "Amendment Decisions",
  "Exemption Order Decisions",
];

export function generateMockASReportData() {
  const works: ReferralWork[] = Object.values(MOCK_AS_WORKS);
  return {
    data: AS_GROUP_HEADERS.map((group) => ({
      group,
      items: works
        .filter((work) => work.group === group)
        .map((work, index) => referralItem(work, index + 1)),
    })),
  };
}
