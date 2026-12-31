import { describeChange, problemsLine, undatedLine } from "../check";
import { TemplateChange } from "models/workTemplate";
import { optionsFixture } from "./fixtures";

const change = (overrides: Partial<TemplateChange>): TemplateChange => ({
  action: "CHANGED",
  item: "PHASE",
  label: "Notification Review",
  phase_code_id: 11,
  event_key: null,
  outcome_index: null,
  effect_index: null,
  moved: false,
  fields: [],
  ...overrides,
});

const describe_ = (overrides: Partial<TemplateChange>) =>
  describeChange(change(overrides), optionsFixture);

describe("A change from the base version", () => {
  it("names what was added or removed", () => {
    expect(describe_({ action: "ADDED", label: "Interregnum" })).to.deep.equal({
      title: "Added phase Interregnum",
      details: [],
    });
    expect(
      describe_({
        action: "REMOVED",
        item: "MILESTONE",
        label: "Review / Site visit",
      }),
    ).to.deep.equal({
      title: "Removed milestone Review / Site visit",
      details: [],
    });
    expect(
      describe_({
        action: "ADDED",
        item: "EFFECT",
        label: "Review / Decision / Approved, effect 3",
      }).title,
    ).to.equal("Added Review / Decision / Approved, effect 3");
  });

  it("says a move, alone or with changed settings", () => {
    expect(
      describe_({
        item: "OUTCOME",
        label: "Review / Decision / Refused",
        moved: true,
      }),
    ).to.deep.equal({
      title: "Moved outcome Review / Decision / Refused",
      details: [],
    });
    expect(
      describe_({
        moved: true,
        fields: [{ field: "number_of_days", old: 60, new: 56 }],
      }),
    ).to.deep.equal({
      title: "Changed phase Notification Review",
      details: ["Moved", "Time limit (days): 60 → 56"],
    });
  });

  it("labels a phase's settings as the forms do", () => {
    expect(
      describe_({
        fields: [
          { field: "day_basis", old: "ZERO", new: "ONE" },
          { field: "is_intake", old: false, new: true },
          {
            field: "start_usually_set_by",
            old: "PREVIOUS_END",
            new: "OWN_START",
          },
          { field: "time_limit_kind", old: "FREE", new: "LEGISLATED" },
        ],
      }).details,
    ).to.deep.equal([
      "Counts from: Day Zero → Day One",
      "Intake phase: No → Yes",
      "Start usually set by: The previous phase's end → Its own start",
      "Time limit kind: Free → Legislated",
    ]);
  });

  it("labels a milestone's settings, with names for its lookups", () => {
    expect(
      describe_({
        item: "MILESTONE",
        label: "Review / Comment Period",
        fields: [
          { field: "phase", old: "Intake", new: "Review" },
          { field: "event_type_id", old: 1, new: 2 },
          { field: "role", old: null, new: "TIME_LIMIT_EXTENSION" },
          { field: "anchor_key", old: "Start", new: null },
          { field: "number_of_days", old: 30, new: 31 },
        ],
      }).details,
    ).to.deep.equal([
      "Phase: Intake → Review",
      "Type: Milestone → Decision",
      "Role: None → Time limit extension",
      "Dated from: Start → The phase's start",
      "Number of days: 30 → 31",
    ]);
  });

  it("labels an effect's kind, target and params", () => {
    expect(
      describe_({
        item: "EFFECT",
        label: "Review / Decision / Approved, effect 1",
        fields: [
          { field: "kind", old: "END_PHASE_HERE", new: "SET_DECISION_MAKER" },
          { field: "target_phase_code_id", old: "Review", new: null },
          { field: "params.position_id", old: null, new: 3 },
          { field: "params.from_phase_start", old: true, new: null },
        ],
      }),
    ).to.deep.equal({
      title: "Changed Review / Decision / Approved, effect 1",
      details: [
        "Kind: End the phase here → Set the decision maker",
        "Target: Review → None",
        "Position: None → CEAO",
        "From phase start: Yes → None",
      ],
    });
  });
});

describe("The line under the planned dates", () => {
  it("counts the milestones a new work leaves undated", () => {
    expect(undatedLine(1)).to.equal(
      "1 more milestone isn't dated until it's added.",
    );
    expect(undatedLine(3)).to.equal(
      "3 more milestones aren't dated until they're added.",
    );
  });
});

describe("The problems line", () => {
  it("says which problems show, once they may be out of date", () => {
    expect(problemsLine(0, "save", false)).to.equal("No problems");
    expect(problemsLine(2, "check", false)).to.equal("2 problems");
    expect(problemsLine(1, "save", true)).to.equal(
      "1 problem as of the last save. Check the draft to update them.",
    );
    expect(problemsLine(0, "check", true)).to.equal(
      "No problems as of the last check. Check the draft to update them.",
    );
  });
});
