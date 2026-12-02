import { faker } from "@faker-js/faker";

type WorkIssue = {
  expected_resolution_date: string;
  id: number;
  is_active: boolean;
  is_high_priority: boolean;
  is_resolved: boolean;
  latest_update: {
    approved_by: string;
    description: string;
    id: number;
    is_active: boolean;
    is_approved: boolean;
    posted_date: string;
    work_issue_id: number;
  };
  start_date: string;
  title: string;
  work_id: number;
};

type WorkItem = {
  actual_date: string | null;
  anticipated_date_label: string | null;
  anticipated_decision_date: string;
  decision_information: string | null;
  event_configuration_id: number;
  event_date: string;
  event_description: string | null;
  event_id: number;
  event_title: string;
  event_type: string;
  event_type_id: number;
  milestone_id: number;
  oldest_update: string | null;
  pecp_explanation: string | null;
  project_id: number;
  project_name: string;
  sl_no: number;
  status_date_updated: string | null;
  status_staleness: "LOW" | "MODERATE" | "CRITICAL";
  work_id: number;
  work_issues: WorkIssue[];
  work_report_title: string;
  work_short_description: string;
  work_status_text: string | null;
};

type Group = {
  group: string | number;
  items: WorkItem[];
};

type ReportDataAS = {
  data: Group[];
};

function randomStatusStaleness(): "LOW" | "MODERATE" | "CRITICAL" {
  const options = ["LOW", "MODERATE", "CRITICAL"] as const;
  return faker.helpers.arrayElement(options);
}

function randomEventType() {
  const types = [
    { event_type: "decision_referral", event_type_id: 14 },
    { event_type: "review_meeting", event_type_id: 20 },
    { event_type: "final_assessment", event_type_id: 30 },
  ];
  return faker.helpers.arrayElement(types);
}

function createWorkIssue(workId: number): WorkIssue {
  const startDate = faker.date.past({ years: 1 });
  const postedDate = faker.date.between({ from: startDate, to: new Date() });
  return {
    expected_resolution_date: faker.date.future().toISOString(),
    id: faker.number.int(1000),
    is_active: true,
    is_high_priority: faker.datatype.boolean(),
    is_resolved: faker.datatype.boolean(),
    latest_update: {
      approved_by: `${faker.string.alphanumeric(5)}@example.com`,
      description: faker.lorem.paragraph(),
      id: faker.number.int(1000),
      is_active: true,
      is_approved: true,
      posted_date: postedDate.toISOString(),
      work_issue_id: faker.number.int(1000),
    },
    start_date: startDate.toISOString(),
    title: faker.lorem.words(3),
    work_id: workId,
  };
}

function createItem(workId: number, slNo: number): WorkItem {
  const eventType = randomEventType();
  const eventDate = faker.date.future();
  const statusDateUpdated = faker.date.between({
    from: new Date(),
    to: eventDate,
  });
  const numIssues = faker.number.int({ min: 0, max: 2 });
  const workIssues = Array.from({ length: numIssues }, () =>
    createWorkIssue(workId),
  );

  return {
    actual_date: faker.datatype.boolean()
      ? faker.date.past().toISOString()
      : null,
    anticipated_decision_date: eventDate.toISOString(),
    anticipated_date_label: faker.datatype.boolean()
      ? "Referral Date"
      : "Decision Date",
    decision_information: faker.datatype.boolean()
      ? faker.date.future().toISOString().slice(0, 10) + " Decision Info"
      : null,
    event_configuration_id: faker.number.int(50000),
    event_date: eventDate.toISOString(),
    event_description: faker.datatype.boolean() ? faker.lorem.sentence() : null,
    event_id: faker.number.int(10000),
    event_title: faker.lorem.words(3),
    event_type: eventType.event_type,
    event_type_id: eventType.event_type_id,
    milestone_id: faker.number.int({ min: 1, max: 10 }),
    oldest_update: faker.datatype.boolean()
      ? faker.date.past().toISOString()
      : null,
    pecp_explanation: null,
    project_id: faker.number.int(500),
    project_name: faker.company.name(),
    sl_no: slNo,
    status_date_updated: statusDateUpdated.toISOString(),
    status_staleness: randomStatusStaleness(),
    work_id: workId,
    work_issues: workIssues,
    work_report_title: faker.lorem.words(4),
    work_short_description: faker.lorem.sentences(2),
    work_status_text: faker.datatype.boolean()
      ? faker.lorem.sentences(2)
      : null,
  };
}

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

function createASGroup(groupName: string, numItems: number): Group {
  const items = Array.from({ length: numItems }, (_, idx) =>
    createItem(idx + 1, idx + 1),
  );
  return { group: groupName, items };
}

export const AS_GROUP_HEADERS = [
  "EA Certificate Referrals",
  "EA Referrals & Decisions",
  "Proposed Projects",
];

export function generateMockASReportData(): ReportDataAS {
  return {
    data: AS_GROUP_HEADERS.map((groupName) =>
      createASGroup(groupName, faker.number.int({ min: 1, max: 4 })),
    ),
  };
}
