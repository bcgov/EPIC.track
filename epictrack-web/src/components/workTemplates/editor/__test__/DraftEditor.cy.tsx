import { MemoryRouter, Route, Routes } from "react-router-dom";
import { workTemplatesApi } from "api/workTemplates";
import {
  draftFixture,
  optionsFixture,
} from "api/workTemplates/__test__/fixtures";
import { TemplatePhase, WorkTemplateVersion } from "models/workTemplate";
import ETNotificationProvider from "components/shared/notificationProvider/ETNotificationProvider";
import WorkTemplateEditor from "../WorkTemplateEditor";

const mountDraft = () =>
  cy.mount(
    <ETNotificationProvider>
      <MemoryRouter initialEntries={["/admin/work-templates/1/versions/3"]}>
        <Routes>
          <Route
            path="/admin/work-templates/:templateId/versions/:version"
            element={<WorkTemplateEditor />}
          />
          <Route path="/admin/work-templates" element={<p>Template list</p>} />
        </Routes>
      </MemoryRouter>
    </ETNotificationProvider>,
  );

const details = () => cy.get("[data-testid=template-details]");
const field = (name: string) => details().find(`[name="${name}"]`);
const treePhase = (name: string) =>
  cy.contains("[data-testid=tree-phase]", name);
const treeMilestone = (name: string) =>
  cy.contains("[data-testid=tree-milestone]", name);

const savedPhases = (): Cypress.Chainable<TemplatePhase[]> =>
  cy
    .get("@saveDraft")
    .its("lastCall.args")
    .then((args) => (args as unknown as [unknown, TemplatePhase[]])[1]);

const saved: WorkTemplateVersion = {
  ...draftFixture,
  updated_at: "2026-12-30T21:00:00+00:00",
  problems: [],
};

describe("WorkTemplateEditor removing a phase", () => {
  it("won't while a milestone in another phase is dated from it", () => {
    const crossPhase = {
      ...draftFixture,
      phases: draftFixture.phases.map((phase) => ({
        ...phase,
        events: phase.events.map((event) =>
          event.key === "k-close"
            ? { ...event, anchor_key: "k-start-3" }
            : event,
        ),
      })),
    };
    cy.stub(workTemplatesApi, "getVersion").resolves(crossPhase);
    cy.stub(workTemplatesApi, "getOptions").resolves(optionsFixture);
    mountDraft();
    treePhase("Notification Decision").click();
    cy.contains("button", "Remove phase").should("be.disabled");
    details().should(
      "contain",
      "Comment Period Closes is dated from a milestone in this phase.",
    );
  });
});

describe("WorkTemplateEditor on a draft", () => {
  beforeEach(() => {
    cy.stub(workTemplatesApi, "getVersion")
      .as("getVersion")
      .resolves(draftFixture);
    cy.stub(workTemplatesApi, "getOptions").resolves(optionsFixture);
    cy.stub(workTemplatesApi, "saveDraft").as("saveDraft").resolves(saved);
    cy.stub(workTemplatesApi, "discardDraft").as("discardDraft").resolves();
    mountDraft();
  });

  it("saves an edit with the version it was loaded as", () => {
    cy.contains("Unsaved changes").should("not.exist");
    cy.contains("button", "Save draft").should("be.disabled");
    field("name").clear().type("Intake");
    treePhase("Intake").should("exist");
    cy.contains("Unsaved changes");
    cy.contains("button", "Save draft").click();
    cy.get("@saveDraft").should("have.been.calledOnce");
    cy.get("@saveDraft")
      .its("lastCall.args.0")
      .should("have.property", "updated_at", draftFixture.updated_at);
    savedPhases().its("0.name").should("equal", "Intake");
    cy.contains("Unsaved changes").should("not.exist");
    cy.contains("No problems");
  });

  it("shows what the save returns", () => {
    cy.get("@saveDraft").invoke("resolves", {
      ...saved,
      phases: draftFixture.phases.map((phase, index) =>
        index === 0 ? { ...phase, number_of_days: 99 } : phase,
      ),
    });
    field("name").type("!");
    cy.contains("button", "Save draft").click();
    cy.contains("Unsaved changes").should("not.exist");
    field("number_of_days").should("have.value", "99");
  });

  it("holds edits while a save is on its way", () => {
    cy.get("@saveDraft").invoke("returns", new Promise(() => undefined));
    field("name").type("!");
    cy.contains("button", "Save draft").click();
    field("name").should("be.disabled");
    cy.contains("button", "Add a phase").should("be.disabled");
  });

  it("shows why a save was refused and keeps the changes", () => {
    cy.get("@saveDraft").invoke(
      "rejects",
      Object.assign(new Error("The draft changed since it was opened."), {
        name: "ApiError",
        status: 409,
      }),
    );
    field("number_of_days").clear().type("30");
    cy.contains("button", "Save draft").click();
    cy.contains("The draft changed since it was opened.");
    cy.contains("Unsaved changes");
  });

  it("won't save a blank name", () => {
    field("name").clear();
    cy.contains("button", "Save draft").should("be.disabled");
    cy.contains("Every phase, milestone and outcome needs a name.");
  });

  it("stops a day count at seven characters", () => {
    field("number_of_days").clear().type("123456789");
    field("number_of_days").should("have.value", "1234567");
  });

  it("discards the draft once confirmed", () => {
    cy.contains("button", "Discard draft").click();
    cy.contains("button", "Keep it").click();
    cy.get("@discardDraft").should("not.have.been.called");
    cy.contains("button", "Discard draft").click();
    cy.get("[role=dialog]").contains("button", "Discard").click();
    cy.get("@discardDraft").should("have.been.calledWith", 1, 3);
    cy.contains("Template list");
  });

  it("shows each problem where it is", () => {
    cy.get("[data-testid=version-problems]").should(
      "contain",
      "More than one milestone has sets_work_start",
    );
    cy.contains("3 problems");
    treePhase("Notification Review").should("contain", "1 problem");
    treePhase("Notification Intake").should("not.contain", "problem");
    treeMilestone("Delegation of PN Decision")
      .should("contain", "1 problem")
      .click();
    cy.get("[data-testid=effect-form]")
      .first()
      .should("contain", "needs param 'position_id'");
    cy.get("[data-testid=effect-form]")
      .eq(1)
      .should("not.contain", "needs param");
    cy.get("[data-testid=milestone-form] > [data-testid=problems]").should(
      "not.exist",
    );
    treePhase("Notification Review").click();
    field("number_of_days")
      .parents(".MuiFormControl-root")
      .should("contain", "number_of_days is negative");
  });

  it("says the problems are from the last save once it changes", () => {
    field("number_of_days").clear().type("30");
    cy.contains("Save the draft to check it again.");
  });

  it("adds a phase after the selected one, with a START and an END", () => {
    cy.contains("button", "Add a phase").click();
    cy.get("[data-testid=tree-phase]").should("have.length", 5);
    cy.get("[data-testid=tree-phase]").eq(1).should("contain", "New phase");
    field("name").should("have.value", "New phase");
    cy.get("@saveDraft").invoke(
      "callsFake",
      (_draft: WorkTemplateVersion, sent: TemplatePhase[]) =>
        Promise.resolve({
          ...saved,
          phases: sent.map((phase) =>
            phase.phase_code_id === -1
              ? { ...phase, phase_code_id: 99 }
              : phase,
          ),
        }),
    );
    cy.contains("button", "Save draft").click();
    cy.contains("Unsaved changes").should("not.exist");
    field("name").should("have.value", "New phase");
    savedPhases().then((phases) => {
      expect(phases[1].phase_code_id).to.equal(-1);
      expect(phases[1].events.map((e) => e.event_position)).to.deep.equal([
        "START",
        "END",
      ]);
    });
  });

  it("adds a milestone before the phase's END", () => {
    treePhase("Notification Decision").click();
    cy.contains("button", "Add a milestone").click();
    field("name").should("have.value", "New milestone");
    treeMilestone("New milestone")
      .next()
      .should("contain", "Notification Decision");
  });

  it("removes a milestone and moves another", () => {
    treeMilestone("Comment Period Closes").click();
    cy.contains("button", "Move up").click();
    cy.get("[data-testid=tree-milestone]")
      .eq(4)
      .should("contain", "Comment Period Closes");
    treeMilestone("Decision: Project Notification").click();
    cy.contains("button", "Remove milestone").click();
    cy.get("[data-testid=tree-milestone]").should("have.length", 11);
    details().should("contain", "Notification Review");
  });

  it("won't remove a milestone others are dated from", () => {
    cy.get("[data-testid=tree-milestone]").eq(4).click();
    cy.contains("button", "Remove milestone").should("be.disabled");
    details().should(
      "contain",
      "Comment Period Closes is dated from this milestone.",
    );
    treeMilestone("Comment Period Closes").click();
    field("anchor_key").select("The phase's start");
    cy.get("[data-testid=tree-milestone]").eq(4).click();
    cy.contains("button", "Remove milestone").should("be.enabled");
  });

  it("removes a phase once confirmed", () => {
    treePhase("Notification Decision").click();
    cy.contains("button", "Remove phase").click();
    cy.contains("Remove Notification Decision and its 2 milestones?");
    cy.get("[role=dialog]").contains("button", "Remove").click();
    cy.get("[data-testid=tree-phase]").should("have.length", 3);
    field("name").should("have.value", "Notification Review");
  });

  it("changes an effect's kind and its params", () => {
    treeMilestone("Delegation of PN Decision").click();
    cy.get("[data-testid=effect-form]")
      .first()
      .within(() => {
        cy.get("[name=kind]").select("SET_WORK_STATE");
        cy.get('[name="params.work_state"]').select("Completed");
      });
    cy.get("[data-testid=effect-form]")
      .eq(1)
      .within(() => {
        cy.get("[name=target]").select("Notification Review");
        cy.get('[name="params.all_later"]').select("Yes");
      });
    cy.get("[data-testid=effect-form]")
      .eq(2)
      .within(() => {
        cy.get('[name="params.offset_days"]').clear();
        cy.get('[name="params.from_phase_start"]').select("Not set");
      });
    cy.contains("button", "Save draft").click();
    savedPhases().then((phases) => {
      const effects = phases[0].events[1].outcomes[0].effects;
      expect(effects[0]).to.deep.equal({
        kind: "SET_WORK_STATE",
        target_phase_code_id: null,
        target_event_key: null,
        params: { work_state: "COMPLETED" },
      });
      expect(effects[1].target_phase_code_id).to.equal(11);
      expect(effects[1].params).to.deep.equal({ all_later: true });
      expect(effects[2].params).to.deep.equal({ visibility: "MANDATORY" });
    });
  });

  it("adds an outcome and an effect", () => {
    treeMilestone("Decision: Project Notification").click();
    cy.contains("button", "Add an outcome").click();
    cy.get("[data-testid=outcome-form]")
      .eq(1)
      .within(() => {
        cy.get("[name=outcome-name]").should("have.value", "New outcome");
        cy.contains("button", "Add an effect").click();
        cy.get("[name=kind]").should("have.value", "SET_WORK_STATE");
      });
  });

  it("anchors a milestone to another in its phase", () => {
    treeMilestone("Comment Period Closes").click();
    field("anchor_key").select("Start of Notification Review");
    field("anchor_point").select("Start");
    field("offset_days").clear().type("-3");
    cy.contains("button", "Save draft").click();
    savedPhases().then((phases) => {
      expect(phases[1].events[2]).to.include({
        anchor_key: "k-start-2",
        anchor_point: "START",
        offset_days: -3,
      });
    });
  });

  it("warns before the tab closes with unsaved changes", () => {
    const leaving = (win: Window & typeof globalThis) => {
      const event = new win.Event("beforeunload", { cancelable: true });
      win.dispatchEvent(event);
      return event.defaultPrevented;
    };
    cy.window().then((win) => expect(leaving(win)).to.equal(false));
    field("name").type("!");
    cy.contains("Unsaved changes");
    cy.window().then((win) => expect(leaving(win)).to.equal(true));
  });
});
