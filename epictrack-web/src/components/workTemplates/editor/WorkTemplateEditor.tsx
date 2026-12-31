import React from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Box,
  Button,
  CircularProgress,
  Grid,
  Paper,
  Stack,
} from "@mui/material";
import dayjs, { Dayjs } from "dayjs";
import {
  DraftAction,
  MilestoneLookups,
  datedFrom,
  editPhases,
  hasBlankName,
  newMilestone,
  newPhase,
  problemsLine,
  versionProblems,
  workTemplatesApi,
} from "api/workTemplates";
import { isApiError } from "apiManager/apiError";
import {
  TemplateCheck,
  TemplateLookup,
  TemplatePhase,
  TemplateProblem,
  WorkTemplateOptions,
  WorkTemplateVersion,
} from "models/workTemplate";
import {
  ETCaption2,
  ETHeading2,
  ETPageContainer,
  ETParagraph,
} from "components/shared";
import TrackDialog from "components/shared/TrackDialog";
import { ETTab, ETTabs } from "components/shared/tab/Tab";
import { showNotification } from "components/shared/notificationProvider";
import {
  DATE_FORMAT,
  DISPLAY_DATE_FORMAT,
} from "constants/application-constant";
import CheckPanel, { CheckStale } from "./CheckPanel";
import { ProblemList } from "./fields";
import MilestoneDetails from "./MilestoneDetails";
import MilestoneForm from "./MilestoneForm";
import PhaseDetails from "./PhaseDetails";
import PhaseForm from "./PhaseForm";
import TemplateTree, { TreeSelection } from "./TemplateTree";

const TEMPLATE_LIST = "/admin/work-templates";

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

const firstActive = (lookups: TemplateLookup[]) =>
  (lookups.find((lookup) => lookup.is_active) ?? lookups[0])?.id ?? 0;

const milestones = (count: number) =>
  `${count} ${count === 1 ? "milestone" : "milestones"}`;

const failure = (error: unknown, fallback: string) =>
  isApiError(error) ? error.message : fallback;

const samePhaseCodes = (a: TemplatePhase[], b: TemplatePhase[]) =>
  a.length === b.length &&
  a.every((phase, index) => phase.phase_code_id === b[index].phase_code_id);

type Confirming = { discard: true } | { phase: TemplatePhase };

const WorkTemplateEditor = () => {
  const { templateId, version } = useParams();
  const navigate = useNavigate();
  const [loaded, setLoaded] = React.useState<{
    version: WorkTemplateVersion;
    options: WorkTemplateOptions;
  }>();
  const [phases, setPhases] = React.useState<TemplatePhase[]>([]);
  const [dirty, setDirty] = React.useState(false);
  const [saving, setSaving] = React.useState(false);
  const [confirming, setConfirming] = React.useState<Confirming>();
  const [failed, setFailed] = React.useState(false);
  const [selection, setSelection] = React.useState<TreeSelection>();
  const [tab, setTab] = React.useState<"settings" | "check">("settings");
  const [startDate, setStartDate] = React.useState<Dayjs>(() => dayjs());
  const [checking, setChecking] = React.useState(false);
  // With what it was for, so a later edit, save or start date shows it's out of date.
  const [checked, setChecked] = React.useState<{
    result: TemplateCheck;
    phases: TemplatePhase[];
    startDate: string;
    saved?: boolean;
  }>();
  const [problemsFrom, setProblemsFrom] = React.useState<"save" | "check">(
    "save",
  );

  React.useEffect(() => {
    let current = true;
    Promise.all([
      workTemplatesApi.getVersion(Number(templateId), Number(version)),
      workTemplatesApi.getOptions(Number(templateId)),
    ])
      .then(([found, options]) => {
        if (!current) return;
        setLoaded({ version: found, options });
        setPhases(found.phases);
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

  // BrowserRouter can't block in-app navigation, so only closing the tab is guarded.
  React.useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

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

  const saved = loaded.version;
  const options = loaded.options;
  const isDraft = saved.status === "DRAFT";
  const lookups: MilestoneLookups = {
    event_type_id: firstActive(options.event_types),
    event_category_id: firstActive(options.event_categories),
  };
  const blankName = hasBlankName(phases);
  const fromCheck = problemsFrom === "check" ? checked : undefined;
  const problems = fromCheck ? fromCheck.result.problems : saved.problems;
  const stale = fromCheck ? fromCheck.phases !== phases : dirty;
  let checkStale: CheckStale | undefined;
  if (checked && checked.phases !== phases) checkStale = "edited";
  else if (checked?.saved) checkStale = "saved";
  else if (checked && checked.startDate !== startDate.format(DATE_FORMAT))
    checkStale = "start";

  const edit = (action: DraftAction) => {
    setPhases((current) => editPhases(current, action));
    setDirty(true);
  };

  const addPhase = () => {
    const phase = newPhase(
      phases,
      [crypto.randomUUID(), crypto.randomUUID()],
      lookups,
    );
    edit({ type: "addPhase", phase, after: selection?.phaseCode });
    setSelection({ phaseCode: phase.phase_code_id });
  };

  const addMilestone = (phase: TemplatePhase) => {
    const milestone = newMilestone(phase, crypto.randomUUID(), lookups);
    edit({ type: "addMilestone", phaseCode: phase.phase_code_id, milestone });
    setSelection({
      phaseCode: phase.phase_code_id,
      milestoneKey: milestone.key,
    });
  };

  const removePhase = (phase: TemplatePhase) => {
    const index = phases.indexOf(phase);
    const neighbour = phases[index - 1] ?? phases[index + 1];
    edit({ type: "removePhase", phaseCode: phase.phase_code_id });
    setSelection(
      neighbour ? { phaseCode: neighbour.phase_code_id } : undefined,
    );
  };

  const save = async () => {
    const sent = phases;
    setSaving(true);
    try {
      const next = await workTemplatesApi.saveDraft(saved, sent);
      // A new phase's code changes on save, so its place keeps it selected.
      const at = phases.findIndex(
        (phase) => phase.phase_code_id === selection?.phaseCode,
      );
      setLoaded({ version: next, options });
      setPhases(next.phases);
      setDirty(false);
      setProblemsFrom("save");
      // New phases' codes change on save, and the check's links use the old ones.
      setChecked((current) =>
        current?.phases === sent
          ? {
              ...current,
              phases: next.phases,
              saved: current.saved || !samePhaseCodes(sent, next.phases),
            }
          : current,
      );
      if (selection && next.phases[at]) {
        setSelection({
          ...selection,
          phaseCode: next.phases[at].phase_code_id,
        });
      }
      showNotification("Draft saved", { type: "success" });
    } catch (error) {
      showNotification(failure(error, "Could not save the draft"), {
        type: "error",
      });
    } finally {
      setSaving(false);
    }
  };

  const check = async () => {
    const sent = phases;
    const from = startDate.format(DATE_FORMAT);
    setChecking(true);
    try {
      const result = await workTemplatesApi.checkDraft(saved, sent, from);
      setChecked({ result, phases: sent, startDate: from });
      setProblemsFrom("check");
    } catch (error) {
      showNotification(failure(error, "Could not check the draft"), {
        type: "error",
      });
    } finally {
      setChecking(false);
    }
  };

  const select = (next?: TreeSelection) => {
    setSelection(next);
    setTab("settings");
  };

  const goTo = (problem: TemplateProblem) =>
    select(
      problem.phase_code_id === null
        ? undefined
        : {
            phaseCode: problem.phase_code_id,
            milestoneKey: problem.event_key ?? undefined,
          },
    );

  const discard = async () => {
    setConfirming(undefined);
    try {
      await workTemplatesApi.discardDraft(
        saved.work_template_id,
        saved.version,
      );
      setDirty(false);
      navigate(TEMPLATE_LIST);
    } catch (error) {
      showNotification(failure(error, "Could not discard the draft"), {
        type: "error",
      });
    }
  };

  const phase = phases.find(
    (candidate) => candidate.phase_code_id === selection?.phaseCode,
  );
  const milestone = phase?.events.find(
    (candidate) => candidate.key === selection?.milestoneKey,
  );
  let details = (
    <ETParagraph>Select a phase or milestone to see its settings.</ETParagraph>
  );
  if (milestone && phase && isDraft) {
    details = (
      <MilestoneForm
        key={milestone.key}
        milestone={milestone}
        phase={phase}
        phases={phases}
        options={options}
        problems={problems}
        edit={edit}
        onRemove={() => {
          edit({ type: "removeMilestone", key: milestone.key });
          setSelection({ phaseCode: phase.phase_code_id });
        }}
      />
    );
  } else if (milestone) {
    details = (
      <MilestoneDetails
        milestone={milestone}
        version={saved}
        options={options}
      />
    );
  } else if (phase && isDraft) {
    const index = phases.indexOf(phase);
    details = (
      <PhaseForm
        key={phase.phase_code_id}
        phase={phase}
        position={{ first: index === 0, last: index === phases.length - 1 }}
        problems={problems}
        dependents={datedFrom(
          phases,
          phase.events.map((event) => event.key),
        ).map((event) => event.name)}
        edit={edit}
        onAddMilestone={() => addMilestone(phase)}
        onRemove={() => setConfirming({ phase })}
      />
    );
  } else if (phase) {
    details = <PhaseDetails phase={phase} />;
  }

  return (
    <ETPageContainer direction="row" container columnSpacing={2} rowSpacing={2}>
      <Grid item xs={12}>
        <ETHeading2 bold>
          {`${saved.work_template_name}, ${saved.ea_act_name}`}
        </ETHeading2>
        <ETParagraph>{versionLine(saved)}</ETParagraph>
        {saved.change_note && <ETParagraph>{saved.change_note}</ETParagraph>}
        {isDraft && (
          <Stack spacing={1} sx={{ mt: 1 }}>
            <Stack direction="row" spacing={2} alignItems="center">
              <Button
                variant="contained"
                disabled={!dirty || saving || blankName}
                onClick={save}
              >
                Save draft
              </Button>
              <Button
                variant="outlined"
                color="error"
                onClick={() => setConfirming({ discard: true })}
              >
                Discard draft
              </Button>
              {dirty && <ETCaption2 bold>Unsaved changes</ETCaption2>}
            </Stack>
            {blankName && (
              <ETParagraph sx={{ color: "error.main" }}>
                Every phase, milestone and outcome needs a name.
              </ETParagraph>
            )}
            <ETParagraph>
              {problemsLine(problems.length, problemsFrom, stale)}
            </ETParagraph>
            {versionProblems(problems).length > 0 && (
              <Box data-testid="version-problems">
                <ProblemList problems={versionProblems(problems)} />
              </Box>
            )}
          </Stack>
        )}
      </Grid>
      <Grid item xs={12} md={5}>
        <TemplateTree
          phases={phases}
          problems={problems}
          selection={selection}
          onSelect={select}
        />
        {isDraft && (
          <Button
            size="small"
            sx={{ mt: 1 }}
            disabled={saving}
            onClick={addPhase}
          >
            Add a phase
          </Button>
        )}
      </Grid>
      <Grid item xs={12} md={7}>
        <Paper data-testid="template-details" variant="outlined" sx={{ p: 2 }}>
          {isDraft && (
            <ETTabs
              value={tab}
              onChange={(
                _event: React.SyntheticEvent,
                next: "settings" | "check",
              ) => setTab(next)}
              sx={{ mb: 2 }}
            >
              <ETTab label="Settings" value="settings" />
              <ETTab label="Check" value="check" />
            </ETTabs>
          )}
          {isDraft && tab === "check" ? (
            <CheckPanel
              startDate={startDate}
              onStartDate={setStartDate}
              canCheck={!saving && !checking && !blankName}
              onCheck={check}
              result={checked?.result}
              stale={checkStale}
              options={options}
              onGoTo={goTo}
            />
          ) : (
            // Edits during a save would be replaced by what it returns.
            <Box
              component="fieldset"
              disabled={saving}
              sx={{ border: 0, p: 0, m: 0, minWidth: 0 }}
            >
              {details}
            </Box>
          )}
        </Paper>
      </Grid>
      <TrackDialog
        open={confirming !== undefined && "discard" in confirming}
        dialogTitle="Discard this draft?"
        dialogContentText={`Version ${saved.version} and its changes are deleted, with any phases it added. This can't be undone.`}
        okButtonText="Discard"
        cancelButtonText="Keep it"
        isActionsRequired
        onOk={discard}
        onCancel={() => setConfirming(undefined)}
      />
      <TrackDialog
        open={confirming !== undefined && "phase" in confirming}
        dialogTitle={
          confirming && "phase" in confirming
            ? `Remove ${confirming.phase.name} and its ${milestones(confirming.phase.events.length)}?`
            : ""
        }
        dialogContentText="Effects aimed at it or its milestones are left without a target."
        okButtonText="Remove"
        cancelButtonText="Keep it"
        isActionsRequired
        onOk={() => {
          if (confirming && "phase" in confirming)
            removePhase(confirming.phase);
          setConfirming(undefined);
        }}
        onCancel={() => setConfirming(undefined)}
      />
    </ETPageContainer>
  );
};

export default WorkTemplateEditor;
