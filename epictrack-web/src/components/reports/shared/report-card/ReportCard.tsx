import { ReactNode } from "react";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Box,
  Chip,
  Stack,
  Tooltip,
  Typography,
} from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import { StalenessEnum } from "../../../../constants/application-constant";
import { Palette } from "styles/theme";
import { LABEL_WIDTH, formatDate } from "./cardParts";

const CHIP_COLOURS: Record<string, typeof Palette.success> = {
  [StalenessEnum.GOOD]: Palette.success,
  [StalenessEnum.WARN]: Palette.secondary,
  [StalenessEnum.CRITICAL]: Palette.error,
};

/** The theme's dark text on its light shade, as ETChip does, bordered in the dots' colour. */
const freshnessChipStyle = (staleness: string) => {
  const colours = CHIP_COLOURS[staleness] ?? Palette.error;
  return {
    background: colours.bg.light,
    color: colours.dark,
    border: `1px solid ${colours.main}`,
  };
};

export interface Freshness {
  label: string;
  staleness: string;
  tooltip: string;
}

interface ReportCardProps {
  cardKey: string;
  expanded: boolean;
  onToggle: (cardKey: string) => void;
  date?: string;
  dateLabel: ReactNode;
  overdue: boolean;
  title: ReactNode;
  subtitle: ReactNode;
  freshness: Freshness;
  /** The card's Detail rows, shown when it is open */
  children: ReactNode;
}

/** One work on a report: its date, title and freshness, with its details below. */
export default function ReportCard({
  cardKey,
  expanded,
  onToggle,
  date,
  dateLabel,
  overdue,
  title,
  subtitle,
  freshness,
  children,
}: ReportCardProps) {
  return (
    <Accordion
      expanded={expanded}
      onChange={() => onToggle(cardKey)}
      disableGutters
      variant="outlined"
      sx={{ "&:before": { display: "none" }, "& + &": { borderTop: 0 } }}
    >
      <AccordionSummary
        expandIcon={<ExpandMoreIcon />}
        aria-controls={`${cardKey}-details`}
        id={`${cardKey}-summary`}
      >
        <Stack direction="row" spacing={3} alignItems="center" width="100%">
          <Box sx={{ width: LABEL_WIDTH, flexShrink: 0 }}>
            <Typography fontWeight="bold">
              {date ? formatDate(date) : "No date"}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              {dateLabel}
            </Typography>
            {overdue && (
              <Chip
                label="Overdue"
                size="small"
                color="error"
                variant="outlined"
                sx={{ mt: 0.5 }}
              />
            )}
          </Box>
          <Box sx={{ flexGrow: 1, minWidth: 0 }}>
            <Typography fontWeight="bold">{title}</Typography>
            <Typography variant="body2" color="text.secondary">
              {subtitle}
            </Typography>
          </Box>
          <Tooltip title={freshness.tooltip}>
            <Chip
              label={freshness.label}
              sx={{
                fontWeight: "bold",
                flexShrink: 0,
                ...freshnessChipStyle(freshness.staleness),
              }}
            />
          </Tooltip>
        </Stack>
      </AccordionSummary>
      <AccordionDetails id={`${cardKey}-details`}>
        <Box
          component="dl"
          sx={{
            display: "grid",
            gridTemplateColumns: `${LABEL_WIDTH}px 1fr`,
            columnGap: 3,
            rowGap: 2,
            m: 0,
          }}
        >
          {children}
        </Box>
      </AccordionDetails>
    </Accordion>
  );
}
