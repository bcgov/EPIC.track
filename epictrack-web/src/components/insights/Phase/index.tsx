import { TableFilterProvider } from "components/insights/TableFilterContext";
import { PhaseInsightsContextProvider } from "./PhaseInsightsContext";
import TimeLimits from "./TimeLimits";

const PhaseInsights = () => (
  <TableFilterProvider>
    <PhaseInsightsContextProvider>
      <TimeLimits />
    </PhaseInsightsContextProvider>
  </TableFilterProvider>
);

export default PhaseInsights;
