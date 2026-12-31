import { Box, Button, Stack } from "@mui/material";
import {
  ANCHOR_POINTS,
  DraftAction,
  datedFrom,
  EVENT_POSITIONS,
  EVENT_VISIBILITIES,
  humanize,
  milestoneProblems,
  roleLabel,
} from "api/workTemplates";
import {
  TemplateLookup,
  TemplateMilestone,
  TemplatePhase,
  TemplateProblem,
  WorkTemplateOptions,
} from "models/workTemplate";
import { ETHeading3, ETHeading4, ETParagraph } from "components/shared";
import EffectForm from "./EffectForm";
import {
  CheckSetting,
  Choice,
  DatedFromIt,
  NumberSetting,
  ProblemList,
  SelectSetting,
  TextSetting,
  placeProblems,
  withCurrent,
} from "./fields";

const PHASE_START = "";
const NO_ROLE = "";

const FIELDS = [
  "name",
  "event_type_id",
  "event_category_id",
  "event_position",
  "visibility",
  "role",
  "anchor_key",
  "anchor_point",
  "offset_days",
  "number_of_days",
  "multiple_days",
  "repeatable",
  "sets_work_start",
  "sets_official_start",
];

const FLAGS: [keyof TemplateMilestone, string][] = [
  ["multiple_days", "Multiple days"],
  ["repeatable", "Repeatable"],
  ["sets_work_start", "Sets the work's start"],
  ["sets_official_start", "Sets the official start"],
];

const lookupChoices = (lookups: TemplateLookup[], current: number): Choice[] =>
  lookups
    .filter((lookup) => lookup.is_active || lookup.id === current)
    .map((lookup) => ({ value: String(lookup.id), label: lookup.name }));

const positionOf = (index: number, count: number) => ({
  first: index === 0,
  last: index === count - 1,
});

interface MilestoneFormProps {
  milestone: TemplateMilestone;
  phase: TemplatePhase;
  phases: TemplatePhase[];
  options: WorkTemplateOptions;
  problems: TemplateProblem[];
  edit: (action: DraftAction) => void;
  onRemove: () => void;
}

const MilestoneForm = ({
  milestone,
  phase,
  phases,
  options,
  problems,
  edit,
  onRemove,
}: MilestoneFormProps) => {
  const key = milestone.key;
  const set = (changes: Partial<TemplateMilestone>) =>
    edit({ type: "setMilestone", key, changes });
  const own = milestoneProblems(problems, key);
  const placed = placeProblems(
    own.filter((problem) => problem.outcome_index === null),
    FIELDS,
  );
  const index = phase.events.findIndex((event) => event.key === key);
  const inPlace = milestone.event_position !== "INTERMEDIATE";
  const anchors = phase.events.filter((event) => event.key !== key);
  const dependents = datedFrom(phases, [key]).map((event) => event.name);

  return (
    <Stack spacing={2} data-testid="milestone-form">
      <ETHeading3 bold>{milestone.name || "Unnamed milestone"}</ETHeading3>
      <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
        <Button
          size="small"
          disabled={index === 0}
          onClick={() => edit({ type: "moveMilestone", key, by: -1 })}
        >
          Move up
        </Button>
        <Button
          size="small"
          disabled={index === phase.events.length - 1}
          onClick={() => edit({ type: "moveMilestone", key, by: 1 })}
        >
          Move down
        </Button>
        <Button
          size="small"
          color="error"
          disabled={dependents.length > 0}
          onClick={onRemove}
        >
          Remove milestone
        </Button>
      </Stack>
      <DatedFromIt names={dependents} from="this milestone" />
      <ProblemList problems={placed.rest} />
      <TextSetting
        name="name"
        label="Name"
        value={milestone.name}
        onChange={(name) => set({ name })}
        problems={placed.of("name")}
      />
      <SelectSetting
        name="event_type_id"
        label="Type"
        value={String(milestone.event_type_id)}
        choices={withCurrent(
          lookupChoices(options.event_types, milestone.event_type_id),
          String(milestone.event_type_id),
        )}
        onChange={(id) => set({ event_type_id: Number(id) })}
        problems={placed.of("event_type_id")}
      />
      <SelectSetting
        name="event_category_id"
        label="Category"
        value={String(milestone.event_category_id)}
        choices={withCurrent(
          lookupChoices(options.event_categories, milestone.event_category_id),
          String(milestone.event_category_id),
        )}
        onChange={(id) => set({ event_category_id: Number(id) })}
        problems={placed.of("event_category_id")}
      />
      <SelectSetting
        name="event_position"
        label="Position"
        value={milestone.event_position}
        choices={withCurrent(
          EVENT_POSITIONS.map((value) => ({ value, label: humanize(value) })),
          milestone.event_position,
        )}
        onChange={(event_position) => set({ event_position })}
        problems={placed.of("event_position")}
      />
      <SelectSetting
        name="visibility"
        label="Visibility"
        value={milestone.visibility}
        choices={withCurrent(
          EVENT_VISIBILITIES.map((value) => ({
            value,
            label: humanize(value),
          })),
          milestone.visibility,
        )}
        onChange={(visibility) => set({ visibility })}
        problems={placed.of("visibility")}
      />
      <SelectSetting
        name="role"
        label="Role"
        value={milestone.role ?? NO_ROLE}
        choices={withCurrent(
          [
            { value: NO_ROLE, label: "None" },
            ...options.roles.map((role) => ({
              value: role,
              label: roleLabel(role),
            })),
          ],
          milestone.role ?? NO_ROLE,
        )}
        onChange={(role) => set({ role: role === NO_ROLE ? null : role })}
        problems={placed.of("role")}
      />
      {inPlace ? (
        <ETParagraph>
          {`Dated on the phase's ${milestone.event_position === "START" ? "start" : "end"}.`}
        </ETParagraph>
      ) : (
        <>
          <SelectSetting
            name="anchor_key"
            label="Dated from"
            value={milestone.anchor_key ?? PHASE_START}
            choices={withCurrent(
              [
                { value: PHASE_START, label: "The phase's start" },
                ...anchors.map((event) => ({
                  value: event.key,
                  label: event.name,
                })),
              ],
              milestone.anchor_key ?? PHASE_START,
              "A milestone that isn't in this phase",
            )}
            onChange={(anchor) =>
              set({ anchor_key: anchor === PHASE_START ? null : anchor })
            }
            problems={placed.of("anchor_key")}
          />
          {milestone.anchor_key && (
            <SelectSetting
              name="anchor_point"
              label="From its"
              value={milestone.anchor_point}
              choices={withCurrent(
                ANCHOR_POINTS.map((value) => ({
                  value,
                  label: humanize(value),
                })),
                milestone.anchor_point,
              )}
              onChange={(anchor_point) => set({ anchor_point })}
              problems={placed.of("anchor_point")}
            />
          )}
          <NumberSetting
            name="offset_days"
            label="Days after (negative for before)"
            value={milestone.offset_days}
            empty={0}
            onChange={(days) => set({ offset_days: days ?? 0 })}
            problems={placed.of("offset_days")}
          />
        </>
      )}
      <NumberSetting
        name="number_of_days"
        label="Number of days"
        value={milestone.number_of_days}
        empty={0}
        onChange={(days) => set({ number_of_days: days ?? 0 })}
        problems={placed.of("number_of_days")}
      />
      {FLAGS.map(([name, label]) => (
        <CheckSetting
          key={name}
          name={name}
          label={label}
          value={Boolean(milestone[name])}
          onChange={(value) => set({ [name]: value })}
          problems={placed.of(name)}
        />
      ))}

      <ETHeading4 bold>Outcomes</ETHeading4>
      {milestone.outcomes.length === 0 && <ETParagraph>None</ETParagraph>}
      {milestone.outcomes.map((outcome, outcomeIndex) => {
        const ofOutcome = own.filter(
          (problem) => problem.outcome_index === outcomeIndex,
        );
        return (
          <Box
            // Outcomes have no id; the index is what the actions and problems use.
            key={outcomeIndex}
            data-testid="outcome-form"
            sx={{ border: 1, borderColor: "divider", borderRadius: 1, p: 2 }}
          >
            <Stack spacing={1.5}>
              <ProblemList
                problems={ofOutcome.filter((p) => p.effect_index === null)}
              />
              <TextSetting
                name="outcome-name"
                label="Outcome"
                value={outcome.name}
                onChange={(name) =>
                  edit({ type: "setOutcome", key, index: outcomeIndex, name })
                }
              />
              <Stack direction="row" spacing={1}>
                <Button
                  size="small"
                  disabled={outcomeIndex === 0}
                  onClick={() =>
                    edit({
                      type: "moveOutcome",
                      key,
                      index: outcomeIndex,
                      by: -1,
                    })
                  }
                >
                  Outcome up
                </Button>
                <Button
                  size="small"
                  disabled={outcomeIndex === milestone.outcomes.length - 1}
                  onClick={() =>
                    edit({
                      type: "moveOutcome",
                      key,
                      index: outcomeIndex,
                      by: 1,
                    })
                  }
                >
                  Outcome down
                </Button>
                <Button
                  size="small"
                  color="error"
                  onClick={() =>
                    edit({ type: "removeOutcome", key, index: outcomeIndex })
                  }
                >
                  Remove outcome
                </Button>
              </Stack>
              {outcome.effects.map((effect, effectIndex) => (
                <EffectForm
                  key={effectIndex}
                  effect={effect}
                  kinds={options.effect_kinds}
                  phases={phases}
                  problems={ofOutcome.filter(
                    (problem) => problem.effect_index === effectIndex,
                  )}
                  position={positionOf(effectIndex, outcome.effects.length)}
                  onChange={(changed) =>
                    edit({
                      type: "setEffect",
                      key,
                      outcome: outcomeIndex,
                      index: effectIndex,
                      effect: changed,
                    })
                  }
                  onMove={(by) =>
                    edit({
                      type: "moveEffect",
                      key,
                      outcome: outcomeIndex,
                      index: effectIndex,
                      by,
                    })
                  }
                  onRemove={() =>
                    edit({
                      type: "removeEffect",
                      key,
                      outcome: outcomeIndex,
                      index: effectIndex,
                    })
                  }
                />
              ))}
              <Box>
                <Button
                  size="small"
                  disabled={options.effect_kinds.length === 0}
                  onClick={() =>
                    edit({
                      type: "addEffect",
                      key,
                      outcome: outcomeIndex,
                      effect: {
                        kind: options.effect_kinds[0]?.name ?? "",
                        target_phase_code_id: null,
                        target_event_key: null,
                        params: {},
                      },
                    })
                  }
                >
                  Add an effect
                </Button>
              </Box>
            </Stack>
          </Box>
        );
      })}
      <Box>
        <Button
          size="small"
          onClick={() =>
            edit({
              type: "addOutcome",
              key,
              outcome: { name: "New outcome", effects: [] },
            })
          }
        >
          Add an outcome
        </Button>
      </Box>
    </Stack>
  );
};

export default MilestoneForm;
