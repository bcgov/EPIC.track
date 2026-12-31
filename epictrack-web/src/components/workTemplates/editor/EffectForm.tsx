import { Box, Button, Stack } from "@mui/material";
import { effectKindLabel, paramLabel } from "api/workTemplates";
import {
  EffectKindOption,
  EffectParam,
  TemplateEffect,
  TemplatePhase,
  TemplateProblem,
} from "models/workTemplate";
import {
  Choice,
  NumberSetting,
  ProblemList,
  SelectSetting,
  TextSetting,
  placeProblems,
  withCurrent,
} from "./fields";

const NOT_SET = "";
const NONE = "null";

const labelOf = (param: EffectParam) =>
  `${paramLabel(param.name)}${param.required ? "" : " (optional)"}`;

const blank = (param: EffectParam): Choice => ({
  value: NOT_SET,
  label: param.required ? "Choose one" : "Not set",
});

/** The select's options for a param with choices or a yes/no. */
const paramChoices = (param: EffectParam): Choice[] | undefined => {
  if (param.choices) {
    return [
      blank(param),
      ...param.choices.map((choice) => ({
        value: String(choice.value),
        label: choice.is_active ? choice.label : `${choice.label} (retired)`,
      })),
      ...(param.types.includes("null") ? [{ value: NONE, label: "None" }] : []),
    ];
  }
  if (param.types.includes("bool")) {
    return [
      blank(param),
      { value: "true", label: "Yes" },
      { value: "false", label: "No" },
    ];
  }
  return undefined;
};

const asText = (value: unknown) =>
  value === undefined ? NOT_SET : value === null ? NONE : String(value);

const fromText = (param: EffectParam, text: string): unknown => {
  if (text === NONE) return null;
  if (param.types.includes("bool")) return text === "true";
  const choice = param.choices?.find((each) => String(each.value) === text);
  return choice ? choice.value : text;
};

const targetChoices = (
  kind: EffectKindOption,
  phases: TemplatePhase[],
): Choice[] => {
  const blankTarget = {
    value: NOT_SET,
    label: kind.target_required ? "Choose one" : "None",
  };
  if (kind.target === "phase") {
    return [
      blankTarget,
      ...phases.map((phase) => ({
        value: String(phase.phase_code_id),
        label: phase.name,
      })),
    ];
  }
  return [
    blankTarget,
    ...phases.flatMap((phase) =>
      phase.events.map((milestone) => ({
        value: milestone.key,
        label: `${milestone.name} (${phase.name})`,
      })),
    ),
  ];
};

interface EffectFormProps {
  effect: TemplateEffect;
  kinds: EffectKindOption[];
  phases: TemplatePhase[];
  problems: TemplateProblem[];
  position: { first: boolean; last: boolean };
  onChange: (effect: TemplateEffect) => void;
  onMove: (by: -1 | 1) => void;
  onRemove: () => void;
}

const EffectForm = ({
  effect,
  kinds,
  phases,
  problems,
  position,
  onChange,
  onMove,
  onRemove,
}: EffectFormProps) => {
  const kind = kinds.find((each) => each.name === effect.kind);
  const params = kind?.params ?? [];
  const placed = placeProblems(problems, [
    "kind",
    "target",
    ...params.map((param) => `params.${param.name}`),
  ]);
  const setParam = (name: string, value: unknown) => {
    const next = { ...effect.params };
    if (value === undefined) delete next[name];
    else next[name] = value;
    onChange({ ...effect, params: next });
  };
  const target =
    kind?.target === "phase"
      ? asText(effect.target_phase_code_id ?? undefined)
      : asText(effect.target_event_key ?? undefined);
  const setTarget = (value: string) =>
    onChange(
      kind?.target === "phase"
        ? {
            ...effect,
            target_phase_code_id: value === NOT_SET ? null : Number(value),
          }
        : { ...effect, target_event_key: value === NOT_SET ? null : value },
    );

  return (
    <Box
      data-testid="effect-form"
      sx={{ borderLeft: 2, borderColor: "divider", pl: 2 }}
    >
      <Stack spacing={1.5}>
        <ProblemList problems={placed.rest} />
        <SelectSetting
          name="kind"
          label="Effect"
          value={effect.kind}
          choices={withCurrent(
            kinds.map((each) => ({
              value: each.name,
              label: effectKindLabel(each.name),
            })),
            effect.kind,
          )}
          onChange={(name) =>
            onChange({
              kind: name,
              target_phase_code_id: null,
              target_event_key: null,
              params: {},
            })
          }
          problems={placed.of("kind")}
        />
        {kind?.target && (
          <SelectSetting
            name="target"
            label={
              kind.target === "phase" ? "Target phase" : "Target milestone"
            }
            value={target}
            choices={withCurrent(
              targetChoices(kind, phases),
              target,
              "Not in this version",
            )}
            onChange={setTarget}
            problems={placed.of("target")}
          />
        )}
        {params.map((param) => {
          const name = `params.${param.name}`;
          const value = effect.params[param.name];
          const choices = paramChoices(param);
          if (choices) {
            return (
              <SelectSetting
                key={name}
                name={name}
                label={labelOf(param)}
                value={asText(value)}
                choices={withCurrent(choices, asText(value))}
                onChange={(text) =>
                  setParam(
                    param.name,
                    text === NOT_SET ? undefined : fromText(param, text),
                  )
                }
                problems={placed.of(name)}
              />
            );
          }
          if (param.types.includes("int")) {
            return (
              <NumberSetting
                key={name}
                name={name}
                label={labelOf(param)}
                value={typeof value === "number" ? value : undefined}
                onChange={(number) => setParam(param.name, number)}
                problems={placed.of(name)}
              />
            );
          }
          return (
            <TextSetting
              key={name}
              name={name}
              label={labelOf(param)}
              value={value === undefined ? "" : String(value)}
              onChange={(text) => setParam(param.name, text || undefined)}
              problems={placed.of(name)}
            />
          );
        })}
        <Stack direction="row" spacing={1}>
          <Button
            size="small"
            disabled={position.first}
            onClick={() => onMove(-1)}
          >
            Effect up
          </Button>
          <Button
            size="small"
            disabled={position.last}
            onClick={() => onMove(1)}
          >
            Effect down
          </Button>
          <Button size="small" color="error" onClick={onRemove}>
            Remove effect
          </Button>
        </Stack>
      </Stack>
    </Box>
  );
};

export default EffectForm;
