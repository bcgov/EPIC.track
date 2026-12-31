import { Button, Stack, TextField } from "@mui/material";
import {
  BOUNDARY_SIDES,
  DAY_BASES,
  DraftAction,
  PHASE_VISIBILITIES,
  TIME_LIMIT_KINDS,
  boundarySideLabel,
  dayBasisLabel,
  humanize,
  phaseProblems,
} from "api/workTemplates";
import { TemplatePhase, TemplateProblem } from "models/workTemplate";
import { ETHeading3 } from "components/shared";
import {
  CheckSetting,
  DatedFromIt,
  NumberSetting,
  ProblemList,
  SelectSetting,
  TextSetting,
  placeProblems,
  withCurrent,
} from "./fields";

const NEW_PHASE_COLOR = "#6d7274";

const FIELDS = [
  "name",
  "time_limit_kind",
  "number_of_days",
  "day_basis",
  "start_usually_set_by",
  "visibility",
  "in_default_sequence",
  "is_intake",
  "requires_overage_responsibility",
  "shares_previous_time_limit",
  "starts_after_day_zero",
];

const FLAGS: [keyof TemplatePhase, string][] = [
  ["in_default_sequence", "In the default sequence"],
  ["is_intake", "Intake phase"],
  ["requires_overage_responsibility", "Needs an overage responsibility"],
  [
    "shares_previous_time_limit",
    "Shares the earlier legislated phase's time limit",
  ],
  ["starts_after_day_zero", "Starts the day after its Day Zero"],
];

const choicesOf = (values: string[], label: (value: string) => string) =>
  values.map((value) => ({ value, label: label(value) }));

interface PhaseFormProps {
  phase: TemplatePhase;
  position: { first: boolean; last: boolean };
  problems: TemplateProblem[];
  /** Milestones in other phases dated from this one's. */
  dependents: string[];
  edit: (action: DraftAction) => void;
  onAddMilestone: () => void;
  onRemove: () => void;
}

const PhaseForm = ({
  phase,
  position,
  problems,
  dependents,
  edit,
  onAddMilestone,
  onRemove,
}: PhaseFormProps) => {
  const code = phase.phase_code_id;
  const set = (changes: Partial<TemplatePhase>) =>
    edit({ type: "setPhase", phaseCode: code, changes });
  const placed = placeProblems(phaseProblems(problems, code), FIELDS);
  const select = (
    name:
      "time_limit_kind" | "day_basis" | "start_usually_set_by" | "visibility",
    label: string,
    values: string[],
    describe: (value: string) => string,
  ) => (
    <SelectSetting
      name={name}
      label={label}
      value={phase[name]}
      choices={withCurrent(choicesOf(values, describe), phase[name])}
      onChange={(value) => set({ [name]: value })}
      problems={placed.of(name)}
    />
  );

  return (
    <Stack spacing={2} data-testid="phase-form">
      <ETHeading3 bold>{phase.name || "Unnamed phase"}</ETHeading3>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <Button
          size="small"
          disabled={position.first}
          onClick={() => edit({ type: "movePhase", phaseCode: code, by: -1 })}
        >
          Move up
        </Button>
        <Button
          size="small"
          disabled={position.last}
          onClick={() => edit({ type: "movePhase", phaseCode: code, by: 1 })}
        >
          Move down
        </Button>
        <Button size="small" onClick={onAddMilestone}>
          Add a milestone
        </Button>
        <Button
          size="small"
          color="error"
          disabled={dependents.length > 0}
          onClick={onRemove}
        >
          Remove phase
        </Button>
      </Stack>
      <DatedFromIt names={dependents} from="a milestone in this phase" />
      <ProblemList problems={placed.rest} />
      <TextSetting
        name="name"
        label="Name"
        value={phase.name}
        onChange={(name) => set({ name })}
        problems={placed.of("name")}
      />
      {select("time_limit_kind", "Time limit kind", TIME_LIMIT_KINDS, humanize)}
      <NumberSetting
        name="number_of_days"
        label="Time limit (days)"
        value={phase.number_of_days}
        empty={0}
        onChange={(days) => set({ number_of_days: days ?? 0 })}
        problems={placed.of("number_of_days")}
      />
      {select("day_basis", "Counts from", DAY_BASES, dayBasisLabel)}
      {select(
        "start_usually_set_by",
        "Start usually set by",
        BOUNDARY_SIDES,
        boundarySideLabel,
      )}
      {select("visibility", "Visibility", PHASE_VISIBILITIES, humanize)}
      {FLAGS.map(([name, label]) => (
        <CheckSetting
          key={name}
          name={name}
          label={label}
          value={Boolean(phase[name])}
          onChange={(value) => set({ [name]: value })}
          problems={placed.of(name)}
        />
      ))}
      {code < 0 && (
        <TextField
          type="color"
          name="color"
          label="Colour"
          value={phase.color ?? NEW_PHASE_COLOR}
          onChange={(event) => set({ color: event.target.value })}
          helperText="Set when the draft is first saved."
          size="small"
          sx={{ maxWidth: 200 }}
        />
      )}
    </Stack>
  );
};

export default PhaseForm;
