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
import { OverageResponsibilityEnum } from "../../../../models/phaseOverageResponsibilities";
import { endWithExtension, eventsApi } from "api/events";
import OverageResponsibilitySelect from "../../phase/overageResponsibility/OverageResponsibilitySelect";
import TimeLimitSummary from "./TimeLimitSummary";
import { WorkPhaseAdditionalInfo } from "../../../../models/work";
import { showNotification } from "../../../shared/notificationProvider";
import { dayCount } from "../../../../utils";
import {
  COMMON_ERROR_MESSAGE,
  MONTH_DAY_YEAR,
} from "../../../../constants/application-constant";

const REASON_MAX_LENGTH = 60;

interface ExtensionForOverageInputProps {
  days: number;
  phaseInfo?: WorkPhaseAdditionalInfo | null;
  endDate?: string;
  eaActId?: number;
  actSectionId?: number;
  onActSectionChange: (actSectionId?: number) => void;
  /** The phase's Overage Responsibility, which is the extension's cause. */
  responsibilities: OverageResponsibilityEnum[];
  onResponsibilitiesChange: (
    responsibilities: OverageResponsibilityEnum[],
  ) => void;
  reason: string;
  onReasonChange: (reason: string) => void;
  awaitingApproval: boolean;
  onAwaitingApprovalChange: (awaitingApproval: boolean) => void;
  /** False when the END completes the work, which can't wait on the approval. */
  allowAwaitingApproval?: boolean;
}

/** The Time Limit Extension a legislated END needs, added in the same step as the END, dated or awaiting approval. */
const ExtensionForOverageInput = ({
  days,
  phaseInfo,
  endDate,
  eaActId,
  actSectionId,
  onActSectionChange,
  responsibilities,
  onResponsibilitiesChange,
  reason,
  onReasonChange,
  awaitingApproval,
  onAwaitingApprovalChange,
  allowAwaitingApproval = true,
}: ExtensionForOverageInputProps) => {
  const [actSections, setActSections] = useState<ListType[]>([]);

  useEffect(() => {
    if (!eaActId) return;
    eventsApi
      .listActSections(eaActId)
      .then(setActSections)
      .catch(() => showNotification(COMMON_ERROR_MESSAGE, { type: "error" }));
  }, [eaActId]);

  const endDay = Moment(endDate).format(MONTH_DAY_YEAR);
  return (
    <Grid container direction="column" gap={1} sx={{ mt: 2 }}>
      {phaseInfo?.time_limit_ends && (
        <TimeLimitSummary
          info={phaseInfo}
          newEnd={endWithExtension(phaseInfo.time_limit_ends, days)}
          awaitingApproval={awaitingApproval}
        />
      )}
      <ETParagraph data-cy="overage-extension-summary">
        This legislated phase would end {dayCount(days)} over its legislated
        time limit, requiring a Time Limit Extension.{" "}
        {awaitingApproval
          ? `A ${days}-day extension awaiting approval will be added first to this phase, without a date. Enter its actual date once it's approved.`
          : `A ${days}-day extension dated ${endDay} (the same date as this milestone) will be added first to this phase.`}
      </ETParagraph>
      {allowAwaitingApproval && (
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
      )}
      <ETFormLabel required>Overage Responsibility</ETFormLabel>
      <div data-cy="overage-responsibility">
        <OverageResponsibilitySelect
          value={responsibilities}
          onChange={onResponsibilitiesChange}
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
