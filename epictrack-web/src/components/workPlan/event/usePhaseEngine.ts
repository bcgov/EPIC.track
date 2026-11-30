import { useEffect, useState } from "react";
import { eventsApi } from "api/events";

/** The API's date engine, or undefined until it's known or if it can't be read. */
export const usePhaseEngine = () => {
  const [phaseEngine, setPhaseEngine] = useState<string>();
  useEffect(() => {
    let current = true;
    eventsApi
      .getPhaseEngine()
      .then((engine) => current && setPhaseEngine(engine))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, []);
  return phaseEngine;
};
