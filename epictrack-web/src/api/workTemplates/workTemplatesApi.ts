import { trackClient } from "apiManager/clients";
import {
  TemplatePhase,
  WorkTemplate,
  WorkTemplateOptions,
  WorkTemplateVersion,
} from "models/workTemplate";
import {
  TrackWorkTemplateDto,
  TrackWorkTemplateOptionsDto,
  TrackWorkTemplateVersionDto,
} from "./dto";
import {
  toWorkTemplate,
  toWorkTemplateOptions,
  toWorkTemplateVersion,
} from "./mapper";

/** A plain object so Cypress can stub its methods. */
export const workTemplatesApi = {
  list: async (): Promise<WorkTemplate[]> =>
    (await trackClient.get<TrackWorkTemplateDto[]>("work-templates")).map(
      toWorkTemplate,
    ),

  getVersion: async (
    templateId: number,
    version: number,
  ): Promise<WorkTemplateVersion> =>
    toWorkTemplateVersion(
      await trackClient.get<TrackWorkTemplateVersionDto>(
        `work-templates/${templateId}/versions/${version}`,
      ),
    ),

  /** A copy of the latest published version, as the next version. */
  createDraft: async (templateId: number): Promise<WorkTemplateVersion> =>
    toWorkTemplateVersion(
      await trackClient.post<TrackWorkTemplateVersionDto>(
        `work-templates/${templateId}/drafts`,
      ),
    ),

  /** Saves it with its problems, unless it changed since `draft` was loaded. */
  saveDraft: async (
    draft: WorkTemplateVersion,
    phases: TemplatePhase[],
  ): Promise<WorkTemplateVersion> =>
    toWorkTemplateVersion(
      await trackClient.put<TrackWorkTemplateVersionDto>(
        `work-templates/${draft.work_template_id}/versions/${draft.version}`,
        { updated_at: draft.updated_at, phases },
      ),
    ),

  discardDraft: async (templateId: number, version: number): Promise<void> => {
    await trackClient.delete(
      `work-templates/${templateId}/versions/${version}`,
    );
  },

  getOptions: async (templateId: number): Promise<WorkTemplateOptions> =>
    toWorkTemplateOptions(
      await trackClient.get<TrackWorkTemplateOptionsDto>(
        `work-templates/${templateId}/options`,
      ),
    ),
};
