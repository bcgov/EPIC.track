import { MemoryRouter as Router } from "react-router-dom";
import PhaseContainer from "../PhaseContainer";
import { WorkplanContext, initialWorkPlanContext } from "../../WorkPlanContext";

const buildPhase = (overrides?: any) => ({
  current_milestone: "Start",
  days_left: 0,
  days_taken: 10,
  end_milestone: {
    actual_date: null,
    anticipated_date: "2026-03-10T00:00:00.000Z",
    name: "Decision",
  },
  is_last_phase: false,
  milestone_progress: 0,
  next_milestone: "Decision",
  total_number_of_days: 10,
  work_phase: {
    id: 2,
    name: "Screening",
    phase: {
      id: 1,
      name: "Screening",
    },
    start_date: "2026-03-01T00:00:00.000Z",
    end_date: "2026-03-10T00:00:00.000Z",
    milestone_progress: 0,
    next_milestone: "Decision",
    is_completed: true,
    is_suspended: false,
    legislated: true,
    requires_overage_responsibility: true,
    suspended_date: "",
    number_of_days: "10",
    responsibility_notes: "",
  },
  ...overrides,
});

describe("PhaseContainer", () => {
  it("renders empty-state message when no phases are available", () => {
    cy.mount(
      <Router>
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            loading: false,
            work: {
              id: 101,
              current_work_phase_id: 2,
            } as any,
            workPhases: [],
            selectedWorkPhase: undefined,
          }}
        >
          <PhaseContainer />
        </WorkplanContext.Provider>
      </Router>,
    );

    cy.contains("This work has no phases to be displayed").should("exist");
  });

  it("shows date miscalculation warning when decision is complete and work is completed", () => {
    cy.mount(
      <Router>
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            loading: false,
            work: {
              id: 101,
              title: "Test Work",
              current_work_phase_id: undefined,
              is_completed: true,
            } as any,
            workPhases: [
              buildPhase({
                days_taken: 11,
                total_number_of_days: 10,
                extension_days_needed: 1,
                is_last_phase: true,
                end_milestone: {
                  actual_date: "2026-03-20T00:00:00.000Z",
                  anticipated_date: "2026-03-10T00:00:00.000Z",
                  name: "Decision",
                },
                work_phase: {
                  ...buildPhase().work_phase,
                  id: 2,
                  name: "Screening",
                  is_completed: true,
                },
              }),
            ] as any,
            selectedWorkPhase: {
              work_phase: {
                id: 999,
                name: "Other",
              },
            } as any,
          }}
        >
          <PhaseContainer />
        </WorkplanContext.Provider>
      </Router>,
    );

    cy.contains("Date Miscalculation").should("exist");
    cy.contains("submit a Data Fix request").should("exist");
  });

  const mountPhases = (
    workPhases: any[],
    currentWorkPhaseId?: number,
    isCompleted = false,
    workState?: string,
  ) =>
    cy.mount(
      <Router>
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            loading: false,
            work: {
              id: 101,
              title: "Test Work",
              current_work_phase_id: currentWorkPhaseId,
              is_completed: isCompleted,
              work_state: workState,
            } as any,
            workPhases,
            selectedWorkPhase: {
              work_phase: { id: 999, name: "Other" },
            } as any,
          }}
        >
          <PhaseContainer />
        </WorkplanContext.Provider>
      </Router>,
    );

  const completedPhase = (id: number, name: string, overrides?: any) =>
    buildPhase({
      ...overrides,
      work_phase: { ...buildPhase().work_phase, id, name },
    });

  const lastPhase = (id: number, name: string, overrides?: any) =>
    completedPhase(id, name, {
      is_last_phase: true,
      end_milestone: {
        actual_date: "2026-03-20T00:00:00.000Z",
        anticipated_date: "2026-03-10T00:00:00.000Z",
        name: "Decision",
      },
      ...overrides,
    });

  it("leaves a running work's overages to its phase panels", () => {
    mountPhases(
      [
        completedPhase(2, "Screening", {
          days_taken: 13,
          extension_days_needed: 3,
        }),
        buildPhase({
          is_last_phase: true,
          milestone_progress: 50,
          days_taken: 5,
          total_number_of_days: 2,
          extension_days_needed: 3,
          work_phase: {
            ...buildPhase().work_phase,
            id: 3,
            name: "Notification Decision",
            is_completed: false,
            start_date: "2026-12-03T00:00:00.000Z",
          },
        }),
      ],
      3,
    );

    cy.contains("Notification Decision").should("exist");
    cy.contains("to complete this Work").should("not.exist");
    cy.contains("Date Miscalculation").should("not.exist");
  });

  it("doesn't flag a work that isn't completed, even with its decision dated", () => {
    mountPhases([
      completedPhase(2, "Screening", {
        days_taken: 12,
        extension_days_needed: 2,
      }),
      lastPhase(3, "Referral"),
    ]);

    cy.contains("Referral").should("exist");
    cy.contains("Date Miscalculation").should("not.exist");
  });

  it("doesn't flag a completed work whose overage awaits an extension's approval", () => {
    mountPhases(
      [
        completedPhase(2, "Screening", { days_taken: 5 }),
        lastPhase(3, "Referral", {
          days_taken: 12,
          extension_days_needed: 0,
          pending_extension_days: 2,
        }),
      ],
      undefined,
      true,
    );

    cy.contains("Referral").should("exist");
    cy.contains("Date Miscalculation").should("not.exist");
  });

  it("flags a completed work with a phase over its time, whatever the other phases' early days", () => {
    mountPhases(
      [
        completedPhase(2, "Screening", { days_taken: 5 }),
        lastPhase(3, "Referral", { days_taken: 12, extension_days_needed: 2 }),
      ],
      undefined,
      true,
    );

    cy.contains("Date Miscalculation").should("exist");
  });

  ["WITHDRAWN", "TERMINATED"].forEach((workState) => {
    it(`doesn't flag a ${workState.toLowerCase()} work for the phase it ended in running over its time`, () => {
      mountPhases(
        [
          completedPhase(1, "Pre-EA", { days_taken: 80 }),
          lastPhase(2, "Early Engagement", {
            days_taken: 460,
            total_number_of_days: 90,
            extension_days_needed: 370,
          }),
        ],
        undefined,
        true,
        workState,
      );

      cy.contains("Early Engagement").should("exist");
      cy.contains("Date Miscalculation").should("not.exist");
    });

    it(`flags a ${workState.toLowerCase()} work with an earlier phase over its time`, () => {
      mountPhases(
        [
          completedPhase(1, "Early Engagement", {
            days_taken: 95,
            total_number_of_days: 90,
            extension_days_needed: 5,
          }),
          lastPhase(2, "Process Planning", { days_taken: 30 }),
        ],
        undefined,
        true,
        workState,
      );

      cy.contains("Date Miscalculation").should("exist");
    });
  });

  it("flags a closed work with a phase over its time", () => {
    mountPhases(
      [lastPhase(3, "Referral", { days_taken: 12, extension_days_needed: 2 })],
      undefined,
      true,
      "CLOSED",
    );

    cy.contains("Date Miscalculation").should("exist");
  });

  it("renders a current final phase that has no end milestone", () => {
    cy.mount(
      <Router>
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            loading: false,
            work: {
              id: 101,
              title: "Test Work",
              current_work_phase_id: 3,
              is_completed: true,
            } as any,
            workPhases: [
              buildPhase({
                is_last_phase: true,
                end_milestone: null,
                work_phase: {
                  ...buildPhase().work_phase,
                  id: 3,
                  name: "Final Review",
                  is_completed: false,
                },
              }),
            ] as any,
            selectedWorkPhase: {
              work_phase: {
                id: 999,
                name: "Other",
              },
            } as any,
          }}
        >
          <PhaseContainer />
        </WorkplanContext.Provider>
      </Router>,
    );

    cy.contains("Final Review").should("exist");
    cy.contains("Date Miscalculation").should("not.exist");
  });

  it("toggles completed phases visibility while keeping current and future phases visible", () => {
    const completedPhase = buildPhase({
      work_phase: {
        ...buildPhase().work_phase,
        id: 2,
        name: "Completed Phase",
        is_completed: true,
      },
      end_milestone: {
        ...buildPhase().end_milestone,
        actual_date: "2026-03-10T00:00:00.000Z",
      },
    });

    const currentPhase = buildPhase({
      work_phase: {
        ...buildPhase().work_phase,
        id: 3,
        name: "Current Phase",
        is_completed: false,
      },
      end_milestone: {
        ...buildPhase().end_milestone,
        actual_date: null,
      },
    });

    cy.mount(
      <Router>
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            loading: false,
            work: {
              id: 101,
              title: "Test Work",
              current_work_phase_id: 3,
              is_completed: false,
            } as any,
            workPhases: [completedPhase, currentPhase] as any,
            selectedWorkPhase: {
              work_phase: {
                id: 999,
                name: "Other",
              },
            } as any,
          }}
        >
          <PhaseContainer />
        </WorkplanContext.Provider>
      </Router>,
    );

    cy.contains("COMPLETED PHASES").should("exist");
    cy.contains("CURRENT + FUTURE PHASES").should("exist");
    cy.contains("Completed Phase").should("exist");
    cy.contains("Current Phase").should("exist");

    cy.get('input[type="checkbox"]').first().click({ force: true });
    cy.contains("Completed Phase").should("not.exist");
    cy.contains("Current Phase").should("exist");
  });

  it("switches completed date view to actual plus anticipated", () => {
    const completedPhase = buildPhase({
      work_phase: {
        ...buildPhase().work_phase,
        id: 10,
        name: "Done Phase",
        is_completed: true,
      },
      end_milestone: {
        ...buildPhase().end_milestone,
        actual_date: "2026-03-10T00:00:00.000Z",
      },
    });

    cy.mount(
      <Router>
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            loading: false,
            work: {
              id: 102,
              title: "Test Work",
              current_work_phase_id: undefined,
              is_completed: false,
            } as any,
            workPhases: [completedPhase] as any,
            selectedWorkPhase: {
              work_phase: {
                id: 999,
                name: "Other",
              },
            } as any,
          }}
        >
          <PhaseContainer />
        </WorkplanContext.Provider>
      </Router>,
    );

    cy.contains("Phase Date View: Actual").should("exist");
    cy.contains("Phase Date View: Actual").click({ force: true });
    cy.contains("Actual + Anticipated").click({ force: true });
    cy.contains("Phase Date View: Actual + Anticipated").should("exist");
  });
});
