import Moment from "moment";
import { Grid } from "@mui/material";
import { ETParagraph } from "../../../shared";
import { DISPLAY_DATE_FORMAT } from "../../../../constants/application-constant";
import { WorkPhaseAdditionalInfo } from "../../../../models/work";
import { dayCount } from "../../../../utils";

interface TimeLimitSummaryProps {
  info: WorkPhaseAdditionalInfo;
  /** Where this extension takes the end, from endWithExtension. */
  newEnd: string | null;
  /** The extension has no actual order date yet. */
  awaitingApproval: boolean;
}

const formatDay = (day: string) => Moment(day).format(DISPLAY_DATE_FORMAT);

const Row = ({
  label,
  value,
  dataCy,
}: {
  label: string;
  value: string;
  dataCy: string;
}) => (
  <>
    <Grid item xs={4}>
      <ETParagraph bold>{label}</ETParagraph>
    </Grid>
    <Grid item xs={8}>
      <ETParagraph data-cy={dataCy}>{value}</ETParagraph>
    </Grid>
  </>
);

/** A legislated phase's time limit, its extensions and when it ends, with the end this extension gives it. */
const TimeLimitSummary = ({
  info,
  newEnd,
  awaitingApproval,
}: TimeLimitSummaryProps) => {
  const sharedWith = info.shares_time_limit_with ?? [];
  const shared = info.shared_time_limit;
  // What the limit leaves this phase after the earlier phases sharing it, less extensions.
  const left = info.total_number_of_days - (info.extension_days ?? 0);
  const used = shared ? shared - left : 0;
  const limit = !(sharedWith.length && shared)
    ? dayCount(left)
    : used > 0
      ? `${dayCount(Math.max(0, left))}: ${sharedWith.join(" and ")} used ${used} of the ${shared} they share`
      : `${dayCount(shared)}, shared with ${sharedWith.join(" and ")}`;
  const extensions =
    [
      info.extension_days ? `${dayCount(info.extension_days)} dated` : "",
      info.awaiting_extension_days
        ? `${dayCount(info.awaiting_extension_days)} awaiting approval`
        : "",
    ]
      .filter(Boolean)
      .join(" · ") || "None";
  const ends = info.time_limit_ends;
  return (
    <Grid container data-cy="time-limit-summary" rowSpacing={0.5}>
      <Row label="Time limit" value={limit} dataCy="time-limit" />
      <Row
        label="Extensions so far"
        value={extensions}
        dataCy="time-limit-extensions"
      />
      {ends && (
        <Row
          label="Time limit ends"
          value={formatDay(ends)}
          dataCy="time-limit-ends"
        />
      )}
      {ends && newEnd && newEnd !== ends && (
        <Row
          label={`With this extension${awaitingApproval ? ", once approved" : ""}`}
          value={formatDay(newEnd)}
          dataCy="time-limit-with-extension"
        />
      )}
    </Grid>
  );
};

export default TimeLimitSummary;
