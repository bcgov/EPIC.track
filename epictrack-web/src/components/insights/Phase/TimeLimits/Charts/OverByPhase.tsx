import { useState } from "react";
import {
  BY_PHASE_VIEWS,
  ByPhaseView,
  OVER_STATUSES,
  overByPhase,
} from "components/insights/Phase/timeLimits";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import { ChartCard, Select, SharesTooltip, StatusBarChart } from "./parts";

const OverByPhase = () => {
  const { filteredRows } = usePhaseInsightsContext();
  const [view, setView] = useState<ByPhaseView>("count");
  const percent = view === "percent";
  const data = overByPhase(filteredRows, view);
  return (
    <ChartCard
      title="OVER THE TIME LIMIT, BY PHASE"
      about="How many of each phase's completed time limits went over the original limit, and how the days over were covered. Show the percent to compare phases with different numbers of time limits. A shared time limit counts once."
      controls={
        <Select
          label="Show"
          name="by-phase-view"
          value={view}
          options={BY_PHASE_VIEWS}
          onChange={setView}
          minWidth={140}
        />
      }
      empty={!data.length}
    >
      <StatusBarChart
        data={data}
        percent={percent}
        right={percent ? 104 : 48}
        endText={(shares) =>
          percent
            ? `${Math.round(shares.over_percent)}% (${shares.over} of ${shares.total})`
            : `${shares.over} of ${shares.total}`
        }
        tooltip={<SharesTooltip statuses={[...OVER_STATUSES, "WITHIN"]} />}
      />
    </ChartCard>
  );
};

export default OverByPhase;
