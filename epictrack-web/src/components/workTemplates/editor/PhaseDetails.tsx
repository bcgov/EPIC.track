import { Stack } from "@mui/material";
import {
  boundarySideLabel,
  dayBasisLabel,
  days,
  humanize,
  yesNo,
} from "api/workTemplates";
import { TemplatePhase } from "models/workTemplate";
import { ETHeading3 } from "components/shared";
import SettingsList from "./SettingsList";

const PhaseDetails = ({ phase }: { phase: TemplatePhase }) => (
  <Stack spacing={2}>
    <ETHeading3 bold>{phase.name}</ETHeading3>
    <SettingsList
      settings={[
        {
          label: "Time limit",
          value: `${humanize(phase.time_limit_kind)}, ${days(phase.number_of_days)}`,
        },
        { label: "Counts from", value: dayBasisLabel(phase.day_basis) },
        {
          label: "Starts the day after its Day Zero",
          value: yesNo(phase.starts_after_day_zero),
        },
        {
          label: "Shares the earlier legislated phase's time limit",
          value: yesNo(phase.shares_previous_time_limit),
        },
        {
          label: "Needs an overage responsibility",
          value: yesNo(phase.requires_overage_responsibility),
        },
        {
          label: "Start usually set by",
          value: boundarySideLabel(phase.start_usually_set_by),
        },
        { label: "Intake phase", value: yesNo(phase.is_intake) },
        {
          label: "In the default sequence",
          value: yesNo(phase.in_default_sequence),
        },
        { label: "Visibility", value: humanize(phase.visibility) },
      ]}
    />
  </Stack>
);

export default PhaseDetails;
