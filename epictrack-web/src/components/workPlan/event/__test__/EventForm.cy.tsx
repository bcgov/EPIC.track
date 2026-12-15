import EventForm from "../EventForm";
import { EventProvider } from "../EventContext";
import { AppConfig } from "config";
import { EventPosition } from "models/event";
import { EventCategory, EventType } from "api/events/ids";
import {
  Endpoint,
  setupIntercepts,
} from "../../../../../cypress/support/utils";
import { eventsApi } from "api/events";
import { ApiError } from "apiManager/apiError";
import staffService from "services/staffService/staffService";
import { workPhasesApi } from "api/workPhases";
import {
  WorkplanContext,
  initialWorkPlanContext,
} from "components/workPlan/WorkPlanContext";
import { COMMON_ERROR_MESSAGE } from "constants/application-constant";
import { store } from "../../../../store";
import { userDetails } from "services/userService/userSlice";

const endpoints: Endpoint[] = [
  {
    name: "updateMilestone",
    method: "PUT",
    url: `${AppConfig.apiUrl}milestones/events/77*`,
    response: {
      // EventResponseSchema always nests the event configuration.
      body: {
        id: 77,
        name: "Decision issued updated",
        event_configuration_id: 9,
        event_configuration: {
          id: 9,
          name: "Decision Milestone",
          event_category_id: EventCategory.MILESTONE,
          event_type_id: 1,
          multiple_days: false,
          event_position: EventPosition.INTERMEDIATE,
          visibility: "OPTIONAL",
          work_phase_id: 55,
          start_at: null,
        },
      },
    },
  },
];

const existingEvent = {
  id: 77,
  name: "Decision issued",
  event_configuration_id: 9,
  event_configuration: {
    id: 9,
    name: "Decision Milestone",
    event_category_id: EventCategory.MILESTONE,
    event_type_id: 1,
    multiple_days: false,
    event_position: EventPosition.INTERMEDIATE,
    visibility: "OPTIONAL",
    work_phase_id: 55,
  },
  anticipated_date: "2026-03-20T00:00:00.000Z",
  actual_date: "2026-03-22T00:00:00.000Z",
  notes: '{"blocks":[],"entityMap":{}}',
  description: "Initial milestone description",
  high_priority: false,
  number_of_days: 0,
} as any;

const baseEvent = {
  ...existingEvent,
  actual_date: null,
} as any;

const INTERRUPTION_KINDS = [
  {
    id: 1,
    code: "EAO_EXTENSION",
    name: "EAO-side extension",
    role: "TIME_LIMIT_EXTENSION",
  },
  {
    id: 2,
    code: "PROPONENT_EXTENSION",
    name: "Proponent extension",
    role: "TIME_LIMIT_EXTENSION",
  },
  {
    id: 3,
    code: "PROPONENT_SUSPENSION",
    name: "Proponent suspension",
    role: "TIME_LIMIT_SUSPENSION",
  },
  {
    id: 4,
    code: "FORCE_MAJEURE_SUSPENSION",
    name: "Force majeure suspension",
    role: "TIME_LIMIT_SUSPENSION",
  },
];

const suspensionConfiguration = {
  ...existingEvent.event_configuration,
  event_category_id: EventCategory.SUSPENSION,
  role: "TIME_LIMIT_SUSPENSION",
};

/** The phase's Overage Responsibilities, as the API lists them. */
const phaseHas = (responsibilities: string[]) =>
  (workPhasesApi.listOverageResponsibilities as any).resolves(
    responsibilities.map((responsibility, i) => ({
      id: i + 1,
      responsibility,
      is_active: true,
      work_phase_id: 55,
    })),
  );

/** Picks a party in the responsibility select inside `dataCy`. */
const pickResponsibility = (dataCy: string, party = "Proponent") => {
  cy.get(`[data-cy="${dataCy}"] input`).click({ force: true });
  cy.contains('[role="option"]', party).click();
};

const enterActualDate = () => {
  cy.get("#actual_date")
    .parents(".MuiFormControl-root")
    .first()
    .find("button")
    .click();
  cy.contains('[role="gridcell"]', /^22$/).click();
};

/** Mounts the form in phase 55, suspended since `suspendedDate` unless it's null. */
const mountInPhase = (
  event: any,
  isFormFieldsLocked: boolean,
  suspendedDate: string | null,
) =>
  cy.mount(
    <WorkplanContext.Provider
      value={{
        ...initialWorkPlanContext,
        work: { id: 101, ea_act_id: 3, work_type_id: 6 } as any,
        selectedWorkPhase: {
          work_phase: {
            id: 55,
            start_date: "2026-03-01T00:00:00.000Z",
            legislated: true,
            is_suspended: suspendedDate !== null,
            suspended_date: suspendedDate,
          },
        } as any,
      }}
    >
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={event}
          isFormFieldsLocked={isFormFieldsLocked}
        />
      </EventProvider>
    </WorkplanContext.Provider>,
  );

const PHASE_MOVES = [
  {
    name: "Notification Decision",
    start: { from: "2026-12-04", to: "2026-11-25" },
  },
];
const PUSHED_MOVE = {
  name: "Effects Assessment",
  end: { from: "2027-01-02", to: "2027-01-05" },
};

describe("EventForm", () => {
  beforeEach(() => {
    setupIntercepts(endpoints);

    cy.stub(eventsApi, "listActSections").resolves([
      { id: 1, name: "Section 1" },
    ]);
    cy.stub(eventsApi, "listInterruptionKinds").resolves(INTERRUPTION_KINDS);

    cy.stub(workPhasesApi, "getInfo").resolves(undefined);
    cy.stub(workPhasesApi, "listOverageResponsibilities").resolves([]);
    cy.stub(workPhasesApi, "setOverageResponsibilities")
      .as("setResponsibilities")
      .resolves();
  });

  it("submits updated milestone details", () => {
    const onSave = cy.stub().as("onSave");

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={onSave}
          event={existingEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.get('input[placeholder="Title"]')
      .clear()
      .type("Decision issued updated");
    cy.get("#event-form").submit();

    cy.wait("@updateMilestone");
    cy.get("@onSave").should("have.been.called");
  });

  it("submits an unlocked milestone update when actual date is not provided", () => {
    cy.stub(eventsApi, "update")
      .as("updateMilestoneDirect")
      .resolves({ id: 77 } as any);

    const onSave = cy.stub().as("onSave");

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={onSave}
          event={baseEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.get("#event-form").submit();

    cy.get("@updateMilestoneDirect").should("have.been.calledOnce");
    cy.get("@onSave").should("have.been.called");
  });

  it("renders extension-specific fields and labels", () => {
    const extensionEvent = {
      ...baseEvent,
      event_configuration: {
        ...baseEvent.event_configuration,
        event_category_id: EventCategory.EXTENSION,
        event_type_id: EventType.SUBMISSION,
      },
    } as any;

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={extensionEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.contains("Anticipated Order Date").should("exist");
    cy.contains("Actual Order Date").should("exist");
    cy.contains("Current Phase End Date").should("not.exist");
    cy.contains("Number of Days").should("exist");
    cy.contains("Act Section").should("exist");
  });

  it("renders multi-day input when milestone configuration is multiple-days", () => {
    const multiDayEvent = {
      ...baseEvent,
      event_configuration: {
        ...baseEvent.event_configuration,
        event_category_id: EventCategory.MILESTONE,
        multiple_days: true,
      },
    } as any;

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={multiDayEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.contains("Anticipated Start Date").should("exist");
    cy.contains("Actual Start Date").should("exist");
    cy.contains("Number of Days").should("exist");
    cy.contains("End Date").should("exist");
  });

  it("renders single-day PCP attendee input for open house events", () => {
    const openHouseEvent = {
      ...baseEvent,
      event_configuration: {
        ...baseEvent.event_configuration,
        event_category_id: EventCategory.PCP,
        event_type_id: EventType.OPEN_HOUSE,
      },
    } as any;

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={openHouseEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.contains("Number of Attendees").should("exist");
  });

  it("renders PCP response fields for non-open-house PCP events", () => {
    const pcpEvent = {
      ...baseEvent,
      event_configuration: {
        ...baseEvent.event_configuration,
        event_category_id: EventCategory.PCP,
        event_type_id: EventType.COMMENT_PERIOD,
      },
    } as any;

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={pcpEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.contains("Number of Responses").should("exist");
    cy.contains("Topic").should("exist");
    cy.contains("Number of Attendees").should("not.exist");
  });

  it("renders suspension-specific fields for time limit suspension events", () => {
    const suspensionEvent = {
      ...baseEvent,
      event_configuration: suspensionConfiguration,
    } as any;

    mountInPhase(suspensionEvent, false, null);

    cy.contains("Cause").should("exist");
    cy.contains("Estimated Days Suspended").should("exist");
    cy.contains("Act Section").should("exist");
    cy.contains("Reason").should("exist");
  });

  it("asks for the cause when a suspension's actual date is entered", () => {
    cy.stub(eventsApi, "checkDatePush").resolves({
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
      extension_days_required: 0,
    });
    cy.stub(eventsApi, "update").as("update");
    const plannedSuspension = {
      ...baseEvent,
      event_configuration: suspensionConfiguration,
      act_section_id: 1,
      number_of_days: 20,
    } as any;

    mountInPhase(plannedSuspension, false, null);
    cy.get("#actual_date")
      .parents(".MuiFormControl-root")
      .first()
      .find("button")
      .click();
    cy.contains('[role="gridcell"]', /^22$/).click();
    cy.get("#event-form").submit();

    cy.contains("Please select the cause").should("exist");
    cy.get("@update").should("not.have.been.called");
  });

  it("keeps the running suspension's estimate editable once it's dated", () => {
    const datedSuspension = {
      ...existingEvent,
      event_configuration: suspensionConfiguration,
      actual_date: "2026-04-02T07:00:00.000Z",
      number_of_days: 20,
    } as any;

    mountInPhase(datedSuspension, true, "2026-04-02T07:00:00.000Z");
    cy.get('[data-cy="suspension-estimate"] input').should("be.enabled");
    cy.get('input[placeholder="Title"]').should("be.disabled");

    mountInPhase(datedSuspension, true, null);
    cy.get('[data-cy="suspension-estimate"] input').should("be.disabled");
  });

  describe("a Time Limit Extension's time limit", () => {
    const timeLimitExtension = {
      id: 7,
      name: "s.38 Extension of Time Limit",
      event_category_id: EventCategory.EXTENSION,
      role: "TIME_LIMIT_EXTENSION",
      multiple_days: false,
      event_position: EventPosition.INTERMEDIATE,
    };
    const overTime = {
      work_phase: { id: 55, number_of_days: 180, is_completed: false },
      total_number_of_days: 180,
      extension_days_needed: 534,
      planned_extension_days: 9,
      extension_days: 0,
      awaiting_extension_days: 0,
      time_limit_ends: "2026-03-02",
      shares_time_limit_with: [],
      shared_time_limit: null,
    };

    beforeEach(() => {
      (workPhasesApi.getInfo as any).resolves(overTime);
      cy.stub(eventsApi, "checkDatePush").as("check").resolves({
        phase_end_push_required: false,
        subsequent_event_push_required: false,
        days_pushed: 9,
        extension_days_required: 0,
      });
    });

    it("starts a new extension with the days its planned end needs, and says what saving moves", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      mountInPhase(undefined, false, null);
      cy.contains("label", /^Milestone Type/)
        .parent()
        .find("input")
        .first()
        .click({ force: true })
        .type("s.38{enter}", { force: true });

      cy.get('input[name="number_of_days"]').should("have.value", "9");
      cy.get('[data-cy="time-limit"]').should("have.text", "180 days");
      cy.get('[data-cy="time-limit-ends"]').should("have.text", "02 Mar 2026");
      cy.get('[data-cy="time-limit-with-extension"]').should(
        "have.text",
        "11 Mar 2026",
      );
      cy.contains("Leave it empty while the extension awaits approval.").should(
        "exist",
      );
      cy.get('[data-cy="extension-effect"]').should(
        "have.text",
        "Awaiting approval: no dates move until its actual order date is entered.",
      );

      cy.get("#actual_date")
        .parents(".MuiFormControl-root")
        .first()
        .find("button")
        .click();
      cy.get('button[role="gridcell"]:not([disabled])').last().click();
      cy.get('[data-cy="extension-effect"]').should(
        "have.text",
        "Saving moves the later planned dates 9 days.",
      );
    });

    it("starts a new extension with no days when its planned end is within the time limit", () => {
      (workPhasesApi.getInfo as any).resolves({
        ...overTime,
        planned_extension_days: 0,
      });
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      mountInPhase(undefined, false, null);
      cy.contains("label", /^Milestone Type/)
        .parent()
        .find("input")
        .first()
        .click({ force: true })
        .type("s.38{enter}", { force: true });

      cy.get('[data-cy="time-limit-ends"]').should("exist");
      cy.get('input[name="number_of_days"]').should("have.value", "");
    });

    it("leaves the days of an extension already saved, even none", () => {
      mountInPhase(
        {
          ...baseEvent,
          event_configuration_id: 7,
          event_configuration: {
            ...baseEvent.event_configuration,
            ...timeLimitExtension,
          },
          number_of_days: 0,
        },
        false,
        null,
      );

      cy.get('[data-cy="time-limit-ends"]').should("exist");
      cy.get('input[name="number_of_days"]').should("have.value", "0");
    });
  });

  describe("a Time Limit Extension's cause", () => {
    const plannedExtension = {
      ...baseEvent,
      event_configuration_id: 7,
      event_configuration: {
        ...baseEvent.event_configuration,
        id: 7,
        name: "s.38 Extension of Time Limit",
        event_category_id: EventCategory.EXTENSION,
        role: "TIME_LIMIT_EXTENSION",
      },
      act_section_id: 1,
      number_of_days: 5,
    } as any;

    beforeEach(() => {
      cy.stub(eventsApi, "checkDatePush").resolves({
        phase_end_push_required: false,
        subsequent_event_push_required: false,
        days_pushed: 0,
        extension_days_required: 0,
      });
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...plannedExtension });
    });

    it("is the phase's Overage Responsibility, filled in, with no Cause", () => {
      phaseHas(["Proponent"]);
      mountInPhase(plannedExtension, false, null);

      cy.get('[data-cy="extension-overage-responsibility"]').should(
        "contain.text",
        "Proponent",
      );
      cy.get('[data-cy="interruption-kind"]').should("not.exist");
      cy.contains("Cause").should("not.exist");
    });

    it("is saved to the phase before the extension is dated", () => {
      phaseHas(["Proponent"]);
      mountInPhase(plannedExtension, false, null);
      cy.get('[data-cy="extension-overage-responsibility"]').should(
        "contain.text",
        "Proponent",
      );
      pickResponsibility("extension-overage-responsibility", "Nation");
      enterActualDate();
      cy.get("#event-form").submit();
      cy.contains('[role="dialog"] button', "Yes").click();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@setResponsibilities").then((set: any) => {
        cy.get("@update").then((update: any) => {
          expect(set).to.have.been.calledOnceWith(55, 101, [
            "Proponent",
            "Nation",
          ]);
          expect(set).to.have.been.calledBefore(update);
        });
      });
    });

    it("is needed before the extension can be dated", () => {
      mountInPhase(plannedExtension, false, null);
      enterActualDate();
      cy.get("#event-form").submit();

      cy.contains("Please select the overage responsibility").should("exist");
      cy.get("@setResponsibilities").should("not.have.been.called");
      cy.get("@update").should("not.have.been.called");
    });

    it("isn't touched by a save made before it has loaded", () => {
      (workPhasesApi.listOverageResponsibilities as any).returns(
        new Promise(() => undefined),
      );
      mountInPhase(plannedExtension, false, null);
      cy.get('[data-cy="extension-overage-responsibility"]').should("exist");
      cy.get("#event-form").submit();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@setResponsibilities").should("not.have.been.called");
    });
  });

  it("disables key controls when form fields are locked", () => {
    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={existingEvent}
          isFormFieldsLocked={true}
        />
      </EventProvider>,
    );

    cy.get('input[placeholder="Title"]').should("be.disabled");
    cy.get("#anticipated_date").should("be.disabled");
    cy.get("#actual_date").should("be.disabled");
  });

  it("renders decision-specific fields when decision event has an actual date", () => {
    cy.stub(staffService, "getActiveStaffByPosition")
      .as("getActiveStaffByPosition")
      .resolves({
        status: 200,
        data: [{ id: 1, full_name: "Decision Maker" }],
      } as any);

    cy.stub(eventsApi, "listOutcomes")
      .as("getOutcomeConfigurations")
      .resolves([{ id: 5, name: "Approved" }]);

    const decisionEvent = {
      ...existingEvent,
      event_configuration: {
        ...existingEvent.event_configuration,
        event_category_id: EventCategory.DECISION,
      },
      actual_date: "2026-03-22T00:00:00.000Z",
    } as any;

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={decisionEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.get("@getActiveStaffByPosition").should("have.been.called");
    cy.get("@getOutcomeConfigurations").should("have.been.called");
    cy.contains("Decision Maker").should("exist");
    cy.contains("Decision").should("exist");
  });

  it("shows error notification when decision outcomes fail to load", () => {
    cy.stub(staffService, "getActiveStaffByPosition")
      .as("getActiveStaffByPosition")
      .resolves({
        status: 200,
        data: [{ id: 1, full_name: "Decision Maker" }],
      } as any);

    cy.stub(eventsApi, "listOutcomes")
      .as("getOutcomeConfigurations")
      .rejects(new Error("boom"));

    const decisionEvent = {
      ...existingEvent,
      event_configuration: {
        ...existingEvent.event_configuration,
        event_category_id: EventCategory.DECISION,
      },
      actual_date: "2026-03-22T00:00:00.000Z",
    } as any;

    cy.mount(
      <EventProvider>
        <EventForm
          onSave={cy.stub()}
          event={decisionEvent}
          isFormFieldsLocked={false}
        />
      </EventProvider>,
    );

    cy.get("@getActiveStaffByPosition").should("have.been.called");
    cy.get("@getOutcomeConfigurations").should("have.been.called");
    cy.contains(COMMON_ERROR_MESSAGE).should("exist");
  });

  it("prefills resumption milestone config when creating in a suspended phase", () => {
    cy.stub(eventsApi, "listConfigurations")
      .as("getConfigurations")
      .resolves([
        {
          id: 301,
          name: "Resume Clock",
          event_category_id: EventCategory.SUSPENSION,
          role: "TIME_LIMIT_RESUMPTION",
          multiple_days: false,
          event_position: EventPosition.INTERMEDIATE,
        },
      ] as any);

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: {
            id: 101,
            start_date: "2026-03-01T00:00:00.000Z",
          } as any,
          workPhases: [
            {
              work_phase: {
                id: 55,
                legislated: true,
                is_completed: false,
              },
            },
          ] as any,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-03-01T00:00:00.000Z",
              legislated: true,
              is_suspended: true,
            },
            milestone_progress: 0,
          } as any,
        }}
      >
        <EventProvider>
          <EventForm onSave={cy.stub()} isFormFieldsLocked={false} />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

    cy.get("@getConfigurations").should("have.been.called");
    cy.get('input[placeholder="Title"]').should("have.value", "Resume Clock");
    cy.contains("Milestone Type").parent().find("input").should("be.disabled");
  });

  it("shows warning when suspended phase has no resumption milestone config", () => {
    cy.stub(eventsApi, "listConfigurations")
      .as("getConfigurations")
      .resolves([
        {
          id: 302,
          name: "Optional Milestone",
          event_category_id: EventCategory.MILESTONE,
          event_type_id: EventType.SUBMISSION,
          multiple_days: false,
          event_position: EventPosition.INTERMEDIATE,
        },
      ] as any);

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: {
            id: 101,
            start_date: "2026-03-01T00:00:00.000Z",
          } as any,
          workPhases: [
            {
              work_phase: {
                id: 55,
                legislated: true,
                is_completed: false,
              },
            },
          ] as any,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-03-01T00:00:00.000Z",
              legislated: true,
              is_suspended: true,
            },
            milestone_progress: 0,
          } as any,
        }}
      >
        <EventProvider>
          <EventForm onSave={cy.stub()} isFormFieldsLocked={false} />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

    cy.get("@getConfigurations").should("have.been.called");
    cy.contains(
      "No resumption milestone configuration found to resume the phase",
    ).should("exist");
  });

  it("disables anticipated date when selecting an end event at phase start", () => {
    (workPhasesApi.getInfo as any).resolves({ milestone_progress: 0 });

    const endEvent = {
      ...baseEvent,
      event_configuration_id: 11,
      event_configuration: {
        ...baseEvent.event_configuration,
        id: 11,
        event_position: EventPosition.END,
        event_category_id: EventCategory.MILESTONE,
      },
    } as any;

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: {
            id: 101,
            start_date: "2026-03-01T00:00:00.000Z",
          } as any,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-03-01T00:00:00.000Z",
              legislated: true,
              is_suspended: false,
            },
          } as any,
        }}
      >
        <EventProvider>
          <EventForm
            onSave={cy.stub()}
            event={endEvent}
            isFormFieldsLocked={false}
          />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

    cy.get("#anticipated_date").should("be.disabled");
  });
  it("creates a milestone through eventsApi with the phase id and push flag", () => {
    cy.stub(eventsApi, "listConfigurations").resolves([
      {
        id: 301,
        name: "Resume Clock",
        event_category_id: EventCategory.SUSPENSION,
        role: "TIME_LIMIT_RESUMPTION",
        multiple_days: false,
        event_position: EventPosition.INTERMEDIATE,
      },
    ] as any);
    cy.stub(eventsApi, "checkDatePush").resolves({
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
    });
    cy.stub(eventsApi, "create")
      .as("create")
      .resolves({ id: 501 } as any);
    const onSave = cy.stub().as("onSave");

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: {
            id: 101,
            start_date: "2026-03-01T00:00:00.000Z",
          } as any,
          workPhases: [
            {
              work_phase: {
                id: 55,
                legislated: true,
                is_completed: false,
              },
            },
          ] as any,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-03-01T00:00:00.000Z",
              legislated: true,
              is_suspended: true,
            },
            milestone_progress: 0,
          } as any,
        }}
      >
        <EventProvider>
          <EventForm onSave={onSave} isFormFieldsLocked={false} />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

    cy.get('input[placeholder="Title"]').should("have.value", "Resume Clock");
    cy.get("#event-form").submit();

    cy.get("@create").should("have.been.calledOnce");
    cy.get("@create")
      .its("firstCall.args")
      .then(([workPhaseId, input, pushEvents]) => {
        expect(workPhaseId).to.equal(55);
        expect(input.name).to.equal("Resume Clock");
        // The select holds its value as a string, which the API parses.
        expect(Number(input.event_configuration_id)).to.equal(301);
        expect(pushEvents).to.equal(false);
      });
    cy.get("@onSave").should("have.been.called");
  });

  describe("closing a legislated phase over its time limit", () => {
    const endEvent = {
      ...baseEvent,
      event_configuration: {
        ...baseEvent.event_configuration,
        event_position: EventPosition.END,
      },
    } as any;
    const timeLimitExtension = {
      id: 7,
      name: "s.38 Extension of Time Limit",
      event_category_id: EventCategory.EXTENSION,
      role: "TIME_LIMIT_EXTENSION",
      multiple_days: false,
      event_position: EventPosition.INTERMEDIATE,
    };

    const mountEnd = (check: object = {}) => {
      cy.stub(eventsApi, "checkDatePush")
        .as("check")
        .resolves({
          phase_end_push_required: false,
          subsequent_event_push_required: false,
          days_pushed: 0,
          extension_days_required: 5,
          ...check,
        });
      cy.mount(
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            work: { id: 101, ea_act_id: 3, work_type_id: 6 } as any,
            selectedWorkPhase: {
              work_phase: {
                id: 55,
                start_date: "2026-03-01T00:00:00.000Z",
                legislated: true,
                is_suspended: false,
              },
            } as any,
          }}
        >
          <EventProvider>
            <EventForm
              onSave={cy.stub()}
              event={endEvent}
              isFormFieldsLocked={false}
            />
          </EventProvider>
        </WorkplanContext.Provider>,
      );
      enterActualDate();
      cy.get("@check").should("have.been.called");
      cy.get("#event-form").submit();
    };
    const pickDialogResponsibility = () =>
      pickResponsibility("overage-responsibility");

    it("adds the extension first, then saves the END with the date it pushed", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create")
        .as("create")
        .resolves({ id: 900 } as any);
      cy.stub(eventsApi, "get")
        .as("get")
        .resolves({
          ...endEvent,
          anticipated_date: "2026-03-27T00:00:00.000Z",
        });
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...endEvent } as any);

      mountEnd();

      cy.contains(
        '[role="dialog"]',
        "Add the extension and lock this Milestone?",
      ).should("exist");
      cy.get('[data-cy="overage-extension-summary"]').should(
        "contain.text",
        "This legislated phase would end 5 days over its legislated time limit, requiring a Time Limit Extension.",
      );
      cy.contains('[role="dialog"] button', "Add extension and lock").should(
        "be.disabled",
      );
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").should(
        "be.disabled",
      );
      pickDialogResponsibility();
      cy.get('[data-cy="overage-reason"] textarea')
        .first()
        .type("Signed with the decision");
      cy.contains('[role="dialog"] button', "Add extension and lock").click();

      cy.get("@create").should("have.been.calledOnce");
      cy.get("@update").should("have.been.calledOnce");
      cy.get("@get").should("have.been.calledWith", 77);
      cy.get("@create").then((create: any) => {
        cy.get("@update").then((update: any) => {
          expect(create).to.have.been.calledBefore(update);
          const [workPhaseId, extension, pushEvents] = create.firstCall.args;
          const [eventId, end] = update.firstCall.args;
          expect(workPhaseId).to.equal(55);
          expect(pushEvents).to.equal(true);
          expect(extension).to.include({
            name: "s.38 Extension of Time Limit",
            event_configuration_id: 7,
            number_of_days: 5,
            act_section_id: 1,
            reason: "Signed with the decision",
          });
          expect(extension).not.to.have.property("interruption_kind_id");
          expect(eventId).to.equal(77);
          expect(extension.actual_date).to.equal(String(end.actual_date));
          expect(extension.anticipated_date).to.equal(String(end.actual_date));
          expect(end.anticipated_date).to.equal("2026-03-27T00:00:00.000Z");
        });
      });
      cy.get("@setResponsibilities").then((set: any) => {
        cy.get("@create").then((create: any) => {
          expect(set).to.have.been.calledOnceWith(55, 101, ["Proponent"]);
          expect(set).to.have.been.calledBefore(create);
        });
      });
    });

    it("adds an extension awaiting approval undated, still asking for the responsibility", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create")
        .as("create")
        .resolves({ id: 900 } as any);
      cy.stub(eventsApi, "get").resolves({ ...endEvent });
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...endEvent } as any);

      mountEnd();
      cy.get('[data-cy="overage-extension-approval"]')
        .contains("Awaiting approval")
        .click();
      cy.get('[data-cy="overage-extension-summary"]').should(
        "contain.text",
        "awaiting approval will be added first to this phase, without a date",
      );
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").should(
        "be.disabled",
      );
      pickDialogResponsibility();
      cy.contains('[role="dialog"] button', "Add extension and lock").click();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@setResponsibilities").should(
        "have.been.calledOnceWith",
        55,
        101,
        ["Proponent"],
      );
      cy.get("@create").then((create: any) => {
        cy.get("@update").then((update: any) => {
          expect(create).to.have.been.calledBefore(update);
          const [, extension] = create.firstCall.args;
          const [, end] = update.firstCall.args;
          expect(extension).to.include({
            number_of_days: 5,
            act_section_id: 1,
            actual_date: undefined,
          });
          // The END is entered after its planned date, so the extension is planned on that.
          expect(extension.anticipated_date).to.equal(
            "2026-03-20T00:00:00.000Z",
          );
          expect(String(end.actual_date)).not.to.equal(
            extension.anticipated_date,
          );
        });
      });
    });

    it("shows the time limit, and where the extension takes it", () => {
      (workPhasesApi.getInfo as any).resolves({
        work_phase: { id: 55, number_of_days: 180, is_completed: false },
        total_number_of_days: 180,
        extension_days: 0,
        awaiting_extension_days: 0,
        time_limit_ends: "2026-03-17",
        shares_time_limit_with: [],
        shared_time_limit: null,
      });
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);

      mountEnd();

      cy.get('[role="dialog"] [data-cy="time-limit-ends"]').should(
        "have.text",
        "17 Mar 2026",
      );
      cy.get('[role="dialog"] [data-cy="time-limit-with-extension"]').should(
        "have.text",
        "22 Mar 2026",
      );
      cy.get('[data-cy="overage-extension-approval"]')
        .contains("Awaiting approval")
        .click();
      cy.contains(
        '[role="dialog"]',
        "With this extension, once approved",
      ).should("exist");
    });

    it("adds the extension only once when the END save fails and is retried", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create")
        .as("create")
        .resolves({ id: 900 } as any);
      cy.stub(eventsApi, "get").resolves({
        ...endEvent,
        anticipated_date: "2026-03-27T00:00:00.000Z",
      });
      const update = cy.stub(eventsApi, "update").as("update");
      update.onFirstCall().rejects(
        new ApiError({
          client: "track",
          status: 422,
          code: "UnprocessableEventError",
          message: "The milestone date is outside the phase.",
        }),
      );
      update.onSecondCall().resolves({ ...endEvent } as any);

      mountEnd();
      pickDialogResponsibility();
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").click();
      cy.contains(
        '[role="dialog"]',
        "The milestone date is outside the phase.",
      ).should("exist");
      cy.contains('[role="dialog"] button', "Go Back").click();
      cy.get("#event-form").submit();
      cy.contains('[role="dialog"]', "Lock this Milestone?").should("exist");
      cy.contains('[role="dialog"] button', "Yes").click();

      cy.get("@update").should("have.been.calledTwice");
      cy.get("@create").should("have.been.calledOnce");
      cy.get("@update").then((update: any) => {
        expect(update.firstCall.args[1].anticipated_date).to.equal(
          "2026-03-27T00:00:00.000Z",
        );
        expect(update.secondCall.args[1].anticipated_date).to.equal(
          "2026-03-27T00:00:00.000Z",
        );
      });
    });

    it("says so and saves nothing when the phase has no extension milestone", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([]);
      cy.stub(eventsApi, "create").as("create");
      cy.stub(eventsApi, "update").as("update");

      mountEnd();
      pickDialogResponsibility();
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").click();

      cy.contains(
        '[role="dialog"]',
        "This phase has no Time Limit Extension milestone to add.",
      ).should("exist");
      cy.get("@create").should("not.have.been.called");
      cy.get("@update").should("not.have.been.called");
    });

    it("fills in the responsibility the phase already has", () => {
      phaseHas(["EAO"]);
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create")
        .as("create")
        .resolves({ id: 900 } as any);
      cy.stub(eventsApi, "get").resolves({ ...endEvent });
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...endEvent } as any);

      mountEnd();
      cy.get('[data-cy="overage-responsibility"]').should(
        "contain.text",
        "EAO",
      );
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").click();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@setResponsibilities").should(
        "have.been.calledOnceWith",
        55,
        101,
        ["EAO"],
      );
    });

    it("asks for the responsibility alone when the END needs only that", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create").as("create");
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...endEvent } as any);

      mountEnd({
        extension_days_required: 0,
        overage_responsibility_required: true,
      });

      cy.contains('[role="dialog"]', "Lock this Milestone?").should("exist");
      cy.get('[data-cy="overage-act-section"]').should("not.exist");
      cy.contains('[role="dialog"] button', "Yes").should("be.disabled");
      pickResponsibility("overage-responsibility-for-end");
      cy.contains('[role="dialog"] button', "Yes").click();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@create").should("not.have.been.called");
      cy.get("@setResponsibilities").then((set: any) => {
        cy.get("@update").then((update: any) => {
          expect(set).to.have.been.calledOnceWith(55, 101, ["Proponent"]);
          expect(set).to.have.been.calledBefore(update);
        });
      });
    });

    it("adds only a dated extension when the END completes the work", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create")
        .as("create")
        .resolves({ id: 900 } as any);
      cy.stub(eventsApi, "get").resolves({ ...endEvent });
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...endEvent } as any);

      mountEnd({ completes_work: true });

      cy.get('[data-cy="overage-extension-summary"]').should(
        "contain.text",
        "(the same date as this milestone) will be added first to this phase.",
      );
      cy.get('[data-cy="overage-extension-approval"]').should("not.exist");
      pickDialogResponsibility();
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").click();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@create").then((create: any) => {
        cy.get("@update").then((update: any) => {
          const [, extension] = create.firstCall.args;
          const [, end] = update.firstCall.args;
          expect(extension.actual_date).to.equal(String(end.actual_date));
        });
      });
    });

    /** A decision END where only "Revised PN Submission Required" leaves the work open. */
    const mountDecisionEnd = () => {
      cy.stub(staffService, "getActiveStaffByPosition").resolves({
        status: 200,
        data: [{ id: 1, full_name: "Decision Maker" }],
      } as any);
      cy.stub(eventsApi, "listOutcomes").resolves([
        { id: 5, name: "No Further Review Required" },
        { id: 6, name: "Revised PN Submission Required" },
      ]);
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "checkDatePush")
        .as("check")
        .callsFake(async (input: any) => ({
          phase_end_push_required: false,
          subsequent_event_push_required: false,
          days_pushed: 0,
          extension_days_required: 5,
          completes_work: String(input.outcome_id) !== "6",
        }));
      const decisionEnd = {
        ...endEvent,
        event_configuration: {
          ...endEvent.event_configuration,
          event_category_id: EventCategory.DECISION,
        },
      };
      cy.mount(
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            work: { id: 101, ea_act_id: 3, work_type_id: 6 } as any,
            selectedWorkPhase: {
              work_phase: {
                id: 55,
                start_date: "2026-03-01T00:00:00.000Z",
                legislated: true,
                is_suspended: false,
              },
            } as any,
          }}
        >
          <EventProvider>
            <EventForm
              onSave={cy.stub()}
              event={decisionEnd}
              isFormFieldsLocked={false}
            />
          </EventProvider>
        </WorkplanContext.Provider>,
      );
      enterActualDate();
      cy.contains("label", /^Decision Maker/)
        .parent()
        .find("input")
        .first()
        .click({ force: true })
        .type("Decision Maker{enter}", { force: true });
    };
    const pickDecision = (name: string, id: string) => {
      cy.contains("label", /^Decision(?! Maker)/)
        .parent()
        .find("input")
        .first()
        .click({ force: true })
        .type(`${name}{enter}`, { force: true });
      cy.get("@check").should((check: any) => {
        expect(String(check.lastCall.args[0].outcome_id)).to.equal(id);
      });
    };

    it("checks again once the decision is picked, since it decides whether the work completes", () => {
      mountDecisionEnd();
      pickDecision("Revised PN", "6");

      cy.get("#event-form").submit();
      cy.get('[data-cy="overage-extension-approval"]').should("exist");
    });

    it("dates the extension once the decision changes to one that completes the work", () => {
      cy.stub(eventsApi, "create")
        .as("create")
        .resolves({ id: 900 } as any);
      cy.stub(eventsApi, "get").resolves({ ...endEvent });
      cy.stub(eventsApi, "update")
        .as("update")
        .resolves({ ...endEvent } as any);

      mountDecisionEnd();
      pickDecision("Revised PN", "6");
      cy.get("#event-form").submit();
      cy.get('[data-cy="overage-extension-approval"]')
        .contains("Awaiting approval")
        .click();
      cy.contains('[role="dialog"] button', "No").click();
      pickDecision("No Further", "5");
      cy.get("#event-form").submit();

      cy.get('[data-cy="overage-extension-approval"]').should("not.exist");
      pickDialogResponsibility();
      cy.get('[data-cy="overage-act-section"] input')
        .click({ force: true })
        .type("Section 1{enter}", { force: true });
      cy.contains('[role="dialog"] button', "Add extension and lock").click();

      cy.get("@update").should("have.been.calledOnce");
      cy.get("@create").then((create: any) => {
        cy.get("@update").then((update: any) => {
          const [, extension] = create.firstCall.args;
          const [, end] = update.firstCall.args;
          expect(extension.actual_date).to.equal(String(end.actual_date));
        });
      });
    });

    it("won't complete the work while an extension awaits approval", () => {
      cy.stub(eventsApi, "listConfigurations").resolves([
        timeLimitExtension,
      ] as any);
      cy.stub(eventsApi, "create").as("create");
      cy.stub(eventsApi, "update").as("update");

      mountEnd({ completes_work: true, extension_awaiting_approval: true });

      cy.contains('[role="dialog"]', "Lock this Milestone?").should("exist");
      cy.get('[data-cy="error-box-title"]').should(
        "contain.text",
        "The work can't be completed while a Time Limit Extension is awaiting approval.",
      );
      cy.get('[data-cy="overage-extension-summary"]').should("not.exist");
      cy.get('[data-cy="overage-responsibility-for-end"]').should("not.exist");
      cy.contains('[role="dialog"] button', "Add extension and lock").should(
        "not.exist",
      );
      cy.contains('[role="dialog"] button', "Yes").should("not.exist");
      cy.contains('[role="dialog"] button', "Go Back").click();

      cy.get("@create").should("not.have.been.called");
      cy.get("@update").should("not.have.been.called");
    });
  });

  it("shows the server's message in the lock dialog when the save is rejected", () => {
    cy.stub(eventsApi, "checkDatePush").resolves({
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
    });
    cy.stub(eventsApi, "update")
      .as("update")
      .rejects(
        new ApiError({
          client: "track",
          status: 422,
          code: "UnprocessableEventError",
          message: "The milestone date is outside the phase.",
        }),
      );

    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-03-01T00:00:00.000Z",
              legislated: true,
              is_suspended: false,
            },
          } as any,
        }}
      >
        <EventProvider>
          <EventForm
            onSave={cy.stub()}
            event={baseEvent}
            isFormFieldsLocked={false}
          />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

    // Typing is reset by the field's onDateChange, so pick from the calendar.
    cy.get("#actual_date")
      .parents(".MuiFormControl-root")
      .first()
      .find("button")
      .click();
    cy.contains('[role="gridcell"]', /^22$/).click();
    cy.get("#event-form").submit();
    cy.contains("Lock this Milestone?").should("exist");
    cy.contains('[role="dialog"] button', "Yes").click();

    cy.get("@update").should("have.been.calledOnce");
    // In the dialog, not just the snackbar the other error branch uses.
    cy.contains('[role="dialog"]', "Lock this Milestone?").should(
      "contain.text",
      "The milestone date is outside the phase.",
    );
    cy.contains('[role="dialog"] button', "Go Back").should("exist");
  });
});

describe("correcting a dated milestone", () => {
  const original = store.getState().user.userDetail;
  const withRoles = (roles: string[]) =>
    store.dispatch(userDetails({ ...original, roles }));

  beforeEach(() => {
    cy.stub(eventsApi, "listActSections").resolves([]);
    cy.stub(workPhasesApi, "getInfo").resolves(undefined);
    cy.stub(workPhasesApi, "listOverageResponsibilities").resolves([]);
  });
  afterEach(() => {
    store.dispatch(userDetails(original));
  });

  const mountDated = () =>
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, ea_act_id: 3 } as any,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-03-01T00:00:00.000Z",
              legislated: false,
              is_suspended: false,
            },
          } as any,
        }}
      >
        <EventProvider>
          <EventForm
            onSave={cy.stub().as("onSave")}
            event={existingEvent}
            isFormFieldsLocked={true}
          />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

  it("lets a correct_dates user correct the recorded date under v2, with no lock dialog", () => {
    withRoles(["correct_dates"]);
    cy.stub(eventsApi, "getPhaseEngine").resolves("v2");
    cy.stub(eventsApi, "checkDatePush").resolves({
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
      extension_days_required: 0,
    });
    cy.stub(eventsApi, "update")
      .as("update")
      .resolves({ ...existingEvent } as any);

    mountDated();
    cy.get("#actual_date").should("be.disabled");
    cy.get('[data-cy="correct-dates"]').click();
    cy.get("#actual_date").should("be.enabled");
    cy.get('input[placeholder="Title"]').should("be.disabled");
    cy.get("#actual_date")
      .parents(".MuiFormControl-root")
      .first()
      .find("button")
      .click();
    cy.contains('[role="gridcell"]', /^25$/).click();
    cy.get("#event-form").submit();

    cy.contains('[role="dialog"]', "Lock this Milestone?").should("not.exist");
    cy.get("@update")
      .its("firstCall.args.1.actual_date")
      .then((actual) => {
        expect(new Date(actual).getDate()).to.equal(25);
      });
  });

  const correctTo25 = (moves: object) => {
    withRoles(["correct_dates"]);
    cy.stub(eventsApi, "getPhaseEngine").resolves("v2");
    cy.stub(eventsApi, "checkDatePush").resolves({
      phase_end_push_required: false,
      subsequent_event_push_required: true,
      days_pushed: 0,
      extension_days_required: 0,
      ...moves,
    });

    mountDated();
    cy.get('[data-cy="correct-dates"]').click();
    cy.get("#actual_date")
      .parents(".MuiFormControl-root")
      .first()
      .find("button")
      .click();
    cy.contains('[role="gridcell"]', /^25$/).click();
  };

  it("says which phases a correction moves, and which only with the later milestones", () => {
    correctTo25({
      phase_moves: PHASE_MOVES,
      phase_moves_with_push: [...PHASE_MOVES, PUSHED_MOVE],
    });

    cy.contains("Correcting this date moves these phases:").should(
      "be.visible",
    );
    cy.contains("If all subsequent Milestones are updated too:").should(
      "be.visible",
    );
    cy.get('[data-cy="phase-move"]').should(($lines) =>
      expect($lines.toArray().map((line) => line.textContent)).to.deep.equal([
        "Notification Decision will start 9 days earlier, on 25 Nov 2026.",
        "Effects Assessment will end 3 days later, on 05 Jan 2027.",
      ]),
    );
  });

  it("says when only updating the later milestones moves other phases", () => {
    correctTo25({ phase_moves: [], phase_moves_with_push: PHASE_MOVES });

    cy.contains(
      "If all subsequent Milestones are updated, correcting this date moves these phases:",
    ).should("be.visible");
    cy.get('[data-cy="phase-move"]').should(
      "have.text",
      "Notification Decision will start 9 days earlier, on 25 Nov 2026.",
    );
  });

  it("doesn't offer the correction under v1", () => {
    cy.stub(eventsApi, "getPhaseEngine").resolves("v1");
    withRoles(["correct_dates"]);
    mountDated();
    cy.get('input[placeholder="Title"]').should(
      "have.value",
      "Decision issued",
    );
    cy.get('[data-cy="correct-dates"]').should("not.exist");
  });

  it("doesn't offer the correction to extended_edit alone", () => {
    cy.stub(eventsApi, "getPhaseEngine").resolves("v2");
    withRoles(["correct_dates"]);
    mountDated();
    // Offered first, so the form has loaded v2 before the role goes.
    cy.get('[data-cy="correct-dates"]').should("exist");

    cy.then(() => withRoles(["extended_edit"]));
    cy.get('[data-cy="correct-dates"]').should("not.exist");
  });
});

describe("recording a later phase's START", () => {
  beforeEach(() => {
    cy.stub(eventsApi, "listActSections").resolves([]);
    cy.stub(workPhasesApi, "getInfo").resolves(undefined);
    cy.stub(workPhasesApi, "listOverageResponsibilities").resolves([]);
  });

  const reviewStart = {
    ...baseEvent,
    event_configuration_id: 12,
    event_configuration: {
      ...baseEvent.event_configuration,
      id: 12,
      name: "Review start",
      event_position: EventPosition.START,
      visibility: "MANDATORY",
    },
    anticipated_date: "2026-11-08T09:00:00.000Z",
  } as any;

  const mountReviewStart = () =>
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: {
            id: 101,
            ea_act_id: 3,
            start_date: "2026-10-15T09:00:00.000Z",
          } as any,
          workPhases: [
            { work_phase: { id: 54, start_date: "2026-10-15T09:00:00.000Z" } },
            { work_phase: { id: 55, start_date: "2026-11-08T09:00:00.000Z" } },
          ] as any,
          selectedWorkPhase: {
            work_phase: {
              id: 55,
              start_date: "2026-11-08T09:00:00.000Z",
              legislated: true,
              is_suspended: false,
            },
          } as any,
        }}
      >
        <EventProvider>
          <EventForm
            onSave={cy.stub()}
            event={reviewStart}
            isFormFieldsLocked={false}
          />
        </EventProvider>
      </WorkplanContext.Provider>,
    );

  const openActualDate = () =>
    cy
      .get("#actual_date")
      .parents(".MuiFormControl-root")
      .first()
      .find("button")
      .click();

  it("offers days before the phase's start under v2, since the previous phase then ends the day before", () => {
    cy.stub(eventsApi, "getPhaseEngine").resolves("v2");
    mountReviewStart();
    openActualDate();
    cy.contains('button[role="gridcell"]', /^7$/).should("not.be.disabled");
  });

  it("says nothing of the phases recording a date moves", () => {
    cy.stub(eventsApi, "getPhaseEngine").resolves("v2");
    cy.stub(eventsApi, "checkDatePush").as("check").resolves({
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
      extension_days_required: 0,
      phase_moves: PHASE_MOVES,
    });
    mountReviewStart();
    openActualDate();
    cy.contains('button[role="gridcell"]', /^7$/).click();

    cy.get("@check").should("have.been.called");
    cy.get('[data-cy="phase-move"]').should("not.exist");
  });

  it("starts at the phase's start under v1", () => {
    cy.stub(eventsApi, "getPhaseEngine").resolves("v1");
    mountReviewStart();
    openActualDate();
    cy.contains('button[role="gridcell"]', /^8$/).should("not.be.disabled");
    cy.contains('button[role="gridcell"]', /^7$/).should("be.disabled");
  });
});
