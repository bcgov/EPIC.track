import { byResponsibility } from "components/insights/Phase/timeLimits";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import { ChartCard, SharesTooltip, StatusBarChart } from "./parts";

const ByResponsibility = () => {
  const { filteredRows } = usePhaseInsightsContext();
  const data = byResponsibility(filteredRows);
  return (
    <ChartCard
      title="OVER THE TIME LIMIT, BY RESPONSIBILITY"
      about="Who was responsible for the time limits that went over, extended or not. A time limit with two parties responsible counts for each."
      empty={!data.length}
    >
      <StatusBarChart
        data={data}
        axisWidth={140}
        right={32}
        endText={(shares) => shares.over}
        tooltip={
          <SharesTooltip
            summary={(shares) =>
              `${shares.over} time limit${shares.over === 1 ? "" : "s"} over`
            }
            value={(shares, status) => shares[status]}
          />
        }
      />
    </ChartCard>
  );
};

export default ByResponsibility;
