import { MemoryRouter, Route, Routes } from "react-router-dom";
import { workTemplatesApi } from "api/workTemplates";
import { WorkTemplate, WorkTemplateVersionSummary } from "models/workTemplate";
import { draftFixture } from "api/workTemplates/__test__/fixtures";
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
      cy.contains("button", "Start a draft");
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

describe("WorkTemplateList starting a draft", () => {
  const mountList = () =>
    cy.mount(
      <ETNotificationProvider>
        <MemoryRouter initialEntries={["/admin/work-templates"]}>
          <Routes>
            <Route
              path="/admin/work-templates"
              element={<WorkTemplateList />}
            />
            <Route
              path="/admin/work-templates/:templateId/versions/:version"
              element={<p>Editing a version</p>}
            />
          </Routes>
        </MemoryRouter>
      </ETNotificationProvider>,
    );

  beforeEach(() => {
    cy.stub(workTemplatesApi, "list").resolves([
      template(1, "Project Notification", [
        version(20, 1, "PUBLISHED", "2026-11-26T18:00:00+00:00"),
      ]),
      template(2, "Minister's Designation", [version(31, 1, "DRAFT")]),
      template(3, "Amendment", []),
    ]);
  });

  it("starts one from the latest published version and opens it", () => {
    cy.stub(workTemplatesApi, "createDraft")
      .as("createDraft")
      .resolves({ ...draftFixture, version: 2 });
    mountList();
    cy.contains("tr", "Minister's Designation")
      .contains("button", "Start a draft")
      .should("not.exist");
    cy.contains("tr", "Amendment").should("contain", "None");
    cy.contains("tr", "Amendment")
      .contains("button", "Start a draft")
      .should("not.exist");
    cy.contains("tr", "Project Notification")
      .contains("button", "Start a draft")
      .click();
    cy.get("@createDraft").should("have.been.calledWith", 1);
    cy.contains("Editing a version");
  });

  it("says why one couldn't be started", () => {
    cy.stub(workTemplatesApi, "createDraft").rejects(
      Object.assign(new Error("Version 2 is already a draft"), {
        name: "ApiError",
        status: 409,
      }),
    );
    mountList();
    cy.contains("tr", "Project Notification")
      .contains("button", "Start a draft")
      .click();
    cy.contains("Version 2 is already a draft");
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
