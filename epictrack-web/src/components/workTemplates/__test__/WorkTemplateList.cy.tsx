import { MemoryRouter } from "react-router-dom";
import { workTemplatesApi } from "api/workTemplates";
import { WorkTemplate, WorkTemplateVersionSummary } from "models/workTemplate";
import ETNotificationProvider from "components/shared/notificationProvider/ETNotificationProvider";
import WorkTemplateList from "../WorkTemplateList";

const version = (
  id: number,
  number: number,
  status: WorkTemplateVersionSummary["status"],
  published_at: string | null = null,
): WorkTemplateVersionSummary => ({
  id,
  version: number,
  status,
  change_note: null,
  based_on_version_id: null,
  published_at,
  published_by: null,
});

const template = (
  id: number,
  name: string,
  versions: WorkTemplateVersionSummary[],
): WorkTemplate => ({
  id,
  name,
  work_type_id: id,
  ea_act_id: 3,
  ea_act_name: "EA Act (2018)",
  versions,
});

describe("WorkTemplateList", () => {
  beforeEach(() => {
    cy.stub(workTemplatesApi, "list").resolves([
      template(1, "Project Notification", [
        version(20, 1, "PUBLISHED", "2026-11-26T18:00:00+00:00"),
      ]),
      template(2, "Minister's Designation", [
        version(30, 1, "PUBLISHED", "2026-11-26T18:00:00+00:00"),
        version(31, 2, "DRAFT"),
      ]),
    ]);
    cy.mount(
      <MemoryRouter>
        <WorkTemplateList />
      </MemoryRouter>,
    );
  });

  it("lists each template with its Act and latest published version", () => {
    cy.contains("tr", "Project Notification").within(() => {
      cy.contains("EA Act (2018)");
      cy.contains("Version 1, 26 Nov 2026");
      cy.contains("a", "Project Notification").should(
        "have.attr",
        "href",
        "/admin/work-templates/1/versions/1",
      );
      cy.contains("None");
    });
  });

  it("links to a template's draft", () => {
    cy.contains("tr", "Minister's Designation").within(() => {
      cy.contains("a", "Version 2").should(
        "have.attr",
        "href",
        "/admin/work-templates/2/versions/2",
      );
    });
  });
});

describe("WorkTemplateList when the list can't load", () => {
  it("says so", () => {
    cy.stub(workTemplatesApi, "list").rejects(new Error("down"));
    cy.mount(
      <ETNotificationProvider>
        <MemoryRouter>
          <WorkTemplateList />
        </MemoryRouter>
      </ETNotificationProvider>,
    );
    cy.contains("Could not load the work templates").should("exist");
  });
});
