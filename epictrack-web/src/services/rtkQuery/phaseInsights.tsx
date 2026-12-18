import { createApi, fetchBaseQuery } from "@reduxjs/toolkit/query/react";
import { AppConfig } from "config";
import { PhaseTimeLimitInsight } from "models/insights";
import { prepareHeaders } from "./util";

export const phaseInsightsApi = createApi({
  reducerPath: "phaseInsightsApi",
  baseQuery: fetchBaseQuery({
    baseUrl: AppConfig.apiUrl,
    prepareHeaders,
  }),
  endpoints: (builder) => ({
    getPhaseTimeLimits: builder.query<
      PhaseTimeLimitInsight[],
      { staffId?: number } | void
    >({
      query: ({ staffId } = {}) => ({
        url: "insights/phase-time-limits",
        params: staffId === undefined ? undefined : { staff_id: staffId },
      }),
    }),
  }),
  refetchOnMountOrArgChange: 300,
});

export const { useGetPhaseTimeLimitsQuery } = phaseInsightsApi;
