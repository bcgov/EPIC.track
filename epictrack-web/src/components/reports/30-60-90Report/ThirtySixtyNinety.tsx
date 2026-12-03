import { useCallback, useEffect, useState } from "react";
import { Container } from "@mui/system";
import {
  Alert,
  Box,
  Button,
  Grid,
  Skeleton,
  Stack,
  Typography,
} from "@mui/material";
import ReportService from "../../../services/reportService";
import {
  RESULT_STATUS,
  REPORT_TYPE,
  DISPLAY_DATE_FORMAT,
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
import { Palette } from "styles/theme";
import WorkCard, { StalenessDot } from "./WorkCard";
import { ReportGroup, StalenessThresholds, sectionRange } from "./reportItem";

interface Period {
  [key: string]: ReportGroup[];
}

interface ReportData {
  data: Period;
}

const LEGEND: [StalenessEnum, string][] = [
  [StalenessEnum.GOOD, "Updated recently"],
  [StalenessEnum.WARN, "Update due soon"],
  [StalenessEnum.CRITICAL, "Update overdue or missing"],
];

export default function ThirtySixtyNinety() {
  const [includeFirstPhase, setIncludeFirstPhase] = useState<boolean>(false);
  const [reports, setReports] = useState<Period>();
  const [showReportDateBanner, setShowReportDateBanner] =
    useState<boolean>(false);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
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

  const toggleWork = useCallback((workKey: string) => {
    setExpanded((keys) => {
      const next = new Set(keys);
      if (next.has(workKey)) {
        next.delete(workKey);
      } else {
        next.add(workKey);
      }
      return next;
    });
  }, []);

  const expandAll = () =>
    setExpanded(
      new Set(
        Object.values(reports ?? {}).reduce<string[]>(
          (keys, groups) => keys.concat(groups.map((g) => String(g.group))),
          [],
        ),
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
            <Stack
              direction="row"
              alignItems="center"
              flexWrap="wrap"
              gap={2}
              sx={{ mb: 1 }}
            >
              <Typography fontWeight="bold">
                Report for{" "}
                {shownDate &&
                  dateUtils.formatDate(shownDate, DISPLAY_DATE_FORMAT)}
              </Typography>
              {LEGEND.map(([staleness, label]) => (
                <Stack
                  key={staleness}
                  direction="row"
                  spacing={1}
                  alignItems="center"
                >
                  <StalenessDot staleness={staleness} />
                  <Typography variant="body2" color="text.secondary">
                    {label}
                  </Typography>
                </Stack>
              ))}
              <Box sx={{ ml: "auto" }}>
                <Button size="small" onClick={expandAll}>
                  Expand all
                </Button>
                <Button size="small" onClick={() => setExpanded(new Set())}>
                  Collapse all
                </Button>
              </Box>
            </Stack>
            {Object.keys(reports).map((section) => {
              const groups = reports[section];
              return (
                <Box
                  key={section}
                  component="section"
                  aria-labelledby={`${section}-day-heading`}
                  sx={{ mt: 4 }}
                >
                  <Stack
                    direction="row"
                    alignItems="baseline"
                    spacing={2}
                    sx={{
                      pb: 1,
                      mb: 1.5,
                      borderBottom: `2px solid ${Palette.neutral.bg.dark}`,
                    }}
                  >
                    <Typography
                      id={`${section}-day-heading`}
                      component="h2"
                      variant="h6"
                      fontWeight="bold"
                    >
                      {section} days
                    </Typography>
                    <Typography color="text.secondary">
                      {sectionRange(section, shownDate)}
                    </Typography>
                    <Typography
                      color="text.secondary"
                      fontWeight="bold"
                      sx={{ ml: "auto" }}
                    >
                      {groups.length} {groups.length === 1 ? "work" : "works"}
                    </Typography>
                  </Stack>
                  {groups.length === 0 && (
                    <Typography color="text.secondary">
                      No works in this period
                    </Typography>
                  )}
                  {groups.map((group) => {
                    const workKey = String(group.group);
                    const item = group.items[0];
                    return (
                      <WorkCard
                        key={workKey}
                        workKey={workKey}
                        item={item}
                        reportDate={shownDate}
                        expanded={expanded.has(workKey)}
                        onToggle={toggleWork}
                        issueThresholds={issueThresholds}
                      />
                    );
                  })}
                </Box>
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
