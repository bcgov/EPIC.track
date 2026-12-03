import moment from "moment";

/** Whole calendar days from one date to a later one, in local time. */
export const daysBetween = (from: string, to: string) =>
  moment(to).startOf("day").diff(moment(from).startOf("day"), "days");

/** How long before the report date an update was made. */
export const freshnessLabel = (updated?: string, reportDate?: string) => {
  if (!updated || !reportDate) return "Needs status";
  const days = daysBetween(updated, reportDate);
  if (days < 0) return "Updated after report date";
  if (days === 0) return "Updated today";
  return `Updated ${days} day${days === 1 ? "" : "s"} ago`;
};
