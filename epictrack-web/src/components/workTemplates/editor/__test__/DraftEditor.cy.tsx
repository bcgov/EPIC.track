import { MemoryRouter, Route, Routes } from "react-router-dom";
import { workTemplatesApi } from "api/workTemplates";
import dayjs from "dayjs";
import {
  checkFixture,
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
    cy.contains(
      "3 problems as of the last save. Check the draft to update them.",
    );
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

describe("WorkTemplateEditor checking a draft", () => {
  const checkTab = () => cy.contains("[role=tab]", "Check");
  const panel = () => cy.get("[data-testid=check-panel]");
  const runCheck = () => {
    checkTab().click();
    panel().contains("button", "Check").click();
  };

  beforeEach(() => {
    cy.stub(workTemplatesApi, "getVersion").resolves(draftFixture);
    cy.stub(workTemplatesApi, "getOptions").resolves(optionsFixture);
    cy.stub(workTemplatesApi, "saveDraft").as("saveDraft").resolves(saved);
    cy.stub(workTemplatesApi, "checkDraft")
      .as("checkDraft")
      .resolves(checkFixture);
    mountDraft();
  });

  it("checks the unsaved phases from today", () => {
    field("name").clear().type("Intake");
    runCheck();
    cy.get("@checkDraft").should("have.been.calledOnce");
    cy.get("@checkDraft")
      .its("lastCall.args")
      .then((args) => {
        const [draft, phases, start] = args as unknown as [
          { version: number },
          TemplatePhase[],
          string,
        ];
        expect(draft.version).to.equal(draftFixture.version);
        expect(phases[0].name).to.equal("Intake");
        expect(start).to.equal(dayjs().format("YYYY-MM-DD"));
      });
  });

  it("shows the check's problems in place of the save's", () => {
    runCheck();
    cy.contains("1 problem");
    cy.get("[data-testid=version-problems]").should("not.exist");
    treePhase("Notification Intake").should("not.contain", "problem");
    treeMilestone("Comment Period").should("contain", "1 problem");
  });

  it("marks them out of date after an edit", () => {
    runCheck();
    cy.contains("[role=tab]", "Settings").click();
    field("name").type("!");
    cy.contains(
      "1 problem as of the last check. Check the draft to update them.",
    );
    checkTab().click();
    panel().should("contain", "Edited since this check.");
  });

  it("keeps a check current over a save of the tree it checked", () => {
    field("name").clear().type("Intake");
    runCheck();
    cy.contains("[role=tab]", "Settings").click();
    cy.contains("button", "Save draft").click();
    cy.get("@saveDraft").should("have.been.calledOnce");
    checkTab().click();
    panel().should("contain", "Problems");
    panel().should("not.contain", "since this check");
  });

  it("marks a check out of date once a save gives a new phase its code", () => {
    cy.contains("button", "Add a phase").click();
    runCheck();
    cy.contains("[role=tab]", "Settings").click();
    cy.contains("button", "Save draft").click();
    cy.get("@saveDraft").should("have.been.calledOnce");
    checkTab().click();
    panel().should(
      "contain",
      "Saved since this check. Check again to update it.",
    );
  });

  it("marks a check out of date once the start date changes", () => {
    runCheck();
    panel().should("not.contain", "since this check");
    const day = dayjs().date() === 15 ? 16 : 15;
    panel().find('[aria-label^="Choose date"]').click();
    cy.contains('button[role="gridcell"]', new RegExp(`^${day}$`)).click();
    panel().should(
      "contain",
      "The start date changed since this check. Check again to update it.",
    );
  });

  it("replaces every change line on the next check", () => {
    const added = (name: string) => ({
      ...checkFixture.changes![1],
      label: `Notification Review / ${name}`,
      event_key: `k-${name}`,
    });
    cy.get("@checkDraft").invoke("resolves", {
      ...checkFixture,
      changes: [added("New milestone"), added("New milestone")],
    });
    runCheck();
    panel().find("li:contains('Added milestone')").should("have.length", 2);
    cy.contains("[role=tab]", "Settings").click();
    checkTab().click();
    cy.get("@checkDraft").invoke("resolves", {
      ...checkFixture,
      changes: [added("Site visit"), added("Open house")],
    });
    panel().contains("button", "Check").click();
    panel().should("contain", "Open house");
    panel().find("li:contains('Added milestone')").should("have.length", 2);
    panel().should("not.contain", "New milestone");
  });

  it("goes to a problem's milestone", () => {
    runCheck();
    panel().contains("its anchors form a cycle").click();
    cy.get("[data-testid=milestone-form]");
    field("name").should("have.value", "Comment Period");
  });

  it("shows a new work's planned dates and the changes", () => {
    runCheck();
    panel().should("contain", "01 Mar 2027 to 21 Mar 2027");
    panel().should("contain", "Last Day of Intake Phase");
    panel().should("contain", "21 Mar 2027");
    panel().should("contain", "1 more milestone isn't dated until it's added.");
    // Notification Review has none undated, so says nothing of them.
    panel().should("not.contain", "0 more milestones");
    panel().should("contain", "Changed phase Notification Review");
    panel().should("contain", "Time limit (days): 60 → 56");
    panel().should(
      "contain",
      "Added milestone Notification Review / Site visit",
    );
  });

  it("says why there are no dates, or no changes", () => {
    cy.get("@checkDraft").invoke("resolves", {
      ...checkFixture,
      planned: null,
      planned_note:
        "Planned dates need every milestone dated from one in its own phase, with no loops.",
      changes: [],
    });
    runCheck();
    panel().should("contain", "Planned dates need every milestone dated");
    panel().should("contain", "No changes from the version it's based on.");
  });

  it("shows the save's problems once saved again", () => {
    runCheck();
    cy.contains("[role=tab]", "Settings").click();
    field("name").type("!");
    cy.contains("button", "Save draft").click();
    cy.contains("No problems");
    treeMilestone("Comment Period").should("not.contain", "problem");
  });

  it("won't check a blank name", () => {
    field("name").clear();
    checkTab().click();
    panel().contains("button", "Check").should("be.disabled");
  });

  it("gives the reason a check was refused", () => {
    cy.get("@checkDraft").invoke(
      "rejects",
      Object.assign(
        new Error("Phase code 99 isn't in this template's versions."),
        {
          name: "ApiError",
          status: 422,
        },
      ),
    );
    runCheck();
    cy.contains("Phase code 99 isn't in this template's versions.");
  });
});
