import { Stack, Typography } from "@mui/material";
import { StalenessEnum } from "../../../constants/application-constant";
import ReportCard from "../shared/report-card/ReportCard";
import {
  Detail,
  DottedEntry,
  Muted,
  Text,
  formatDate,
} from "../shared/report-card/cardParts";
import { freshnessLabel } from "../shared/report-card/freshness";
import {
  ReportItem,
  StalenessThresholds,
  approvedUpdateDate,
  cardDate,
  dateLabel,
  isOverdue,
  itemNote,
  oldestUpdate,
  overallStaleness,
  reportIssues,
  updateStaleness,
} from "./reportItem";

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
    <ReportCard
      cardKey={workKey}
      expanded={expanded}
      onToggle={onToggle}
      date={cardDate(item)}
      dateLabel={dateLabel(item)}
      overdue={isOverdue(item, reportDate)}
      title={item.project_name}
      subtitle={`${item.work_report_title} · ${item.event_title}`}
      freshness={{
        label: freshnessLabel(oldestUpdate(item, issues), reportDate),
        staleness,
        tooltip:
          "Time since the oldest of the work's status and high-profile issue updates",
      }}
    >
      <Detail label="Description">
        {item.work_short_description ? (
          <Text>{item.work_short_description}</Text>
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
            <Text>{item.work_status_text}</Text>
          </DottedEntry>
        ) : (
          <Muted>No approved status</Muted>
        )}
      </Detail>
      <Detail label="Key Issues">
        {/* Like the PDF, only open issues with an approved update */}
        {issues.length === 0 && <Muted>No open high-profile issues</Muted>}
        <Stack spacing={1.5}>
          {issues.map((issue) => (
            <DottedEntry
              key={issue.id}
              staleness={issueStaleness(issue)}
              heading={<Typography fontWeight="bold">{issue.title}</Typography>}
            >
              <Typography variant="body2" color="text.secondary">
                Updated {formatDate(approvedUpdateDate(issue) as string)}
              </Typography>
              {issue.latest_update?.description && (
                <Text>{issue.latest_update.description}</Text>
              )}
            </DottedEntry>
          ))}
        </Stack>
      </Detail>
      {note && (
        <Detail label={note.label}>
          <Text>{note.text}</Text>
        </Detail>
      )}
    </ReportCard>
  );
}
