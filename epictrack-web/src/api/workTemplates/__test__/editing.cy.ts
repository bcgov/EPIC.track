import { TemplateMilestone, TemplatePhase } from "models/workTemplate";
import {
  datedFrom,
  editPhases,
  hasBlankName,
  milestoneProblems,
  newMilestone,
  newPhase,
  phaseProblems,
  versionProblems,
} from "../editing";
import { draftFixture, versionFixture } from "./fixtures";

const phases = versionFixture.phases;
const LOOKUP = { event_type_id: 7, event_category_id: 8 };

const phase = (list: TemplatePhase[], code: number) =>
  list.find((candidate) => candidate.phase_code_id === code) as TemplatePhase;

const milestone = (list: TemplatePhase[], key: string) =>
  list
    .flatMap((candidate) => candidate.events)
    .find((candidate) => candidate.key === key) as TemplateMilestone;

const keys = (list: TemplatePhase[], code: number) =>
  phase(list, code).events.map((event) => event.key);

const delegation = (list: TemplatePhase[]) =>
  milestone(list, "k-deleg").outcomes[0].effects;

describe("Draft edits", () => {
  it("change one phase's settings and leave the rest", () => {
    const edited = editPhases(phases, {
      type: "setPhase",
      phaseCode: 11,
      changes: { name: "Review", number_of_days: 50 },
    });
    expect(phase(edited, 11)).to.include({
      name: "Review",
      number_of_days: 50,
    });
    expect(phase(edited, 10)).to.equal(phase(phases, 10));
    expect(phase(phases, 11).name).to.equal("Notification Review");
  });

  it("make a new phase with a temporary code, a START and an END", () => {
    const added = newPhase(phases, ["s-new", "e-new"], LOOKUP);
    expect(added.phase_code_id).to.equal(-1);
    expect(added.events.map((event) => event.event_position)).to.deep.equal([
      "START",
      "END",
    ]);
    // Copied from the version's own START and END milestones.
    expect(added.events[0]).to.include({
      key: "s-new",
      event_type_id: 1,
      event_category_id: 1,
    });
    const second = newPhase(
      editPhases(phases, { type: "addPhase", phase: added }),
      ["s2", "e2"],
      LOOKUP,
    );
    expect(second.phase_code_id).to.equal(-2);
  });

  it("take the fallback type when the version has no START", () => {
    const added = newPhase([], ["s", "e"], LOOKUP);
    expect(added.events[0]).to.include(LOOKUP);
  });

  it("add a phase after the one given, or at the end", () => {
    const added = newPhase(phases, ["s", "e"], LOOKUP);
    const after = editPhases(phases, {
      type: "addPhase",
      phase: added,
      after: 10,
    });
    expect(after.map((candidate) => candidate.phase_code_id)).to.deep.equal([
      10, -1, 11, 12, 13,
    ]);
    const last = editPhases(phases, { type: "addPhase", phase: added });
    expect(last.map((candidate) => candidate.phase_code_id)).to.deep.equal([
      10, 11, 12, 13, -1,
    ]);
  });

  it("remove a phase and clear what aimed at it or its milestones", () => {
    const withoutReview = editPhases(phases, {
      type: "removePhase",
      phaseCode: 11,
    });
    expect(
      withoutReview.map((candidate) => candidate.phase_code_id),
    ).to.deep.equal([10, 12, 13]);
    expect(delegation(withoutReview)[2].target_event_key).to.equal(null);
    expect(delegation(withoutReview)[1].target_phase_code_id).to.equal(12);

    const withoutDecision = editPhases(phases, {
      type: "removePhase",
      phaseCode: 12,
    });
    expect(delegation(withoutDecision)[1].target_phase_code_id).to.equal(null);
  });

  it("move a phase, and leave it at either end", () => {
    const codes = (list: TemplatePhase[]) =>
      list.map((candidate) => candidate.phase_code_id);
    expect(
      codes(editPhases(phases, { type: "movePhase", phaseCode: 12, by: -1 })),
    ).to.deep.equal([10, 12, 11, 13]);
    expect(
      codes(editPhases(phases, { type: "movePhase", phaseCode: 12, by: 1 })),
    ).to.deep.equal([10, 11, 13, 12]);
    expect(
      editPhases(phases, { type: "movePhase", phaseCode: 10, by: -1 }),
    ).to.equal(phases);
    expect(
      editPhases(phases, { type: "movePhase", phaseCode: 13, by: 1 }),
    ).to.equal(phases);
  });

  it("change a milestone, and unanchor it once it's a START or END", () => {
    const renamed = editPhases(phases, {
      type: "setMilestone",
      key: "k-comment",
      changes: { name: "Public Comment Period" },
    });
    expect(milestone(renamed, "k-comment")).to.include({
      name: "Public Comment Period",
      anchor_key: "k-start-2",
    });
    const ended = editPhases(phases, {
      type: "setMilestone",
      key: "k-close",
      changes: { event_position: "END" },
    });
    expect(milestone(ended, "k-close")).to.include({
      event_position: "END",
      anchor_key: null,
    });
  });

  it("make a milestone from the phase's first, or the fallback", () => {
    const made = newMilestone(phase(phases, 11), "k-new", LOOKUP);
    expect(made).to.include({
      key: "k-new",
      name: "New milestone",
      event_position: "INTERMEDIATE",
      visibility: "MANDATORY",
      event_type_id: 1,
      event_category_id: 1,
      anchor_key: null,
    });
    expect(
      newMilestone({ ...phase(phases, 11), events: [] }, "k", LOOKUP),
    ).to.include(LOOKUP);
  });

  it("add a milestone before its phase's END", () => {
    const made = newMilestone(phase(phases, 12), "k-new", LOOKUP);
    const added = editPhases(phases, {
      type: "addMilestone",
      phaseCode: 12,
      milestone: made,
    });
    expect(keys(added, 12)).to.deep.equal(["k-start-3", "k-new", "k-end-3"]);
    const noEnd = editPhases(
      editPhases(phases, { type: "removeMilestone", key: "k-end-3" }),
      { type: "addMilestone", phaseCode: 12, milestone: made },
    );
    expect(keys(noEnd, 12)).to.deep.equal(["k-start-3", "k-new"]);
  });

  it("remove a milestone and clear the effects aimed at it", () => {
    const withoutComment = editPhases(phases, {
      type: "removeMilestone",
      key: "k-comment",
    });
    expect(keys(withoutComment, 11)).to.not.include("k-comment");
    // Left for the API to refuse: none would date it from the phase's start.
    expect(milestone(withoutComment, "k-close").anchor_key).to.equal(
      "k-comment",
    );

    const withoutDecision = editPhases(phases, {
      type: "removeMilestone",
      key: "k-decision",
    });
    expect(delegation(withoutDecision)[2].target_event_key).to.equal(null);
  });

  it("move a milestone within its phase", () => {
    const moved = editPhases(phases, {
      type: "moveMilestone",
      key: "k-close",
      by: -1,
    });
    expect(keys(moved, 11)).to.deep.equal([
      "k-start-2",
      "k-close",
      "k-comment",
      "k-decision",
      "k-end-2",
    ]);
    expect(
      editPhases(phases, { type: "moveMilestone", key: "k-start-2", by: -1 }),
    ).to.equal(phases);
  });

  it("add, rename, move and remove outcomes", () => {
    let edited = editPhases(phases, {
      type: "addOutcome",
      key: "k-deleg",
      outcome: { name: "Minister's Decision", effects: [] },
    });
    const names = () =>
      milestone(edited, "k-deleg").outcomes.map((outcome) => outcome.name);
    expect(names()).to.deep.equal(["CEAO's Decision", "Minister's Decision"]);
    edited = editPhases(edited, {
      type: "setOutcome",
      key: "k-deleg",
      index: 1,
      name: "Minister decides",
    });
    edited = editPhases(edited, {
      type: "moveOutcome",
      key: "k-deleg",
      index: 1,
      by: -1,
    });
    expect(names()).to.deep.equal(["Minister decides", "CEAO's Decision"]);
    edited = editPhases(edited, {
      type: "removeOutcome",
      key: "k-deleg",
      index: 0,
    });
    expect(names()).to.deep.equal(["CEAO's Decision"]);
  });

  it("add, change, move and remove effects", () => {
    const effect = {
      kind: "SET_WORK_STATE",
      target_phase_code_id: null,
      target_event_key: null,
      params: { work_state: "COMPLETED" },
    };
    let edited = editPhases(phases, {
      type: "addEffect",
      key: "k-deleg",
      outcome: 0,
      effect,
    });
    const kinds = () => delegation(edited).map((each) => each.kind);
    expect(kinds()).to.deep.equal([
      "SET_DECISION_MAKER",
      "SKIP_PHASES",
      "ADD_OCCURRENCE",
      "SET_WORK_STATE",
    ]);
    edited = editPhases(edited, {
      type: "setEffect",
      key: "k-deleg",
      outcome: 0,
      index: 3,
      effect: { ...effect, params: { work_state: "IN_PROGRESS" } },
    });
    expect(delegation(edited)[3].params).to.deep.equal({
      work_state: "IN_PROGRESS",
    });
    edited = editPhases(edited, {
      type: "moveEffect",
      key: "k-deleg",
      outcome: 0,
      index: 3,
      by: -1,
    });
    edited = editPhases(edited, {
      type: "removeEffect",
      key: "k-deleg",
      outcome: 0,
      index: 0,
    });
    expect(kinds()).to.deep.equal([
      "SKIP_PHASES",
      "SET_WORK_STATE",
      "ADD_OCCURRENCE",
    ]);
    expect(delegation(phases)).to.have.length(3);
  });
});

describe("Milestones dated from others", () => {
  it("are found outside the keys given", () => {
    const names = (keysGiven: string[]) =>
      datedFrom(phases, keysGiven).map((each) => each.key);
    expect(names(["k-comment"])).to.deep.equal(["k-close"]);
    expect(names(["k-start-2"])).to.deep.equal(["k-comment"]);
    expect(names(keys(phases, 11))).to.deep.equal([]);
    expect(names(["k-deleg"])).to.deep.equal([]);
  });
});

describe("A blank name", () => {
  it("is found on a phase, a milestone or an outcome", () => {
    expect(hasBlankName(phases)).to.equal(false);
    const blank = (action: Parameters<typeof editPhases>[1]) =>
      hasBlankName(editPhases(phases, action));
    expect(
      blank({ type: "setPhase", phaseCode: 12, changes: { name: " " } }),
    ).to.equal(true);
    expect(
      blank({ type: "setMilestone", key: "k-close", changes: { name: "" } }),
    ).to.equal(true);
    expect(
      blank({ type: "setOutcome", key: "k-deleg", index: 0, name: "" }),
    ).to.equal(true);
  });
});

describe("Draft problems", () => {
  const problems = draftFixture.problems;

  it("are found for the version, a phase and a milestone", () => {
    expect(versionProblems(problems).map((p) => p.field)).to.deep.equal([
      "sets_work_start",
    ]);
    expect(phaseProblems(problems, 11).map((p) => p.field)).to.deep.equal([
      "number_of_days",
    ]);
    expect(phaseProblems(problems, 10)).to.deep.equal([]);
    expect(
      milestoneProblems(problems, "k-deleg").map((p) => p.field),
    ).to.deep.equal(["params.position_id"]);
  });
});
