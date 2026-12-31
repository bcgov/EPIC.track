import { AppConfig } from "config";
import { workTemplatesApi } from "../workTemplatesApi";
import { WorkTemplateVersion } from "models/workTemplate";
import {
  checkFixture,
  draftFixture,
  optionsFixture,
  versionFixture,
} from "./fixtures";

const apiPath = new URL(AppConfig.apis.track.baseUrl, window.location.origin)
  .pathname;
const path = (suffix: string) => `${apiPath}${suffix}`;

// Matches WorkTemplateResponseSchema.
const trackTemplate = {
  id: 1,
  work_type_id: 1,
  ea_act_id: 3,
  ea_act_name: "EA Act (2018)",
  name: "Project Notification",
  versions: [
    {
      id: 20,
      work_template_id: 1,
      version: 1,
      status: "PUBLISHED",
      change_note: null,
      based_on_version_id: null,
      published_at: "2026-11-26T18:00:00+00:00",
      published_by: null,
    },
  ],
};

const asDto = (version: WorkTemplateVersion, legacyId: number | null) => ({
  ...version,
  phases: version.phases.map((phase) => ({
    ...phase,
    events: phase.events.map((event) => ({
      ...event,
      legacy_event_template_id: legacyId,
    })),
  })),
});

// Version 1's milestones still carry their legacy template id.
const trackVersion = asDto(versionFixture, 99);
const trackDraft = asDto(draftFixture, null);

describe("Track work templates api", () => {
  beforeEach(() => {
    cy.intercept({ method: "GET", pathname: path("work-templates") }, [
      trackTemplate,
    ]);
    cy.intercept(
      { method: "GET", pathname: path("work-templates/1/versions/2") },
      trackVersion,
    );
    cy.intercept(
      { method: "GET", pathname: path("work-templates/1/options") },
      optionsFixture,
    );
  });

  it("lists templates with their Act and versions", () => {
    cy.then(() => workTemplatesApi.list()).should("deep.equal", [
      {
        id: 1,
        name: "Project Notification",
        work_type_id: 1,
        ea_act_id: 3,
        ea_act_name: "EA Act (2018)",
        versions: [
          {
            id: 20,
            version: 1,
            status: "PUBLISHED",
            change_note: null,
            based_on_version_id: null,
            published_at: "2026-11-26T18:00:00+00:00",
            published_by: null,
          },
        ],
      },
    ]);
  });

  it("reads a version without the legacy template ids", () => {
    cy.then(() => workTemplatesApi.getVersion(1, 2)).should(
      "deep.equal",
      versionFixture,
    );
  });

  it("starts a draft", () => {
    cy.intercept(
      { method: "POST", pathname: path("work-templates/1/drafts") },
      { statusCode: 201, body: trackDraft },
    ).as("create");
    cy.then(() => workTemplatesApi.createDraft(1)).should(
      "deep.equal",
      draftFixture,
    );
    cy.wait("@create");
  });

  it("saves a draft's phases with when it was loaded", () => {
    const phases = draftFixture.phases.slice(1);
    cy.intercept(
      { method: "PUT", pathname: path("work-templates/1/versions/3") },
      trackDraft,
    ).as("save");
    cy.then(() => workTemplatesApi.saveDraft(draftFixture, phases)).should(
      "deep.equal",
      draftFixture,
    );
    cy.wait("@save").its("request.body").should("deep.equal", {
      updated_at: "2026-12-30T20:00:00.123456+00:00",
      phases,
    });
  });

  it("gives the server's reason when a save is refused", () => {
    cy.intercept(
      { method: "PUT", pathname: path("work-templates/1/versions/3") },
      {
        statusCode: 409,
        body: { message: "The draft changed since it was opened." },
      },
    );
    cy.then(() =>
      workTemplatesApi.saveDraft(draftFixture, draftFixture.phases).then(
        () => "saved",
        (error: Error) => error.message,
      ),
    ).should("equal", "The draft changed since it was opened.");
  });

  it("discards a draft", () => {
    cy.intercept(
      { method: "DELETE", pathname: path("work-templates/1/versions/3") },
      { statusCode: 204 },
    ).as("discard");
    cy.then(() => workTemplatesApi.discardDraft(1, 3));
    cy.wait("@discard");
  });

  it("checks a draft's unsaved phases from a start date", () => {
    const phases = draftFixture.phases.slice(1);
    cy.intercept(
      {
        method: "POST",
        pathname: path("work-templates/1/versions/3/check"),
      },
      checkFixture,
    ).as("check");
    cy.then(() =>
      workTemplatesApi.checkDraft(draftFixture, phases, "2027-03-01"),
    ).should("deep.equal", checkFixture);
    cy.wait("@check").its("request.body").should("deep.equal", {
      start_date: "2027-03-01",
      phases,
    });
  });

  it("reads a template's options", () => {
    cy.then(() => workTemplatesApi.getOptions(1)).should(
      "deep.equal",
      optionsFixture,
    );
  });
});
