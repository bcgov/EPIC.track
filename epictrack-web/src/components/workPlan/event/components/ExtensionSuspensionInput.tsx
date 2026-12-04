import { useContext, useEffect, useState } from "react";
import { Grid, TextField } from "@mui/material";
import { ETFormLabel, ETFormLabelWithCharacterLimit } from "../../../shared";
import ControlledSelectV2 from "../../../shared/controlledInputComponents/ControlledSelectV2";
import { ListType } from "../../../../models/code";
import { InterruptionKind } from "../../../../models/event";
import EventConfiguration from "../../../../models/eventConfiguration";
import { Controller, useFormContext } from "react-hook-form";
import {
  eventsApi,
  isTimeLimitSuspension,
  kindsFor,
  takesInterruptionKind,
  takesOverageResponsibility,
} from "api/events";
import OverageResponsibilitySelect from "../../phase/overageResponsibility/OverageResponsibilitySelect";
import { WorkplanContext } from "../../WorkPlanContext";
import { showNotification } from "../../../shared/notificationProvider";
import { COMMON_ERROR_MESSAGE } from "../../../../constants/application-constant";

interface ExtensionSuspensionInputProps {
  isFormFieldsLocked: boolean;
  configuration?: EventConfiguration | null;
  /** A suspension's cause is required while the actual date is being entered. */
  kindRequired?: boolean;
  /** An extension's cause, its phase's Overage Responsibility, is required to add or date it. */
  responsibilityRequired?: boolean;
  /** A running suspension's estimate stays editable after it's dated. */
  estimateRevisable?: boolean;
  onChangeDay?: () => void;
}

const ExtensionSuspensionInput = (props: ExtensionSuspensionInputProps) => {
  const [actSections, setActSections] = useState<ListType[]>([]);
  const [kinds, setKinds] = useState<InterruptionKind[]>([]);
  const [reasonCount, setReasonCount] = useState<number>(0);
  const changeReasonTextHandler = (event: any) => {
    setReasonCount(event.target.value.length);
  };
  const {
    register,
    control,
    formState: { errors },
  } = useFormContext();
  const ctx = useContext(WorkplanContext);
  const takesKind = takesInterruptionKind(props.configuration);
  const suspension = isTimeLimitSuspension(props.configuration);
  const takesResponsibility = takesOverageResponsibility(props.configuration);

  useEffect(() => {
    const eaActId = ctx.work?.ea_act_id;
    const getActSections = async (eaActId: number) => {
      try {
        setActSections(await eventsApi.listActSections(eaActId));
      } catch (e) {
        showNotification(COMMON_ERROR_MESSAGE, {
          type: "error",
        });
      }
    };
    if (eaActId) getActSections(eaActId);
  }, [ctx.work?.ea_act_id]);

  useEffect(() => {
    const workTypeId = ctx.work?.work_type_id;
    if (!takesKind || !workTypeId) return;
    eventsApi
      .listInterruptionKinds(workTypeId)
      .then(setKinds)
      .catch(() => showNotification(COMMON_ERROR_MESSAGE, { type: "error" }));
  }, [ctx.work?.work_type_id, takesKind]);

  return (
    <>
      {takesResponsibility && (
        <Grid item xs={12} data-cy="extension-overage-responsibility">
          <ETFormLabel required={props.responsibilityRequired}>
            Overage Responsibility
          </ETFormLabel>
          <Controller
            name="overage_responsibilities"
            control={control}
            render={({ field, fieldState }) => (
              <OverageResponsibilitySelect
                value={field.value ?? []}
                onChange={field.onChange}
                disabled={props.isFormFieldsLocked}
                error={!!fieldState.error}
                helperText={fieldState.error?.message}
              />
            )}
          />
        </Grid>
      )}
      {takesKind && (
        <Grid item xs={12} data-cy="interruption-kind">
          <ETFormLabel required={props.kindRequired}>Cause</ETFormLabel>
          <ControlledSelectV2
            disabled={props.isFormFieldsLocked}
            helperText={errors?.interruption_kind_id?.message?.toString()}
            options={kindsFor(kinds, props.configuration?.role)}
            getOptionValue={(o: InterruptionKind) => o?.id.toString()}
            getOptionLabel={(o: InterruptionKind) => o?.name}
            {...register("interruption_kind_id")}
          ></ControlledSelectV2>
        </Grid>
      )}
      {suspension && (
        <Grid item xs={6} data-cy="suspension-estimate">
          <ETFormLabel required>Estimated Days Suspended</ETFormLabel>
          <TextField
            fullWidth
            disabled={props.isFormFieldsLocked && !props.estimateRevisable}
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
      )}
      <Grid item xs={12}>
        <ETFormLabel required>Act Section</ETFormLabel>
        <ControlledSelectV2
          disabled={props.isFormFieldsLocked}
          helperText={errors?.act_section_id?.message?.toString()}
          options={actSections || []}
          getOptionValue={(o: ListType) => o?.id.toString()}
          getOptionLabel={(o: ListType) => o?.name}
          {...register("act_section_id")}
        ></ControlledSelectV2>
      </Grid>
      <Grid item xs={12}>
        <ETFormLabelWithCharacterLimit
          characterCount={reasonCount}
          maxCharacterLength={60}
        >
          Reason
        </ETFormLabelWithCharacterLimit>
        <TextField
          fullWidth
          multiline
          disabled={props.isFormFieldsLocked}
          rows={3}
          InputProps={{
            inputProps: {
              maxLength: 60,
            },
          }}
          error={!!errors?.reason?.message}
          helperText={errors?.reason?.message?.toString()}
          {...register("reason")}
          onChange={changeReasonTextHandler}
        />
      </Grid>
    </>
  );
};
export default ExtensionSuspensionInput;
