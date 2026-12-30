import React from "react";
import { List, ListItemButton, ListItemText } from "@mui/material";
import {
  TemplateMilestone,
  TemplatePhase,
  WorkTemplateVersion,
} from "models/workTemplate";
import { days, humanize } from "api/workTemplates";

/** A phase, or one of its milestones when the key is set. */
export interface TreeSelection {
  phaseCode: number;
  milestoneKey?: string;
}

const ADDED_BY_AN_OUTCOME = "Added by an outcome";

const phaseSummary = (phase: TemplatePhase) =>
  [
    `${humanize(phase.time_limit_kind)}, ${days(phase.number_of_days)}`,
    phase.in_default_sequence ? null : ADDED_BY_AN_OUTCOME,
  ]
    .filter(Boolean)
    .join(" · ");

const milestoneSummary = (milestone: TemplateMilestone) =>
  [
    milestone.event_position === "INTERMEDIATE"
      ? null
      : humanize(milestone.event_position),
    milestone.visibility === "HIDDEN"
      ? ADDED_BY_AN_OUTCOME
      : humanize(milestone.visibility),
  ]
    .filter(Boolean)
    .join(" · ");

interface TemplateTreeProps {
  version: WorkTemplateVersion;
  selection?: TreeSelection;
  onSelect: (selection: TreeSelection) => void;
}

const TemplateTree = ({ version, selection, onSelect }: TemplateTreeProps) => (
  <List dense disablePadding aria-label="Phases and milestones">
    {version.phases.map((phase) => (
      <React.Fragment key={phase.phase_code_id}>
        <ListItemButton
          data-testid="tree-phase"
          selected={
            selection?.phaseCode === phase.phase_code_id &&
            !selection.milestoneKey
          }
          onClick={() => onSelect({ phaseCode: phase.phase_code_id })}
        >
          <ListItemText
            primary={phase.name}
            primaryTypographyProps={{ fontWeight: "bold" }}
            secondary={phaseSummary(phase)}
          />
        </ListItemButton>
        {phase.events.map((milestone) => (
          <ListItemButton
            key={milestone.key}
            data-testid="tree-milestone"
            sx={{ pl: 4 }}
            selected={selection?.milestoneKey === milestone.key}
            onClick={() =>
              onSelect({
                phaseCode: phase.phase_code_id,
                milestoneKey: milestone.key,
              })
            }
          >
            <ListItemText
              primary={milestone.name}
              secondary={milestoneSummary(milestone)}
            />
          </ListItemButton>
        ))}
      </React.Fragment>
    ))}
  </List>
);

export default TemplateTree;
