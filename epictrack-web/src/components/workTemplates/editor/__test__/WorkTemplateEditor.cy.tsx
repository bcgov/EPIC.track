import { MemoryRouter, Route, Routes } from "react-router-dom";
import { workTemplatesApi } from "api/workTemplates";
import {
  optionsFixture,
  versionFixture,
} from "api/workTemplates/__test__/fixtures";
import WorkTemplateEditor from "../WorkTemplateEditor";

const mountEditor = () =>
  cy.mount(
    <MemoryRouter initialEntries={["/admin/work-templates/1/versions/2"]}>
      <Routes>
        <Route
          path="/admin/work-templates/:templateId/versions/:version"
          element={<WorkTemplateEditor />}
        />
      </Routes>
    </MemoryRouter>,
  );

const setting = (label: string) => cy.contains("[data-testid=setting]", label);

describe("WorkTemplateEditor", () => {
  describe("with the version loaded", () => {
    beforeEach(() => {
      cy.stub(workTemplatesApi, "getVersion")
        .as("getVersion")
        .resolves(versionFixture);
      cy.stub(workTemplatesApi, "getOptions")
        .as("getOptions")
        .resolves(optionsFixture);
      mountEditor();
    });

    it("shows the version and its phases and milestones in order", () => {
      cy.get("@getVersion").should("have.been.calledWith", 1, 2);
      cy.get("@getOptions").should("have.been.calledWith", 1);
      cy.contains("Project Notification, EA Act (2018)");
      cy.contains("Version 2, published 29 Dec 2026 by jdoe@idir");
      cy.contains("Shorter review");
      cy.get("[data-testid=tree-phase]").should("have.length", 4);
      cy.get("[data-testid=tree-phase]")
        .eq(2)
        .should("contain", "Notification Decision")
        .and("not.contain", "Added by an outcome");
      cy.get("[data-testid=tree-phase]")
        .eq(3)
        .should("contain", "Revised Project Notification Development")
        .and("contain", "Added by an outcome");
      cy.get("[data-testid=tree-milestone]")
        .eq(1)
        .should("contain", "Delegation of PN Decision");
      cy.contains(
        "[data-testid=tree-milestone]",
        "Decision: Project Notification",
      ).should("contain", "Added by an outcome");
    });

    it("shows the first phase's settings to begin with", () => {
      cy.get("[data-testid=template-details]").within(() => {
        cy.contains("Notification Intake");
        setting("Time limit").should("contain", "Free, 21 days");
        setting("Counts from").should("contain", "Day One");
        setting("Intake phase").should("contain", "Yes");
      });
    });

    it("shows a milestone's settings, outcomes and effects", () => {
      cy.contains(
        "[data-testid=tree-milestone]",
        "Delegation of PN Decision",
      ).click();
      cy.get("[data-testid=template-details]").within(() => {
        setting("Type").should("contain", "Decision");
        setting("Visibility").should("contain", "Optional");
        setting("Dated").should("contain", "5 days after the phase's start");
        cy.contains("CEAO's Decision");
        cy.contains("[data-testid=effect]", "Set the decision maker").should(
          "contain",
          "Position: CEAO",
        );
        cy.contains("[data-testid=effect]", "Skip phases").should(
          "contain",
          "Notification Decision",
        );
        cy.contains("[data-testid=effect]", "Add another occurrence")
          .should(
            "contain",
            "Decision: Project Notification (Notification Review)",
          )
          .and("contain", "Offset days: 60");
      });
    });

    it("offers no editing on a published version", () => {
      cy.contains("Notification Intake");
      cy.contains("button", "Save draft").should("not.exist");
      cy.contains("button", "Add a phase").should("not.exist");
      cy.get("[data-testid=template-details] input").should("not.exist");
      cy.contains("[role=tab]", "Check").should("not.exist");
    });

    it("shows a milestone's role and a later phase's settings", () => {
      cy.contains(
        "[data-testid=tree-milestone]",
        "Project Notification Report referred",
      ).click();
      setting("Role").should("contain", "Time limit extension");
      cy.contains("[data-testid=tree-phase]", "Notification Decision").click();
      setting("Shares the earlier legislated phase's time limit").should(
        "contain",
        "Yes",
      );
      setting("Time limit").should("contain", "Legislated, 4 days");
    });
  });

  it("says so when the version can't be loaded", () => {
    cy.stub(workTemplatesApi, "getVersion").rejects(new Error("404"));
    cy.stub(workTemplatesApi, "getOptions").resolves(optionsFixture);
    mountEditor();
    cy.contains("The template version couldn't be loaded.");
  });
});
