import { useCallback, useEffect, useState } from "react";
import { Container } from "@mui/system";
import {
  Alert,
  Autocomplete,
  Grid,
  Skeleton,
  TextField,
  Typography,
} from "@mui/material";
import ReportService from "../../../services/reportService";
import {
  RESULT_STATUS,
  REPORT_TYPE,
  COMMON_ERROR_MESSAGE,
} from "../../../constants/application-constant";
import { dateUtils } from "../../../utils";
import ReportHeader from "../shared/report-header/ReportHeader";
import { ETReportContainer } from "../../shared";
import { showNotification } from "components/shared/notificationProvider";
import {
  ReportSection,
  ReportToolbar,
} from "../shared/report-card/reportLayout";
import useExpanded from "../shared/report-card/useExpanded";
import ReferralCard from "./ReferralCard";
import { ReferralGroup } from "./referralItem";

interface ReportData {
  data: ReferralGroup[];
}

const NO_RECORDS_MESSAGE = "No records to download";

/** An id for a group's heading, made from its name. */
const headingId = (group: string) =>
  `${group.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-heading`;

export default function AnticipatedEAOSchedule() {
  const [includeFirstPhase, setIncludeFirstPhase] = useState<boolean>(false);
  const [reports, setReports] = useState<ReferralGroup[]>([]);
  const [showReportDateBanner, setShowReportDateBanner] =
    useState<boolean>(false);
  // Today, so a report for today needs only Generate
  const [reportDate, setReportDate] = useState<string>(() =>
    dateUtils.formatDate(new Date().toISOString()),
  );
  // The date of the report on screen, which the picker can move away from
  const [shownDate, setShownDate] = useState<string>();
  const [resultStatus, setResultStatus] = useState<string>();
  const [hiddenTypes, setHiddenTypes] = useState<string[]>([]);
  const { expanded, toggle, expandAll, collapseAll } = useExpanded();

  useEffect(() => {
    const diff = dateUtils.diff(
      reportDate || "",
      new Date(2019, 11, 19).toISOString(),
      "days",
    );
    setShowReportDateBanner(diff < 0 && !Number.isNaN(diff));
  }, [reportDate]);

  const fetchReportData = useCallback(async () => {
    setResultStatus(RESULT_STATUS.LOADING);
    try {
      const reportData = await ReportService.fetchReportData(
        REPORT_TYPE.EA_REFERRAL,
        {
          report_date: reportDate,
          first_phase: includeFirstPhase,
        },
      );
      if (reportData.status === 204) {
        setResultStatus(RESULT_STATUS.NO_RECORD);
        return;
      }
      setReports((reportData.data as ReportData).data);
      setShownDate(reportDate);
      setResultStatus(RESULT_STATUS.LOADED);
    } catch {
      setResultStatus(RESULT_STATUS.ERROR);
    }
  }, [reportDate, includeFirstPhase]);

  const downloadPDFReport = useCallback(async () => {
    try {
      const binaryResponse = await ReportService.downloadPDF(
        REPORT_TYPE.EA_REFERRAL,
        {
          report_date: reportDate,
          // The API leaves the hidden types out of the PDF
          filters: hiddenTypes.length > 0 ? { exclude: hiddenTypes } : {},
          first_phase: includeFirstPhase,
        },
      );
      if (binaryResponse.status === 204) {
        showNotification(NO_RECORDS_MESSAGE, { type: "warning" });
        return;
      }
      const url = window.URL.createObjectURL(
        new Blob([(binaryResponse as any).data]),
      );
      const link = document.createElement("a");
      link.href = url;
      // The name the API gives the file
      link.download = `Anticipated EA Referral Schedule_${(
        reportDate ?? ""
      ).replace(/-/g, "_")}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => window.URL.revokeObjectURL(url));
    } catch {
      showNotification(COMMON_ERROR_MESSAGE, { type: "error" });
    }
  }, [includeFirstPhase, reportDate, hiddenTypes]);

  // Hidden types stay choosable on a report without them, so the picker never holds a value it can't show
  const typeOptions = Array.from(
    new Set([...reports.map((report) => report.group), ...hiddenTypes]),
  );
  const shownGroups = reports.filter(
    (report) => !hiddenTypes.includes(report.group),
  );

  return (
    <ETReportContainer
      direction="row"
      justifyContent="flex-start"
      alignItems="flex-start"
      container
      rowSpacing={3}
    >
      <Grid item sm={12}>
        <ReportHeader
          reportDate={reportDate}
          setReportDate={setReportDate}
          setIncludeFirstPhase={setIncludeFirstPhase}
          includeFirstPhase={includeFirstPhase}
          fetchReportData={fetchReportData}
          downloadPDFReport={downloadPDFReport}
          showReportDateBanner={showReportDateBanner}
          loading={resultStatus === RESULT_STATUS.LOADING}
        />
      </Grid>
      {/* Lined up with the header's padding */}
      <Grid item sm={12} sx={{ px: "2.5rem" }}>
        {resultStatus === RESULT_STATUS.LOADED && (
          <>
            <ReportToolbar
              shownDate={shownDate}
              onExpandAll={() =>
                expandAll(
                  shownGroups.flatMap((group) =>
                    group.items.map((item) => String(item.work_id)),
                  ),
                )
              }
              onCollapseAll={collapseAll}
            >
              <Autocomplete
                multiple
                size="small"
                limitTags={2}
                options={typeOptions}
                value={hiddenTypes}
                onChange={(_event, value) => setHiddenTypes(value)}
                sx={{ minWidth: 280 }}
                renderInput={(params) => (
                  <TextField {...params} label="Hide types" />
                )}
              />
            </ReportToolbar>
            {/* The PDF's note under its title */}
            <Typography variant="body2" color="text.secondary">
              *Anticipated decision dates subject to change
            </Typography>
            {shownGroups.length === 0 && (
              <Typography color="text.secondary" sx={{ mt: 4 }}>
                Every type is hidden
              </Typography>
            )}
            {shownGroups.map((group) => (
              <ReportSection
                key={group.group}
                headingId={headingId(group.group)}
                title={group.group}
                count={group.items.length}
              >
                {group.items.map((item) => {
                  const cardKey = String(item.work_id);
                  return (
                    <ReferralCard
                      key={cardKey}
                      cardKey={cardKey}
                      item={item}
                      reportDate={shownDate}
                      expanded={expanded.has(cardKey)}
                      onToggle={toggle}
                    />
                  );
                })}
              </ReportSection>
            ))}
          </>
        )}

        {resultStatus === RESULT_STATUS.NO_RECORD && (
          <Container>
            <Alert severity="warning">No Records Found</Alert>
          </Container>
        )}
        {resultStatus === RESULT_STATUS.ERROR && (
          <Container>
            <Alert severity="error">
              Error occured during processing. Please try again after some time.
            </Alert>
          </Container>
        )}
        {resultStatus === RESULT_STATUS.LOADING && (
          <>
            <Skeleton />
            <Skeleton animation="wave" />
            <Skeleton animation={false} />
          </>
        )}
      </Grid>
    </ETReportContainer>
  );
}
