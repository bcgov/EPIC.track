import React from "react";
import { Box, Button, Link, Stack } from "@mui/material";
import dayjs, { Dayjs } from "dayjs";
import { describeChange, undatedLine } from "api/workTemplates";
import {
  PlannedPhase,
  TemplateCheck,
  TemplateProblem,
  WorkTemplateOptions,
} from "models/workTemplate";
import { ETCaption2, ETParagraph, ETSubhead } from "components/shared";
import TrackDatePicker from "components/shared/DatePicker";
import { DISPLAY_DATE_FORMAT } from "constants/application-constant";

const shown = (date: string) => dayjs(date).format(DISPLAY_DATE_FORMAT);

const List = ({ children }: { children: React.ReactNode }) => (
  <Box component="ul" sx={{ m: 0, pl: 3 }}>
    {children}
  </Box>
);

const Problems = ({
  problems,
  onGoTo,
}: {
  problems: TemplateProblem[];
  onGoTo: (problem: TemplateProblem) => void;
}) => {
  if (!problems.length) return <ETParagraph>No problems</ETParagraph>;
  return (
    <List>
      {problems.map((problem, index) => (
        <li key={`${index}-${problem.message}`}>
          {problem.phase_code_id === null ? (
            <ETParagraph sx={{ color: "error.main" }}>
              {problem.message}
            </ETParagraph>
          ) : (
            <Link
              component="button"
              color="error"
              textAlign="left"
              sx={{ font: "inherit" }}
              onClick={() => onGoTo(problem)}
            >
              {problem.message}
            </Link>
          )}
        </li>
      ))}
    </List>
  );
};

const PlannedDates = ({ phases }: { phases: PlannedPhase[] }) => (
  <Stack spacing={1}>
    {phases.map((phase) => (
      <Box key={phase.phase_code_id}>
        <ETParagraph bold>{phase.name}</ETParagraph>
        <ETCaption2>{`${shown(phase.start_date)} to ${shown(phase.end_date)}`}</ETCaption2>
        <List>
          {phase.milestones.map((milestone) => (
            <li key={milestone.key}>
              <ETParagraph>{`${milestone.name}: ${shown(milestone.date)}`}</ETParagraph>
            </li>
          ))}
        </List>
        {phase.undated > 0 && (
          <ETCaption2 sx={{ display: "block" }}>
            {undatedLine(phase.undated)}
          </ETCaption2>
        )}
      </Box>
    ))}
  </Stack>
);

const Changes = ({
  result,
  options,
}: {
  result: TemplateCheck;
  options: WorkTemplateOptions;
}) => {
  if (result.changes === null) {
    return (
      <ETParagraph>
        This version isn&apos;t based on another, so there&apos;s nothing to
        compare.
      </ETParagraph>
    );
  }
  if (!result.changes.length) {
    return (
      <ETParagraph>No changes from the version it&apos;s based on.</ETParagraph>
    );
  }
  return (
    <List>
      {result.changes.map((change, index) => {
        const { title, details } = describeChange(change, options);
        return (
          <li key={`${index}-${title}`}>
            <ETParagraph>{title}</ETParagraph>
            {details.map((line) => (
              <ETCaption2 key={line} sx={{ display: "block" }}>
                {line}
              </ETCaption2>
            ))}
          </li>
        );
      })}
    </List>
  );
};

export type CheckStale = "edited" | "saved" | "start";

const STALE: Record<CheckStale, string> = {
  edited: "Edited since this check. Check again to update it.",
  saved: "Saved since this check. Check again to update it.",
  start: "The start date changed since this check. Check again to update it.",
};

interface CheckPanelProps {
  startDate: Dayjs;
  onStartDate: (date: Dayjs) => void;
  canCheck: boolean;
  onCheck: () => void;
  result?: TemplateCheck;
  /** Why the result no longer matches the draft, if it doesn't. */
  stale?: CheckStale;
  options: WorkTemplateOptions;
  onGoTo: (problem: TemplateProblem) => void;
}

const CheckPanel = ({
  startDate,
  onStartDate,
  canCheck,
  onCheck,
  result,
  stale,
  options,
  onGoTo,
}: CheckPanelProps) => (
  <Stack spacing={2} data-testid="check-panel">
    <ETParagraph>Checks the draft as it is now, without saving it.</ETParagraph>
    <Stack direction="row" spacing={2} alignItems="center">
      <Box sx={{ width: 220 }}>
        <TrackDatePicker
          label="New work starts"
          value={startDate}
          onChange={(value: Dayjs | null) => value && onStartDate(value)}
        />
      </Box>
      <Button variant="contained" disabled={!canCheck} onClick={onCheck}>
        Check
      </Button>
    </Stack>
    {result && (
      <>
        {stale && <ETCaption2 bold>{STALE[stale]}</ETCaption2>}
        <Box>
          <ETSubhead bold>Problems</ETSubhead>
          <Problems problems={result.problems} onGoTo={onGoTo} />
        </Box>
        <Box>
          <ETSubhead bold>Planned dates</ETSubhead>
          {result.planned ? (
            <PlannedDates phases={result.planned} />
          ) : (
            <ETParagraph>{result.planned_note}</ETParagraph>
          )}
        </Box>
        <Box>
          <ETSubhead bold>Changes</ETSubhead>
          <Changes result={result} options={options} />
        </Box>
      </>
    )}
  </Stack>
);

export default CheckPanel;
