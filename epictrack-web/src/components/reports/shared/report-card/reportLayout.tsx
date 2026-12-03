import { ReactNode } from "react";
import { Box, Button, Stack, Typography } from "@mui/material";
import { StalenessEnum } from "../../../../constants/application-constant";
import { Palette } from "styles/theme";
import { StalenessDot, formatDate } from "./cardParts";

const LEGEND: [StalenessEnum, string][] = [
  [StalenessEnum.GOOD, "Updated recently"],
  [StalenessEnum.WARN, "Update due soon"],
  [StalenessEnum.CRITICAL, "Update overdue or missing"],
];

interface ReportToolbarProps {
  shownDate?: string;
  onExpandAll: () => void;
  onCollapseAll: () => void;
  /** Further controls, shown before Expand all */
  children?: ReactNode;
}

/** The row above a report's sections: its date, the colour legend and Expand/Collapse all. */
export const ReportToolbar = ({
  shownDate,
  onExpandAll,
  onCollapseAll,
  children,
}: ReportToolbarProps) => (
  <Stack
    direction="row"
    alignItems="center"
    flexWrap="wrap"
    gap={2}
    sx={{ mb: 1 }}
  >
    <Typography fontWeight="bold">
      Report for {shownDate && formatDate(shownDate)}
    </Typography>
    {LEGEND.map(([staleness, label]) => (
      <Stack key={staleness} direction="row" spacing={1} alignItems="center">
        <StalenessDot staleness={staleness} />
        <Typography variant="body2" color="text.secondary">
          {label}
        </Typography>
      </Stack>
    ))}
    <Stack direction="row" alignItems="center" gap={2} sx={{ ml: "auto" }}>
      {children}
      <Box>
        <Button size="small" onClick={onExpandAll}>
          Expand all
        </Button>
        <Button size="small" onClick={onCollapseAll}>
          Collapse all
        </Button>
      </Box>
    </Stack>
  </Stack>
);

interface ReportSectionProps {
  headingId: string;
  title: ReactNode;
  subtitle?: ReactNode;
  count: number;
  emptyText?: string;
  children: ReactNode;
}

/** A report section: its heading, an optional subtitle and its work count, then its cards. */
export const ReportSection = ({
  headingId,
  title,
  subtitle,
  count,
  emptyText,
  children,
}: ReportSectionProps) => (
  <Box component="section" aria-labelledby={headingId} sx={{ mt: 4 }}>
    <Stack
      direction="row"
      alignItems="baseline"
      spacing={2}
      sx={{
        pb: 1,
        mb: 1.5,
        borderBottom: `2px solid ${Palette.neutral.bg.dark}`,
      }}
    >
      <Typography id={headingId} component="h2" variant="h6" fontWeight="bold">
        {title}
      </Typography>
      {subtitle && <Typography color="text.secondary">{subtitle}</Typography>}
      <Typography color="text.secondary" fontWeight="bold" sx={{ ml: "auto" }}>
        {count} {count === 1 ? "work" : "works"}
      </Typography>
    </Stack>
    {count === 0 && emptyText && (
      <Typography color="text.secondary">{emptyText}</Typography>
    )}
    {children}
  </Box>
);
