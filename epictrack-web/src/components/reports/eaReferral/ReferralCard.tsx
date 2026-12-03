import { Box, Stack, Typography } from "@mui/material";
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
  ReferralItem,
  commentPeriod,
  decisionMakers,
  highProfileNotes,
  isOverdue,
  workTitle,
} from "./referralItem";

interface ReferralCardProps {
  cardKey: string;
  item: ReferralItem;
  reportDate?: string;
  expanded: boolean;
  onToggle: (cardKey: string) => void;
}

/** One work on the referral schedule: its date, title and freshness, with the PDF's details below in its order. */
export default function ReferralCard({
  cardKey,
  item,
  reportDate,
  expanded,
  onToggle,
}: ReferralCardProps) {
  const staleness = item.staleness ?? StalenessEnum.CRITICAL;
  const period = commentPeriod(item);
  const notes = highProfileNotes(item);

  return (
    <ReportCard
      cardKey={cardKey}
      expanded={expanded}
      onToggle={onToggle}
      date={item.referral_date}
      dateLabel={item.anticipated_date_label}
      overdue={isOverdue(item, reportDate)}
      title={workTitle(item)}
      subtitle={item.anticipated_date_title}
      freshness={{
        label: freshnessLabel(item.date_updated, reportDate),
        staleness,
        tooltip: "Time since the work's latest approved status",
      }}
    >
      {/* Like the PDF, rows it leaves out when empty are left out */}
      {item.proponent && (
        <Detail label="Proponent">
          <Text>{item.proponent}</Text>
        </Detail>
      )}
      {item.region && (
        <Detail label="Region">
          <Text>{item.region}</Text>
        </Detail>
      )}
      {item.location && (
        <Detail label="Location">
          <Text>{item.location}</Text>
        </Detail>
      )}
      <Detail label="EA Type">
        <Text>{item.ea_type}</Text>
      </Detail>
      <Detail label="Decision to be made by">
        {decisionMakers(item).map((name, index) => (
          <Text key={index}>{name}</Text>
        ))}
      </Detail>
      {item.report_description && (
        <Detail label="Work Description">
          <Text>{item.report_description}</Text>
        </Detail>
      )}
      {item.project_description && (
        <Detail label="Project Description">
          <Text>{item.project_description}</Text>
        </Detail>
      )}
      {period && (
        <Detail label="Upcoming Comment Period">
          <Text>{period}</Text>
        </Detail>
      )}
      <Detail label="Next Milestone">
        <Text>{item.next_event_name}</Text>
      </Detail>
      <Detail label="Status">
        {item.date_updated ? (
          <DottedEntry
            staleness={staleness}
            heading={
              <Typography variant="body2" color="text.secondary">
                Updated {formatDate(item.date_updated)}
              </Typography>
            }
          >
            <Text>{item.additional_info}</Text>
          </DottedEntry>
        ) : (
          <Muted>No approved status</Muted>
        )}
      </Detail>
      {notes.length > 0 && (
        <Detail label="Notes">
          <Stack spacing={1.5}>
            {notes.map((issue) => (
              <Box key={issue.id}>
                <Typography fontWeight="bold">{issue.title}</Typography>
                <Text>{issue.description}</Text>
              </Box>
            ))}
          </Stack>
        </Detail>
      )}
    </ReportCard>
  );
}
