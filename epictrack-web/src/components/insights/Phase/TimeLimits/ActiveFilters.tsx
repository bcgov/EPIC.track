import { Box, Link } from "@mui/material";
import { ETCaption2 } from "components/shared";
import { ColumnFilter } from "components/shared/MasterTrackTable/type";
import { Palette } from "styles/theme";
import { useTableFilterContext } from "components/insights/TableFilterContext";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import { FILTER_HEADERS, isActive } from "components/insights/Phase/timeLimits";

const describe = (filter: ColumnFilter) => {
  const value = Array.isArray(filter.value)
    ? filter.value.join(", ")
    : String(filter.value);
  return `${FILTER_HEADERS[filter.id] ?? filter.id}: ${value}`;
};

const ActiveFilters = () => {
  const { columnFilters, setColumnFilters } = useTableFilterContext();
  const { rows, filteredRows } = usePhaseInsightsContext();
  const active = columnFilters.filter((filter) => isActive(filter.value));
  return (
    <Box
      data-cy="time-limit-filters"
      sx={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 1 }}
    >
      <ETCaption2 color={Palette.neutral.dark}>
        {active.length
          ? `Showing ${filteredRows.length} of ${rows.length} time limits. ${active.map(describe).join("; ")}.`
          : `Showing all ${rows.length} completed time limits. Filter the table to redraw the charts.`}
      </ETCaption2>
      {active.length > 0 && (
        <Link
          component="button"
          onClick={() => setColumnFilters([])}
          sx={{ fontSize: "0.875rem" }}
        >
          Clear filters
        </Link>
      )}
    </Box>
  );
};

export default ActiveFilters;
