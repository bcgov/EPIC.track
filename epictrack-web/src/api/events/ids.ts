// Backend database IDs. Only api/events and specs import these; screens use rules.ts.

export enum EventCategory {
  MILESTONE = 1,
  EXTENSION = 2,
  SUSPENSION = 3,
  DECISION = 4,
  PCP = 5,
  CALENDAR = 6,
  FINANCE = 7,
  SPECIAL_EXTENSION = 8,
}

export enum EventType {
  OPEN_HOUSE = 23,
  VIRTUAL_OPEN_HOUSE = 24,
  SUBMISSION = 9,
}

/** What a milestone does on a legislated phase's clock. */
export enum EventRole {
  TIME_LIMIT_EXTENSION = "TIME_LIMIT_EXTENSION",
  TIME_LIMIT_SUSPENSION = "TIME_LIMIT_SUSPENSION",
  TIME_LIMIT_RESUMPTION = "TIME_LIMIT_RESUMPTION",
}
