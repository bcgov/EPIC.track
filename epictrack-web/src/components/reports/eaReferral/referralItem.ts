import { dateUtils } from "../../../utils";
import { isDecisionCategory } from "api/events";
import { formatDate } from "../shared/report-card/cardParts";

/** A work on the referral schedule, as the API sends it. */
export interface ReferralItem {
  [field: string]: any;
}

export interface ReferralGroup {
  group: string;
  items: ReferralItem[];
}

// The API's WorkTypeEnum.AMENDMENT. The PDF titles only these works by their amendment, not joint or complex amendments.
const AMENDMENT_WORK_TYPE_ID = 7;

/** The work's title, as the PDF prints it. */
export const workTitle = (item: ReferralItem): string =>
  item.work_type_id === AMENDMENT_WORK_TYPE_ID
    ? item.amendment_title
    : item.project_name;

/** Who makes the decision, as the PDF lists them: the minister follows on decisions. */
export const decisionMakers = (item: ReferralItem): string[] =>
  [
    item.decision_by,
    isDecisionCategory(item.category_type) ? item.minister : undefined,
  ].filter(Boolean);

/** The next comment period, as the PDF prints it. */
export const commentPeriod = (item: ReferralItem): string | undefined =>
  item.next_pecp_date
    ? `${item.next_pecp_phase_name ?? ""} - ${formatDate(
        item.next_pecp_date,
      )} (${item.next_pecp_number_of_days} days)`
    : undefined;

/** The PDF's Notes: the open high-profile issues with an approved update, whose text the API sends as the description. */
export const highProfileNotes = (item: ReferralItem): any[] =>
  (item.work_issues ?? []).filter(
    (issue: any) => issue.is_high_priority && issue.description != null,
  );

/** Not yet done, and its date is before the report date. */
export const isOverdue = (item: ReferralItem, reportDate?: string) =>
  Boolean(reportDate) &&
  !item.actual_date &&
  dateUtils.isAfterDay(reportDate as string, item.referral_date);
