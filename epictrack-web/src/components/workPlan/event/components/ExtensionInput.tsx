import { Grid, TextField } from "@mui/material";
import dayjs, { Dayjs } from "dayjs";
import { useFormContext } from "react-hook-form";
import { When } from "react-if";
import { DATE_FORMAT } from "../../../../constants/application-constant";
import { ETFormLabel, ETParagraph } from "../../../shared";
import TrackDatePicker from "../../../shared/DatePicker";
import ExtensionSuspensionInput from "./ExtensionSuspensionInput";
import TimeLimitSummary from "./TimeLimitSummary";
import EventConfiguration from "../../../../models/eventConfiguration";
import {
  MilestoneEvent,
  MilestoneEventDateCheck,
} from "../../../../models/event";
import { WorkPhaseAdditionalInfo } from "../../../../models/work";
import {
  daysForEnd,
  endWithExtension,
  extendsTimeLimit,
  extensionEffect,
} from "api/events";

interface ExtensionInputProps {
  isFormFieldsLocked: boolean;
  /** A correction unlocks a dated extension's days. */
  daysLocked?: boolean;
  onChangeDay: () => void;
  configuration?: EventConfiguration | null;
  responsibilityRequired?: boolean;
  phaseInfo?: WorkPhaseAdditionalInfo | null;
  /** The last date check, which says what saving moves. */
  dateCheck?: MilestoneEventDateCheck;
  /** The extension as saved, if it is. */
  event?: MilestoneEvent;
}

const ExtensionInput = (props: ExtensionInputProps) => {
  const {
    register,
    formState: { errors },
    setValue,
    watch,
  } = useFormContext();

  const days = Number(watch("number_of_days")) || 0;
  const actualDate = watch("actual_date");
  const timeLimitEnds = props.phaseInfo?.time_limit_ends;
  const showsTimeLimit = extendsTimeLimit(props.configuration, timeLimitEnds);
  const daysDisabled = props.daysLocked ?? props.isFormFieldsLocked;
  // Saving a recorded extension moves nothing, so there's nothing to say.
  const recorded = Boolean(props.event?.actual_date) && daysDisabled;
  const newEnd = endWithExtension(timeLimitEnds, days, props.event);

  const onEndChange = (day: Dayjs | null) => {
    if (!timeLimitEnds || !day?.isValid()) return;
    setValue(
      "number_of_days",
      daysForEnd(timeLimitEnds, day.format(DATE_FORMAT), props.event),
      { shouldValidate: true },
    );
    props.onChangeDay?.();
  };

  return (
    <>
      {showsTimeLimit && props.phaseInfo && (
        <Grid item xs={12}>
          <TimeLimitSummary
            info={props.phaseInfo}
            newEnd={newEnd}
            awaitingApproval={!actualDate}
          />
        </Grid>
      )}
      <Grid item xs={6}>
        <ETFormLabel required>Number of Days</ETFormLabel>
        <TextField
          fullWidth
          disabled={daysDisabled}
          helperText={errors?.number_of_days?.message?.toString()}
          error={!!errors?.number_of_days?.message}
          type="number"
          InputProps={{
            inputProps: { min: 0 },
          }}
          {...register("number_of_days", {
            onChange: () => props.onChangeDay?.(),
          })}
        />
      </Grid>
      <When condition={showsTimeLimit}>
        <Grid item xs={6}>
          <ETFormLabel>New Time Limit End</ETFormLabel>
          <TrackDatePicker
            value={newEnd ? dayjs(newEnd) : null}
            onChange={onEndChange}
            disabled={daysDisabled}
            slotProps={{
              textField: { id: "new_time_limit_end", fullWidth: true },
            }}
          />
        </Grid>
      </When>
      <ExtensionSuspensionInput
        isFormFieldsLocked={props.isFormFieldsLocked}
        configuration={props.configuration}
        responsibilityRequired={props.responsibilityRequired}
      />
      <When condition={!recorded}>
        <Grid item xs={12}>
          <ETParagraph data-cy="extension-effect">
            {extensionEffect(
              props.dateCheck,
              actualDate,
              Boolean(props.phaseInfo?.work_phase.is_completed),
            )}
          </ETParagraph>
        </Grid>
      </When>
    </>
  );
};
export default ExtensionInput;
