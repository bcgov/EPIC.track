import { AppConfig } from "config";
import { workTemplatesApi } from "../workTemplatesApi";
import { optionsFixture, versionFixture } from "./fixtures";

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

// Version 1's milestones still carry their legacy template id.
const trackVersion = {
  ...versionFixture,
  phases: versionFixture.phases.map((phase) => ({
    ...phase,
    events: phase.events.map((event) => ({
      ...event,
      legacy_event_template_id: 99,
    })),
  })),
};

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

  it("reads a template's options", () => {
    cy.then(() => workTemplatesApi.getOptions(1)).should(
      "deep.equal",
      optionsFixture,
    );
  });
});
