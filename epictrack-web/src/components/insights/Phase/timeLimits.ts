import { ColumnFilter } from "components/shared/MasterTrackTable/type";
import { PhaseTimeLimitInsight, TimeLimitStatus } from "models/insights";
import { COLORS } from "components/insights/utils";

type Row = PhaseTimeLimitInsight;

export const STATUS_LABELS: Record<TimeLimitStatus, string> = {
  WITHIN: "Within the time limit",
  EXTENDED: "Over, covered by an extension",
  AWAITING_APPROVAL: "Over, awaiting approval",
  NOT_COVERED: "Over, not covered",
};

// Stacked from the baseline, so the days no extension covers line up across bars.
export const OVER_STATUSES: TimeLimitStatus[] = [
  "NOT_COVERED",
  "AWAITING_APPROVAL",
  "EXTENDED",
];

// From the palette the other insights charts use.
export const STATUS_COLORS: Record<TimeLimitStatus, string> = {
  NOT_COVERED: COLORS[1],
  AWAITING_APPROVAL: COLORS[5],
  EXTENDED: COLORS[0],
  WITHIN: "#9c9c9c",
};

export const NOT_RECORDED = "Not recorded";
const SELECT_ALL = "<SELECT_ALL>";

const isOver = (row: Row) => row.status !== "WITHIN";

export const statusLabel = (row: Row) => STATUS_LABELS[row.status];

export const legislatedLabel = (row: Row) => (row.legislated ? "Yes" : "No");

export const responsibilityLabels = (row: Row) =>
  row.responsibilities.length ? row.responsibilities : [NOT_RECORDED];

// A filter narrows the rows unless it's empty or includes select all.
export const isActive = (value: unknown) =>
  Array.isArray(value)
    ? value.length > 0 && !value.includes(SELECT_ALL)
    : Boolean(value);

type FilterColumn = {
  header: string;
  values: (row: Row) => (string | number | null)[];
};

// The table's multi-select columns: what the table, the charts' filters and the filter summary read.
export const FILTER_COLUMNS = {
  work_type_name: {
    header: "Work type",
    values: (row) => [row.work_type_name],
  },
  ea_act_name: { header: "Act", values: (row) => [row.ea_act_name] },
  phase_name: { header: "Phase", values: (row) => [row.phase_name] },
  legislated: { header: "Legislated", values: (row) => [legislatedLabel(row)] },
  work_lead_name: { header: "Lead", values: (row) => [row.work_lead_name] },
  eao_team_name: { header: "Team", values: (row) => [row.eao_team_name] },
  year_closed: { header: "Year closed", values: (row) => [row.year_closed] },
  status: { header: "Status", values: (row) => [statusLabel(row)] },
  responsibilities: { header: "Responsibility", values: responsibilityLabels },
} satisfies Record<string, FilterColumn>;

export type FilterColumnId = keyof typeof FILTER_COLUMNS;

const oneOf =
  ({ values }: FilterColumn) =>
  (row: Row, filter: unknown) => {
    if (!Array.isArray(filter) || !isActive(filter)) return true;
    const wanted = filter.map(String);
    return values(row).some((value) => wanted.includes(String(value ?? "")));
  };

const filterEntries = Object.entries(FILTER_COLUMNS) as [
  FilterColumnId,
  FilterColumn,
][];

export const FILTER_HEADERS: Record<string, string> = {
  work_title: "Work",
  ...Object.fromEntries(filterEntries.map(([id, { header }]) => [id, header])),
};

// One predicate per table column id; the table and the charts both filter with these.
export const FILTERS: Record<string, (row: Row, filter: unknown) => boolean> = {
  work_title: (row, filter) =>
    !isActive(filter) ||
    row.work_title.toLowerCase().includes(String(filter).trim().toLowerCase()),
  ...Object.fromEntries(
    filterEntries.map(([id, column]) => [id, oneOf(column)]),
  ),
};

export const filterRows = (rows: Row[], filters: ColumnFilter[]) =>
  rows.filter((row) =>
    filters.every((filter) =>
      FILTERS[filter.id] ? FILTERS[filter.id](row, filter.value) : true,
    ),
  );

export type StatusCounts = {
  key: string;
  total: number;
  over: number;
} & Record<TimeLimitStatus, number>;

const emptyCounts = (key: string): StatusCounts => ({
  key,
  total: 0,
  over: 0,
  WITHIN: 0,
  EXTENDED: 0,
  AWAITING_APPROVAL: 0,
  NOT_COVERED: 0,
});

const count = (counts: StatusCounts, row: Row) => {
  counts.total += 1;
  counts[row.status] += 1;
  if (isOver(row)) counts.over += 1;
};

const round = (value: number) => Math.round(value * 100) / 100;

export type StatusShares = StatusCounts &
  Record<`${TimeLimitStatus}_percent`, number> & { over_percent: number };

const percent = (part: number, total: number) => round((part / total) * 100);

const withShares = (counts: StatusCounts): StatusShares => ({
  ...counts,
  over_percent: percent(counts.over, counts.total),
  WITHIN_percent: percent(counts.WITHIN, counts.total),
  EXTENDED_percent: percent(counts.EXTENDED, counts.total),
  AWAITING_APPROVAL_percent: percent(counts.AWAITING_APPROVAL, counts.total),
  NOT_COVERED_percent: percent(counts.NOT_COVERED, counts.total),
});

const byOverThenKey = (a: StatusCounts, b: StatusCounts) =>
  b.over - a.over || a.key.localeCompare(b.key);

const byShareThenKey = (a: StatusShares, b: StatusShares) =>
  b.over_percent - a.over_percent || byOverThenKey(a, b);

export type ByPhaseView = "count" | "percent";

export const BY_PHASE_VIEWS: Record<ByPhaseView, string> = {
  count: "Count",
  percent: "Percent",
};

// Counts the rows under each of a row's keys, with each status's share.
const countBy = (rows: Row[], keys: (row: Row) => string[]): StatusShares[] => {
  const groups = new Map<string, StatusCounts>();
  rows.forEach((row) =>
    keys(row).forEach((key) => {
      if (!groups.has(key)) groups.set(key, emptyCounts(key));
      count(groups.get(key)!, row);
    }),
  );
  return Array.from(groups.values()).map(withShares);
};

export const overByPhase = (rows: Row[], view: ByPhaseView = "count") =>
  countBy(rows, (row) => [row.phase_name]).sort(
    view === "percent" ? byShareThenKey : byOverThenKey,
  );

// A time limit with two parties responsible counts for each.
export const byResponsibility = (rows: Row[]) =>
  countBy(rows.filter(isOver), responsibilityLabels).sort(byOverThenKey);

export type MedianMeasure = "over_limit" | "over_allowed" | "under_limit";
export type MedianGroup = "phase" | "work_type" | "work_type_phase";

export const MEDIAN_MEASURES: Record<MedianMeasure, string> = {
  over_limit: "Days over the original time limit",
  over_allowed: "Days over after extensions",
  under_limit: "Days under the time limit",
};

export const MEDIAN_GROUPS: Record<MedianGroup, string> = {
  phase: "Phase",
  work_type: "Work type",
  work_type_phase: "Work type and phase",
};

const MEASURES: Record<MedianMeasure, (row: Row) => number> = {
  over_limit: (row) => row.days_over_limit,
  over_allowed: (row) => row.days_over_allowed,
  under_limit: (row) => -row.days_over_limit,
};

const GROUPS: Record<MedianGroup, (row: Row) => string> = {
  phase: (row) => row.phase_name,
  work_type: (row) => row.work_type_name ?? "",
  work_type_phase: (row) => `${row.work_type_name ?? ""}: ${row.phase_name}`,
};

// As Postgres's percentile_cont: linear between the two nearest values.
export const percentile = (sorted: number[], fraction: number) => {
  const position = fraction * (sorted.length - 1);
  const low = Math.floor(position);
  const high = Math.ceil(position);
  return sorted[low] + (sorted[high] - sorted[low]) * (position - low);
};

export type MedianDays = {
  key: string;
  count: number;
  median: number;
  iqr_low: number;
  iqr_high: number;
};

// Only the time limits a measure applies to (days > 0) count.
export const medianDays = (
  rows: Row[],
  measure: MedianMeasure,
  groupBy: MedianGroup,
): MedianDays[] => {
  const groups = new Map<string, number[]>();
  rows.forEach((row) => {
    const days = MEASURES[measure](row);
    if (days <= 0) return;
    const key = GROUPS[groupBy](row);
    const values = groups.get(key);
    if (values) values.push(days);
    else groups.set(key, [days]);
  });
  return Array.from(groups.entries())
    .map(([key, values]) => {
      const sorted = values.sort((a, b) => a - b);
      return {
        key,
        count: sorted.length,
        median: round(percentile(sorted, 0.5)),
        iqr_low: round(percentile(sorted, 0.25)),
        iqr_high: round(percentile(sorted, 0.75)),
      };
    })
    .sort((a, b) => b.median - a.median || a.key.localeCompare(b.key));
};

export const trendByYear = (rows: Row[]) =>
  countBy(rows, (row) =>
    row.year_closed === null ? [] : [String(row.year_closed)],
  ).sort((a, b) => a.key.localeCompare(b.key));

export const extensionsText = (row: Row) =>
  row.extensions
    .map((extension) =>
      [
        `${extension.days} days`,
        extension.actual_date
          ? `dated ${extension.actual_date}`
          : "awaiting approval",
        extension.act_section,
        extension.reason,
      ]
        .filter(Boolean)
        .join(", "),
    )
    .join("; ");

export const csvRows = (rows: Row[]) =>
  rows.map((row) => ({
    Work: row.work_title,
    "Work type": row.work_type_name ?? "",
    Act: row.ea_act_name ?? "",
    Phase: row.phase_name,
    Legislated: legislatedLabel(row),
    Lead: row.work_lead_name ?? "",
    Team: row.eao_team_name ?? "",
    Start: row.start_date ?? "",
    End: row.end_date ?? "",
    "Year closed": row.year_closed ?? "",
    "Time limit": row.time_limit,
    "Extension days": row.extension_days,
    "Awaiting approval days": row.awaiting_extension_days,
    "Suspended days": row.suspended_days,
    "Time allowed": row.time_allowed,
    "Days taken": row.days_taken,
    "Days over the time limit": row.days_over_limit,
    "Days over after extensions": row.days_over_allowed,
    Status: statusLabel(row),
    Responsibility: row.responsibilities.join(", "),
    Notes: row.responsibility_notes.join(" | "),
    Extensions: extensionsText(row),
    "Work active": row.work_is_active ? "Yes" : "No",
  }));
