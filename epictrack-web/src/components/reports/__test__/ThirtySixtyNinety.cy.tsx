import moment from "moment";
import { AppConfig } from "config";
import { COMMON_ERROR_MESSAGE } from "constants/application-constant";
import { Endpoint, setupIntercepts } from "../../../../cypress/support/utils";
import { MOCK_306090_WORKS, generateMock306090ReportData } from "./mockData";
import ThirtySixtyNinety from "../30-60-90Report/ThirtySixtyNinety";

const reportUrl = `${AppConfig.apiUrl}reports/30-60-90`;
const fileUrl = `${AppConfig.apiUrl}reports/file/30-60-90`;

const endpoints: Endpoint[] = [
  {
    name: "get306090Report",
    method: "POST",
    url: reportUrl,
    response: { body: generateMock306090ReportData() },
  },
  {
    name: "download306090Report",
    method: "POST",
    url: fileUrl,
  },
  {
    name: "getIssueStaleness",
    method: "GET",
    url: `${AppConfig.apiUrl}staleness-settings/*`,
    response: { body: { warning_length: 7, staleness_length: 10 } },
  },
];

const pickToday = () => {
  cy.get('[aria-label="Choose date"]').click();
  cy.get('[aria-current="date"]').click();
  cy.get("body").type("{esc}");
  cy.get('[role="dialog"]').should("not.exist");
};

const generate = () => {
  pickToday();
  cy.contains("button", "Generate").click();
  cy.wait("@get306090Report");
};

/** Expand a work and run the callback inside its accordion. */
const withinWork = (projectName: string, callback: () => void) => {
  cy.contains(projectName).click();
  cy.contains(projectName).closest(".MuiAccordion-root").within(callback);
};

describe("30-60-90 Report", () => {
  beforeEach(() => {
    setupIntercepts(endpoints);
    cy.mount(<ThirtySixtyNinety />);
  });

  it("sends the report date and intake setting the API expects", () => {
    generate();

    cy.get("@get306090Report")
      .its("request.body")
      .should("deep.equal", {
        report_date: moment().format("YYYY-MM-DD"),
        first_phase: false,
      });
  });

  it("puts each work in its section", () => {
    generate();

    cy.get('[aria-label="30-day-section"]')
      .closest(".MuiAccordion-root")
      .should("contain.text", MOCK_306090_WORKS.referral.projectName)
      .and("contain.text", MOCK_306090_WORKS.decision.projectName)
      .and("contain.text", MOCK_306090_WORKS.issue.projectName);
    cy.get('[aria-label="60-day-section"]')
      .closest(".MuiAccordion-root")
      .should("contain.text", MOCK_306090_WORKS.commentPeriod.projectName);
    cy.get('[aria-label="90-day-section"]')
      .closest(".MuiAccordion-root")
      .should("contain.text", MOCK_306090_WORKS.milestone.projectName);
  });

  it("labels each work's date by its kind, as the PDF does", () => {
    generate();

    const labels: [{ projectName: string; eventDate: string }, string][] = [
      [MOCK_306090_WORKS.referral, "Referral Date"],
      [MOCK_306090_WORKS.decision, "Decision Date"],
      [MOCK_306090_WORKS.issue, "Issue Date"],
      [MOCK_306090_WORKS.commentPeriod, "Comment Period Date"],
      [MOCK_306090_WORKS.milestone, "Milestone Date"],
    ];
    labels.forEach(([work, label]) => {
      withinWork(work.projectName, () => {
        cy.contains("td", label)
          .next()
          .should("have.text", moment(work.eventDate).format("DD MMM YYYY"));
      });
    });
    cy.contains("Anticipated Decision Date").should("not.exist");
  });

  it("marks an issue with no approved update as needing one", () => {
    generate();

    withinWork(MOCK_306090_WORKS.issue.projectName, () => {
      cy.contains('[role="tab"]', "Issues").click();
      cy.get('[role="tabpanel"]:not([hidden])').within(() => {
        cy.contains("Dispute Resolution")
          .closest(".MuiBox-root")
          .should("contain.text", "20 Nov 2026")
          .and("contain.text", "Approved update");
        cy.contains("Awaiting Approval")
          .closest(".MuiBox-root")
          .should("contain.text", "Needs Update")
          .and("not.contain.text", moment().format("DD MMM YYYY"));
      });
    });
  });

  it("keeps each work on its own tab", () => {
    generate();

    withinWork(MOCK_306090_WORKS.referral.projectName, () => {
      cy.contains('[role="tab"]', "Status").click();
      cy.contains('[role="tab"]', "Status").should(
        "have.attr",
        "aria-selected",
        "true",
      );
    });
    withinWork(MOCK_306090_WORKS.decision.projectName, () => {
      cy.contains('[role="tab"]', "Basic").should(
        "have.attr",
        "aria-selected",
        "true",
      );
    });
  });

  it("disables Generate while the report loads", () => {
    cy.intercept("POST", reportUrl, {
      body: generateMock306090ReportData(),
      delay: 500,
    }).as("slowReport");
    pickToday();

    cy.contains("button", "Generate").click().should("be.disabled");
    cy.wait("@slowReport");
    cy.contains("button", "Generate").should("not.be.disabled");
  });

  it("downloads the PDF under the API's file name without re-running the report", () => {
    cy.window().then((win) => {
      cy.stub(win.HTMLAnchorElement.prototype, "click").as("saveFile");
    });
    pickToday();

    cy.contains("button", "Download").click();

    cy.wait("@download306090Report")
      .its("request.body")
      .should("deep.equal", {
        report_date: moment().format("YYYY-MM-DD"),
        first_phase: false,
      });
    cy.get("@saveFile")
      .should("have.been.calledOnce")
      .its("firstCall.thisValue.download")
      .should("equal", `30-60-90_${moment().format("YYYY_MM_DD")}.pdf`);
    cy.get("@get306090Report.all").should("have.length", 0);
  });

  it("tells the user when the download fails", () => {
    cy.intercept("POST", fileUrl, { statusCode: 500 }).as("failedDownload");
    pickToday();

    cy.contains("button", "Download").click();

    cy.wait("@failedDownload");
    cy.contains(COMMON_ERROR_MESSAGE).should("be.visible");
  });
});
