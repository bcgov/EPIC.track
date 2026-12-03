import { useState } from "react";
import { MemoryRouter as Router } from "react-router-dom";
import ReportHeader from "components/reports/shared/report-header/ReportHeader";

// Mounts the header holding its report date the way the report pages do
const mountHeader = (reportDate?: string, showReportDateBanner = false) => {
  const fetchReportData = cy.stub().as("fetchReportData");
  const downloadPDFReport = cy.stub().as("downloadPDFReport");
  const Harness = () => {
    const [date, setDate] = useState(reportDate);
    return (
      <ReportHeader
        reportDate={date}
        setReportDate={setDate}
        fetchReportData={fetchReportData}
        downloadPDFReport={downloadPDFReport}
        showReportDateBanner={showReportDateBanner}
      />
    );
  };
  cy.mount(
    <Router>
      <Harness />
    </Router>,
  );
};

describe("ReportHeader", () => {
  beforeEach(() => {
    cy.clock(new Date(2026, 11, 3, 12), ["Date"]);
  });

  it("renders report header with date picker", () => {
    mountHeader("2026-12-03");

    cy.contains("Report Date").should("exist");
    cy.contains("Generate").should("exist");
    cy.contains("Download").should("exist");
  });

  it("shows the report date it is given", () => {
    mountHeader("2026-12-03");

    cy.get("#ReportDate").should("have.value", "2026-12-03");
  });

  it("shows an error message if no date is selected on Generate", () => {
    mountHeader();

    cy.contains("Generate").click();

    cy.get('[role="alert"]').should(
      "contain.text",
      "Please select a date before generating the report.",
    );
  });

  it("allows selecting a date via date picker and Generates the report", () => {
    mountHeader();

    cy.get('[aria-label^="Choose date"]').click();
    cy.contains('[role="gridcell"]', /^15$/).click();
    cy.get("body").click(0, 0);
    cy.get('[role="dialog"]').should("not.exist");

    cy.get("#ReportDate").should("have.value", "2026-12-15");
    cy.contains("Generate").click();
    cy.get("@fetchReportData").should("have.been.called");
  });

  it("renders stale banner when showReportDateBanner is true", () => {
    mountHeader("2026-12-03", true);

    cy.get('[role="alert"]').should(
      "contain.text",
      "Currently EPIC.track only contains EA Act (2018) data",
    );
  });
});
