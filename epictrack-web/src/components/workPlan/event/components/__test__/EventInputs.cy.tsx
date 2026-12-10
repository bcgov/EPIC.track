import React from "react";
import { Grid } from "@mui/material";
import { FormProvider, useForm } from "react-hook-form";
import ExtensionInput from "../ExtensionInput";
import DecisionInput from "../DecisionInput";
import ExtensionSuspensionInput from "../ExtensionSuspensionInput";
import PCPInput from "../PCPInput";
import MultiDaysInput from "../MultiDaysInput";
import SingleDayPCPInput from "../SingleDayPCPInput";
import {
  WorkplanContext,
  initialWorkPlanContext,
} from "../../../WorkPlanContext";
import { eventsApi } from "api/events";

const FormWrapper = ({
  children,
  actualDate = null,
}: {
  children: React.ReactNode;
  actualDate?: string | null;
}) => {
  const methods = useForm({
    defaultValues: {
      number_of_days: 0,
      actual_date: actualDate,
      act_section_id: "",
      reason: "",
      decision_maker_id: "",
      outcome_id: "",
    },
  });

  return (
    <FormProvider {...methods}>
      <Grid container spacing={2}>
        {children}
      </Grid>
    </FormProvider>
  );
};

describe("Event extension and decision inputs", () => {
  beforeEach(() => {
    cy.stub(eventsApi, "listOutcomes")
      .as("getOutcomeConfigurations")
      .resolves([{ id: 7, name: "Approved" }]);

    cy.stub(eventsApi, "listActSections")
      .as("getActSectionsByEaAct")
      .resolves([{ id: 2, name: "Section 25" }]);
  });

  const timeLimitExtension = {
    id: 7,
    name: "s.38 Extension of Time Limit",
    event_category_id: 2,
    role: "TIME_LIMIT_EXTENSION",
  } as any;
  const reviewInfo = {
    work_phase: { id: 12, number_of_days: 56, is_completed: false },
    shares_time_limit_with: ["Notification Decision"],
    shared_time_limit: 60,
    total_number_of_days: 60,
    extension_days: 0,
    awaiting_extension_days: 11,
    time_limit_ends: "2026-03-02",
  } as any;
  const mountExtension = (
    configuration: any,
    phaseInfo: any = reviewInfo,
    actualDate: string | null = null,
    event?: any,
    locked = false,
  ) =>
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: { id: 101, ea_act_id: 1 } as any,
        }}
      >
        <FormWrapper actualDate={actualDate}>
          <ExtensionInput
            isFormFieldsLocked={locked}
            onChangeDay={cy.stub().as("onChangeDay")}
            configuration={configuration}
            phaseInfo={phaseInfo}
            event={event}
          />
        </FormWrapper>
      </WorkplanContext.Provider>,
    );

  it("shows the time limit and when it ends, with the days and the new end set either way", () => {
    mountExtension(timeLimitExtension);

    cy.contains("Current Phase End Date").should("not.exist");
    cy.get('[data-cy="time-limit"]').should(
      "have.text",
      "60 days, shared with Notification Decision",
    );
    cy.contains("Extensions so far").should("exist");
    cy.get('[data-cy="time-limit-extensions"]').should(
      "have.text",
      "11 days awaiting approval",
    );
    cy.get('[data-cy="time-limit-ends"]').should("have.text", "02 Mar 2026");
    cy.get('[data-cy="time-limit-with-extension"]').should("not.exist");

    cy.get('input[name="number_of_days"]').clear().type("11");
    cy.get("@onChangeDay").should("have.been.called");
    cy.contains("With this extension, once approved").should("exist");
    cy.get('[data-cy="time-limit-with-extension"]').should(
      "have.text",
      "13 Mar 2026",
    );
    cy.get("#new_time_limit_end").should("have.value", "2026-03-13");

    cy.get("#new_time_limit_end")
      .parents(".MuiFormControl-root")
      .first()
      .find("button")
      .click();
    cy.contains('[role="gridcell"]', /^20$/).click();
    cy.get('input[name="number_of_days"]').should("have.value", "18");
    cy.get('[data-cy="time-limit-with-extension"]').should(
      "have.text",
      "20 Mar 2026",
    );
    cy.get('[data-cy="extension-effect"]').should(
      "have.text",
      "Awaiting approval: no dates move until its actual order date is entered.",
    );
  });

  it("shows a shared time limit's later phase what the earlier one left it", () => {
    const decisionInfo = {
      ...reviewInfo,
      work_phase: { id: 13, number_of_days: 4, is_completed: false },
      shares_time_limit_with: ["Notification Review"],
      total_number_of_days: 15,
      extension_days: 5,
      awaiting_extension_days: 0,
    };
    mountExtension(timeLimitExtension, decisionInfo);
    cy.get('[data-cy="time-limit"]').should(
      "have.text",
      "10 days: Notification Review used 50 of the 60 they share",
    );
    cy.get('[data-cy="time-limit-extensions"]').should(
      "have.text",
      "5 days dated",
    );

    mountExtension(timeLimitExtension, {
      ...decisionInfo,
      total_number_of_days: 1,
    });
    cy.get('[data-cy="time-limit"]').should(
      "have.text",
      "0 days: Notification Review used 64 of the 60 they share",
    );
  });

  it("counts only a correction's change to a dated extension, and says what saving it moves", () => {
    const dated = {
      id: 3,
      number_of_days: 5,
      actual_date: "2026-02-20T08:00:00.000Z",
    };
    mountExtension(
      timeLimitExtension,
      { ...reviewInfo, extension_days: 5, awaiting_extension_days: 0 },
      dated.actual_date,
      dated,
    );

    cy.get('[data-cy="time-limit-extensions"]').should(
      "have.text",
      "5 days dated",
    );
    cy.get('input[name="number_of_days"]').clear().type("5");
    cy.get('[data-cy="time-limit-with-extension"]').should("not.exist");
    cy.get('input[name="number_of_days"]').clear().type("8");
    cy.contains("With this extension").should("exist");
    cy.contains("once approved").should("not.exist");
    cy.get('[data-cy="time-limit-with-extension"]').should(
      "have.text",
      "05 Mar 2026",
    );
    cy.get('[data-cy="extension-effect"]').should(
      "have.text",
      "No other dates move.",
    );
  });

  it("says nothing of what saving moves once the extension is recorded", () => {
    const dated = {
      id: 3,
      number_of_days: 5,
      actual_date: "2026-02-20T08:00:00.000Z",
    };
    mountExtension(
      timeLimitExtension,
      reviewInfo,
      dated.actual_date,
      dated,
      true,
    );

    cy.get('[data-cy="time-limit-summary"]').should("exist");
    cy.get('[data-cy="extension-effect"]').should("not.exist");
  });

  it("asks only the days of a PCP Time Limit Extension, or of one outside a legislated phase", () => {
    mountExtension({ id: 8, event_category_id: 2, role: null });
    cy.get('[data-cy="time-limit-summary"]').should("not.exist");
    cy.get("#new_time_limit_end").should("not.exist");
    cy.contains("Number of Days").should("exist");
    cy.get('[data-cy="extension-effect"]').should("exist");

    mountExtension(timeLimitExtension, {
      ...reviewInfo,
      time_limit_ends: null,
    });
    cy.get('[data-cy="time-limit-summary"]').should("not.exist");
    cy.get("#new_time_limit_end").should("not.exist");
  });

  it("says a completed phase's extension moves no dates", () => {
    mountExtension(
      timeLimitExtension,
      {
        ...reviewInfo,
        work_phase: { ...reviewInfo.work_phase, is_completed: true },
      },
      "2026-03-05T08:00:00.000Z",
    );

    cy.get('[data-cy="extension-effect"]').should(
      "have.text",
      "The phase is complete: the extension adds to its time allowed, and no dates move.",
    );
  });

  it("loads outcomes for decision input", () => {
    cy.mount(
      <FormWrapper>
        <DecisionInput
          configurationId={9}
          decisionMakers={[{ id: 1, full_name: "Alex Johnson" } as any]}
          isFormFieldsLocked={false}
        />
      </FormWrapper>,
    );

    cy.get("@getOutcomeConfigurations").should("have.been.calledWith", 9);
    cy.contains("Decision Maker").should("exist");
    cy.contains("Decision").should("exist");
  });

  it("loads act sections and updates reason count", () => {
    cy.mount(
      <WorkplanContext.Provider
        value={{
          ...initialWorkPlanContext,
          work: {
            id: 101,
            ea_act_id: 2,
          } as any,
        }}
      >
        <FormWrapper>
          <ExtensionSuspensionInput isFormFieldsLocked={false} />
        </FormWrapper>
      </WorkplanContext.Provider>,
    );

    cy.get("@getActSectionsByEaAct").should("have.been.calledWith", 2);
    cy.contains("Act Section").should("exist");
    cy.get('textarea[name="reason"]').type("abc");
    cy.contains("57/60 characters left").should("exist");
  });

  it("asks a suspension's cause and estimate, and a time limit extension's overage responsibility", () => {
    cy.stub(eventsApi, "listInterruptionKinds")
      .as("listInterruptionKinds")
      .resolves([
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
      ]);
    const mount = (role: string | null) =>
      cy.mount(
        <WorkplanContext.Provider
          value={{
            ...initialWorkPlanContext,
            work: { id: 101, ea_act_id: 2, work_type_id: 6 } as any,
          }}
        >
          <FormWrapper>
            <ExtensionSuspensionInput
              isFormFieldsLocked={false}
              configuration={{ id: 1, role } as any}
              kindRequired
              responsibilityRequired
            />
          </FormWrapper>
        </WorkplanContext.Provider>,
      );

    mount("TIME_LIMIT_SUSPENSION");
    cy.get("@listInterruptionKinds").should("have.been.calledWith", 6);
    cy.get('[data-cy="interruption-kind"] input')
      .first()
      .click({ force: true });
    cy.contains('[role="option"]', "Proponent suspension").should("exist");
    cy.contains('[role="option"]', "Proponent extension").should("not.exist");
    cy.contains("Estimated Days Suspended").should("exist");
    cy.get('[data-cy="extension-overage-responsibility"]').should("not.exist");

    mount("TIME_LIMIT_EXTENSION");
    cy.get('[data-cy="interruption-kind"]').should("not.exist");
    cy.get('[data-cy="extension-overage-responsibility"] input')
      .first()
      .click({ force: true });
    cy.contains('[role="option"]', "Proponent").should("exist");
    cy.contains('[role="option"]', "Partner Agency").should("exist");
    cy.contains("Estimated Days Suspended").should("not.exist");

    mount(null);
    cy.get('[data-cy="interruption-kind"]').should("not.exist");
    cy.get('[data-cy="extension-overage-responsibility"]').should("not.exist");
    cy.contains("Act Section").should("exist");
  });

  it("renders PCP input fields and updates topic character counter", () => {
    cy.mount(
      <FormWrapper>
        <PCPInput />
      </FormWrapper>,
    );

    cy.contains("Number of Responses").should("exist");
    cy.get('input[name="number_of_responses"]').clear().type("12");
    cy.get('input[name="number_of_responses"]').should("have.value", "12");

    cy.get('input[name="topic"]').type("abc");
    cy.contains("147/150 characters left").should("exist");
  });

  it("calls day change on mount and keeps fields disabled when locked", () => {
    const onChangeDay = cy.stub().as("onChangeDayLocked");
    const numberOfDaysRef = { current: null };
    const endDateRef = { current: null };

    cy.mount(
      <FormWrapper>
        <MultiDaysInput
          numberOfDaysRef={numberOfDaysRef as any}
          endDateRef={endDateRef as any}
          onChangeDay={onChangeDay}
          isFormFieldsLocked
        />
      </FormWrapper>,
    );

    cy.get("@onChangeDayLocked").should("have.been.calledOnce");
    cy.get('input[name="number_of_days"]').should("be.disabled");
    cy.get('input[placeholder="MM-DD-YYYY"]').should("be.disabled");
  });

  it("renders single day PCP input and accepts attendee count", () => {
    cy.mount(
      <FormWrapper>
        <SingleDayPCPInput />
      </FormWrapper>,
    );

    cy.contains("Number of Attendees").should("exist");
    cy.get('input[name="number_of_attendees"]').clear().type("8");
    cy.get('input[name="number_of_attendees"]').should("have.value", "8");
  });
});
