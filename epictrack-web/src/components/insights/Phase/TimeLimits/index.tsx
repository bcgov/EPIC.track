import { Grid } from "@mui/material";
import InsightAccordion from "components/insights/InsightsAccordion";
import BarChartSkeleton from "components/insights/BarChartSkeleton";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import ActiveFilters from "./ActiveFilters";
import TimeLimitTable from "./TimeLimitTable";
import OverByPhase from "./Charts/OverByPhase";
import ByResponsibility from "./Charts/ByResponsibility";
import MedianDays from "./Charts/MedianDays";
import TrendByYear from "./Charts/TrendByYear";

// Paired by height: the two phase lists, then the two short charts.
const CHARTS = [OverByPhase, MedianDays, ByResponsibility, TrendByYear];

const TimeLimits = () => {
  const { loading } = usePhaseInsightsContext();
  return (
    <InsightAccordion
      title="Time Limits"
      showMoreLabel
      defaultShowMore
      showMoreContent={<TimeLimitTable />}
      defaultExpanded
    >
      <Grid container spacing={2}>
        <Grid item xs={12}>
          <ActiveFilters />
        </Grid>
        {CHARTS.map((Chart, index) => (
          <Grid key={index} className="chart-item" item xs={12} lg={6}>
            {loading ? <BarChartSkeleton /> : <Chart />}
          </Grid>
        ))}
      </Grid>
    </InsightAccordion>
  );
};

export default TimeLimits;
