import React from "react";
import { useNavigate } from "react-router-dom";
import { MRT_ColumnDef } from "material-react-table";
import { Button, Grid } from "@mui/material";
import dayjs from "dayjs";
import { workTemplatesApi, draftOf, latestPublished } from "api/workTemplates";
import { WorkTemplateVersionSummary } from "models/workTemplate";
import MasterTrackTable from "components/shared/MasterTrackTable";
import { searchFilter } from "components/shared/MasterTrackTable/filters";
import { ETGridTitle, ETPageContainer } from "components/shared";
import { showNotification } from "components/shared/notificationProvider";
import { isApiError } from "apiManager/apiError";
import { DISPLAY_DATE_FORMAT } from "constants/application-constant";

interface TemplateRow {
  id: number;
  name: string;
  ea_act_name: string;
  published?: WorkTemplateVersionSummary;
  draft?: WorkTemplateVersionSummary;
}

export const versionPath = (templateId: number, version: number) =>
  `/admin/work-templates/${templateId}/versions/${version}`;

const publishedText = (version?: WorkTemplateVersionSummary) => {
  if (!version) return "None";
  const date = version.published_at
    ? `, ${dayjs(version.published_at).format(DISPLAY_DATE_FORMAT)}`
    : "";
  return `Version ${version.version}${date}`;
};

const WorkTemplateList = () => {
  const [rows, setRows] = React.useState<TemplateRow[]>([]);
  const [loading, setLoading] = React.useState(true);
  const navigate = useNavigate();

  const startDraft = React.useCallback(
    (templateId: number) =>
      workTemplatesApi
        .createDraft(templateId)
        .then((draft) => navigate(versionPath(templateId, draft.version)))
        .catch((error) =>
          showNotification(
            isApiError(error) ? error.message : "Could not start a draft",
            { type: "error" },
          ),
        ),
    [navigate],
  );

  React.useEffect(() => {
    workTemplatesApi
      .list()
      .then((templates) =>
        setRows(
          templates.map((template) => ({
            id: template.id,
            name: template.name,
            ea_act_name: template.ea_act_name,
            published: latestPublished(template),
            draft: draftOf(template),
          })),
        ),
      )
      .catch(() =>
        showNotification("Could not load the work templates", {
          type: "error",
        }),
      )
      .finally(() => setLoading(false));
  }, []);

  const columns = React.useMemo<MRT_ColumnDef<TemplateRow>[]>(
    () => [
      {
        accessorKey: "name",
        header: "Work Type",
        sortingFn: "sortFn",
        filterFn: searchFilter,
        Cell: ({ row, renderedCellValue }) =>
          row.original.published ? (
            <ETGridTitle
              to={versionPath(row.original.id, row.original.published.version)}
            >
              {renderedCellValue}
            </ETGridTitle>
          ) : (
            renderedCellValue
          ),
      },
      {
        accessorKey: "ea_act_name",
        header: "EA Act",
        filterFn: searchFilter,
      },
      {
        id: "published",
        header: "Published Version",
        accessorFn: (row) => publishedText(row.published),
        enableColumnFilter: false,
      },
      {
        id: "draft",
        header: "Draft",
        accessorFn: (row) =>
          row.draft ? `Version ${row.draft.version}` : "None",
        enableColumnFilter: false,
        Cell: ({ row, renderedCellValue }) => {
          if (row.original.draft) {
            return (
              <ETGridTitle
                to={versionPath(row.original.id, row.original.draft.version)}
              >
                {renderedCellValue}
              </ETGridTitle>
            );
          }
          // A draft starts as a copy of the latest published version.
          if (!row.original.published) return renderedCellValue;
          return (
            <Button size="small" onClick={() => startDraft(row.original.id)}>
              Start a draft
            </Button>
          );
        },
      },
    ],
    [startDraft],
  );

  return (
    <ETPageContainer direction="row" container columnSpacing={2} rowSpacing={3}>
      <Grid item xs={12}>
        <MasterTrackTable
          columns={columns}
          data={rows}
          initialState={{ sorting: [{ id: "name", desc: false }] }}
          state={{ isLoading: loading, showGlobalFilter: true }}
        />
      </Grid>
    </ETPageContainer>
  );
};

export default WorkTemplateList;
