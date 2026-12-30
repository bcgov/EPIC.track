import { trackClient } from "apiManager/clients";
import {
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

  getOptions: async (templateId: number): Promise<WorkTemplateOptions> =>
    toWorkTemplateOptions(
      await trackClient.get<TrackWorkTemplateOptionsDto>(
        `work-templates/${templateId}/options`,
      ),
    ),
};
