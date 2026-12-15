import Moment from "moment";
import { ApiError } from "apiManager/apiError";
import {
  EVENT_TYPE,
  EventPosition,
  EventsGridModel,
  EventTemplateVisibility,
  MilestoneEvent,
} from "models/event";
import EventConfiguration from "models/eventConfiguration";
import { EVENT_STATUS } from "models/taskEvent";
import { EventCategory, EventRole, EventType } from "../ids";
import {
  DECISION_MAKER_POSITION_IDS,
  addedExtensionDays,
  calendarIconKey,
  canChangeRecord,
  canDeleteRow,
  compareEventRows,
  completesWork,
  dateLabels,
  daysForEnd,
  defaultAnticipatedDate,
  earliestActualDate,
  endWithExtension,
  eventInputs,
  extendsTimeLimit,
  extensionAwaitingApproval,
  extensionDaysRequired,
  extensionEffect,
  extensionForOverage,
  findResumptionConfiguration,
  findTimeLimitExtensionConfiguration,
  isAnticipatedDateLocked,
  isDecisionCategory,
  isEndEventOutOfOrder,
  isEstimateRevisable,
  isPushPreconfirmed,
  isPushRequired,
  isStartOrEndEvent,
  isUnprocessableEventError,
  kindsFor,
  phaseMoveLines,
  correctionMoves,
  milestoneToRow,
  overageResponsibilityRequired,
  requiresActSection,
  requiresDecisionInputs,
  requiresInterruptionKind,
  requiresOverageResponsibility,
  requiresNumberOfDays,
  showsDatePushWarning,
  takesInterruptionKind,
  takesOverageResponsibility,
} from "../rules";

const config = (overrides: Partial<EventConfiguration> = {}) =>
  ({
    id: 1,
    name: "Milestone",
    event_category_id: EventCategory.MILESTONE,
    event_type_id: 1,
    multiple_days: false,
    event_position: EventPosition.INTERMEDIATE,
    visibility: EventTemplateVisibility.OPTIONAL,
    work_phase_id: 55,
    ...overrides,
  }) as EventConfiguration;

const extension = config({ event_category_id: EventCategory.EXTENSION });
const timeLimitExtension = config({
  id: 7,
  name: "s.38 Extension of Time Limit",
  event_category_id: EventCategory.EXTENSION,
  role: EventRole.TIME_LIMIT_EXTENSION,
});
const decision = config({ event_category_id: EventCategory.DECISION });
const suspension = config({
  event_category_id: EventCategory.SUSPENSION,
  role: EventRole.TIME_LIMIT_SUSPENSION,
});
const multiDay = config({ multiple_days: true });
const endEvent = config({ event_position: EventPosition.END });
const startEvent = config({ event_position: EventPosition.START });
const pcp = (eventTypeId: number) =>
  config({ event_category_id: EventCategory.PCP, event_type_id: eventTypeId });

const milestone = (configuration: EventConfiguration) =>
  ({ id: 1, event_configuration: configuration }) as MilestoneEvent;

const row = (overrides: Partial<EventsGridModel>) =>
  ({
    type: EVENT_TYPE.MILESTONE,
    event_configuration: config(),
    visibility: EventTemplateVisibility.OPTIONAL,
    is_complete: false,
    ...overrides,
  }) as EventsGridModel;

const allFalse = {
  extension: false,
  multipleDays: false,
  pcp: false,
  singleDayPcp: false,
  decision: false,
  suspension: false,
};

describe("event rules", () => {
  it("picks the event form's inputs for each kind of event", () => {
    const cases: [string, EventConfiguration | undefined, boolean, object][] = [
      ["no configuration", undefined, false, {}],
      ["plain milestone", config(), true, {}],
      ["multi-day milestone", multiDay, false, { multipleDays: true }],
      [
        "multi-day extension",
        { ...extension, multiple_days: true },
        false,
        { extension: true },
      ],
      ["PCP comment period", pcp(1), false, { pcp: true }],
      ["open house", pcp(EventType.OPEN_HOUSE), false, { singleDayPcp: true }],
      [
        "virtual open house",
        pcp(EventType.VIRTUAL_OPEN_HOUSE),
        false,
        { singleDayPcp: true },
      ],
      ["decision before it happens", decision, false, {}],
      ["decision with an actual date", decision, true, { decision: true }],
      ["time-limit suspension", suspension, false, { suspension: true }],
    ];
    cases.forEach(([name, configuration, actualAdded, shown]) => {
      expect(eventInputs(configuration, actualAdded), name).to.deep.equal({
        ...allFalse,
        ...shown,
      });
    });
  });

  it("requires the fields each kind of event needs", () => {
    expect(requiresNumberOfDays(multiDay)).to.equal(true);
    expect(requiresNumberOfDays(extension)).to.equal(true);
    expect(requiresNumberOfDays(suspension)).to.equal(true);
    expect(requiresNumberOfDays(config())).to.equal(false);

    expect(requiresDecisionInputs(decision, true)).to.equal(true);
    expect(requiresDecisionInputs(decision, false)).to.equal(false);
    expect(requiresDecisionInputs(config(), true)).to.equal(false);

    expect(requiresActSection(extension)).to.equal(true);
    expect(requiresActSection(suspension)).to.equal(true);
    expect(requiresActSection(config())).to.equal(false);
  });

  it("asks for a suspension's cause once it's dated", () => {
    expect(takesInterruptionKind(suspension)).to.equal(true);
    expect(takesInterruptionKind(timeLimitExtension)).to.equal(false);
    expect(takesInterruptionKind(extension)).to.equal(false);
    expect(requiresInterruptionKind(suspension, true)).to.equal(true);
    expect(requiresInterruptionKind(suspension, false)).to.equal(false);
    expect(requiresInterruptionKind(timeLimitExtension, true)).to.equal(false);
    expect(requiresInterruptionKind(config(), true)).to.equal(false);
    // One dated before is locked, so it saves without a cause.
    const datedBefore = {
      ...milestone(suspension),
      actual_date: "2026-04-02T07:00:00.000Z",
    } as MilestoneEvent;
    expect(requiresInterruptionKind(suspension, true, datedBefore)).to.equal(
      false,
    );
  });

  it("asks for the phase's Overage Responsibility when an extension is added or dated", () => {
    expect(takesOverageResponsibility(timeLimitExtension)).to.equal(true);
    expect(takesOverageResponsibility(extension)).to.equal(false);
    expect(takesOverageResponsibility(suspension)).to.equal(false);

    expect(requiresOverageResponsibility(timeLimitExtension, false)).to.equal(
      true,
    );
    const planned = milestone(timeLimitExtension);
    expect(
      requiresOverageResponsibility(timeLimitExtension, false, planned),
    ).to.equal(false);
    expect(
      requiresOverageResponsibility(timeLimitExtension, true, planned),
    ).to.equal(true);
    const datedBefore = {
      ...planned,
      actual_date: "2026-04-02T07:00:00.000Z",
    } as MilestoneEvent;
    expect(
      requiresOverageResponsibility(timeLimitExtension, true, datedBefore),
    ).to.equal(false);
    expect(requiresOverageResponsibility(suspension, true)).to.equal(false);
    expect(requiresOverageResponsibility(extension, true)).to.equal(false);

    const check = {
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
      extension_days_required: 0,
    };
    expect(
      overageResponsibilityRequired({
        ...check,
        overage_responsibility_required: true,
      }),
    ).to.equal(true);
    expect(overageResponsibilityRequired(check)).to.equal(false);
    expect(overageResponsibilityRequired(undefined)).to.equal(false);
  });

  it("shows the time limit only for a Time Limit Extension in a legislated phase", () => {
    expect(extendsTimeLimit(timeLimitExtension, "2026-03-02")).to.equal(true);
    expect(extendsTimeLimit(timeLimitExtension, null)).to.equal(false);
    expect(extendsTimeLimit(timeLimitExtension, undefined)).to.equal(false);
    // A PCP Time Limit Extension or an Interregnum has no role.
    expect(extendsTimeLimit(extension, "2026-03-02")).to.equal(false);
  });

  it("moves the time limit's end by the days the save adds", () => {
    const ends = "2026-03-02";
    const awaiting = {
      ...milestone(timeLimitExtension),
      number_of_days: 5,
    } as MilestoneEvent;
    const dated = {
      ...awaiting,
      actual_date: "2026-02-20T08:00:00.000Z",
    } as MilestoneEvent;

    expect(addedExtensionDays(11)).to.equal(11);
    expect(addedExtensionDays(11, awaiting)).to.equal(11);
    // A dated one already counts, so a correction adds only its change.
    expect(addedExtensionDays(8, dated)).to.equal(3);
    expect(addedExtensionDays(5, dated)).to.equal(0);

    expect(endWithExtension(ends, 11)).to.equal("2026-03-13");
    expect(endWithExtension(ends, 11, awaiting)).to.equal("2026-03-13");
    expect(endWithExtension(ends, 8, dated)).to.equal("2026-03-05");
    expect(endWithExtension(ends, 2, dated)).to.equal("2026-02-27");
    expect(endWithExtension(null, 11)).to.equal(null);

    expect(daysForEnd(ends, "2026-03-13")).to.equal(11);
    expect(daysForEnd(ends, "2026-03-13", awaiting)).to.equal(11);
    expect(daysForEnd(ends, "2026-03-05", dated)).to.equal(8);
  });

  it("says what saving an extension does", () => {
    const check = {
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
      extension_days_required: 0,
    };
    const pushes = (days: number) => ({ ...check, days_pushed: days });
    const dated = "2026-03-01T08:00:00.000Z";

    expect(extensionEffect(pushes(30), null, false)).to.equal(
      "Awaiting approval: no dates move until its actual order date is entered.",
    );
    expect(extensionEffect(pushes(30), dated, true)).to.equal(
      "The phase is complete: the extension adds to its time allowed, and no dates move.",
    );
    expect(extensionEffect(check, null, true)).to.equal(
      "The phase is complete: once dated, the extension adds to its time allowed, and no dates move.",
    );
    expect(extensionEffect(pushes(30), dated, false)).to.equal(
      "Saving moves the later planned dates 30 days.",
    );
    expect(extensionEffect(pushes(1), dated, false)).to.equal(
      "Saving moves the later planned dates 1 day.",
    );
    expect(extensionEffect(check, dated, false)).to.equal(
      "No other dates move.",
    );
    expect(extensionEffect(undefined, dated, false)).to.equal(
      "No other dates move.",
    );
  });

  it("reads whether the END completes the work, and whether an extension holds it up", () => {
    const check = {
      phase_end_push_required: false,
      subsequent_event_push_required: false,
      days_pushed: 0,
      extension_days_required: 0,
    };
    expect(completesWork({ ...check, completes_work: true })).to.equal(true);
    expect(completesWork(check)).to.equal(false);
    expect(completesWork(undefined)).to.equal(false);
    expect(
      extensionAwaitingApproval({
        ...check,
        extension_awaiting_approval: true,
      }),
    ).to.equal(true);
    expect(extensionAwaitingApproval(check)).to.equal(false);
    expect(extensionAwaitingApproval(undefined)).to.equal(false);
  });

  it("offers the kinds for the milestone's role", () => {
    const kinds = [
      {
        id: 1,
        code: "EAO_EXTENSION",
        name: "EAO-side extension",
        role: EventRole.TIME_LIMIT_EXTENSION,
      },
      {
        id: 3,
        code: "PROPONENT_SUSPENSION",
        name: "Proponent suspension",
        role: EventRole.TIME_LIMIT_SUSPENSION,
      },
    ];
    expect(kindsFor(kinds, EventRole.TIME_LIMIT_SUSPENSION)).to.deep.equal([
      kinds[1],
    ]);
    expect(kindsFor(kinds, null)).to.deep.equal([]);
  });

  it("lets a later phase's START be recorded from the day after the previous phase started, under v2 only", () => {
    const phaseStart = "2026-11-08T09:00:00.000Z";
    const previousStart = "2026-10-15T09:00:00.000Z";
    const day = (date: unknown) => Moment(date as string).format("YYYY-MM-DD");
    expect(
      day(earliestActualDate(startEvent, phaseStart, previousStart, "v2")),
    ).to.equal("2026-10-16");
    expect(
      earliestActualDate(startEvent, phaseStart, previousStart, "v1"),
    ).to.equal(phaseStart);
    expect(
      earliestActualDate(startEvent, phaseStart, undefined, "v2"),
    ).to.equal(phaseStart);
    expect(
      earliestActualDate(endEvent, phaseStart, previousStart, "v2"),
    ).to.equal(phaseStart);
    expect(
      earliestActualDate(config(), phaseStart, previousStart, "v2"),
    ).to.equal(phaseStart);
  });

  it("lets a correct_dates user change a dated milestone under v2 only", () => {
    const dated = {
      ...milestone(config()),
      actual_date: "2026-04-02T07:00:00.000Z",
    } as MilestoneEvent;
    const corrector = ["edit", "correct_dates"];
    expect(canChangeRecord(dated, "v2", corrector)).to.equal(true);
    expect(canChangeRecord(dated, "v1", corrector)).to.equal(false);
    expect(canChangeRecord(dated, undefined, corrector)).to.equal(false);
    expect(canChangeRecord(dated, "v2", ["edit", "extended_edit"])).to.equal(
      false,
    );
    expect(canChangeRecord(milestone(config()), "v2", corrector)).to.equal(
      false,
    );
  });

  it("lets the running suspension's estimate be revised", () => {
    const dated = {
      ...milestone(suspension),
      actual_date: "2026-04-02T07:00:00.000Z",
    } as MilestoneEvent;
    expect(isEstimateRevisable(dated, "2026-04-02T07:00:00.000Z")).to.equal(
      true,
    );
    expect(isEstimateRevisable(dated, "2026-03-01T08:00:00.000Z")).to.equal(
      false,
    );
    expect(isEstimateRevisable(dated, null)).to.equal(false);
    expect(
      isEstimateRevisable(milestone(suspension), "2026-04-02T07:00:00.000Z"),
    ).to.equal(false);
    expect(
      isEstimateRevisable(
        { ...dated, event_configuration: timeLimitExtension },
        "2026-04-02T07:00:00.000Z",
      ),
    ).to.equal(false);
  });

  it("labels the dates by kind of event", () => {
    expect(dateLabels(extension)).to.deep.equal({
      anticipated: "Anticipated Order Date",
      actual: "Actual Order Date",
    });
    expect(dateLabels(multiDay)).to.deep.equal({
      anticipated: "Anticipated Start Date",
      actual: "Actual Start Date",
    });
    expect(dateLabels(config())).to.deep.equal({
      anticipated: "Anticipated Date",
      actual: "Actual Date",
    });
    expect(dateLabels(undefined).anticipated).to.equal("Anticipated Date");
  });

  it("finds the resumption milestone type", () => {
    const resumption = config({
      id: 38,
      role: EventRole.TIME_LIMIT_RESUMPTION,
    });
    expect(findResumptionConfiguration([config(), resumption])).to.equal(
      resumption,
    );
    expect(findResumptionConfiguration([config()])).to.equal(undefined);
  });

  it("defaults a new milestone's date to offset_days into the phase", () => {
    const phaseStart = "2026-03-01T00:00:00.000Z";
    expect(
      (
        defaultAnticipatedDate(config({ offset_days: 30 }), phaseStart) as Date
      ).toISOString(),
    ).to.equal("2026-03-31T00:00:00.000Z");
    expect(defaultAnticipatedDate(config(), phaseStart)).to.equal(phaseStart);
    expect(defaultAnticipatedDate(undefined, phaseStart)).to.equal(phaseStart);
    expect(defaultAnticipatedDate(config({ offset_days: 30 }))).to.equal(
      undefined,
    );
  });

  it("locks the END date of a legislated phase with no progress", () => {
    expect(isAnticipatedDateLocked(endEvent, true, 0)).to.equal(true);
    expect(isAnticipatedDateLocked(endEvent, true, 10)).to.equal(false);
    expect(isAnticipatedDateLocked(endEvent, false, 0)).to.equal(false);
    expect(isAnticipatedDateLocked(endEvent, true, undefined)).to.equal(false);
    expect(isAnticipatedDateLocked(startEvent, true, 0)).to.equal(false);
    expect(isAnticipatedDateLocked(undefined, true, 0)).to.equal(false);
  });

  it("decides when later events are pushed", () => {
    const pushes = {
      phase_end_push_required: true,
      subsequent_event_push_required: true,
      days_pushed: 3,
      extension_days_required: 0,
    };
    expect(isPushRequired(pushes, milestone(config()))).to.equal(true);
    expect(isPushRequired(pushes, undefined)).to.equal(true);
    expect(isPushRequired(pushes, milestone(extension))).to.equal(false);
    expect(isPushRequired(undefined, milestone(config()))).to.equal(false);

    expect(showsDatePushWarning(pushes, true, config())).to.equal(true);
    expect(showsDatePushWarning(pushes, true, extension)).to.equal(false);
    expect(showsDatePushWarning(pushes, false, config())).to.equal(false);

    expect(isPushPreconfirmed(milestone(extension))).to.equal(true);
    expect(isPushPreconfirmed(milestone(config()))).to.equal(false);
    expect(isPushPreconfirmed(undefined)).to.equal(false);
  });

  it("builds the extension a legislated END needs, dated with the END", () => {
    const check = {
      phase_end_push_required: false,
      subsequent_event_push_required: true,
      days_pushed: 5,
      extension_days_required: 5,
    };

    expect(extensionDaysRequired(check)).to.equal(5);
    expect(extensionDaysRequired(undefined)).to.equal(0);
    expect(
      findTimeLimitExtensionConfiguration([config(), timeLimitExtension]),
    ).to.equal(timeLimitExtension);
    expect(findTimeLimitExtensionConfiguration([config()])).to.equal(undefined);
    expect(
      extensionForOverage(
        timeLimitExtension,
        "2026-07-05T00:00:00.000Z",
        5,
        1,
        "",
      ),
    ).to.deep.equal({
      name: "s.38 Extension of Time Limit",
      event_configuration_id: 7,
      anticipated_date: "2026-07-05T00:00:00.000Z",
      actual_date: "2026-07-05T00:00:00.000Z",
      number_of_days: 5,
      act_section_id: 1,
      reason: undefined,
    });
  });

  it("adds an extension awaiting approval undated, planned no later than the END", () => {
    const timeLimitExtension = {
      id: 7,
      name: "s.38 Extension of Time Limit",
      role: EventRole.TIME_LIMIT_EXTENSION,
    } as any;
    const awaiting = (plannedEnd: string) =>
      extensionForOverage(
        timeLimitExtension,
        "2026-07-05T00:00:00.000Z",
        5,
        1,
        "Minister to sign",
        true,
        plannedEnd,
      );

    expect(awaiting("2026-07-01T00:00:00.000Z")).to.deep.equal({
      name: "s.38 Extension of Time Limit",
      event_configuration_id: 7,
      anticipated_date: "2026-07-01T00:00:00.000Z",
      actual_date: undefined,
      number_of_days: 5,
      act_section_id: 1,
      reason: "Minister to sign",
    });
    expect(awaiting("2026-07-09T00:00:00.000Z")).to.include({
      anticipated_date: "2026-07-05T00:00:00.000Z",
    });
  });

  it("lists the decision maker positions and the report's decision category", () => {
    expect(DECISION_MAKER_POSITION_IDS).to.equal("1,2");
    expect(isDecisionCategory(EventCategory.DECISION)).to.equal(true);
    expect(isDecisionCategory(EventCategory.MILESTONE)).to.equal(false);
  });

  it("turns a milestone into an event list row", () => {
    const now = Moment("2026-03-15T12:00:00Z");
    const base = {
      id: 9,
      name: "Submission",
      event_configuration: config({
        visibility: EventTemplateVisibility.MANDATORY,
      }),
    } as MilestoneEvent;

    const done = milestoneToRow(
      {
        ...base,
        anticipated_date: "2026-03-01T00:00:00Z",
        actual_date: "2026-03-02T00:00:00Z",
      },
      now,
    );
    expect(done).to.include({
      type: EVENT_TYPE.MILESTONE,
      start_date: "2026-03-02T00:00:00Z",
      is_complete: true,
      status: EVENT_STATUS.COMPLETED,
      visibility: EventTemplateVisibility.MANDATORY,
      name: "Submission",
    });
    expect(
      milestoneToRow(
        { ...base, anticipated_date: "2026-03-10T00:00:00Z", actual_date: "" },
        now,
      ).status,
    ).to.equal(EVENT_STATUS.INPROGRESS);
    expect(
      milestoneToRow(
        { ...base, anticipated_date: "2026-04-10T00:00:00Z", actual_date: "" },
        now,
      ).status,
    ).to.equal(EVENT_STATUS.NOT_STARTED);
  });

  it("sorts the event list", () => {
    const rows = [
      row({
        id: 2,
        start_date: "2026-03-01",
        event_configuration: endEvent,
        is_complete: true,
      }),
      row({ id: 3, start_date: "2026-03-05" }),
      row({
        id: 5,
        type: EVENT_TYPE.TASK,
        name: "Task 10",
        start_date: "2026-03-05",
      }),
      row({
        id: 4,
        start_date: "2026-03-05",
        visibility: EventTemplateVisibility.MANDATORY,
      }),
      row({
        id: 6,
        type: EVENT_TYPE.TASK,
        name: "Task 2",
        start_date: "2026-03-05",
      }),
      row({ id: 7, start_date: "2026-03-03" }),
      row({ id: 1, start_date: "2026-03-10", event_configuration: startEvent }),
    ];
    // START, then by date; mandatory before optional; milestones before
    // tasks, tasks by name; a completed END last.
    expect([...rows].sort(compareEventRows).map((r) => r.id)).to.deep.equal([
      1, 7, 4, 3, 6, 5, 2,
    ]);
  });

  it("warns when a mandatory event sorts after the END event", () => {
    const end = row({ id: 2, event_configuration: endEvent });
    const mandatory = row({
      id: 3,
      visibility: EventTemplateVisibility.MANDATORY,
    });
    expect(isEndEventOutOfOrder([end, mandatory])).to.equal(true);
    expect(isEndEventOutOfOrder([mandatory, end])).to.equal(false);
    expect(isEndEventOutOfOrder([mandatory])).to.equal(false);
    expect(isEndEventOutOfOrder([end, row({ id: 4 })])).to.equal(false);
  });

  it("only lets optional rows be deleted, and bolds START and END", () => {
    expect(canDeleteRow(row({}))).to.equal(true);
    expect(
      canDeleteRow(row({ visibility: EventTemplateVisibility.MANDATORY })),
    ).to.equal(false);
    expect(
      canDeleteRow(row({ type: EVENT_TYPE.TASK, visibility: undefined })),
    ).to.equal(true);
    // An outcome can make an optional milestone the phase's end.
    expect(canDeleteRow(row({ event_configuration: endEvent }))).to.equal(
      false,
    );
    expect(canDeleteRow(row({ event_configuration: startEvent }))).to.equal(
      false,
    );

    expect(isStartOrEndEvent(startEvent)).to.equal(true);
    expect(isStartOrEndEvent(endEvent)).to.equal(true);
    expect(isStartOrEndEvent(config())).to.equal(false);
  });

  it("recognizes the errors the lock dialog shows", () => {
    const apiError = (code: string) =>
      new ApiError({ client: "track", status: 422, code, message: "No" });
    expect(isUnprocessableEventError(apiError("UnprocessableEventError"))).to.be
      .true;
    expect(isUnprocessableEventError(apiError("UnprocessableEndEventError"))).to
      .be.true;
    expect(isUnprocessableEventError(apiError("SomethingElse"))).to.be.false;
    expect(isUnprocessableEventError(new Error("UnprocessableEventError"))).to
      .be.false;
  });

  it("picks the calendar icon", () => {
    expect(calendarIconKey(row({ type: EVENT_TYPE.TASK }))).to.equal("Task");
    expect(
      calendarIconKey(
        row({
          event_configuration: config({ event_type_id: EventType.SUBMISSION }),
        }),
      ),
    ).to.equal("Submission");
    expect(calendarIconKey(row({ event_configuration: decision }))).to.equal(
      "Decision",
    );
    expect(calendarIconKey(row({ event_configuration: pcp(1) }))).to.equal(
      "PCP",
    );
    expect(calendarIconKey(row({}))).to.equal("Milestone");
  });

  it("says how each phase a change moves will move", () => {
    expect(
      phaseMoveLines([
        {
          name: "Notification Decision",
          start: { from: "2026-12-04", to: "2026-11-25" },
          end: { from: "2026-12-14", to: "2026-12-05" },
        },
        {
          name: "Effects Assessment",
          start: { from: "2026-11-01", to: "2026-11-02" },
          end: { from: "2027-03-01", to: "2027-03-02" },
        },
        {
          name: "Notification Decision",
          start: { from: "2026-12-04", to: "2026-11-25" },
        },
        { name: "Intake", end: { from: "2026-11-07", to: "2026-11-05" } },
        {
          name: "Review",
          start: { from: "2026-11-08", to: "2026-11-06" },
          end: { from: "2027-01-02", to: "2027-01-05" },
        },
      ]),
    ).to.deep.equal([
      "Notification Decision will be pulled back 9 days, to 25 Nov 2026.",
      "Effects Assessment will be pushed forward 1 day, to 02 Nov 2026.",
      "Notification Decision will start 9 days earlier, on 25 Nov 2026.",
      "Intake will end 2 days earlier, on 05 Nov 2026.",
      "Review will start 2 days earlier, on 06 Nov 2026, and end 3 days later, on 05 Jan 2027.",
    ]);
    expect(phaseMoveLines(undefined)).to.deep.equal([]);
  });

  it("keeps apart the phases that move only with the later milestones", () => {
    const intake = {
      name: "Intake",
      end: { from: "2026-11-07", to: "2026-11-09" },
    };
    const review = {
      name: "Review",
      start: { from: "2026-11-08", to: "2026-11-10" },
      end: { from: "2027-01-02", to: "2027-01-04" },
    };

    expect(
      correctionMoves({
        phase_moves: [intake],
        phase_moves_with_push: [intake, review],
      }),
    ).to.deep.equal({
      alone: ["Intake will end 2 days later, on 09 Nov 2026."],
      withPush: ["Review will be pushed forward 2 days, to 10 Nov 2026."],
    });
    expect(correctionMoves(undefined)).to.deep.equal({
      alone: [],
      withPush: [],
    });
  });
});
