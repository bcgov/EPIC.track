import { useState } from "react";
import { Box } from "@mui/material";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ErrorBar,
  ResponsiveContainer,
  Tooltip,
  TooltipProps,
  XAxis,
  YAxis,
} from "recharts";
import {
  MEDIAN_GROUPS,
  MEDIAN_MEASURES,
  MedianDays as MedianDaysRow,
  MedianGroup,
  MedianMeasure,
  medianDays,
} from "components/insights/Phase/timeLimits";
import { usePhaseInsightsContext } from "components/insights/Phase/PhaseInsightsContext";
import { Palette } from "styles/theme";
import { BAR_COLOR } from "components/insights/utils";
import {
  CURSOR,
  ChartCard,
  LegendItem,
  LegendRow,
  Select,
  Swatch,
  TICK,
  TooltipBox,
  barHeight,
  PHASE_AXIS_WIDTH,
} from "./parts";

const MedianTooltip = ({ active, payload }: TooltipProps<number, string>) => {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as MedianDaysRow;
  return (
    <TooltipBox>
      <strong>{row.key}</strong>
      <div>Median: {row.median} days</div>
      <div>
        Middle half: {row.iqr_low} to {row.iqr_high} days
      </div>
      <div>
        From {row.count} time limit{row.count === 1 ? "" : "s"}
      </div>
    </TooltipBox>
  );
};

const MedianDays = () => {
  const { filteredRows } = usePhaseInsightsContext();
  const [measure, setMeasure] = useState<MedianMeasure>("over_limit");
  const [groupBy, setGroupBy] = useState<MedianGroup>("phase");
  const data = medianDays(filteredRows, measure, groupBy);
  return (
    <ChartCard
      title="MEDIAN DAYS"
      about="The median and middle half of the days, among the time limits the measure applies to: those over the original limit, still over after extensions, or under the limit."
      controls={
        <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1 }}>
          <Select
            label="Measure"
            name="median-measure"
            value={measure}
            options={MEDIAN_MEASURES}
            onChange={setMeasure}
          />
          <Select
            label="Group"
            name="median-group"
            value={groupBy}
            options={MEDIAN_GROUPS}
            onChange={setGroupBy}
          />
        </Box>
      }
      empty={!data.length}
    >
      <ResponsiveContainer width="100%" height={barHeight(data.length)}>
        <BarChart
          layout="vertical"
          data={data}
          margin={{ left: 8, right: 32, bottom: 24 }}
        >
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis
            type="number"
            allowDecimals={false}
            tick={TICK}
            label={{
              value: MEDIAN_MEASURES[measure],
              position: "insideBottom",
              dy: 16,
              fontSize: 12,
            }}
          />
          <YAxis
            dataKey="key"
            type="category"
            width={groupBy === "work_type_phase" ? 300 : PHASE_AXIS_WIDTH}
            tick={TICK}
            interval={0}
          />
          <Tooltip content={<MedianTooltip />} cursor={CURSOR} />
          <Bar
            dataKey="median"
            name="Median"
            fill={BAR_COLOR}
            barSize={20}
            isAnimationActive={false}
          >
            <ErrorBar
              dataKey={(row: MedianDaysRow) => [
                row.median - row.iqr_low,
                row.iqr_high - row.median,
              ]}
              width={4}
              strokeWidth={2}
              stroke={Palette.neutral.dark}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <LegendRow>
        <LegendItem swatch={<Swatch color={BAR_COLOR} />} label="Median" />
        <LegendItem
          swatch={
            <svg width="20" height="12" aria-hidden="true">
              <rect
                x="2"
                y="5"
                width="16"
                height="2"
                fill={Palette.neutral.dark}
              />
              <rect
                x="1"
                y="2"
                width="2"
                height="8"
                fill={Palette.neutral.dark}
              />
              <rect
                x="17"
                y="2"
                width="2"
                height="8"
                fill={Palette.neutral.dark}
              />
            </svg>
          }
          label="Middle half (interquartile range)"
        />
      </LegendRow>
    </ChartCard>
  );
};

export default MedianDays;
