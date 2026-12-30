import React from "react";
import { useParams } from "react-router-dom";
import { CircularProgress, Grid, Paper } from "@mui/material";
import dayjs from "dayjs";
import { workTemplatesApi } from "api/workTemplates";
import { WorkTemplateOptions, WorkTemplateVersion } from "models/workTemplate";
import { ETHeading2, ETPageContainer, ETParagraph } from "components/shared";
import { DISPLAY_DATE_FORMAT } from "constants/application-constant";
import MilestoneDetails from "./MilestoneDetails";
import PhaseDetails from "./PhaseDetails";
import TemplateTree, { TreeSelection } from "./TemplateTree";

const versionLine = (version: WorkTemplateVersion) => {
  const line = `Version ${version.version}`;
  if (version.status !== "PUBLISHED") {
    return `${line}, ${version.status.toLowerCase()}`;
  }
  const date = version.published_at
    ? ` ${dayjs(version.published_at).format(DISPLAY_DATE_FORMAT)}`
    : "";
  const by = version.published_by ? ` by ${version.published_by}` : "";
  return `${line}, published${date}${by}`;
};

const WorkTemplateEditor = () => {
  const { templateId, version } = useParams();
  const [loaded, setLoaded] = React.useState<{
    version: WorkTemplateVersion;
    options: WorkTemplateOptions;
  }>();
  const [failed, setFailed] = React.useState(false);
  const [selection, setSelection] = React.useState<TreeSelection>();

  React.useEffect(() => {
    let current = true;
    Promise.all([
      workTemplatesApi.getVersion(Number(templateId), Number(version)),
      workTemplatesApi.getOptions(Number(templateId)),
    ])
      .then(([found, options]) => {
        if (!current) return;
        setLoaded({ version: found, options });
        const first = found.phases[0];
        setSelection(first ? { phaseCode: first.phase_code_id } : undefined);
      })
      .catch((error) => {
        console.error("Work template version: ", error);
        if (current) setFailed(true);
      });
    return () => {
      current = false;
    };
  }, [templateId, version]);

  if (failed) {
    return (
      <ETPageContainer>
        <ETParagraph>The template version couldn't be loaded.</ETParagraph>
      </ETPageContainer>
    );
  }
  if (!loaded) {
    return (
      <ETPageContainer>
        <CircularProgress />
      </ETPageContainer>
    );
  }

  const phase = loaded.version.phases.find(
    (candidate) => candidate.phase_code_id === selection?.phaseCode,
  );
  const milestone = phase?.events.find(
    (candidate) => candidate.key === selection?.milestoneKey,
  );
  let details = (
    <ETParagraph>Select a phase or milestone to see its settings.</ETParagraph>
  );
  if (milestone) {
    details = (
      <MilestoneDetails
        milestone={milestone}
        version={loaded.version}
        options={loaded.options}
      />
    );
  } else if (phase) {
    details = <PhaseDetails phase={phase} />;
  }

  return (
    <ETPageContainer direction="row" container columnSpacing={2} rowSpacing={2}>
      <Grid item xs={12}>
        <ETHeading2 bold>
          {`${loaded.version.work_template_name}, ${loaded.version.ea_act_name}`}
        </ETHeading2>
        <ETParagraph>{versionLine(loaded.version)}</ETParagraph>
        {loaded.version.change_note && (
          <ETParagraph>{loaded.version.change_note}</ETParagraph>
        )}
      </Grid>
      <Grid item xs={12} md={5}>
        <TemplateTree
          version={loaded.version}
          selection={selection}
          onSelect={setSelection}
        />
      </Grid>
      <Grid item xs={12} md={7}>
        <Paper data-testid="template-details" variant="outlined" sx={{ p: 2 }}>
          {details}
        </Paper>
      </Grid>
    </ETPageContainer>
  );
};

export default WorkTemplateEditor;
