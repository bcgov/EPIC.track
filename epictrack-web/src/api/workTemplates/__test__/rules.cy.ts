import { WorkTemplate, WorkTemplateVersionSummary } from "models/workTemplate";
import {
  anchorDescription,
  draftOf,
  effectKindLabel,
  effectParams,
  effectTargetName,
  latestPublished,
  roleLabel,
} from "../rules";
import { optionsFixture, versionFixture } from "./fixtures";

const summary = (
  version: number,
  status: WorkTemplateVersionSummary["status"],
): WorkTemplateVersionSummary => ({
  id: version,
  version,
  status,
  change_note: null,
  based_on_version_id: null,
  published_at: null,
  published_by: null,
});

const template = (versions: WorkTemplateVersionSummary[]): WorkTemplate => ({
  id: 1,
  name: "Project Notification",
  work_type_id: 1,
  ea_act_id: 3,
  ea_act_name: "EA Act (2018)",
  versions,
});

const milestone = (key: string) =>
  versionFixture.phases
    .flatMap((phase) => phase.events)
    .find((event) => event.key === key)!;

const effect = (kind: string) =>
  milestone("k-deleg").outcomes[0].effects.find((e) => e.kind === kind)!;

const kind = (name: string) =>
  optionsFixture.effect_kinds.find((k) => k.name === name)!;

describe("work template rules", () => {
  it("finds the latest published version and the draft", () => {
    const versions = [
      summary(1, "PUBLISHED"),
      summary(3, "DRAFT"),
      summary(2, "PUBLISHED"),
    ];
    expect(latestPublished(template(versions))?.version).to.equal(2);
    expect(draftOf(template(versions))?.version).to.equal(3);
    expect(latestPublished(template([summary(1, "DRAFT")]))).to.equal(
      undefined,
    );
    expect(draftOf(template([summary(1, "PUBLISHED")]))).to.equal(undefined);
  });

  it("says what a milestone is dated from", () => {
    expect(anchorDescription(milestone("k-start-1"), versionFixture)).to.equal(
      "On the phase's start",
    );
    expect(anchorDescription(milestone("k-deleg"), versionFixture)).to.equal(
      "5 days after the phase's start",
    );
    expect(anchorDescription(milestone("k-close"), versionFixture)).to.equal(
      "1 day before Comment Period's end",
    );
    expect(
      anchorDescription(
        { ...milestone("k-close"), anchor_key: "gone", offset_days: 1 },
        versionFixture,
      ),
    ).to.equal("1 day after a milestone that isn't in this version");
    expect(
      anchorDescription(
        { ...milestone("k-end-2"), offset_days: 56 },
        versionFixture,
      ),
    ).to.equal("On the phase's end");
    expect(
      anchorDescription(
        { ...milestone("k-start-1"), offset_days: 3 },
        versionFixture,
      ),
    ).to.equal("On the phase's start");
  });

  it("names an effect's target", () => {
    expect(effectTargetName(effect("SKIP_PHASES"), versionFixture)).to.equal(
      "Notification Decision",
    );
    expect(effectTargetName(effect("ADD_OCCURRENCE"), versionFixture)).to.equal(
      "Decision: Project Notification (Notification Review)",
    );
    expect(
      effectTargetName(
        { ...effect("SKIP_PHASES"), target_phase_code_id: 99 },
        versionFixture,
      ),
    ).to.equal("Not in this version");
    expect(effectTargetName(effect("SET_DECISION_MAKER"), versionFixture)).to.be
      .undefined;
  });

  it("labels an effect's params in its kind's order", () => {
    expect(
      effectParams(effect("ADD_OCCURRENCE"), kind("ADD_OCCURRENCE")),
    ).to.deep.equal([
      { label: "Offset days", value: "60" },
      { label: "Visibility", value: "Mandatory" },
      { label: "From phase start", value: "Yes" },
    ]);
    expect(
      effectParams(effect("SET_DECISION_MAKER"), kind("SET_DECISION_MAKER")),
    ).to.deep.equal([{ label: "Position", value: "CEAO" }]);
    expect(
      effectParams(
        { ...effect("SET_DECISION_MAKER"), params: { position_id: 7, x: 1 } },
        kind("SET_DECISION_MAKER"),
      ),
    ).to.deep.equal([
      { label: "Position", value: "7" },
      { label: "X", value: "1" },
    ]);
    expect(effectParams(effect("SET_DECISION_MAKER"), undefined)).to.deep.equal(
      [{ label: "Position", value: "3" }],
    );
    expect(
      effectParams(
        { ...effect("SET_DECISION_MAKER"), params: { position_id: null } },
        kind("SET_DECISION_MAKER"),
      ),
    ).to.deep.equal([{ label: "Position", value: "None" }]);
  });

  it("labels effect kinds and roles", () => {
    expect(effectKindLabel("SKIP_PHASES")).to.equal("Skip phases");
    expect(effectKindLabel("ADD_OCCURRENCE")).to.equal(
      "Add another occurrence",
    );
    expect(effectKindLabel("SET_COLOUR")).to.equal("Set colour");
    expect(roleLabel("TIME_LIMIT_EXTENSION")).to.equal("Time limit extension");
  });
});
