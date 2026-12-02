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
import {
  DISPLAY_DATE_FORMAT,
  StalenessEnum,
} from "../../../constants/application-constant";
import { dateUtils } from "../../../utils";
import { staleLevel } from "utils/uiUtils";
import { Palette } from "styles/theme";
import {
  ReportItem,
  StalenessThresholds,
  approvedUpdateDate,
  dateLabel,
  freshnessLabel,
  isOverdue,
  itemNote,
  oldestUpdate,
  overallStaleness,
  reportIssues,
  updateStaleness,
} from "./reportItem";

const formatDate = (date: string) =>
  dateUtils.formatDate(date, DISPLAY_DATE_FORMAT);

// Wide enough for "Anticipated Comment Period Date" on one line
const LABEL_WIDTH = 240;
// The dot's 10px plus the 8px gap, so lines under a dotted heading line up with its text
const DOT_INDENT = "18px";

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

interface DetailProps {
  label: string;
  children: ReactNode;
}

/** One labelled row of a work's details. */
const Detail = ({ label, children }: DetailProps) => (
  <>
    <Typography component="dt" fontWeight="bold">
      {label}
    </Typography>
    <Box component="dd" sx={{ m: 0 }}>
      {children}
    </Box>
  </>
);

const Muted = ({ children }: { children: ReactNode }) => (
  <Typography color="text.secondary">{children}</Typography>
);

/** A coloured dot for an update's staleness, named for screen readers. */
export const StalenessDot = ({ staleness }: { staleness: string }) => (
  <Box
    role="img"
    aria-label={`Staleness: ${staleness.toLowerCase()}`}
    sx={{
      width: 10,
      height: 10,
      borderRadius: "50%",
      flexShrink: 0,
      ...staleLevel(staleness),
    }}
  />
);

interface DottedEntryProps {
  staleness: string;
  heading: ReactNode;
  children?: ReactNode;
}

/** A heading line led by a staleness dot centred on it, with any further lines indented under its text. */
const DottedEntry = ({ staleness, heading, children }: DottedEntryProps) => (
  <Box>
    <Stack direction="row" spacing={1} alignItems="center">
      <StalenessDot staleness={staleness} />
      {heading}
    </Stack>
    {children && <Box sx={{ pl: DOT_INDENT }}>{children}</Box>}
  </Box>
);

interface WorkCardProps {
  workKey: string;
  item: ReportItem;
  reportDate?: string;
  expanded: boolean;
  onToggle: (workKey: string) => void;
  issueThresholds: StalenessThresholds;
}

/** One work on the 30-60-90: its main date, project and freshness, with its details below. */
export default function WorkCard({
  workKey,
  item,
  reportDate,
  expanded,
  onToggle,
  issueThresholds,
}: WorkCardProps) {
  const issues = reportIssues(item, reportDate);
  const issueStaleness = (issue: any) =>
    reportDate
      ? updateStaleness(
          approvedUpdateDate(issue) as string,
          reportDate,
          issueThresholds,
        )
      : StalenessEnum.CRITICAL;
  const staleness = overallStaleness(
    item.status_staleness ?? StalenessEnum.CRITICAL,
    issues.map(issueStaleness),
  );
  const note = itemNote(item);

  return (
    <Accordion
      expanded={expanded}
      onChange={() => onToggle(workKey)}
      disableGutters
      variant="outlined"
      sx={{ "&:before": { display: "none" }, "& + &": { borderTop: 0 } }}
    >
      <AccordionSummary
        expandIcon={<ExpandMoreIcon />}
        aria-controls={`${workKey}-details`}
        id={`${workKey}-summary`}
      >
        <Stack direction="row" spacing={3} alignItems="center" width="100%">
          <Box sx={{ width: LABEL_WIDTH, flexShrink: 0 }}>
            <Typography fontWeight="bold">
              {formatDate(item.event_date)}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              {dateLabel(item)}
            </Typography>
            {isOverdue(item, reportDate) && (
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
            <Typography fontWeight="bold">{item.project_name}</Typography>
            <Typography variant="body2" color="text.secondary">
              {item.work_report_title} · {item.event_title}
            </Typography>
          </Box>
          <Tooltip title="Time since the oldest of the work's status and high-profile issue updates">
            <Chip
              label={freshnessLabel(oldestUpdate(item, issues), reportDate)}
              sx={{
                fontWeight: "bold",
                flexShrink: 0,
                ...freshnessChipStyle(staleness),
              }}
            />
          </Tooltip>
        </Stack>
      </AccordionSummary>
      <AccordionDetails id={`${workKey}-details`}>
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
          <Detail label="Description">
            {item.work_short_description ? (
              <Typography sx={{ whiteSpace: "pre-line" }}>
                {item.work_short_description}
              </Typography>
            ) : (
              <Muted>No description</Muted>
            )}
          </Detail>
          <Detail label="Status">
            {item.status_date_updated ? (
              <DottedEntry
                staleness={item.status_staleness ?? StalenessEnum.CRITICAL}
                heading={
                  <Typography variant="body2" color="text.secondary">
                    Updated {formatDate(item.status_date_updated)}
                  </Typography>
                }
              >
                <Typography sx={{ whiteSpace: "pre-line" }}>
                  {item.work_status_text}
                </Typography>
              </DottedEntry>
            ) : (
              <Muted>No approved status</Muted>
            )}
          </Detail>
          <Detail label="Issues">
            {/* Like the PDF, only issues with a recent approved update */}
            {issues.length === 0 && (
              <Muted>No recent high-profile issues</Muted>
            )}
            <Stack spacing={1.5}>
              {issues.map((issue) => {
                return (
                  <DottedEntry
                    key={issue.id}
                    staleness={issueStaleness(issue)}
                    heading={
                      <Typography fontWeight="bold">{issue.title}</Typography>
                    }
                  >
                    <Typography variant="body2" color="text.secondary">
                      Updated {formatDate(approvedUpdateDate(issue) as string)}
                    </Typography>
                    {issue.latest_update?.description && (
                      <Typography sx={{ whiteSpace: "pre-line" }}>
                        {issue.latest_update.description}
                      </Typography>
                    )}
                  </DottedEntry>
                );
              })}
            </Stack>
          </Detail>
          {note && (
            <Detail label={note.label}>
              <Typography sx={{ whiteSpace: "pre-line" }}>
                {note.text}
              </Typography>
            </Detail>
          )}
        </Box>
      </AccordionDetails>
    </Accordion>
  );
}
