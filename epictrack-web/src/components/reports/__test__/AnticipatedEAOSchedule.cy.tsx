import { AppConfig } from "config";
import { COMMON_ERROR_MESSAGE } from "constants/application-constant";
import { Endpoint, setupIntercepts } from "../../../../cypress/support/utils";
import { generateMockASReportData, AS_GROUP_HEADERS } from "./mockData";
import AnticipatedEAOSchedule from "../eaReferral/AnticipatedEAOSchedule";

const reportData = generateMockASReportData();
const reportUrl = `${AppConfig.apiUrl}reports/ea_anticipated_schedule`;
const fileUrl = `${AppConfig.apiUrl}reports/file/ea_anticipated_schedule`;

// Every test runs on 3 Dec 2026, so "today" in the date picker is the report date
const REPORT_DATE = "2026-12-03";

const pickToday = () => {
  cy.get('[aria-label^="Choose date"]').click();
  cy.get('[aria-current="date"]').click();
  cy.get("body").type("{esc}");
  cy.get('[role="dialog"]').should("not.exist");
};

const endpoints: Endpoint[] = [
  {
    name: "getAnticipatedSchedule",
    method: "POST",
    url: reportUrl,
    response: {
      body: reportData,
    },
  },
  {
    name: "downloadAnticipatedSchedule",
    method: "POST",
    url: fileUrl,
  },
];

describe("Anticipated/Referral Schedule", () => {
  beforeEach(() => {
    cy.clock(new Date(2026, 11, 3, 12), ["Date"]);
    setupIntercepts(endpoints);
    cy.mount(<AnticipatedEAOSchedule />);
  });

  it("starts on today's date", () => {
    cy.get("#ReportDate").should("have.value", REPORT_DATE);
  });

  it("loads and displays groups", () => {
    // Pick today's date in datepicker
    cy.get('[aria-label^="Choose date"]').click();
    cy.get('[aria-current="date"]').click();
    cy.get("body").type("{esc}");
    cy.get("button").contains("Generate").click();

    // Confirm groups rendered
    AS_GROUP_HEADERS.forEach((header) => {
      cy.contains(header).should("exist");
    });
  });

  it("displays tab content when clicked", () => {
    // Pick today's date in datepicker
    cy.get('[aria-label^="Choose date"]').click();
    cy.get('[aria-current="date"]').click();
    cy.get("body").type("{esc}");
    cy.get("button").contains("Generate").click();

    // Expand first work
    cy.contains(AS_GROUP_HEADERS[0])
      .parentsUntil('[role="region"]')
      .parent()
      .first()
      .within(() => {
        cy.get('[role="region"]').first().click();
      });

    // Basic tab
    cy.get('[role="tabpanel"]:visible')
      .contains("Decision to be made by")
      .should("exist");

    // Project Description tab
    cy.get('[role="tab"]')
      .contains("Project Description")
      .click({ force: true });
    cy.get('[role="tabpanel"]:visible')
      .contains("Project Description:")
      .should("exist");

    // Status tab
    cy.get('[role="tab"]')
      .contains("Anticipated Referral Date/Next PCP/Status")
      .click({ force: true });
    // Check that Referral Date or Decision Date exists
    cy.get('[role="tabpanel"]:visible').then(($panel) => {
      const decisionReferralDate =
        $panel.text().includes("Referral Date") ||
        $panel.text().includes("Decision Date");
      expect(decisionReferralDate).to.equal(true);
    });
    cy.get('[role="tabpanel"]:visible').contains("Status").should("exist");
  });

  it("disables Generate while the report loads", () => {
    cy.intercept("POST", reportUrl, { body: reportData, delay: 500 }).as(
      "slowReport",
    );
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

    cy.wait("@downloadAnticipatedSchedule")
      .its("request.body")
      .should("deep.equal", {
        report_date: REPORT_DATE,
        filters: {},
        first_phase: false,
      });
    cy.get("@saveFile")
      .should("have.been.calledOnce")
      .its("firstCall.thisValue.download")
      .should("equal", "Anticipated EA Referral Schedule_2026_12_03.pdf");
    cy.get("@getAnticipatedSchedule.all").should("have.length", 0);
  });

  it("leaves the hidden types out of the download", () => {
    cy.window().then((win) => {
      cy.stub(win.HTMLAnchorElement.prototype, "click");
    });
    pickToday();
    cy.contains("button", "Generate").click();
    cy.wait("@getAnticipatedSchedule");

    cy.get(".MuiAutocomplete-root input").click();
    cy.contains('[role="option"]', AS_GROUP_HEADERS[1]).click();
    cy.contains("button", "Download").click();

    cy.wait("@downloadAnticipatedSchedule")
      .its("request.body.filters")
      .should("deep.equal", { exclude: [AS_GROUP_HEADERS[1]] });
  });

  it("says so when there is nothing to download", () => {
    cy.intercept("POST", fileUrl, { statusCode: 204 }).as("emptyDownload");
    cy.window().then((win) => {
      cy.stub(win.HTMLAnchorElement.prototype, "click").as("saveFile");
    });
    pickToday();

    cy.contains("button", "Download").click();

    cy.wait("@emptyDownload");
    cy.contains("No records to download").should("be.visible");
    cy.get("@saveFile").should("not.have.been.called");
  });

  it("tells the user when the download fails", () => {
    cy.intercept("POST", fileUrl, { statusCode: 500 }).as("failedDownload");
    pickToday();

    cy.contains("button", "Download").click();

    cy.wait("@failedDownload");
    cy.contains(COMMON_ERROR_MESSAGE).should("be.visible");
  });
});
