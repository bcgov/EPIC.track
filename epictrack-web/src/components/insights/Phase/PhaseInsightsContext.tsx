import React, { createContext, useCallback, useContext, useMemo } from "react";
import { json2csv } from "json-2-csv";
import { PhaseTimeLimitInsight } from "models/insights";
import { useGetPhaseTimeLimitsQuery } from "services/rtkQuery/phaseInsights";
import { dateUtils } from "utils";
import { useInsightsContext } from "../InsightsContext";
import { useTableFilterContext } from "../TableFilterContext";
import { csvRows, filterRows } from "./timeLimits";

interface PhaseInsightsContextState {
  rows: PhaseTimeLimitInsight[];
  filteredRows: PhaseTimeLimitInsight[];
  loading: boolean;
  exportCsv: () => Promise<void>;
}

export const PhaseInsightsContext = createContext<
  PhaseInsightsContextState | undefined
>(undefined);

const download = (csv: string, filename: string) => {
  const url = window.URL.createObjectURL(new Blob([csv]));
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
};

const byTitle = (a: PhaseTimeLimitInsight, b: PhaseTimeLimitInsight) =>
  a.work_title.localeCompare(b.work_title) ||
  a.phase_name.localeCompare(b.phase_name);

export const PhaseInsightsContextProvider: React.FC<{
  children: React.ReactNode;
}> = ({ children }) => {
  const { isUserInsights, staffId } = useInsightsContext();
  const { columnFilters } = useTableFilterContext();

  const { data, isLoading } = useGetPhaseTimeLimitsQuery({
    staffId: isUserInsights ? staffId : undefined,
  });
  const rows = useMemo(() => data ?? [], [data]);
  const filteredRows = useMemo(
    () => filterRows(rows, columnFilters),
    [rows, columnFilters],
  );

  const exportCsv = useCallback(async () => {
    const csv = await json2csv(csvRows([...filteredRows].sort(byTitle)), {
      emptyFieldValue: "",
    });
    download(
      csv,
      `phase-time-limits-${dateUtils.formatDate(new Date().toISOString())}.csv`,
    );
  }, [filteredRows]);

  const value = useMemo(
    () => ({ rows, filteredRows, loading: isLoading, exportCsv }),
    [rows, filteredRows, isLoading, exportCsv],
  );
  return (
    <PhaseInsightsContext.Provider value={value}>
      {children}
    </PhaseInsightsContext.Provider>
  );
};

export const usePhaseInsightsContext = () => {
  const context = useContext(PhaseInsightsContext);
  if (!context) {
    throw new Error(
      "usePhaseInsightsContext must be used within a PhaseInsightsContextProvider",
    );
  }
  return context;
};
