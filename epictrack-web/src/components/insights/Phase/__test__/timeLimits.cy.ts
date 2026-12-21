import { PhaseTimeLimitInsight } from "models/insights";
import {
  byResponsibility,
  csvRows,
  filterRows,
  isActive,
  medianDays,
  NOT_RECORDED,
  overByPhase,
  percentile,
  STATUS_LABELS,
  trendByYear,
} from "components/insights/Phase/timeLimits";

const row = (
  overrides: Partial<PhaseTimeLimitInsight> = {},
): PhaseTimeLimitInsight => ({
  work_id: 1,
  work_title: "Mine - Assessment",
  work_type_name: "Assessment",
  ea_act_name: "2018",
  work_lead_name: "Lead, Ann",
  eao_team_name: "Mines",
  work_is_active: true,
  work_phase_ids: [10],
  phase_name: "Process Planning",
  legislated: true,
  start_date: "2025-01-01",
  end_date: "2025-03-01",
  year_closed: 2025,
  time_limit: 90,
  extension_days: 0,
  awaiting_extension_days: 0,
  suspended_days: 0,
  time_allowed: 90,
  days_taken: 80,
  days_over_limit: -10,
  days_over_allowed: -10,
  status: "WITHIN",
  responsibilities: [],
  responsibility_notes: [],
  extensions: [],
  ...overrides,
});

const extended = row({
  work_title: "Port - Notification",
  work_type_name: "Project Notification",
  phase_name: "Notification Review + Notification Decision",
  year_closed: 2026,
  time_limit: 60,
  extension_days: 10,
  time_allowed: 70,
  days_taken: 68,
  days_over_limit: 8,
  days_over_allowed: -2,
  status: "EXTENDED",
  responsibilities: ["Proponent", "EAO"],
  extensions: [
    {
      days: 10,
      actual_date: "2026-02-01",
      act_section: "s. 25",
      reason: "Late data",
    },
  ],
});
const awaiting = row({
  days_taken: 94,
  days_over_limit: 4,
  days_over_allowed: 4,
  awaiting_extension_days: 4,
  status: "AWAITING_APPROVAL",
  responsibilities: ["Proponent"],
});
const notCovered = row({
  legislated: false,
  work_type_name: "Amendment",
  phase_name: "Amendment Review",
  days_taken: 120,
  days_over_limit: 30,
  days_over_allowed: 30,
  status: "NOT_COVERED",
  year_closed: 2026,
});
const within = row();
const rows = [extended, awaiting, notCovered, within];

describe("phase time limit insights", () => {
  it("filters by any of the chosen values, and lets select all through", () => {
    expect(
      filterRows(rows, [{ id: "work_type_name", value: ["Assessment"] }]),
    ).to.deep.equal([awaiting, within]);
    expect(
      filterRows(rows, [
        { id: "status", value: [STATUS_LABELS.EXTENDED] },
        { id: "year_closed", value: ["2026"] },
      ]),
    ).to.deep.equal([extended]);
    expect(
      filterRows(rows, [{ id: "legislated", value: ["No"] }]),
    ).to.deep.equal([notCovered]);
    expect(
      filterRows(rows, [
        { id: "work_type_name", value: ["<SELECT_ALL>", "Assessment"] },
      ]),
    ).to.have.length(4);
    expect(filterRows(rows, [{ id: "phase_name", value: [] }])).to.have.length(
      4,
    );
  });

  it("matches a responsibility, or Not recorded for none", () => {
    expect(
      filterRows(rows, [{ id: "responsibilities", value: ["EAO"] }]),
    ).to.deep.equal([extended]);
    expect(
      filterRows(rows, [{ id: "responsibilities", value: [NOT_RECORDED] }]),
    ).to.deep.equal([notCovered, within]);
  });

  it("searches the work's title", () => {
    expect(
      filterRows(rows, [{ id: "work_title", value: " port " }]),
    ).to.deep.equal([extended]);
  });

  it("knows when a filter narrows the rows", () => {
    expect(isActive([])).to.equal(false);
    expect(isActive(["<SELECT_ALL>", "Assessment"])).to.equal(false);
    expect(isActive(["Assessment"])).to.equal(true);
    expect(isActive("")).to.equal(false);
    expect(isActive("x")).to.equal(true);
  });

  it("counts each phase's time limits by how they went over", () => {
    expect(overByPhase(rows)).to.deep.equal([
      {
        key: "Amendment Review",
        total: 1,
        over: 1,
        WITHIN: 0,
        EXTENDED: 0,
        AWAITING_APPROVAL: 0,
        NOT_COVERED: 1,
        over_percent: 100,
        WITHIN_percent: 0,
        EXTENDED_percent: 0,
        AWAITING_APPROVAL_percent: 0,
        NOT_COVERED_percent: 100,
      },
      {
        key: "Notification Review + Notification Decision",
        total: 1,
        over: 1,
        WITHIN: 0,
        EXTENDED: 1,
        AWAITING_APPROVAL: 0,
        NOT_COVERED: 0,
        over_percent: 100,
        WITHIN_percent: 0,
        EXTENDED_percent: 100,
        AWAITING_APPROVAL_percent: 0,
        NOT_COVERED_percent: 0,
      },
      {
        key: "Process Planning",
        total: 2,
        over: 1,
        WITHIN: 1,
        EXTENDED: 0,
        AWAITING_APPROVAL: 1,
        NOT_COVERED: 0,
        over_percent: 50,
        WITHIN_percent: 50,
        EXTENDED_percent: 0,
        AWAITING_APPROVAL_percent: 50,
        NOT_COVERED_percent: 0,
      },
    ]);
  });

  it("ranks the phases by count, or by the share that went over", () => {
    const phases = [
      row({ phase_name: "Busy", status: "NOT_COVERED" }),
      row({ phase_name: "Busy", status: "EXTENDED" }),
      row({ phase_name: "Busy" }),
      row({ phase_name: "Busy" }),
      row({ phase_name: "Rare", status: "NOT_COVERED" }),
    ];
    expect(overByPhase(phases).map((phase) => phase.key)).to.deep.equal([
      "Busy",
      "Rare",
    ]);
    expect(
      overByPhase(phases, "percent").map((phase) => [
        phase.key,
        phase.over_percent,
        phase.NOT_COVERED_percent,
      ]),
    ).to.deep.equal([
      ["Rare", 100, 100],
      ["Busy", 50, 25],
    ]);
  });

  it("counts the time limits that went over by each party responsible", () => {
    const withinWithParty = row({ responsibilities: ["Nation"] });
    const counts = byResponsibility([...rows, withinWithParty]).map(
      ({ key, over, EXTENDED, AWAITING_APPROVAL, NOT_COVERED }) => [
        key,
        over,
        EXTENDED,
        AWAITING_APPROVAL,
        NOT_COVERED,
      ],
    );
    expect(counts).to.deep.equal([
      ["Proponent", 2, 1, 1, 0],
      ["EAO", 1, 1, 0, 0],
      [NOT_RECORDED, 1, 0, 0, 1],
    ]);
  });

  it("interpolates percentiles as Postgres does", () => {
    expect(percentile([1, 2, 3, 4], 0.5)).to.equal(2.5);
    expect(percentile([1, 2, 3, 4], 0.25)).to.equal(1.75);
    expect(percentile([7], 0.75)).to.equal(7);
  });

  it("takes the median of the days each measure counts", () => {
    const more = row({
      days_over_limit: 2,
      days_over_allowed: 2,
      status: "NOT_COVERED",
    });
    expect(medianDays([...rows, more], "over_limit", "phase")).to.deep.equal([
      {
        key: "Amendment Review",
        count: 1,
        median: 30,
        iqr_low: 30,
        iqr_high: 30,
      },
      {
        key: "Notification Review + Notification Decision",
        count: 1,
        median: 8,
        iqr_low: 8,
        iqr_high: 8,
      },
      {
        key: "Process Planning",
        count: 2,
        median: 3,
        iqr_low: 2.5,
        iqr_high: 3.5,
      },
    ]);
    expect(
      medianDays(rows, "over_allowed", "work_type").map((m) => m.key),
    ).to.deep.equal(["Amendment", "Assessment"]);
    expect(medianDays(rows, "under_limit", "work_type_phase")).to.deep.equal([
      {
        key: "Assessment: Process Planning",
        count: 1,
        median: 10,
        iqr_low: 10,
        iqr_high: 10,
      },
    ]);
  });

  it("leaves out the time limits a measure gives 0 days", () => {
    const coveredExactly = row({
      days_taken: 96,
      extension_days: 6,
      time_allowed: 96,
      days_over_limit: 6,
      days_over_allowed: 0,
      status: "EXTENDED",
    });
    const onTheDay = row({
      days_taken: 90,
      days_over_limit: 0,
      days_over_allowed: 0,
    });
    const withZeros = [...rows, coveredExactly, onTheDay];
    expect(
      medianDays(withZeros, "over_allowed", "phase").find(
        (m) => m.key === "Process Planning",
      ),
    ).to.deep.equal({
      key: "Process Planning",
      count: 1,
      median: 4,
      iqr_low: 4,
      iqr_high: 4,
    });
    expect(medianDays(withZeros, "under_limit", "phase")).to.deep.equal([
      {
        key: "Process Planning",
        count: 1,
        median: 10,
        iqr_low: 10,
        iqr_high: 10,
      },
    ]);
  });

  it("gives each year's share that went over", () => {
    const trend = trendByYear([...rows, row({ year_closed: null })]);
    expect(
      trend.map((year) => [
        year.key,
        year.total,
        year.over_percent,
        year.NOT_COVERED_percent,
        year.EXTENDED_percent,
        year.AWAITING_APPROVAL_percent,
      ]),
    ).to.deep.equal([
      ["2025", 2, 50, 0, 0, 50],
      ["2026", 2, 100, 50, 50, 0],
    ]);
  });

  it("exports every column", () => {
    const [csv] = csvRows([extended]);
    expect(csv.Phase).to.equal("Notification Review + Notification Decision");
    expect(csv.Status).to.equal("Over, covered by an extension");
    expect(csv.Responsibility).to.equal("Proponent, EAO");
    expect(csv.Extensions).to.equal(
      "10 days, dated 2026-02-01, s. 25, Late data",
    );
    expect(csv["Days over the time limit"]).to.equal(8);
    expect(csv["Days over after extensions"]).to.equal(-2);
  });
});
