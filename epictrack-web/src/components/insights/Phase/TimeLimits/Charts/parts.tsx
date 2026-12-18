import { ComponentProps, ReactElement, ReactNode } from "react";
import { Box, MenuItem, TextField, Tooltip as MuiTooltip } from "@mui/material";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  TooltipProps,
  XAxis,
  YAxis,
} from "recharts";
import { ETCaption1, ETCaption2, GrayBox } from "components/shared";
import { TimeLimitStatus } from "models/insights";
import { Palette } from "styles/theme";
import {
  OVER_STATUSES,
  STATUS_COLORS,
  STATUS_LABELS,
  StatusShares,
} from "components/insights/Phase/timeLimits";

export const TICK = { fontSize: 12, fill: Palette.neutral.dark };
export const CURSOR = { fill: "rgba(0,0,0,0.04)" };

export const PERCENT_AXIS = {
  domain: [0, 100] as [number, number],
  ticks: [0, 25, 50, 75, 100],
  tickFormatter: (value: number) => `${value}%`,
};

export const barHeight = (bars: number) => Math.max(bars * 44 + 80, 240);
export const PHASE_AXIS_WIDTH = 220;

const NoRows = () => (
  <Box
    sx={{
      minHeight: 160,
      display: "flex",
      alignItems: "center",
      justifyContent: "center",
    }}
  >
    <ETCaption2 color={Palette.neutral.main}>
      No time limits match the filters.
    </ETCaption2>
  </Box>
);

export const ChartCard = ({
  title,
  about,
  controls,
  empty = false,
  children,
}: {
  title: string;
  about: string;
  controls?: ReactNode;
  empty?: boolean;
  children: ReactNode;
}) => (
  <GrayBox sx={{ height: "100%" }}>
    <Box
      sx={{
        display: "flex",
        flexWrap: "wrap",
        justifyContent: "space-between",
        alignItems: "center",
        gap: 1,
        mb: 2,
      }}
    >
      <MuiTooltip title={about}>
        <span>
          <ETCaption1 bold>{title}</ETCaption1>
        </span>
      </MuiTooltip>
      {controls}
    </Box>
    {empty ? <NoRows /> : children}
  </GrayBox>
);

export const Swatch = ({ color }: { color: string }) => (
  <svg width="12" height="12" aria-hidden="true">
    <rect width="12" height="12" rx="2" fill={color} />
  </svg>
);

export const LegendRow = ({ children }: { children: ReactNode }) => (
  <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2, mt: 1 }}>
    {children}
  </Box>
);

export const LegendItem = ({
  swatch,
  label,
}: {
  swatch: ReactNode;
  label: string;
}) => (
  <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
    {swatch}
    <ETCaption2 color={Palette.neutral.dark}>{label}</ETCaption2>
  </Box>
);

export const StatusLegend = () => (
  <LegendRow>
    {OVER_STATUSES.map((status) => (
      <LegendItem
        key={status}
        swatch={<Swatch color={STATUS_COLORS[status]} />}
        label={STATUS_LABELS[status]}
      />
    ))}
  </LegendRow>
);

export const TooltipBox = ({ children }: { children: ReactNode }) => (
  <Box
    sx={{
      background: Palette.white,
      border: `1px solid ${Palette.neutral.bg.dark}`,
      p: 1,
      fontSize: 13,
      color: Palette.neutral.dark,
    }}
  >
    {children}
  </Box>
);

const overOfTotal = (shares: StatusShares) =>
  `${shares.over} of ${shares.total} over the time limit (${shares.over_percent}%)`;

const countAndShare = (shares: StatusShares, status: TimeLimitStatus) =>
  `${shares[status]} (${shares[`${status}_percent`]}%)`;

// A group's counts: a heading, a summary, then a line per status.
export const SharesTooltip = ({
  active,
  payload,
  heading = (shares) => shares.key,
  summary = overOfTotal,
  statuses = OVER_STATUSES,
  value = countAndShare,
}: TooltipProps<number, string> & {
  heading?: (shares: StatusShares) => string;
  summary?: (shares: StatusShares) => string;
  statuses?: TimeLimitStatus[];
  value?: (shares: StatusShares, status: TimeLimitStatus) => string | number;
}) => {
  if (!active || !payload?.length) return null;
  const shares = payload[0].payload as StatusShares;
  return (
    <TooltipBox>
      <strong>{heading(shares)}</strong>
      <div>{summary(shares)}</div>
      {statuses.map((status) => (
        <Box
          key={status}
          sx={{ display: "flex", alignItems: "center", gap: 1 }}
        >
          <Swatch color={STATUS_COLORS[status]} />
          {STATUS_LABELS[status]}: {value(shares, status)}
        </Box>
      ))}
    </TooltipBox>
  );
};

type LabelBox = {
  x?: number | string;
  y?: number | string;
  width?: number | string;
  height?: number | string;
  index?: number;
};

// Plain text past the stack's end: recharts' own label wraps to the bar's width.
const endLabel =
  <T,>(data: T[], text: (row: T) => string | number) =>
  ({ x = 0, y = 0, width = 0, height = 0, index = 0 }: LabelBox) => (
    <text
      x={Number(x) + Number(width) + 6}
      y={Number(y) + Number(height) / 2}
      dy={4}
      fontSize={12}
      fill={Palette.neutral.dark}
    >
      {text(data[index])}
    </text>
  );

// The over statuses as one stack from the baseline, the last segment labelled when given a label.
// A function, not a component: recharts only finds bars that are the chart's own children.
export const statusBars = (
  dataKey: (status: TimeLimitStatus) => string,
  size: { barSize?: number; maxBarSize?: number },
  label?: ComponentProps<typeof LabelList>["content"],
) =>
  OVER_STATUSES.map((status, index) => (
    <Bar
      key={status}
      dataKey={dataKey(status)}
      name={STATUS_LABELS[status]}
      stackId="over"
      fill={STATUS_COLORS[status]}
      isAnimationActive={false}
      {...size}
    >
      {label && index === OVER_STATUSES.length - 1 && (
        <LabelList content={label} />
      )}
    </Bar>
  ));

// One horizontal bar per group, its over statuses stacked as counts or as shares of the group.
export const StatusBarChart = <T extends StatusShares>({
  data,
  percent = false,
  axisWidth = PHASE_AXIS_WIDTH,
  right,
  endText,
  tooltip,
}: {
  data: T[];
  percent?: boolean;
  axisWidth?: number;
  right: number;
  endText: (row: T) => string | number;
  tooltip: ReactElement;
}) => (
  <>
    <ResponsiveContainer width="100%" height={barHeight(data.length)}>
      <BarChart
        layout="vertical"
        data={data}
        margin={{ left: 8, right, bottom: 8 }}
      >
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis
          type="number"
          allowDecimals={false}
          tick={TICK}
          {...(percent ? PERCENT_AXIS : {})}
        />
        <YAxis
          dataKey="key"
          type="category"
          width={axisWidth}
          tick={TICK}
          interval={0}
        />
        <Tooltip content={tooltip} cursor={CURSOR} />
        {statusBars(
          (status) => (percent ? `${status}_percent` : status),
          { barSize: 20 },
          endLabel(data, endText),
        )}
      </BarChart>
    </ResponsiveContainer>
    <StatusLegend />
  </>
);

export const Select = <T extends string>({
  label,
  name,
  value,
  options,
  onChange,
  minWidth = 200,
}: {
  label: string;
  name: string;
  value: T;
  options: Record<T, string>;
  onChange: (value: T) => void;
  minWidth?: number;
}) => (
  <TextField
    select
    size="small"
    label={label}
    value={value}
    onChange={(event) => onChange(event.target.value as T)}
    sx={{ minWidth, backgroundColor: Palette.white }}
    inputProps={{ "data-cy": name }}
  >
    {(Object.keys(options) as T[]).map((key) => (
      <MenuItem key={key} value={key}>
        {options[key]}
      </MenuItem>
    ))}
  </TextField>
);
