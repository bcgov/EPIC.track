import { useCallback, useEffect, useState } from "react";
import { Container } from "@mui/system";
import { Alert, Grid, Skeleton } from "@mui/material";
import ReportService from "../../../services/reportService";
import {
  RESULT_STATUS,
  REPORT_TYPE,
  StalenessEnum,
  REPORT_STALENESS_THRESHOLD,
  COMMON_ERROR_MESSAGE,
} from "../../../constants/application-constant";
import { dateUtils } from "../../../utils";
import ReportHeader from "../shared/report-header/ReportHeader";
import { ETReportContainer } from "../../shared";
import stalenessSettingsService from "services/stalenessSettingsService";
import { StalenessSettings } from "models/settings";
import { showNotification } from "components/shared/notificationProvider";
import {
  ReportSection,
  ReportToolbar,
} from "../shared/report-card/reportLayout";
import useExpanded from "../shared/report-card/useExpanded";
import WorkCard from "./WorkCard";
import { ReportGroup, StalenessThresholds, sectionRange } from "./reportItem";

interface Period {
  [key: string]: ReportGroup[];
}

interface ReportData {
  data: Period;
}

export default function ThirtySixtyNinety() {
  const [includeFirstPhase, setIncludeFirstPhase] = useState<boolean>(false);
  const [reports, setReports] = useState<Period>();
  const [showReportDateBanner, setShowReportDateBanner] =
    useState<boolean>(false);
  const { expanded, toggle, expandAll, collapseAll } = useExpanded();
  const [issueStalenessSettings, setIssueStalenessSettings] =
    useState<StalenessSettings>();
  // Today, so a report for today needs only Generate
  const [reportDate, setReportDate] = useState<string>(() =>
    dateUtils.formatDate(new Date().toISOString()),
  );
  // The date of the report on screen, which the picker can move away from
  const [shownDate, setShownDate] = useState<string>();
  const [resultStatus, setResultStatus] = useState<string>();

  useEffect(() => {
    const diff = dateUtils.diff(
      reportDate || "",
      new Date(2019, 11, 19).toISOString(),
      "days",
    );
    setShowReportDateBanner(diff < 0 && !Number.isNaN(diff));
  }, [reportDate]);

  useEffect(() => {
    const fetchStalenessSettings = async () => {
      try {
        const statusStalenessSetting =
          await stalenessSettingsService.getIssueStaleness();
        setIssueStalenessSettings(statusStalenessSetting.data);
      } catch (error) {
        console.warn("Could not load issue staleness settings");
      }
    };

    fetchStalenessSettings();
  }, []);

  const issueThresholds: StalenessThresholds = {
    warning:
      issueStalenessSettings?.warning_length ||
      REPORT_STALENESS_THRESHOLD[REPORT_TYPE.REPORT_30_60_90][
        StalenessEnum.WARN
      ],
    stale:
      issueStalenessSettings?.staleness_length ||
      REPORT_STALENESS_THRESHOLD[REPORT_TYPE.REPORT_30_60_90][
        StalenessEnum.CRITICAL
      ],
  };

  const fetchReportData = useCallback(async () => {
    setResultStatus(RESULT_STATUS.LOADING);
    try {
      const reportData = await ReportService.fetchReportData(
        REPORT_TYPE.REPORT_30_60_90,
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
  }, [includeFirstPhase, reportDate]);

  const downloadPDFReport = useCallback(async () => {
    try {
      const binaryResponse = await ReportService.downloadPDF(
        REPORT_TYPE.REPORT_30_60_90,
        {
          report_date: reportDate,
          first_phase: includeFirstPhase,
        },
      );
      const url = window.URL.createObjectURL(
        new Blob([(binaryResponse as any).data]),
      );
      const link = document.createElement("a");
      link.href = url;
      // The name the API gives the file
      link.download = `30-60-90_${(reportDate ?? "").replace(/-/g, "_")}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => window.URL.revokeObjectURL(url));
    } catch {
      showNotification(COMMON_ERROR_MESSAGE, { type: "error" });
    }
  }, [includeFirstPhase, reportDate]);

  const expandEveryWork = () =>
    expandAll(
      Object.values(reports ?? {}).reduce<string[]>(
        (keys, groups) => keys.concat(groups.map((g) => String(g.group))),
        [],
      ),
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
          fetchReportData={fetchReportData}
          downloadPDFReport={downloadPDFReport}
          setIncludeFirstPhase={setIncludeFirstPhase}
          includeFirstPhase={includeFirstPhase}
          showReportDateBanner={showReportDateBanner}
          loading={resultStatus === RESULT_STATUS.LOADING}
        />
      </Grid>
      {/* Lined up with the header's padding */}
      <Grid item sm={12} sx={{ px: "2.5rem" }}>
        {resultStatus === RESULT_STATUS.LOADED && reports && (
          <>
            <ReportToolbar
              shownDate={shownDate}
              onExpandAll={expandEveryWork}
              onCollapseAll={collapseAll}
            />
            {Object.keys(reports).map((section) => {
              const groups = reports[section];
              return (
                <ReportSection
                  key={section}
                  headingId={`${section}-day-heading`}
                  title={`${section} days`}
                  subtitle={sectionRange(section, shownDate)}
                  count={groups.length}
                  emptyText="No works in this period"
                >
                  {groups.map((group) => {
                    const workKey = String(group.group);
                    return (
                      <WorkCard
                        key={workKey}
                        workKey={workKey}
                        item={group.items[0]}
                        reportDate={shownDate}
                        expanded={expanded.has(workKey)}
                        onToggle={toggle}
                        issueThresholds={issueThresholds}
                      />
                    );
                  })}
                </ReportSection>
              );
            })}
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
