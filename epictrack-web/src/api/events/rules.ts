import Moment from "moment";
import { isApiError } from "apiManager/apiError";
import {
  EVENT_TYPE,
  EventPosition,
  EventsGridModel,
  EventTemplateVisibility,
  InterruptionKind,
  MilestoneEvent,
  MilestoneEventDateCheck,
  MilestoneEventInput,
  PhaseMove,
} from "models/event";
import EventConfiguration from "models/eventConfiguration";
import { POSITION_ENUM } from "models/position";
import { EVENT_STATUS } from "models/taskEvent";
import { dayCount, naturalSortCollator } from "utils";
import {
  DATE_FORMAT,
  DISPLAY_DATE_FORMAT,
  ROLES,
} from "constants/application-constant";
import { EventCategory, EventRole, EventType } from "./ids";

type Config = EventConfiguration | null | undefined;

// --- Event kinds ---

export const isExtension = (config: Config) =>
  config?.event_category_id === EventCategory.EXTENSION;

export const isDecision = (config: Config) =>
  config?.event_category_id === EventCategory.DECISION;

export const isPcp = (config: Config) =>
  config?.event_category_id === EventCategory.PCP;

export const isOpenHouse = (config: Config) =>
  [EventType.OPEN_HOUSE, EventType.VIRTUAL_OPEN_HOUSE].includes(
    Number(config?.event_type_id),
  );

export const isTimeLimitSuspension = (config: Config) =>
  config?.role === EventRole.TIME_LIMIT_SUSPENSION;

/** A Time Limit Suspension records its cause as an interruption kind. */
export const takesInterruptionKind = (config: Config) =>
  config?.role === EventRole.TIME_LIMIT_SUSPENSION;

/** A Time Limit Extension's cause is its phase's Overage Responsibility. */
export const takesOverageResponsibility = (config: Config) =>
  config?.role === EventRole.TIME_LIMIT_EXTENSION;

export const isStartEvent = (config: Config) =>
  config?.event_position === EventPosition.START;

export const isEndEvent = (config: Config) =>
  config?.event_position === EventPosition.END;

export const isStartOrEndEvent = (config: Config) =>
  isStartEvent(config) || isEndEvent(config);

export const isMandatory = (visibility?: EventTemplateVisibility) =>
  visibility === EventTemplateVisibility.MANDATORY;

/** For report rows, which carry only the category id. */
export const isDecisionCategory = (categoryId: unknown) =>
  categoryId === EventCategory.DECISION;

// --- Event form ---

/** A suspension's days are the Lead's estimate of how long it lasts. */
export const requiresNumberOfDays = (config: Config) =>
  config?.multiple_days === true ||
  isExtension(config) ||
  isTimeLimitSuspension(config);

/** The kinds that apply to a milestone of this role. */
export const kindsFor = (kinds: InterruptionKind[], role?: string | null) =>
  kinds.filter((kind) => kind.role === role);

export const PHASE_ENGINE_V2 = "v2";

/** Under v2, a correct_dates user can correct a dated milestone, or delete one, and the dates re-plan. */
export const canChangeRecord = (
  event: MilestoneEvent | undefined,
  phaseEngine: string | undefined,
  roles: string[],
) =>
  Boolean(event?.actual_date) &&
  phaseEngine === PHASE_ENGINE_V2 &&
  roles.includes(ROLES.CORRECT_DATES);

/** A suspension's cause is needed when its actual date is entered. */
export const requiresInterruptionKind = (
  config: Config,
  actualAdded: boolean,
  event?: MilestoneEvent,
) => actualAdded && !event?.actual_date && takesInterruptionKind(config);

/** An extension's phase needs its Overage Responsibility when the extension is added or dated. */
export const requiresOverageResponsibility = (
  config: Config,
  actualAdded: boolean,
  event?: MilestoneEvent,
) =>
  takesOverageResponsibility(config) &&
  (!event || (actualAdded && !event.actual_date));

/** A suspension still running can have its estimate revised, though it's dated. */
export const isEstimateRevisable = (
  event: MilestoneEvent | undefined,
  phaseSuspendedDate?: string | null,
) =>
  Boolean(
    event?.actual_date &&
    phaseSuspendedDate &&
    isTimeLimitSuspension(event.event_configuration) &&
    Moment(event.actual_date).isSame(phaseSuspendedDate, "day"),
  );

/** Decision outcome and decision maker, once the decision has happened. */
export const requiresDecisionInputs = (config: Config, actualAdded: boolean) =>
  actualAdded && isDecision(config);

export const requiresActSection = (config: Config) =>
  isExtension(config) || isTimeLimitSuspension(config);

/** Which of EventForm's category-specific input blocks to show. */
export const eventInputs = (config: Config, actualAdded: boolean) => ({
  extension: isExtension(config),
  multipleDays: !isExtension(config) && !!config?.multiple_days,
  pcp: isPcp(config) && !isOpenHouse(config),
  singleDayPcp: isOpenHouse(config),
  decision: requiresDecisionInputs(config, actualAdded),
  suspension: isTimeLimitSuspension(config),
});

export const dateLabels = (config: Config) => {
  if (config && isExtension(config)) {
    return {
      anticipated: "Anticipated Order Date",
      actual: "Actual Order Date",
    };
  }
  if (config && config.multiple_days) {
    return {
      anticipated: "Anticipated Start Date",
      actual: "Actual Start Date",
    };
  }
  return { anticipated: "Anticipated Date", actual: "Actual Date" };
};

/** The milestone type that extends a legislated phase's time limit. */
export const findTimeLimitExtensionConfiguration = (
  configs: EventConfiguration[],
) => configs.find((config) => config.role === EventRole.TIME_LIMIT_EXTENSION);

/**
 * The extension covering a legislated phase's overage, dated with the END it lets close. One awaiting approval is
 * undated, and planned no later than the END's planned date so it stays inside the phase.
 */
export const extensionForOverage = (
  config: EventConfiguration,
  endDate: string,
  days: number,
  actSectionId: number,
  reason: string,
  awaitingApproval = false,
  plannedEndDate?: string,
): MilestoneEventInput => ({
  name: config.name,
  event_configuration_id: config.id,
  anticipated_date:
    awaitingApproval &&
    plannedEndDate &&
    Moment(plannedEndDate).isBefore(endDate)
      ? plannedEndDate
      : endDate,
  actual_date: awaitingApproval ? undefined : endDate,
  number_of_days: days,
  act_section_id: actSectionId,
  reason: reason || undefined,
});

/** A Time Limit Extension in a legislated phase: its form shows the time limit and when it ends. */
export const extendsTimeLimit = (
  config: Config,
  timeLimitEnds: string | null | undefined,
) => config?.role === EventRole.TIME_LIMIT_EXTENSION && Boolean(timeLimitEnds);

/** Days saving the extension adds to the time allowed: a dated one already counts, so only a correction's change. */
export const addedExtensionDays = (days: number, event?: MilestoneEvent) =>
  event?.actual_date ? days - (event.number_of_days ?? 0) : days;

export const endWithExtension = (
  timeLimitEnds: string | null | undefined,
  days: number,
  event?: MilestoneEvent,
) =>
  timeLimitEnds
    ? Moment(timeLimitEnds)
        .add(addedExtensionDays(days, event), "days")
        .format(DATE_FORMAT)
    : null;

export const daysForEnd = (
  timeLimitEnds: string,
  day: string,
  event?: MilestoneEvent,
) =>
  Moment(Moment(day).format(DATE_FORMAT)).diff(Moment(timeLimitEnds), "days") +
  (event?.actual_date ? (event.number_of_days ?? 0) : 0);

/** What saving the extension moves, from the date check. */
export const extensionEffect = (
  dateCheck: MilestoneEventDateCheck | undefined,
  actualDate: unknown,
  phaseCompleted: boolean,
) => {
  if (phaseCompleted) {
    return actualDate
      ? "The phase is complete: the extension adds to its time allowed, and no dates move."
      : "The phase is complete: once dated, the extension adds to its time allowed, and no dates move.";
  }
  if (!actualDate) {
    return "Awaiting approval: no dates move until its actual order date is entered.";
  }
  const days = dateCheck?.days_pushed ?? 0;
  return days > 0
    ? `Saving moves the later planned dates ${dayCount(days)}.`
    : "No other dates move.";
};

const daysMoved = ({ from, to }: { from: string; to: string }) =>
  Moment(to).diff(Moment(from), "days");

const sideMoved = (side: string, move: { from: string; to: string }) => {
  const days = daysMoved(move);
  return `${side} ${dayCount(Math.abs(days))} ${days < 0 ? "earlier" : "later"}, on ${Moment(move.to).format(DISPLAY_DATE_FORMAT)}`;
};

/** One sentence for each phase a change moves, from the date check. */
export const phaseMoveLines = (moves: PhaseMove[] | undefined) =>
  (moves ?? []).map(({ name, start, end }) => {
    if (start && end && daysMoved(start) === daysMoved(end)) {
      const days = daysMoved(start);
      return `${name} will be ${days < 0 ? "pulled back" : "pushed forward"} ${dayCount(Math.abs(days))}, to ${Moment(start.to).format(DISPLAY_DATE_FORMAT)}.`;
    }
    const sides = [
      start && sideMoved("start", start),
      end && sideMoved("end", end),
    ].filter(Boolean);
    return `${name} will ${sides.join(", and ")}.`;
  });

/** The phases a correction moves either way, then those only the push adds. */
export const correctionMoves = (
  check:
    | Pick<MilestoneEventDateCheck, "phase_moves" | "phase_moves_with_push">
    | undefined,
) => {
  const alone = phaseMoveLines(check?.phase_moves);
  const withPush = phaseMoveLines(check?.phase_moves_with_push).filter(
    (line) => !alone.includes(line),
  );
  return { alone, withPush };
};

/** The milestone type a suspended phase must add next. */
export const findResumptionConfiguration = (configs: EventConfiguration[]) =>
  configs.find((config) => config.role === EventRole.TIME_LIMIT_RESUMPTION);

/** A new milestone's date: `offset_days` into the phase, else the phase start. */
export const defaultAnticipatedDate = (
  config: Config,
  phaseStartDate?: string,
): Date | string | undefined => {
  if (
    config &&
    config.offset_days !== undefined &&
    phaseStartDate !== undefined
  ) {
    const startAtDate = new Date(phaseStartDate);
    return new Date(
      startAtDate.getTime() + config.offset_days * 24 * 60 * 60 * 1000,
    );
  }
  return phaseStartDate;
};

/** A legislated phase's END date is fixed until the phase has progress. */
export const isAnticipatedDateLocked = (
  config: Config,
  phaseLegislated?: boolean,
  milestoneProgress?: number,
) =>
  Boolean(
    config?.id &&
    phaseLegislated &&
    milestoneProgress === 0 &&
    isEndEvent(config),
  );

/** A milestone's earliest actual date is its phase's start, but under v2 a later phase's START also ends the previous phase the day before. */
export const earliestActualDate = (
  config: Config,
  phaseStart: string | undefined,
  previousPhaseStart: string | undefined,
  phaseEngine: string | undefined,
): Date | string | undefined =>
  isStartEvent(config) && previousPhaseStart && phaseEngine === PHASE_ENGINE_V2
    ? Moment(previousPhaseStart).add(1, "day").toDate()
    : phaseStart;

// --- Date pushes ---

export const isPushRequired = (
  dateCheck: MilestoneEventDateCheck | undefined,
  event: MilestoneEvent | undefined,
) =>
  Boolean(dateCheck?.subsequent_event_push_required) &&
  !isExtension(event?.event_configuration);

export const showsDatePushWarning = (
  dateCheck: MilestoneEventDateCheck | undefined,
  phaseLegislated: boolean | undefined,
  config: Config,
) =>
  Boolean(dateCheck?.phase_end_push_required && phaseLegislated) &&
  !isExtension(config);

export const extensionDaysRequired = (
  dateCheck: MilestoneEventDateCheck | undefined,
) => dateCheck?.extension_days_required ?? 0;

export const overageResponsibilityRequired = (
  dateCheck: MilestoneEventDateCheck | undefined,
) => Boolean(dateCheck?.overage_responsibility_required);

/** An END that completes the work can't wait on an extension's approval. */
export const completesWork = (dateCheck: MilestoneEventDateCheck | undefined) =>
  Boolean(dateCheck?.completes_work);

export const extensionAwaitingApproval = (
  dateCheck: MilestoneEventDateCheck | undefined,
) => Boolean(dateCheck?.extension_awaiting_approval);

/** Extensions push later events without asking. */
export const isPushPreconfirmed = (event: MilestoneEvent | undefined) =>
  isExtension(event?.event_configuration);

export const DECISION_MAKER_POSITION_IDS = [
  POSITION_ENUM.ASSOCIATE_DEPUTY_MINISTER,
  POSITION_ENUM.ADM,
].join(",");

// --- Event list ---

export const milestoneToRow = (
  milestone: MilestoneEvent,
  now = Moment(),
): EventsGridModel => {
  const element: any = { ...milestone };
  element.type = EVENT_TYPE.MILESTONE;
  element.start_date = element.actual_date || element.anticipated_date;
  element.is_complete = !!element.actual_date;
  const actualToTodayDiff = Moment(element.start_date).diff(now, "days");
  element.status = element.is_complete
    ? EVENT_STATUS.COMPLETED
    : actualToTodayDiff <= 0
      ? EVENT_STATUS.INPROGRESS
      : EVENT_STATUS.NOT_STARTED;
  element.visibility = element.event_configuration.visibility;
  return element;
};

/** START first, a completed END last, then by date, visibility, type and name. */
export const compareEventRows = (
  eventX: EventsGridModel,
  eventY: EventsGridModel,
) => {
  // START milestone should be first, END milestone should be last
  if (
    eventX.event_configuration?.event_position === EventPosition.START ||
    (eventY.event_configuration?.event_position === EventPosition.END &&
      eventY.is_complete)
  ) {
    return -1;
  }
  if (
    eventY.event_configuration?.event_position === EventPosition.START ||
    (eventX.event_configuration?.event_position === EventPosition.END &&
      eventX.is_complete)
  ) {
    return 1;
  }
  // Next priorit is for dates, lower dates comes first
  const diff = Moment(eventX.start_date).diff(eventY.start_date, "days");
  if (diff < 0) {
    return -1;
  }
  if (diff > 0) {
    return 1;
  }
  // Next if the dates are equal, then
  if (Moment(eventX.start_date).diff(eventY.start_date, "days") === 0) {
    // If both events are MILESTONE, sort it based on the visibility
    if (
      eventX.type === EVENT_TYPE.MILESTONE &&
      eventY.type === EVENT_TYPE.MILESTONE
    ) {
      // If both events are either MANDATORY OR OPTIONAL, sort is based on its autogenerated datebase ids
      if (
        (eventX.visibility === EventTemplateVisibility.MANDATORY &&
          eventY.visibility === EventTemplateVisibility.MANDATORY) ||
        (eventX.visibility === EventTemplateVisibility.OPTIONAL &&
          eventY.visibility === EventTemplateVisibility.OPTIONAL)
      ) {
        return eventX.id < eventY.id ? -1 : 1;
      }
      // MANDATORY should be shown first, then OPTIONAL
      if (
        eventX.visibility === EventTemplateVisibility.MANDATORY ||
        eventY.visibility === EventTemplateVisibility.OPTIONAL
      ) {
        return -1;
      }
      if (
        eventY.visibility === EventTemplateVisibility.MANDATORY ||
        eventX.visibility === EventTemplateVisibility.OPTIONAL
      ) {
        return 1;
      }
    }
    // If both events are either MILESTONE or TASK, sort is based on its autogenerated database ids
    if (
      (eventX.type === EVENT_TYPE.MILESTONE &&
        eventY.type === EVENT_TYPE.MILESTONE) ||
      (eventX.type === EVENT_TYPE.TASK && eventY.type === EVENT_TYPE.TASK)
    ) {
      return naturalSortCollator.compare(eventX.name, eventY.name);
    }
    // MILESTONE should shows first, then TASK
    if (
      eventX.type === EVENT_TYPE.MILESTONE ||
      eventY.type === EVENT_TYPE.TASK
    ) {
      return -1;
    }
    if (
      eventY.type === EVENT_TYPE.MILESTONE ||
      eventX.type === EVENT_TYPE.TASK
    ) {
      return 1;
    }
  }
  return diff;
};

export const findEndEvent = (rows: EventsGridModel[]) =>
  rows.find((row) => isEndEvent(row.event_configuration));

/** A mandatory event sorts after the phase's END event. */
export const isEndEventOutOfOrder = (rows: EventsGridModel[]) => {
  const endEvent = findEndEvent(rows);
  if (!endEvent) return false;
  const endEventIndex = rows.indexOf(endEvent);
  const mandatoryEventIndices = rows.reduce<number[]>((indices, row, index) => {
    if (isMandatory(row.visibility)) {
      indices.push(index);
    }
    return indices;
  }, []);
  return (
    mandatoryEventIndices.length > 0 &&
    endEventIndex < Math.max(...mandatoryEventIndices)
  );
};

/** A phase's start and end milestones hold its dates, so they're never deletable, even when optional. */
export const canDeleteRow = (row: EventsGridModel) =>
  (row.type === EVENT_TYPE.MILESTONE || row.type === EVENT_TYPE.TASK) &&
  !isMandatory(row.visibility) &&
  !isStartOrEndEvent(row.event_configuration);

// --- Errors and calendar ---

/** The save broke a date rule; EventForm shows these in the lock dialog. */
export const isUnprocessableEventError = (error: unknown) =>
  isApiError(error) &&
  (error.code === "UnprocessableEventError" ||
    error.code === "UnprocessableEndEventError");

export type CalendarIconKey =
  "Task" | "Submission" | "Decision" | "PCP" | "Milestone";

export const calendarIconKey = (event: EventsGridModel): CalendarIconKey => {
  if (event.type === EVENT_TYPE.TASK) return "Task";
  if (event.event_configuration.event_type_id === EventType.SUBMISSION)
    return "Submission";
  if (event.event_configuration.event_category_id === EventCategory.DECISION)
    return "Decision";
  if (event.event_configuration.event_category_id === EventCategory.PCP)
    return "PCP";
  return "Milestone";
};
