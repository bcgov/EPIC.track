import {
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { trendByYear } from "components/insights/Phase/timeLimits";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import {
  CURSOR,
  ChartCard,
  PERCENT_AXIS,
  SharesTooltip,
  StatusLegend,
  TICK,
  statusBars,
} from "./parts";

const TrendByYear = () => {
  const { filteredRows } = usePhaseInsightsContext();
  const data = trendByYear(filteredRows);
  return (
    <ChartCard
      title="OVER THE TIME LIMIT, BY YEAR CLOSED"
      about="The share of time limits closed each year that went over the original limit, by how the days over were covered."
      empty={!data.length}
    >
      <ResponsiveContainer width="100%" height={300}>
        <BarChart data={data} margin={{ left: 0, right: 16, top: 16 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="key" tick={TICK} />
          <YAxis tick={TICK} {...PERCENT_AXIS} width={48} />
          <Tooltip
            content={
              <SharesTooltip heading={(year) => `Closed in ${year.key}`} />
            }
            cursor={CURSOR}
          />
          {statusBars((status) => `${status}_percent`, { maxBarSize: 48 })}
        </BarChart>
      </ResponsiveContainer>
      <StatusLegend />
    </ChartCard>
  );
};

export default TrendByYear;
