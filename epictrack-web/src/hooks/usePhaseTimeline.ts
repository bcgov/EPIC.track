import { useMemo } from "react";
import { WorkPhaseAdditionalInfo } from "../models/work";

interface UsePhaseTimelineParams {
  workPhases: WorkPhaseAdditionalInfo[];
  // Withdrawn or terminated: the milestone that ended the work closed its last phase, whatever its time.
  endedEarly?: boolean;
}

interface UsePhaseTimelineReturn {
  currentAndFuturePhases: WorkPhaseAdditionalInfo[];
  completedPhases: WorkPhaseAdditionalInfo[];
  overduePhases: WorkPhaseAdditionalInfo[];
  isDecisionComplete: boolean;
}

export const usePhaseTimeline = ({
  workPhases,
  endedEarly = false,
}: UsePhaseTimelineParams): UsePhaseTimelineReturn => {
  const currentAndFuturePhases: WorkPhaseAdditionalInfo[] = useMemo(
    () => workPhases.filter((p) => !p.work_phase.is_completed),
    [workPhases],
  );

  const completedPhases: WorkPhaseAdditionalInfo[] = useMemo(() => {
    const filtered = workPhases.filter((p) => p.work_phase.is_completed);
    return filtered;
  }, [workPhases]);

  // Each completed legislated phase needs its own extension; days early elsewhere don't cover it.
  const overduePhases: WorkPhaseAdditionalInfo[] = useMemo(
    () =>
      workPhases.filter(
        (p) =>
          p.work_phase.is_completed &&
          p.work_phase.legislated &&
          (p.extension_days_needed ?? 0) > 0 &&
          !(endedEarly && p.is_last_phase),
      ),
    [workPhases, endedEarly],
  );

  const isDecisionComplete = useMemo(() => {
    const finalPhase = workPhases.find((phase) => phase.is_last_phase);
    if (!finalPhase) {
      return false;
    }
    return finalPhase.end_milestone?.actual_date != null;
  }, [workPhases]);

  return {
    currentAndFuturePhases,
    completedPhases,
    overduePhases,
    isDecisionComplete,
  };
};
