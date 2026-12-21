import { MemoryRouter as Router } from "react-router-dom";
import PhaseInsights from "components/insights/Phase";
import { InsightsContext } from "components/insights/InsightsContext";
import { PhaseTimeLimitInsight } from "models/insights";
import { store } from "store";
import { phaseInsightsApi } from "services/rtkQuery/phaseInsights";

const row = (
  overrides: Partial<PhaseTimeLimitInsight>,
): PhaseTimeLimitInsight => ({
  work_id: 1,
  work_title: "Alpha Mine",
  work_type_name: "Assessment",
  ea_act_name: "2018",
  work_lead_name: "Lead One",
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

const rows = [
  row({}),
  row({
    work_id: 2,
    work_title: "Bravo Port",
    work_type_name: "Project Notification",
    work_phase_ids: [20, 21],
    phase_name: "Notification Review + Notification Decision",
    year_closed: 2026,
    time_limit: 60,
    extension_days: 10,
    time_allowed: 70,
    days_taken: 68,
    days_over_limit: 8,
    days_over_allowed: -2,
    status: "EXTENDED",
    responsibilities: ["Proponent"],
    responsibility_notes: ["Waited on the proponent's data"],
    extensions: [
      {
        days: 10,
        actual_date: "2026-02-01",
        act_section: "s. 25",
        reason: "Late data",
      },
    ],
  }),
  row({
    work_id: 3,
    work_title: "Charlie Amendment",
    work_type_name: "Amendment",
    work_phase_ids: [30],
    phase_name: "Amendment Review",
    legislated: false,
    year_closed: 2026,
    days_taken: 120,
    days_over_limit: 30,
    days_over_allowed: 30,
    status: "NOT_COVERED",
  }),
];

const mountPage = (isUserInsights = false, staffId?: number) => {
  // The page keeps the time limits for 5 minutes, so each test starts without them.
  store.dispatch(phaseInsightsApi.util.resetApiState());
  cy.intercept("GET", "**/insights/phase-time-limits*", rows).as("timeLimits");
  cy.mount(
    <Router>
      <InsightsContext.Provider
        value={{
          activeTab: "Phase" as any,
          setActiveTab: cy.stub(),
          isUserInsights,
          setIsUserInsights: cy.stub(),
          isUserAssignedToWork: true,
          staffId,
        }}
      >
        <PhaseInsights />
      </InsightsContext.Provider>
    </Router>,
  );
  cy.wait("@timeLimits");
};

const chart = (title: string) => cy.contains(".chart-item", title);

const filterBy = (header: string, option: string) => {
  cy.contains("thead th", header).find("input").first().click({ force: true });
  cy.contains('[id*="-option-"]', option).click();
  cy.contains("button", "Apply").click();
};

describe("Phase time limit insights", () => {
  it("lists every completed time limit and draws the four charts", () => {
    mountPage();
    cy.contains("Time Limits").should("exist");
    cy.contains("Showing all 3 completed time limits").should("exist");
    ["Alpha Mine", "Bravo Port", "Charlie Amendment"].forEach((title) =>
      cy.contains("tbody", title).should("exist"),
    );
    cy.contains("tbody", "Over, covered by an extension").should("exist");
    chart("OVER THE TIME LIMIT, BY PHASE").should("exist");
    chart("OVER THE TIME LIMIT, BY RESPONSIBILITY")
      .find(".recharts-yAxis")
      .should("contain", "Proponent")
      .and("contain", "Not recorded");
    chart("MEDIAN DAYS").should("exist");
    chart("OVER THE TIME LIMIT, BY YEAR CLOSED")
      .find(".recharts-xAxis")
      .should("contain", "2025")
      .and("contain", "2026");
    [
      "OVER THE TIME LIMIT, BY RESPONSIBILITY",
      "OVER THE TIME LIMIT, BY YEAR CLOSED",
    ].forEach((title) =>
      chart(title).find(".recharts-bar-rectangle path").should("exist"),
    );
  });

  it("asks only for the user's time limits under My insights", () => {
    mountPage(true, 7);
    cy.get("@timeLimits").its("request.url").should("contain", "staff_id=7");
  });

  it("redraws the charts from the table's filters, and clears them", () => {
    mountPage();
    chart("OVER THE TIME LIMIT, BY PHASE")
      .find(".recharts-yAxis")
      .should("contain", "Process Planning");

    filterBy("Status", "Over, not covered");

    cy.contains("Showing 1 of 3 time limits").should("exist");
    cy.contains("tbody", "Alpha Mine").should("not.exist");
    chart("OVER THE TIME LIMIT, BY PHASE")
      .find(".recharts-yAxis")
      .should("contain", "Amendment Review")
      .and("not.contain", "Process Planning");
    chart("OVER THE TIME LIMIT, BY YEAR CLOSED")
      .find(".recharts-xAxis")
      .should("contain", "2026")
      .and("not.contain", "2025");

    cy.contains("button", "Clear filters").click();
    cy.contains("Showing all 3 completed time limits").should("exist");
    chart("OVER THE TIME LIMIT, BY PHASE")
      .find(".recharts-yAxis")
      .should("contain", "Process Planning");
  });

  it("shows each phase's share that went over", () => {
    mountPage();
    chart("OVER THE TIME LIMIT, BY PHASE").should("contain", "0 of 1");
    cy.get('[data-cy="by-phase-view"]').parent().click();
    cy.contains('[role="option"]', "Percent").click();
    chart("OVER THE TIME LIMIT, BY PHASE")
      .should("contain", "100% (1 of 1)")
      .and("contain", "0% (0 of 1)")
      .find(".recharts-xAxis")
      .should("contain", "100%");
  });

  it("switches the median between days over and days under", () => {
    mountPage();
    chart("MEDIAN DAYS")
      .find(".recharts-yAxis")
      .should("contain", "Amendment Review")
      .and("not.contain", "Process Planning");
    cy.get('[data-cy="median-measure"]').parent().click();
    cy.contains('[role="option"]', "Days under the time limit").click();
    chart("MEDIAN DAYS")
      .find(".recharts-yAxis")
      .should("contain", "Process Planning")
      .and("not.contain", "Amendment Review");
  });

  it("keeps the notes and extensions hidden until shown", () => {
    mountPage();
    cy.contains("thead th", "Status").should("exist");
    cy.contains("thead th", "Notes").should("not.exist");
    cy.contains("thead th", "Extensions granted").should("not.exist");
    cy.get('[aria-label="Show/Hide columns"]').click();
    cy.contains('[role="menuitem"]', "Notes")
      .find('input[type="checkbox"]')
      .click({ force: true });
    cy.get("body").type("{esc}");
    cy.contains("thead th", "Notes").should("exist");
    cy.contains("tbody", "Waited on the proponent's data").should("exist");
  });

  it("exports the filtered time limits with every column", () => {
    cy.window().then((win) => {
      const createObjectURL = win.URL.createObjectURL.bind(win.URL);
      cy.stub(win.URL, "createObjectURL")
        .callsFake((blob: Blob) => {
          (win as any).__csvBlob = blob;
          return createObjectURL(blob);
        })
        .as("createObjectURL");
    });
    mountPage();
    filterBy("Work type", "Project Notification");
    cy.contains("Showing 1 of 3 time limits").should("exist");
    cy.get('[data-cy="export-time-limits"]').click();
    cy.get("@createObjectURL").should("have.been.called");
    cy.window()
      .then((win) => (win as any).__csvBlob.text())
      .then((csv: string) => {
        const lines = csv.trim().split("\n");
        expect(lines).to.have.length(2);
        expect(lines[0]).to.contain("Days over the time limit");
        expect(lines[0]).to.contain("Extensions");
        expect(lines[1]).to.contain("Bravo Port");
        expect(lines[1]).to.contain(
          "10 days, dated 2026-02-01, s. 25, Late data",
        );
      });
  });
});
