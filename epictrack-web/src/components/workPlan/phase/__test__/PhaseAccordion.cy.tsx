import { configureStore } from "@reduxjs/toolkit";
import PhaseAccordion from "../PhaseAccordion";
import { WorkplanContext, initialWorkPlanContext } from "../../WorkPlanContext";
import { workPhasesApi } from "api/workPhases";

const makeStore = () => {
  const state = {
    user: {
      userDetail: {
        roles: ["extended_edit"],
      },
    },
    uiState: {},
    loadingState: {},
  };

  return configureStore({
    reducer: () => state,
    preloadedState: state,
  });
};

const basePhase = {
  current_milestone: "Start",
  days_left: 2,
  days_taken: 8,
  end_milestone: {
    name: "Decision",
    anticipated_date: "2026-03-20T00:00:00.000Z",
    actual_date: null,
  },
  milestone_progress: 0,
  next_milestone: "Decision",
  total_number_of_days: 10,
  work_phase: {
    id: 12,
    name: "Readiness",
    phase: {
      name: "Readiness",
    },
    legislated: true,
    requires_overage_responsibility: true,
    is_completed: true,
    is_suspended: false,
    start_date: "2026-03-01T00:00:00.000Z",
  },
} as any;

const mountOverPhase = (
  workPhase: Record<string, unknown>,
  extensionDaysNeeded = 4,
  phase: Record<string, unknown> = {},
) =>
  cy.mount(
    <WorkplanContext.Provider
      value={{
        ...initialWorkPlanContext,
        work: { id: 101, work_type_id: 1 } as any,
        selectedWorkPhase: {
          work_phase: { id: 99 },
        } as any,
        setSelectedWorkPhase: cy.stub(),
        getWorkPhases: cy.stub(),
      }}
    >
      <PhaseAccordion
        phase={{
          ...basePhase,
          days_left: -4,
          days_taken: 14,
          total_number_of_days: 10,
          days_over_limit: 4,
          extension_days_needed: extensionDaysNeeded,
          ...phase,
          work_phase: {
            ...basePhase.work_phase,
            is_completed: false,
            ...workPhase,
          },
        }}
        expanded={false}
        onExpandHandler={cy.stub()}
        showAnticipated={true}
        showActual={false}
        isCurrentPhase={false}
      />
    </WorkplanContext.Provider>,
    { reduxStore: makeStore() },
  );

describe("PhaseAccordion", () => {
  it("syncs selected phase when accordion is expanded", () => {
    const setSelectedWorkPhase = cy.stub().as("setSelectedWorkPhase");

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: undefined,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase,
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={basePhase}
          expanded={true}
          onExpandHandler={cy.stub().as("onExpandHandler")}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.get("@setSelectedWorkPhase").should("have.been.calledWith", basePhase);
  });

  it("renders completed legislated summary with early-days text", () => {
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub().as("setSelectedWorkPhase"),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={basePhase}
          expanded={false}
          onExpandHandler={cy.stub().as("onExpandHandler")}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("Readiness").should("exist");
    cy.contains("8 / 10").should("exist");
    cy.contains("(2 days early)").should("exist");
    cy.contains("Legislated Phase Completed").should("exist");
    cy.contains("select option(s)").should("not.exist");
  });

  it("renders overage responsibility call-to-action for overage phases", () => {
    const overagePhase = {
      ...basePhase,
      days_left: -4,
      days_taken: 14,
      total_number_of_days: 10,
      days_over_limit: 4,
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
      next_milestone: "Decision",
      end_milestone: {
        ...basePhase.end_milestone,
        name: "Decision",
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={overagePhase}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("Overage Responsibility").should("exist");
    cy.contains("select option(s)").should("exist");
    cy.contains("(4 days over)").should("exist");
    cy.contains("Upcoming Legislated Phase").should("exist");
  });

  it("requires a responsibility in a non-legislated phase when the phase says so", () => {
    mountOverPhase({
      legislated: false,
      requires_overage_responsibility: true,
    });

    cy.contains("(4 days over)").should("exist");
    cy.contains("Overage Responsibility").find("span").should("have.text", "*");
  });

  it("tells a legislated phase over its limit to add an extension before it can complete", () => {
    mountOverPhase({
      legislated: true,
      requires_overage_responsibility: true,
    });

    cy.contains("You've exceeded the legislated timeline in Readiness.").should(
      "exist",
    );
    cy.contains(
      "You must add a Time Limit Extension of at least 4 days, dated or awaiting approval, before you can complete this phase.",
    ).should("exist");
    cy.contains("You must add an Overage Responsibility").should("not.exist");
  });

  it("asks for a one-day extension in the singular", () => {
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: { work_phase: { id: 99 } } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={{
            ...basePhase,
            days_taken: 11,
            total_number_of_days: 10,
            days_over_limit: 1,
            extension_days_needed: 1,
            work_phase: { ...basePhase.work_phase, is_completed: false },
          }}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains(
      "You must add a Time Limit Extension of at least 1 day, dated or awaiting approval, before you can complete this phase.",
    ).should("exist");
  });

  it("asks only for the days an extension awaiting approval doesn't cover", () => {
    mountOverPhase({ legislated: true }, 1);

    cy.contains("at least 1 day, dated or awaiting approval").should("exist");
  });

  it("asks for nothing once an extension awaiting approval covers the days over", () => {
    mountOverPhase({ legislated: true }, 0);

    cy.contains("Time Limit Extension").should("not.exist");
  });

  it("asks the work's last phase for an extension without offering one awaiting approval", () => {
    mountOverPhase({ legislated: true }, 4, { is_last_phase: true });

    cy.contains(
      "You must add a Time Limit Extension of at least 4 days before you can complete this phase.",
    ).should("exist");
    cy.contains("awaiting approval").should("not.exist");
  });

  it("tells an open last phase that an extension awaiting approval holds up the work", () => {
    mountOverPhase({ legislated: true }, 0, {
      is_last_phase: true,
      extension_awaiting_approval: true,
    });

    cy.contains("A Time Limit Extension is awaiting approval.").should("exist");
    cy.contains(
      "The work can't be completed until its actual date is entered, or it's deleted if it was refused.",
    ).should("exist");
  });

  it("doesn't hold up a completed phase for an extension awaiting approval", () => {
    mountOverPhase({ legislated: true, is_completed: true }, 0, {
      is_last_phase: true,
      extension_awaiting_approval: true,
    });

    cy.contains("Readiness").should("exist");
    cy.contains("The work can't be completed").should("not.exist");
  });

  it("tells a completed phase that its extension is awaiting approval", () => {
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: { work_phase: { id: 99 } } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={{ ...basePhase, pending_extension_days: 16 }}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains(
      "A Time Limit Extension of 16 days is awaiting approval.",
    ).should("exist");
    cy.contains("Enter its actual date once it's approved.").should("exist");
  });

  it("shows the days allowed once an extension awaiting approval is dated", () => {
    const note =
      "A Time Limit Extension of 11 days is awaiting approval. The time allowed becomes 71 days once it's dated.";
    cy.viewport(1440, 900);
    mountOverPhase({ legislated: true }, 0, {
      days_taken: 35,
      days_left: 25,
      total_number_of_days: 60,
      days_over_limit: 0,
      awaiting_extension_days: 11,
    });

    cy.contains("35 / 60").should("exist");
    cy.get('[data-cy="days-once-approved"]').should(
      "have.text",
      "71 once approved",
    );
    cy.contains(note).should("not.exist");
    cy.get('[data-cy="days-once-approved"]').trigger("mouseover");
    cy.contains(note).should("be.visible");
  });

  it("shows no days once approved with no extension awaiting approval", () => {
    mountOverPhase({ legislated: true }, 0, {
      days_over_limit: 0,
      awaiting_extension_days: 0,
    });

    cy.contains("14 / 10").should("exist");
    cy.get('[data-cy="days-once-approved"]').should("not.exist");
  });

  it("says which phase shares its time limit only when its days are hovered", () => {
    const note =
      "Shares a 30-day time limit with Minister's Designation Decision.";
    cy.viewport(1440, 900);
    mountOverPhase({ legislated: true }, 0, {
      shares_time_limit_with: ["Minister's Designation Decision"],
      shared_time_limit: 30,
      extension_days: 0,
    });

    cy.contains(note).should("not.exist");
    cy.get(`[aria-label="${note}"]`).trigger("mouseover");
    cy.contains(note).should("be.visible");
  });

  it("adds the shared time limit's dated extensions, whichever phase they're in", () => {
    const note =
      "Shares a 60 + 10-day time limit with Notification Review. The 10 days are from Time Limit Extensions.";
    cy.viewport(1440, 900);
    mountOverPhase({ legislated: true }, 0, {
      shares_time_limit_with: ["Notification Review"],
      shared_time_limit: 60,
      extension_days: 10,
      awaiting_extension_days: 5,
    });

    cy.get(`[aria-label="${note}"]`).trigger("mouseover");
    cy.contains(note).should("be.visible");
  });

  it("says a single extension day is from an extension", () => {
    const note =
      "Shares a 60 + 1-day time limit with Notification Review. The 1 day is from Time Limit Extensions.";
    mountOverPhase({ legislated: true }, 0, {
      shares_time_limit_with: ["Notification Review"],
      shared_time_limit: 60,
      extension_days: 1,
    });

    cy.get(`[aria-label="${note}"]`).should("exist");
  });

  it("says nothing of sharing for a phase with a time limit of its own", () => {
    mountOverPhase({ legislated: true }, 0, {
      shares_time_limit_with: [],
      shared_time_limit: null,
    });

    cy.get('[aria-label*="time limit with"]').should("not.exist");
    cy.contains("time limit with").should("not.exist");
  });

  it("tells a non-legislated phase that requires one to add a responsibility", () => {
    mountOverPhase(
      {
        legislated: false,
        requires_overage_responsibility: true,
      },
      4,
      { overage_responsibility_needed: true },
    );

    cy.contains("You've exceeded the timeline in Readiness.").should("exist");
    cy.contains(
      "You must add an Overage Responsibility before you can complete this phase.",
    ).should("exist");
    cy.contains("Time Limit Extension").should("not.exist");
  });

  it("asks a legislated phase an extension covers for its responsibility", () => {
    mountOverPhase({ legislated: true }, 0, {
      days_left: 0,
      total_number_of_days: 14,
      overage_responsibility_needed: true,
    });

    cy.contains("days over)").should("not.exist");
    cy.contains("Overage Responsibility").find("span").should("have.text", "*");
    cy.contains(
      "You must add an Overage Responsibility before you can complete this phase.",
    ).should("exist");
    cy.contains("Time Limit Extension").should("not.exist");
  });

  it("asks for the extension and the responsibility together", () => {
    mountOverPhase({ legislated: true }, 4, {
      overage_responsibility_needed: true,
    });

    cy.contains(
      "You must add a Time Limit Extension of at least 4 days, dated or awaiting approval, and an Overage Responsibility before you can complete this phase.",
    ).should("exist");
  });

  it("shows no Overage Responsibility within the original time limit", () => {
    mountOverPhase({ legislated: true }, 0, {
      days_over_limit: 0,
      days_left: 0,
      total_number_of_days: 14,
    });

    cy.contains("Overage Responsibility").should("not.exist");
    cy.contains("You must add").should("not.exist");
  });

  it("doesn't require a responsibility when the phase says it isn't needed", () => {
    mountOverPhase({
      legislated: false,
      requires_overage_responsibility: false,
    });

    cy.contains("Overage Responsibility").should("exist");
    cy.contains("(4 days over)").should("not.exist");
    cy.contains("Overage Responsibility").find("span").should("not.exist");
  });

  it("renders existing overage responsibilities when loaded", () => {
    cy.stub(workPhasesApi, "listOverageResponsibilities")
      .as("getAllByPhaseId")
      .resolves([
        { id: 1, work_phase_id: 12, responsibility: "EAO", is_active: true },
      ] as any);

    const phaseWithProgress = {
      ...basePhase,
      milestone_progress: 35,
      days_left: -1,
      days_taken: 11,
      total_number_of_days: 10,
      days_over_limit: 1,
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={phaseWithProgress as any}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.get("@getAllByPhaseId").should("have.been.calledWith", 12);
    cy.contains("Overage Responsibility").should("exist");
    cy.contains("EAO").should("exist");
    cy.contains("select option(s)").should("not.exist");
  });

  it("shows notification when overage responsibilities fail to load", () => {
    cy.stub(workPhasesApi, "listOverageResponsibilities").rejects(
      new Error("load failed"),
    );

    const phaseWithProgress = {
      ...basePhase,
      milestone_progress: 10,
      days_left: -2,
      days_taken: 12,
      total_number_of_days: 10,
      days_over_limit: 2,
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={phaseWithProgress as any}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("Could not load phase overage responsibilities.").should(
      "exist",
    );
  });

  it("renders current-phase fields with actual end date and progress bar", () => {
    const currentPhase = {
      ...basePhase,
      days_left: 0,
      days_taken: 10,
      total_number_of_days: 10,
      milestone_progress: 45,
      next_milestone: "Decision",
      end_milestone: {
        ...basePhase.end_milestone,
        actual_date: "2026-03-18T00:00:00.000Z",
      },
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={currentPhase as any}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={true}
          isCurrentPhase={true}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("Actual End").should("exist");
    cy.contains("Next milestone").should("exist");
    cy.contains("Decision").should("exist");
    cy.get(".MuiLinearProgress-root").should("exist");
  });

  it("opens overage responsibility dialog from select option action", () => {
    const overagePhase = {
      ...basePhase,
      days_left: -3,
      days_taken: 13,
      total_number_of_days: 10,
      days_over_limit: 3,
      next_milestone: "Decision",
      end_milestone: {
        ...basePhase.end_milestone,
        name: "Decision",
      },
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={overagePhase as any}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("button", "select option(s)").click({ force: true });
    cy.contains('[role="dialog"]', "Overage Responsibility").should("exist");
    cy.contains("button", "Cancel").click({ force: true });
    cy.contains('[role="dialog"]', "Overage Responsibility").should(
      "not.exist",
    );
  });

  it("opens overage responsibility dialog from edit icon when responsibilities exist", () => {
    cy.stub(workPhasesApi, "listOverageResponsibilities").resolves([
      { id: 1, work_phase_id: 12, responsibility: "EAO", is_active: true },
    ] as any);

    const phaseWithProgress = {
      ...basePhase,
      milestone_progress: 25,
      days_left: -1,
      days_taken: 11,
      total_number_of_days: 10,
      days_over_limit: 1,
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={phaseWithProgress as any}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("EAO").should("exist");
    cy.contains("EAO")
      .parents("div")
      .first()
      .find("button")
      .first()
      .click({ force: true });
    cy.contains('[role="dialog"]', "Overage Responsibility").should("exist");
  });
  it("saves overage responsibilities by enum value, with the work id", () => {
    cy.stub(workPhasesApi, "listOverageResponsibilities").resolves([
      { id: 1, work_phase_id: 12, responsibility: "EAO", is_active: true },
    ] as any);
    cy.stub(workPhasesApi, "saveOverageNotes").as("saveNotes").resolves();
    cy.stub(workPhasesApi, "addOverageResponsibility").as("add").resolves();
    cy.stub(workPhasesApi, "removeOverageResponsibility")
      .as("remove")
      .resolves();

    const phaseWithProgress = {
      ...basePhase,
      milestone_progress: 25,
      days_left: -1,
      days_taken: 11,
      total_number_of_days: 10,
      days_over_limit: 1,
      work_phase: {
        ...basePhase.work_phase,
        is_completed: false,
      },
    };

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, work_type_id: 1 } as any,
          selectedWorkPhase: {
            work_phase: { id: 99 },
          } as any,
          setSelectedWorkPhase: cy.stub(),
          getWorkPhases: cy.stub(),
        }}
      >
        <PhaseAccordion
          phase={phaseWithProgress as any}
          expanded={false}
          onExpandHandler={cy.stub()}
          showAnticipated={true}
          showActual={false}
          isCurrentPhase={false}
        />
      </WorkplanContext.Provider>,
      { reduxStore: makeStore() },
    );

    cy.contains("EAO")
      .parents("div")
      .first()
      .find("button")
      .first()
      .click({ force: true });
    cy.get('[role="dialog"] [aria-label="Remove EAO"]').click({ force: true });
    cy.get('[role="dialog"] input[role="combobox"]').click({ force: true });
    cy.findByText("Proponent").click();
    cy.contains('[role="dialog"] button', "Save").click();

    cy.get("@saveNotes").should("have.been.calledWith", 99);
    cy.get("@add").should("have.been.calledOnceWith", {
      work_phase_id: 99,
      responsibility: "Proponent",
      work_id: 101,
    });
    cy.get("@remove").should("have.been.calledOnceWith", 1, 101);
  });
});
