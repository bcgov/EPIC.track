import { Box, Stack } from "@mui/material";
import {
  anchorDescription,
  effectKindLabel,
  effectParams,
  effectTargetName,
  humanize,
  roleLabel,
  yesNo,
} from "api/workTemplates";
import {
  TemplateEffect,
  TemplateLookup,
  TemplateMilestone,
  WorkTemplateOptions,
  WorkTemplateVersion,
} from "models/workTemplate";
import {
  ETCaption2,
  ETHeading3,
  ETHeading4,
  ETParagraph,
} from "components/shared";
import SettingsList from "./SettingsList";

interface MilestoneDetailsProps {
  milestone: TemplateMilestone;
  version: WorkTemplateVersion;
  options: WorkTemplateOptions;
}

const lookupName = (lookups: TemplateLookup[], id: number) =>
  lookups.find((lookup) => lookup.id === id)?.name ?? `#${id}`;

const EffectItem = ({
  effect,
  version,
  options,
}: {
  effect: TemplateEffect;
  version: WorkTemplateVersion;
  options: WorkTemplateOptions;
}) => {
  const target = effectTargetName(effect, version);
  const kind = options.effect_kinds.find((k) => k.name === effect.kind);
  return (
    <Box component="li" data-testid="effect">
      <ETParagraph>
        {target
          ? `${effectKindLabel(effect.kind)}: ${target}`
          : effectKindLabel(effect.kind)}
      </ETParagraph>
      {effectParams(effect, kind).map((param) => (
        <ETCaption2 key={param.label} sx={{ display: "block" }}>
          {`${param.label}: ${param.value}`}
        </ETCaption2>
      ))}
    </Box>
  );
};

const MilestoneDetails = ({
  milestone,
  version,
  options,
}: MilestoneDetailsProps) => (
  <Stack spacing={2}>
    <ETHeading3 bold>{milestone.name}</ETHeading3>
    <SettingsList
      settings={[
        {
          label: "Type",
          value: lookupName(options.event_types, milestone.event_type_id),
        },
        {
          label: "Category",
          value: lookupName(
            options.event_categories,
            milestone.event_category_id,
          ),
        },
        { label: "Position", value: humanize(milestone.event_position) },
        { label: "Visibility", value: humanize(milestone.visibility) },
        {
          label: "Role",
          value: milestone.role ? roleLabel(milestone.role) : "None",
        },
        { label: "Dated", value: anchorDescription(milestone, version) },
        { label: "Number of days", value: String(milestone.number_of_days) },
        { label: "Multiple days", value: yesNo(milestone.multiple_days) },
        { label: "Repeatable", value: yesNo(milestone.repeatable) },
        {
          label: "Sets the work's start",
          value: yesNo(milestone.sets_work_start),
        },
        {
          label: "Sets the official start",
          value: yesNo(milestone.sets_official_start),
        },
      ]}
    />
    <ETHeading4 bold>Outcomes</ETHeading4>
    {milestone.outcomes.length === 0 && <ETParagraph>None</ETParagraph>}
    {milestone.outcomes.map((outcome, index) => (
      <Box key={`${index}-${outcome.name}`}>
        <ETParagraph bold>{outcome.name}</ETParagraph>
        {outcome.effects.length === 0 ? (
          <ETParagraph>No effects</ETParagraph>
        ) : (
          <Box component="ol" sx={{ m: 0, pl: 3 }}>
            {outcome.effects.map((effect, effectIndex) => (
              <EffectItem
                key={`${effectIndex}-${effect.kind}`}
                effect={effect}
                version={version}
                options={options}
              />
            ))}
          </Box>
        )}
      </Box>
    ))}
  </Stack>
);

export default MilestoneDetails;
