import { useEffect, useState } from "react";
import Moment from "moment";
import {
  FormControlLabel,
  Grid,
  Radio,
  RadioGroup,
  TextField,
} from "@mui/material";
import {
  ETFormLabel,
  ETFormLabelWithCharacterLimit,
  ETParagraph,
} from "../../../shared";
import TrackSelect from "../../../shared/TrackSelect";
import { ListType } from "../../../../models/code";
import { InterruptionKind } from "../../../../models/event";
import { eventsApi, extensionKinds } from "api/events";
import { showNotification } from "../../../shared/notificationProvider";
import {
  COMMON_ERROR_MESSAGE,
  MONTH_DAY_YEAR,
} from "../../../../constants/application-constant";

const REASON_MAX_LENGTH = 60;

interface ExtensionForOverageInputProps {
  days: number;
  endDate?: string;
  eaActId?: number;
  workTypeId?: number;
  actSectionId?: number;
  onActSectionChange: (actSectionId?: number) => void;
  interruptionKindId?: number;
  onInterruptionKindChange: (interruptionKindId?: number) => void;
  reason: string;
  onReasonChange: (reason: string) => void;
  awaitingApproval: boolean;
  onAwaitingApprovalChange: (awaitingApproval: boolean) => void;
}

/** The Time Limit Extension a legislated END needs, added in the same step as the END, dated or awaiting approval. */
const ExtensionForOverageInput = ({
  days,
  endDate,
  eaActId,
  workTypeId,
  actSectionId,
  onActSectionChange,
  interruptionKindId,
  onInterruptionKindChange,
  reason,
  onReasonChange,
  awaitingApproval,
  onAwaitingApprovalChange,
}: ExtensionForOverageInputProps) => {
  const [actSections, setActSections] = useState<ListType[]>([]);
  const [kinds, setKinds] = useState<InterruptionKind[]>([]);

  useEffect(() => {
    if (!eaActId) return;
    eventsApi
      .listActSections(eaActId)
      .then(setActSections)
      .catch(() => showNotification(COMMON_ERROR_MESSAGE, { type: "error" }));
  }, [eaActId]);

  useEffect(() => {
    if (!workTypeId) return;
    eventsApi
      .listInterruptionKinds(workTypeId)
      .then((all) => setKinds(extensionKinds(all)))
      .catch(() => showNotification(COMMON_ERROR_MESSAGE, { type: "error" }));
  }, [workTypeId]);

  const dayCount = `${days} day${days === 1 ? "" : "s"}`;
  const endDay = Moment(endDate).format(MONTH_DAY_YEAR);
  return (
    <Grid container direction="column" gap={1} sx={{ mt: 2 }}>
      <ETParagraph data-cy="overage-extension-summary">
        This legislated phase would end {dayCount} over its time limit, and the
        law requires a Time Limit Extension that covers it.{" "}
        {awaitingApproval
          ? `A ${days}-day extension awaiting approval will be added first, without a date. Enter its actual date once it's approved.`
          : `A ${days}-day extension dated ${endDay} will be added first.`}
      </ETParagraph>
      <RadioGroup
        data-cy="overage-extension-approval"
        value={awaitingApproval ? "awaiting" : "approved"}
        onChange={(e) =>
          onAwaitingApprovalChange(e.target.value === "awaiting")
        }
      >
        <FormControlLabel
          value="approved"
          control={<Radio />}
          label={`Approved: dated ${endDay}`}
        />
        <FormControlLabel
          value="awaiting"
          control={<Radio />}
          label="Awaiting approval: add it without a date"
        />
      </RadioGroup>
      <ETFormLabel required={!awaitingApproval}>Cause</ETFormLabel>
      <div data-cy="overage-interruption-kind">
        <TrackSelect
          options={kinds}
          value={kinds.find((kind) => kind.id === interruptionKindId)}
          getOptionValue={(o: any) => String(o.id)}
          getOptionLabel={(o: any) => o.name}
          onChange={(o: any) => onInterruptionKindChange(o?.id)}
          fullWidth
        />
      </div>
      <ETFormLabel required>Act Section</ETFormLabel>
      <div data-cy="overage-act-section">
        <TrackSelect
          options={actSections}
          value={actSections.find((section) => section.id === actSectionId)}
          getOptionValue={(o: any) => String(o.id)}
          getOptionLabel={(o: any) => o.name}
          onChange={(o: any) => onActSectionChange(o?.id)}
          fullWidth
        />
      </div>
      <ETFormLabelWithCharacterLimit
        characterCount={reason.length}
        maxCharacterLength={REASON_MAX_LENGTH}
      >
        Reason
      </ETFormLabelWithCharacterLimit>
      <TextField
        data-cy="overage-reason"
        fullWidth
        multiline
        rows={3}
        value={reason}
        inputProps={{ maxLength: REASON_MAX_LENGTH }}
        onChange={(e) => onReasonChange(e.target.value)}
      />
    </Grid>
  );
};

export default ExtensionForOverageInput;
