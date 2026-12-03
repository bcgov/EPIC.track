import { AppConfig } from "config";
import { COMMON_ERROR_MESSAGE } from "constants/application-constant";
import { Endpoint, setupIntercepts } from "../../../../cypress/support/utils";
import {
  AS_GROUP_HEADERS,
  MOCK_AS_WORKS,
  generateMockASReportData,
} from "./mockData";
import AnticipatedEAOSchedule from "../eaReferral/AnticipatedEAOSchedule";

const reportUrl = `${AppConfig.apiUrl}reports/ea_anticipated_schedule`;
const fileUrl = `${AppConfig.apiUrl}reports/file/ea_anticipated_schedule`;

const endpoints: Endpoint[] = [
  {
    name: "getAnticipatedSchedule",
    method: "POST",
    url: reportUrl,
    response: { body: generateMockASReportData() },
  },
  {
    name: "downloadAnticipatedSchedule",
    method: "POST",
    url: fileUrl,
  },
];

// Every test runs on 3 Dec 2026, so "today" in the date picker is the report date
const REPORT_DATE = "2026-12-03";
const { referral, overdue, amendment, exemption } = MOCK_AS_WORKS;
const AMENDMENT_TITLE = amendment.fields.amendment_title;

const pickToday = () => {
  cy.get('[aria-label^="Choose date"]').click();
  cy.get('[aria-current="date"]').click();
  cy.get("body").type("{esc}");
  cy.get('[role="dialog"]').should("not.exist");
};

const generate = () => {
  pickToday();
  cy.contains("button", "Generate").click();
  cy.wait("@getAnticipatedSchedule");
};

const section = (group: string) => cy.contains("h2", group).closest("section");
const card = (title: string) => cy.contains(".MuiAccordion-root", title);
const openCard = (title: string) =>
  card(title).find(".MuiAccordionSummary-root").click();
const detailLabels = () =>
  cy.get("dt").then(($labels) => Cypress._.map($labels, "textContent"));
const hideType = (group: string) => {
  cy.contains("label", "Hide types").parent().find("input").click();
  cy.contains('[role="option"]', group).click();
  cy.get("body").type("{esc}");
};

describe("Anticipated/Referral Schedule", () => {
  beforeEach(() => {
    cy.clock(new Date(2026, 11, 3, 12), ["Date"]);
    setupIntercepts(endpoints);
    cy.mount(<AnticipatedEAOSchedule />);
  });

  it("starts on today's date", () => {
    cy.get("#ReportDate").should("have.value", REPORT_DATE);
  });

  it("sends the report date and intake setting the API expects", () => {
    generate();

    cy.get("@getAnticipatedSchedule")
      .its("request.body")
      .should("deep.equal", { report_date: REPORT_DATE, first_phase: false });
  });

  it("heads each type's section with its name and work count, in the API's order", () => {
    generate();

    cy.get("section h2").then(($headings) => {
      expect(Cypress._.map($headings, "textContent")).to.deep.equal(
        AS_GROUP_HEADERS,
      );
    });
    section("EA Certificate Referrals")
      .should("contain.text", "2 works")
      .and("contain.text", referral.projectName)
      .and("contain.text", overdue.projectName);
    section("EA Certificate Referrals")
      .contains("2 works")
      .should("have.css", "font-weight", "700");
    section("Amendment Decisions")
      .should("contain.text", "1 work")
      .and("contain.text", AMENDMENT_TITLE);
    section("Exemption Order Decisions")
      .should("contain.text", "1 work")
      .and("contain.text", exemption.projectName);
  });

  it("notes, as the PDF does, that dates may change", () => {
    generate();

    cy.contains("*Anticipated decision dates subject to change").should(
      "be.visible",
    );
  });

  it("shows each work's date, its kind and the PDF's title", () => {
    const rows: [string, string, string, string][] = [
      [
        referral.projectName,
        "15 Jan 2027",
        "Referral Date",
        "Anticipated EA Certificate Package",
      ],
      [
        overdue.projectName,
        "30 Nov 2026",
        "Referral Date",
        "Anticipated EA Certificate Package",
      ],
      // The PDF titles an amendment by its amendment
      [
        AMENDMENT_TITLE,
        "10 Feb 2027",
        "Decision Date",
        "Anticipated s.32(5) Amendment Decision",
      ],
      [
        exemption.projectName,
        "01 Mar 2027",
        "Decision Date",
        "Anticipated Exemption Order Decision",
      ],
    ];
    generate();

    rows.forEach(([title, date, label, kind]) => {
      card(title)
        .find(".MuiAccordionSummary-root")
        .should("contain.text", date)
        .and("contain.text", label)
        .and("contain.text", kind);
    });
  });

  it("marks dates not met by the report date as overdue", () => {
    generate();

    card(overdue.projectName).should("contain.text", "Overdue");
    card(referral.projectName).should("not.contain.text", "Overdue");
  });

  it("says how fresh each work's status is", () => {
    generate();

    card(referral.projectName).should("contain.text", "Updated 3 days ago");
    card(AMENDMENT_TITLE).should("contain.text", "Updated 7 days ago");
    card(overdue.projectName).should("contain.text", "Needs status");
  });

  it("shows a work's details in the PDF's order, without tabs", () => {
    generate();

    openCard(referral.projectName);
    cy.get('[role="tab"]').should("not.exist");
    card(referral.projectName).within(() => {
      detailLabels().should("deep.equal", [
        "Proponent",
        "Region",
        "Location",
        "EA Type",
        "Decision to be made by",
        "Work Description",
        "Project Description",
        "Upcoming Comment Period",
        "Next Milestone",
        "Status",
        "Notes",
      ]);
      cy.contains("dt", "Proponent")
        .next()
        .should("have.text", "Cedar Ridge Mine Ltd.");
      cy.contains("dt", "EA Type").next().should("have.text", "Assessment");
      // A referral is not a decision, so its minister is left out
      cy.contains("dt", "Decision to be made by")
        .next()
        .should("have.text", "Jordan Park - Associate Deputy Minister");
      cy.contains("dt", "Work Description")
        .next()
        .should("have.text", "Cedar Ridge Mine work description");
      cy.contains("dt", "Upcoming Comment Period")
        .next()
        .should("have.text", "Effects Assessment - 01 Feb 2027 (30 days)");
      cy.contains("dt", "Next Milestone")
        .next()
        .should("have.text", "Referral to Ministers");
      cy.contains("dt", "Status")
        .next()
        .should("contain.text", "Updated 30 Nov 2026")
        .and("contain.text", "Cedar Ridge Mine status")
        .find('[role="img"]')
        .should("have.attr", "aria-label", "Staleness: good");
      // The PDF's Notes: high-profile issues with an approved update
      cy.contains("dt", "Notes")
        .next()
        .should("contain.text", "Water quality")
        .and("contain.text", "Water quality update")
        .and("not.contain.text", "Road access")
        .and("not.contain.text", "Ordinary issue");
    });
    // The PDF prints neither the comment period's title nor its description
    card(referral.projectName).should("not.contain.text", "Not printed");
  });

  it("leaves out the rows the PDF leaves out when empty", () => {
    generate();

    openCard(overdue.projectName);
    card(overdue.projectName).within(() => {
      detailLabels().should("deep.equal", [
        "Region",
        "EA Type",
        "Decision to be made by",
        "Project Description",
        "Next Milestone",
        "Status",
      ]);
      cy.contains("dt", "Status")
        .next()
        .should("have.text", "No approved status");
    });
  });

  it("lists the minister under the decision maker on decisions", () => {
    generate();

    openCard(AMENDMENT_TITLE);
    card(AMENDMENT_TITLE).within(() => {
      cy.contains("dt", "Decision to be made by")
        .next()
        .children()
        .then(($lines) => {
          expect(Cypress._.map($lines, "textContent")).to.deep.equal([
            "Alex Lee",
            "Sam Rivera",
          ]);
        });
      cy.contains("dt", "Status")
        .next()
        .find('[role="img"]')
        .should("have.attr", "aria-label", "Staleness: warn");
    });
  });

  it("expands and collapses every work at once", () => {
    generate();

    cy.contains("button", "Expand all").click();
    cy.get('dt:contains("EA Type"):visible').should("have.length", 4);
    cy.contains("button", "Collapse all").click();
    cy.get("dt:visible").should("have.length", 0);
  });

  it("hides the chosen types", () => {
    generate();

    hideType("Amendment Decisions");

    cy.contains("h2", "Amendment Decisions").should("not.exist");
    section("EA Certificate Referrals").should("exist");
    section("Exemption Order Decisions").should("exist");

    AS_GROUP_HEADERS.filter((group) => group !== "Amendment Decisions").forEach(
      hideType,
    );
    cy.get("section").should("not.exist");
    cy.contains("Every type is hidden").should("be.visible");
  });

  it("keeps the shown report's date when the picker moves on", () => {
    generate();

    cy.get('[aria-label^="Choose date"]').click();
    cy.contains('[role="gridcell"]', /^15$/).click();
    cy.get("body").type("{esc}");

    cy.contains("Report for 03 Dec 2026").should("exist");
    card(referral.projectName).should("contain.text", "Updated 3 days ago");
  });

  it("says when there are no records", () => {
    cy.intercept("POST", reportUrl, { statusCode: 204 }).as(
      "getAnticipatedSchedule",
    );

    generate();

    cy.contains("No Records Found").should("be.visible");
  });

  it("disables Generate while the report loads", () => {
    cy.intercept("POST", reportUrl, {
      body: generateMockASReportData(),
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
    generate();

    hideType("Amendment Decisions");
    cy.contains("button", "Download").click();

    cy.wait("@downloadAnticipatedSchedule")
      .its("request.body.filters")
      .should("deep.equal", { exclude: ["Amendment Decisions"] });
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
