import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Autocomplete,
  Box,
  Grid,
  IconButton,
  TextField,
  Tooltip,
} from "@mui/material";
import ClearAllIcon from "@mui/icons-material/ClearAll";
import {
  MRT_ColumnDef,
  MRT_ColumnFiltersState,
  MRT_ShowHideColumnsButton as MRTShowHideColumnsButton,
  MRT_TableInstance,
  MRT_ToggleFiltersButton as MRTToggleFiltersButton,
  MRT_ToggleFullScreenButton as MRTToggleFullScreenButton,
  MRT_VisibilityState,
} from "material-react-table";
import { json2csv } from "json-2-csv";
import {
  REPORT_TYPE,
  DISPLAY_DATE_FORMAT,
  COMMON_ERROR_MESSAGE,
} from "../../../constants/application-constant";
import ReportService from "../../../services/reportService";
import { dateUtils } from "../../../utils";
import { ResourceForecastModel } from "./type";
import ReportHeader from "../shared/report-header/ReportHeader";
import { ETReportContainer, ETParagraph, IButton } from "../../shared";
import MasterTrackTable from "components/shared/MasterTrackTable";
import { showNotification } from "components/shared/notificationProvider";
import { rowsPerPageOptions } from "components/shared/MasterTrackTable/utils";
import Icons from "components/icons";
import { IconProps } from "components/icons/type";

const DownloadIcon: React.FC<IconProps> = Icons["DownloadIcon"];

export default function ResourceForecast() {
  const [includeFirstPhase, setIncludeFirstPhase] = useState<boolean>(false);
  // Today, so a report for today needs only Generate
  const [reportDate, setReportDate] = useState<string>(() =>
    dateUtils.formatDate(new Date().toISOString()),
  );
  const [showReportDateBanner, setShowReportDateBanner] =
    useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [rfData, setRFData] = useState<ResourceForecastModel[]>([]);
  const [columnFilters, setColumnFilters] = useState<MRT_ColumnFiltersState>(
    [],
  );
  const [columnVisibility, setColumnVisibility] = useState<MRT_VisibilityState>(
    {},
  );
  const [globalFilter, setGlobalFilter] = useState();
  const [filters, setFilters] = useState({});
  const [pagination, setPagination] = useState({
    pageIndex: 0,
    pageSize: 15, //customize the default page size
  });

  const FILENAME_PREFIX = "EAO_Resource_Forecast";

  useEffect(() => {
    const options = rowsPerPageOptions(rfData.length);
    setPagination((prev) => ({
      ...prev,
      pageSize: options[options.length - 1].value,
    }));
  }, [rfData]);

  useEffect(() => {
    const hiddenColumns = Object.keys(columnVisibility).filter(
      (p) => !columnVisibility[p],
    );
    const filteredColumnFilters = columnFilters.filter(
      (p) => !hiddenColumns.includes(p.id),
    );
    if (
      filteredColumnFilters.length !== columnFilters.length ||
      filteredColumnFilters.some(
        (f, i) =>
          f.id !== columnFilters[i]?.id || f.value !== columnFilters[i]?.value,
      )
    ) {
      setColumnFilters(filteredColumnFilters);
    }
  }, [columnFilters, columnVisibility]);

  const exportToCsv = useCallback(
    async (table: MRT_TableInstance<ResourceForecastModel>) => {
      const filteredResult = table.getFilteredRowModel().flatRows.map((p) => {
        return {
          ...p.original,
          [p.original.months[0].label]: p.original.months[0].phase,
          [p.original.months[1].label]: p.original.months[1].phase,
          [p.original.months[2].label]: p.original.months[2].phase,
          [p.original.months[3].label]: p.original.months[3].phase,
        };
      });
      const columns = table
        .getVisibleFlatColumns()
        .map((p) => p.columnDef.id?.toString());
      const csv = await json2csv(filteredResult, {
        emptyFieldValue: "",
        keys: columns as string[],
      });
      const url = window.URL.createObjectURL(new Blob([csv as any]));
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute(
        "download",
        `${FILENAME_PREFIX}-${dateUtils.formatDate(
          reportDate ? reportDate : new Date().toISOString(),
        )}.csv`,
      );
      document.body.appendChild(link);
      link.click();
    },
    [reportDate],
  );

  useEffect(() => {
    const diff = dateUtils.diff(
      reportDate,
      new Date(2019, 11, 19).toISOString(),
      "days",
    );
    setShowReportDateBanner(diff < 0 && !Number.isNaN(diff));
  }, [reportDate]);

  useEffect(() => {
    setFilters((prev) => {
      const state = {
        ...prev,
        exclude: Object.keys(columnVisibility).filter(
          (p) => !columnVisibility[p],
        ),
        filter_search: (() => {
          const result: Record<string, any> = {};
          columnFilters.forEach((filter) => {
            if (
              filter.value !== undefined &&
              filter.value !== null &&
              filter.value !== "" &&
              !(Array.isArray(filter.value) && filter.value.length === 0)
            ) {
              result[filter.id] = filter.value;
            }
          });
          return result;
        })(),
        global_search: globalFilter,
      };
      return state;
    });
  }, [columnFilters, columnVisibility, globalFilter]);

  const setMonthColumns = useCallback(() => {
    let columns: Array<MRT_ColumnDef<ResourceForecastModel>> = [];
    if (rfData && rfData.length > 0) {
      columns = rfData[0].months.map((rfMonth: any, index: number) => {
        return {
          header: rfMonth["label"],
          accessorFn: (row: any) => `${row.months[index].phase}`,
          enableHiding: false,
          size: 200,
          enableColumnFilter: false,
          Cell: ({ row }: any) => {
            const phase = row.original.months[index].phase;
            return phase ? (
              <Tooltip title={row.original.months[index].phase}>
                <Box
                  sx={{
                    bgcolor: row.original.months[index].color,
                    overflow: "hidden",
                    padding: "0.5rem 0.5rem 0.5rem 1rem",
                    textOverflow: "ellipsis",
                  }}
                >
                  {phase}
                </Box>
              </Tooltip>
            ) : null;
          },
        } as MRT_ColumnDef<ResourceForecastModel>;
      });
    }
    return columns;
  }, [rfData]);

  const filterFn = useCallback(
    (filterField: keyof ResourceForecastModel) =>
      rfData
        .filter((p) => p[filterField])
        .map((p) => p[filterField]?.toString())
        .filter((ele, index, arr) => arr.findIndex((t) => t === ele) === index),
    [rfData],
  );

  const eaTypeFilter = filterFn("ea_type");
  const workFilter = filterFn("work_title");
  const projectPhaseFilter = filterFn("project_phase");
  const eaActFilter = filterFn("ea_act");
  const iaacFilter = filterFn("iaac");
  const typeFilter = filterFn("sector(sub)");
  const envRegionFilter = filterFn("env_region");
  const nrsRegionFilter = filterFn("nrs_region");
  const workLeadFilter = filterFn("work_lead");
  const epdFilter = filterFn("responsible_epd");
  const teamFilter = filterFn("eao_team");

  const columns = useMemo<MRT_ColumnDef<ResourceForecastModel>[]>(
    () => [
      {
        accessorKey: "work_title",
        header: "Work",
        enableHiding: false,
        filterVariant: "multi-select",
        filterSelectOptions: workFilter,
        Filter: ({ ...props }) => (
          <Autocomplete
            multiple
            options={workFilter}
            onChange={(e, value) => props.header.column.setFilterValue(value)}
            value={
              props.header.column.getFilterValue()
                ? (props.header.column.getFilterValue() as [])
                : []
            }
            renderInput={(params) => (
              <TextField
                {...params}
                variant="standard"
                placeholder="Select to Hide"
              />
            )}
          />
        ),
        filterFn: (row, id, filterValue) => {
          return !filterValue.includes(row.getValue(id));
        },
        Cell: ({ row }: { row: any }) => (
          <ETParagraph
            enableEllipsis
            enableTooltip
            tooltip={row.original.work_title}
          >
            {row.original.work_title}
          </ETParagraph>
        ),
      },
      {
        accessorKey: "capital_investment",
        header: "Capital Investment",
      },
      {
        accessorKey: "fte_positions_construction",
        header: "Est. FTEs for Construction",
      },
      {
        accessorKey: "fte_positions_operation",
        header: "Est. FTEs for Operation ",
      },
      {
        accessorKey: "ea_type",
        header: "EA Type",
        enableHiding: false,
        filterVariant: "multi-select",
        filterSelectOptions: eaTypeFilter,
      },
      {
        accessorKey: "project_phase",
        header: "Project Phase",
        filterVariant: "multi-select",
        filterSelectOptions: projectPhaseFilter,
        Cell: ({ row }: any) => (
          <ETParagraph
            enableEllipsis
            enableTooltip
            tooltip={row.original.project_phase}
          >
            {row.original.project_phase}
          </ETParagraph>
        ),
      },
      {
        accessorKey: "ea_act",
        header: "EA Act",
        filterVariant: "multi-select",
        filterSelectOptions: eaActFilter,
      },
      {
        accessorKey: "iaac",
        header: "IAAC",
        filterVariant: "multi-select",
        filterSelectOptions: iaacFilter,
      },
      {
        accessorKey: "sector(sub)",
        header: "Type (Subtype)",
        filterVariant: "multi-select",
        filterSelectOptions: typeFilter,
      },
      {
        accessorKey: "env_region",
        header: "ENV Region",
        filterVariant: "multi-select",
        filterSelectOptions: envRegionFilter,
      },
      {
        accessorKey: "nrs_region",
        header: "NRS Region",
        filterVariant: "multi-select",
        filterSelectOptions: nrsRegionFilter,
      },
      {
        accessorKey: "responsible_epd",
        header: "Responsible EPD",
        filterVariant: "multi-select",
        filterSelectOptions: epdFilter,
      },
      {
        accessorKey: "eao_team",
        header: "Lead's Team",
        filterVariant: "multi-select",
        filterSelectOptions: teamFilter,
      },
      {
        accessorKey: "work_lead",
        header: "Work Lead",
        filterVariant: "multi-select",
        filterSelectOptions: workLeadFilter,
      },
      {
        accessorKey: "coleads",
        header: "Co-Leads",
        Cell: ({ row }: any) => (
          <ETParagraph
            enableEllipsis
            enableTooltip
            tooltip={row.original.coleads}
          >
            {row.original.coleads}
          </ETParagraph>
        ),
      },
      {
        accessorKey: "work_team_members",
        header: "Work Team Members",
        Cell: ({ row }: any) => (
          <ETParagraph
            enableEllipsis
            enableTooltip
            tooltip={row.original.work_team_members}
          >
            {row.original.work_team_members}
          </ETParagraph>
        ),
      },
      ...setMonthColumns(),
      {
        accessorKey: "referral_timing",
        accessorFn: (row) =>
          row.referral_timing
            ? dateUtils.formatDate(row.referral_timing, DISPLAY_DATE_FORMAT)
            : "",
        header: "Referral Timing",
        enableHiding: true,
      },
    ],
    [
      setMonthColumns,
      eaActFilter,
      eaTypeFilter,
      envRegionFilter,
      epdFilter,
      iaacFilter,
      nrsRegionFilter,
      workFilter,
      projectPhaseFilter,
      teamFilter,
      typeFilter,
      workLeadFilter,
    ],
  );

  const fetchReportData = useCallback(async () => {
    setIsLoading(true);
    try {
      const reportData = await ReportService.fetchReportData(
        REPORT_TYPE.RESOURCE_FORECAST,
        {
          report_date: reportDate,
          color_intensity: "25",
          first_phase: includeFirstPhase,
        },
      );
      if (reportData.status && reportData.status === 200) {
        const data = reportData.data as never[];
        data.forEach((element) => {
          Object.keys(element).forEach(
            (key) => (element[key] = element[key] ?? ""),
          );
        });
        setRFData(data);
      } else {
        setRFData([]);
      }
    } catch (error) {
      showNotification(COMMON_ERROR_MESSAGE, {
        type: "error",
      });
      setRFData([]);
    } finally {
      setIsLoading(false);
    }
  }, [includeFirstPhase, reportDate]);

  const downloadPDFReport = useCallback(async () => {
    try {
      const binaryReponse = await ReportService.downloadPDF(
        REPORT_TYPE.RESOURCE_FORECAST,
        {
          report_date: reportDate,
          filters,
          color_intensity: "25",
          first_phase: includeFirstPhase,
        },
      );
      const url = window.URL.createObjectURL(
        new Blob([(binaryReponse as any).data]),
      );
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute(
        "download",
        `${FILENAME_PREFIX}-${dateUtils.formatDate(
          reportDate ? reportDate : new Date().toISOString(),
        )}.pdf`,
      );
      document.body.appendChild(link);
      link.click();
    } catch (error) {
      showNotification(COMMON_ERROR_MESSAGE, {
        type: "error",
      });
    }
  }, [includeFirstPhase, reportDate, filters]);

  return (
    <ETReportContainer
      direction="row"
      justifyContent="flex-start"
      alignItems="flex-start"
      container
      columnSpacing={2}
      rowSpacing={3}
    >
      <Grid item sm={12}>
        <ReportHeader
          reportDate={reportDate}
          setReportDate={setReportDate}
          fetchReportData={fetchReportData}
          downloadPDFReport={downloadPDFReport}
          setIncludeFirstPhase={setIncludeFirstPhase}
          includeFirstPhase={includeFirstPhase}
          showReportDateBanner={showReportDateBanner}
        />
      </Grid>
      <Grid item sm={11.75} sx={{ marginLeftight: "1rem" }}>
        <MasterTrackTable
          columns={columns}
          enablePagination
          onPaginationChange={setPagination}
          muiPaginationProps={{
            rowsPerPageOptions: rowsPerPageOptions(rfData.length),
          }}
          state={{
            columnFilters,
            columnVisibility,
            globalFilter,
            isLoading: isLoading,
            showGlobalFilter: true,
            pagination,
          }}
          positionGlobalFilter="left"
          muiSearchTextFieldProps={{
            placeholder: "Search",
            sx: { minWidth: "300px" },
            variant: "outlined",
          }}
          muiTableBodyCellProps={{
            sx: {
              paddingRight: "2px",
            },
          }}
          muiTableContainerProps={{
            sx: {
              maxHeight: {
                xs: "calc(100vh - 200px)",
                sm: "calc(100vh - 250px)",
                md: "calc(100vh - 300px)",
                lg: "calc(100vh - 350px)",
                xl: "calc(100vh - 400px)",
              },
            },
          }}
          onColumnFiltersChange={setColumnFilters}
          onColumnVisibilityChange={setColumnVisibility}
          onGlobalFilterChange={setGlobalFilter}
          enableHiding={true}
          renderToolbarInternalActions={({ table }) => (
            <>
              <MRTToggleFiltersButton table={table} />
              <MRTShowHideColumnsButton table={table} />
              <Tooltip title="Clear all filters">
                <IconButton
                  onClick={() => {
                    setColumnFilters([]);
                    setColumnVisibility({});
                    setGlobalFilter(undefined);
                  }}
                >
                  <ClearAllIcon />
                </IconButton>
              </Tooltip>
              <Tooltip title="Export to csv">
                <IButton onClick={() => exportToCsv(table)}>
                  <DownloadIcon className="icon" />
                </IButton>
              </Tooltip>
              <MRTToggleFullScreenButton table={table} />
            </>
          )}
          data={rfData}
        />
      </Grid>
    </ETReportContainer>
  );
}
