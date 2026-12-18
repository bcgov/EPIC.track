import { FC, useMemo, useState } from "react";
import { Box, Tooltip } from "@mui/material";
import { MRT_ColumnDef, MRT_FilterFn } from "material-react-table";
import MasterTrackTable from "components/shared/MasterTrackTable";
import { TableFilter } from "components/shared/filterSelect/TableFilter";
import { ETGridTitle, IButton } from "components/shared";
import Icons from "components/icons";
import { IconProps } from "components/icons/type";
import { PhaseTimeLimitInsight } from "models/insights";
import { useTableFilterContext } from "components/insights/TableFilterContext";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import {
  FILTERS,
  FILTER_COLUMNS,
  FilterColumnId,
  STATUS_COLORS,
  extensionsText,
  legislatedLabel,
  responsibilityLabels,
  statusLabel,
} from "components/insights/Phase/timeLimits";
import { Swatch } from "./Charts/parts";

const DownloadIcon: FC<IconProps> = Icons["DownloadIcon"];

type Row = PhaseTimeLimitInsight;
type Column = MRT_ColumnDef<Row>;

const filterFn =
  (id: string): MRT_FilterFn<Row> =>
  (row, _columnId, value) =>
    FILTERS[id](row.original, value);

const options = (
  rows: Row[],
  values: (row: Row) => (string | number | null)[],
) =>
  Array.from(
    new Set(
      rows
        .flatMap(values)
        .filter(
          (value): value is string | number => value !== null && value !== "",
        ),
    ),
  ).sort((a, b) => String(a).localeCompare(String(b), "en", { numeric: true }));

// A filter column, read as itself unless `extra` gives an accessorFn.
const multiSelect = (
  id: FilterColumnId,
  rows: Row[],
  extra: Partial<Column> = {},
): Column => ({
  id,
  header: FILTER_COLUMNS[id].header,
  ...(extra.accessorFn ? {} : { accessorKey: id }),
  filterVariant: "multi-select",
  filterSelectOptions: options(rows, FILTER_COLUMNS[id].values) as string[],
  Filter: ({ header: filterHeader, column }) => (
    <TableFilter
      isMulti
      header={filterHeader}
      column={column}
      variant="inline"
      name={`${id}Filter`}
    />
  ),
  filterFn: filterFn(id),
  ...extra,
});

const days = (id: keyof Row, header: string, size = 120): Column => ({
  accessorKey: id,
  header,
  size,
  enableColumnFilter: false,
  muiTableBodyCellProps: { align: "right" },
});

const TimeLimitTable = () => {
  const { columnFilters, setColumnFilters } = useTableFilterContext();
  const { rows, loading, exportCsv } = usePhaseInsightsContext();
  const [pagination, setPagination] = useState({ pageIndex: 0, pageSize: 15 });

  const columns = useMemo<Column[]>(
    () => [
      {
        accessorKey: "work_title",
        header: "Work",
        size: 260,
        Cell: ({ row, renderedCellValue }) => (
          <ETGridTitle
            to={`/work-plan?work_id=${row.original.work_id}`}
            enableTooltip
            tooltip={row.original.work_title}
          >
            {renderedCellValue}
          </ETGridTitle>
        ),
        sortingFn: "sortFn",
        filterFn: filterFn("work_title"),
      },
      multiSelect("work_type_name", rows),
      multiSelect("ea_act_name", rows, { size: 120 }),
      multiSelect("phase_name", rows, { size: 240 }),
      multiSelect("legislated", rows, {
        accessorFn: legislatedLabel,
        filterSelectOptions: ["Yes", "No"],
        size: 130,
      }),
      multiSelect("work_lead_name", rows),
      multiSelect("eao_team_name", rows),
      multiSelect("year_closed", rows, {
        filterSelectOptions: options(
          rows,
          FILTER_COLUMNS.year_closed.values,
        ).reverse() as string[],
        size: 140,
      }),
      days("time_limit", "Time limit"),
      days("extension_days", "Extensions"),
      days("awaiting_extension_days", "Awaiting approval", 150),
      days("suspended_days", "Suspended"),
      days("days_taken", "Days taken"),
      days("days_over_limit", "Over the limit", 140),
      days("days_over_allowed", "Over after extensions", 170),
      multiSelect("status", rows, {
        accessorFn: statusLabel,
        size: 240,
        Cell: ({ row }) => (
          <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
            <Swatch color={STATUS_COLORS[row.original.status]} />
            {statusLabel(row.original)}
          </Box>
        ),
      }),
      multiSelect("responsibilities", rows, {
        accessorFn: (row) => responsibilityLabels(row).join(", "),
        size: 200,
      }),
      {
        id: "responsibility_notes",
        header: "Notes",
        accessorFn: (row) => row.responsibility_notes.join(" | "),
        enableColumnFilter: false,
        size: 280,
      },
      {
        id: "extensions",
        header: "Extensions granted",
        accessorFn: extensionsText,
        enableColumnFilter: false,
        size: 320,
      },
    ],
    [rows],
  );

  return (
    <MasterTrackTable
      columns={columns}
      data={rows}
      initialState={{
        sorting: [{ id: "work_title", desc: false }],
        columnVisibility: { responsibility_notes: false, extensions: false },
      }}
      enableHiding
      loading={loading}
      onColumnFiltersChange={setColumnFilters}
      state={{
        isLoading: loading,
        showGlobalFilter: false,
        pagination,
        columnFilters,
      }}
      renderResultCount
      renderTopToolbarCustomActions={() => (
        <Tooltip title="Export the filtered time limits, every column, to CSV">
          <IButton onClick={exportCsv} data-cy="export-time-limits">
            <DownloadIcon className="icon" />
          </IButton>
        </Tooltip>
      )}
      enablePagination
      muiPaginationProps={{
        rowsPerPageOptions: [
          { value: 15, label: "15" },
          { value: 50, label: "50" },
          { value: Math.max(rows.length, 1), label: "All" },
        ],
      }}
      onPaginationChange={setPagination}
    />
  );
};

export default TimeLimitTable;
