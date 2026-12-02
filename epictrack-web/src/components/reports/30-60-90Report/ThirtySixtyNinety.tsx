import { FC, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Container } from "@mui/system";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Box,
  Chip,
  Divider,
  Grid,
  Skeleton,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableRow,
  Tabs,
  Typography,
} from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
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
import Icons from "../../icons";
import { IconProps } from "../../icons/type";
import ReportHeader from "../shared/report-header/ReportHeader";
import { ETReportContainer } from "../../shared";
import { staleLevel } from "utils/uiUtils";
import { WorkIssue } from "models/Issue";
import stalenessSettingsService from "services/stalenessSettingsService";
import { StalenessSettings } from "models/settings";
import { showNotification } from "components/shared/notificationProvider";

interface Group {
  group: string;
  items: any[];
}

interface Period {
  [key: string]: Group[];
}

interface ReportData {
  data: Period;
}

const IndicatorIcon: FC<IconProps> = Icons["IndicatorIcon"];

// The API's EventTypeEnum.REFERRAL
const REFERRAL_EVENT_TYPE_ID = 5;
const DATE_SOURCES: Record<string, string> = {
  decision_referral: "Decision",
  work_issue: "Issue",
  pcp: "Comment Period",
  other: "Milestone",
};

/** The main item's date label, worded as the PDF words it. */
const dateLabel = (item: any) => {
  const source =
    item.event_type_id === REFERRAL_EVENT_TYPE_ID
      ? "Referral"
      : (DATE_SOURCES[item.event_type] ?? "Milestone");
  return `${source} Date`;
};

/** The date of an issue's latest approved update; an issue with none has no posted_date. */
const approvedUpdateDate = (issue: any): string | undefined =>
  issue.latest_update?.posted_date;

const tabProps = (workKey: string, index: number) => ({
  id: `${workKey}-tab-${index}`,
  "aria-controls": `${workKey}-tabpanel-${index}`,
});

interface TabPanelProps {
  children?: ReactNode;
  workKey: string;
  index: number;
  value: number;
}

function TabPanel({ children, workKey, index, value }: TabPanelProps) {
  return (
    <div
      role="tabpanel"
      hidden={value !== index}
      id={`${workKey}-tabpanel-${index}`}
      aria-labelledby={`${workKey}-tab-${index}`}
    >
      {value === index && (
        <Box sx={{ p: 3 }}>
          <Typography component="div">{children}</Typography>
        </Box>
      )}
    </div>
  );
}

export default function ThirtySixtyNinety() {
  const [includeFirstPhase, setIncludeFirstPhase] = useState<boolean>(false);
  const [reports, setReports] = useState<Period>();
  const [showReportDateBanner, setShowReportDateBanner] =
    useState<boolean>(false);
  const [selectedTabs, setSelectedTabs] = useState<Record<string, number>>({});
  const [issueStalenessSettings, setIssueStalenessSettings] =
    useState<StalenessSettings>();
  const [reportDate, setReportDate] = useState<string>();
  const [resultStatus, setResultStatus] = useState<string>();
  const latestRequest = useRef(0);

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

  const issueStalenessLevel = useCallback(
    (workIssue: any) => {
      const stalenessThreshold =
        issueStalenessSettings?.staleness_length ||
        REPORT_STALENESS_THRESHOLD[REPORT_TYPE.REPORT_30_60_90][
          StalenessEnum.CRITICAL
        ];
      const warningThreshold =
        issueStalenessSettings?.warning_length ||
        REPORT_STALENESS_THRESHOLD[REPORT_TYPE.REPORT_30_60_90][
          StalenessEnum.WARN
        ];

      if (
        workIssue.is_resolved &&
        dateUtils.diff(
          reportDate || "",
          workIssue.expected_resolution_date,
          "days",
        ) > 0
      ) {
        return StalenessEnum.RESOLVED;
      }
      const updateDate = approvedUpdateDate(workIssue);
      if (!updateDate) {
        // Like a work with no approved status
        return StalenessEnum.CRITICAL;
      }
      const diffDays = dateUtils.diff(reportDate || "", updateDate, "days");
      if (diffDays > stalenessThreshold) {
        return StalenessEnum.CRITICAL;
      } else if (diffDays > warningThreshold) {
        return StalenessEnum.WARN;
      }
      return StalenessEnum.GOOD;
    },
    [issueStalenessSettings, reportDate],
  );

  const isIssueStaleIndicatorRequired = (reportItem: any) => {
    return (reportItem["work_issues"] ?? []).some((workIssue: any) =>
      [StalenessEnum.CRITICAL, StalenessEnum.WARN].includes(
        issueStalenessLevel(workIssue),
      ),
    );
  };

  const fetchReportData = useCallback(async () => {
    const request = ++latestRequest.current;
    setResultStatus(RESULT_STATUS.LOADING);
    try {
      const reportData = await ReportService.fetchReportData(
        REPORT_TYPE.REPORT_30_60_90,
        {
          report_date: reportDate,
          first_phase: includeFirstPhase,
        },
      );
      // A newer request has started; its result wins
      if (request !== latestRequest.current) return;
      if (reportData.status === 204) {
        setResultStatus(RESULT_STATUS.NO_RECORD);
        return;
      }
      setReports((reportData.data as ReportData).data);
      setResultStatus(RESULT_STATUS.LOADED);
    } catch {
      if (request === latestRequest.current) {
        setResultStatus(RESULT_STATUS.ERROR);
      }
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

  const overallStalenessLevel = (
    status_staleness: string,
    work_issues: WorkIssue[],
  ) => {
    const issuesStaleness = new Set(
      work_issues
        .filter((issue) => issue.is_active && !issue.is_resolved)
        .map((issue: WorkIssue) => issueStalenessLevel(issue)),
    );

    if (
      status_staleness === StalenessEnum.CRITICAL ||
      issuesStaleness.has(StalenessEnum.CRITICAL)
    ) {
      return StalenessEnum.CRITICAL;
    } else if (
      status_staleness === StalenessEnum.WARN ||
      issuesStaleness.has(StalenessEnum.WARN)
    ) {
      return StalenessEnum.WARN;
    } else if (
      status_staleness === StalenessEnum.GOOD ||
      issuesStaleness.has(StalenessEnum.GOOD)
    ) {
      return StalenessEnum.GOOD;
    }
    return StalenessEnum.CRITICAL;
  };

  return (
    <ETReportContainer
      direction="row"
      justifyContent="flex-start"
      alignItems="flex-start"
      container
      columnSpacing={2}
      rowSpacing={3}
    >
      <Grid item sm={12}>
        <ReportHeader
          setReportDate={setReportDate}
          fetchReportData={fetchReportData}
          downloadPDFReport={downloadPDFReport}
          setIncludeFirstPhase={setIncludeFirstPhase}
          includeFirstPhase={includeFirstPhase}
          showReportDateBanner={showReportDateBanner}
          loading={resultStatus === RESULT_STATUS.LOADING}
        />
      </Grid>
      <Grid item sm={12}>
        {resultStatus === RESULT_STATUS.LOADED &&
          reports &&
          Object.keys(reports).map((key) => {
            return (
              <Accordion key={key} sx={{ mt: "15px" }} expanded>
                <AccordionSummary
                  aria-label={`${key}-day-section`}
                  expandIcon={<ExpandMoreIcon />}
                >
                  <Typography>{key}</Typography>
                </AccordionSummary>
                <AccordionDetails>
                  {/* Iterate over groups within the period */}
                  {reports[key].map((group) => {
                    const item = group.items[0];
                    const workKey = String(group.group);
                    const selectedTab = selectedTabs[workKey] ?? 0;
                    const workIssues: any[] = item["work_issues"] ?? [];
                    return (
                      <Accordion key={workKey}>
                        <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                          <Typography component="div">
                            <Chip
                              style={{
                                marginRight: "0.5rem",
                                borderRadius: "4px",
                                fontSize: "12px",
                                width: "100px",
                                ...staleLevel(
                                  overallStalenessLevel(
                                    item["status_staleness"],
                                    workIssues,
                                  ),
                                ),
                              }}
                              label={
                                <>
                                  <b>
                                    {item["oldest_update"] && reportDate
                                      ? dateUtils
                                          .diff(
                                            reportDate,
                                            item["oldest_update"],
                                            "days",
                                          )
                                          .toString()
                                          .concat(" days ago")
                                      : "Needs Status"}
                                  </b>
                                </>
                              }
                            />
                            {item["project_name"]} - {item["event_title"]}:{" "}
                            {dateUtils.formatDate(
                              item["event_date"],
                              DISPLAY_DATE_FORMAT,
                            )}
                          </Typography>
                        </AccordionSummary>
                        <AccordionDetails>
                          <Tabs
                            onChange={(_, tab: number) =>
                              setSelectedTabs((tabs) => ({
                                ...tabs,
                                [workKey]: tab,
                              }))
                            }
                            value={selectedTab}
                          >
                            <Tab label="Basic" {...tabProps(workKey, 0)} />
                            <Tab
                              label="Work Short Description"
                              {...tabProps(workKey, 1)}
                            />
                            <Tab
                              sx={{
                                display: "flex",
                                flexDirection: "row",
                                gap: "0.5rem",
                              }}
                              label={
                                <>
                                  Status
                                  {item["status_staleness"] ===
                                    StalenessEnum.CRITICAL && <IndicatorIcon />}
                                </>
                              }
                              {...tabProps(workKey, 2)}
                            />
                            <Tab
                              sx={{
                                display: "flex",
                                flexDirection: "row",
                                gap: "0.5rem",
                              }}
                              label={
                                <>
                                  Issues
                                  {isIssueStaleIndicatorRequired(item) && (
                                    <IndicatorIcon />
                                  )}
                                </>
                              }
                              {...tabProps(workKey, 3)}
                            />
                            <Tab
                              label="Decision Information"
                              {...tabProps(workKey, 4)}
                            />
                          </Tabs>
                          <TabPanel
                            workKey={workKey}
                            value={selectedTab}
                            index={0}
                          >
                            <Table>
                              <TableBody>
                                {item["project_name"] && (
                                  <TableRow>
                                    <TableCell>Project Name</TableCell>
                                    <TableCell>
                                      {item["project_name"]}
                                    </TableCell>
                                  </TableRow>
                                )}
                                <TableRow>
                                  <TableCell>Work Report Title</TableCell>
                                  <TableCell>
                                    {item["work_report_title"]}
                                  </TableCell>
                                </TableRow>
                                <TableRow>
                                  <TableCell>{dateLabel(item)}</TableCell>
                                  <TableCell>
                                    {dateUtils.formatDate(
                                      item["event_date"],
                                      DISPLAY_DATE_FORMAT,
                                    )}
                                  </TableCell>
                                </TableRow>
                              </TableBody>
                            </Table>
                          </TabPanel>
                          <TabPanel
                            workKey={workKey}
                            value={selectedTab}
                            index={1}
                          >
                            {item["work_short_description"]}
                          </TabPanel>
                          <TabPanel
                            workKey={workKey}
                            value={selectedTab}
                            index={2}
                          >
                            {item["status_date_updated"] && (
                              <Chip
                                style={{
                                  marginRight: "0.5rem",
                                  borderRadius: "4px",
                                  fontSize: "12px",
                                  width: "100px",
                                  ...staleLevel(item["status_staleness"]),
                                }}
                                label={
                                  <>
                                    <b>
                                      {dateUtils.formatDate(
                                        item["status_date_updated"],
                                        DISPLAY_DATE_FORMAT,
                                      )}
                                    </b>
                                  </>
                                }
                              />
                            )}

                            {item["work_status_text"]}
                          </TabPanel>
                          <TabPanel
                            workKey={workKey}
                            value={selectedTab}
                            index={3}
                          >
                            <Grid
                              container
                              sx={{
                                display: "flex",
                                flexDirection: "column",
                                justifyContent: "space-between",
                                gap: "1rem",
                              }}
                            >
                              {workIssues.map((issue) => {
                                const updateDate = approvedUpdateDate(issue);
                                return (
                                  <Box key={issue.id}>
                                    <Grid container>
                                      <Grid item xs={2}>
                                        <Chip
                                          style={{
                                            marginRight: "0.5rem",
                                            borderRadius: "4px",
                                            fontSize: "12px",
                                            width: "100px",
                                            ...staleLevel(
                                              issueStalenessLevel(issue),
                                            ),
                                          }}
                                          label={
                                            <b>
                                              {updateDate
                                                ? dateUtils.formatDate(
                                                    updateDate,
                                                    DISPLAY_DATE_FORMAT,
                                                  )
                                                : "Needs Update"}
                                            </b>
                                          }
                                        />
                                      </Grid>
                                      <Grid item xs={10}>
                                        {issue["title"]}
                                      </Grid>
                                      <Grid item xs={12}>
                                        {issue.latest_update?.description}
                                      </Grid>
                                    </Grid>
                                    <Divider flexItem />
                                  </Box>
                                );
                              })}
                            </Grid>
                          </TabPanel>
                          <TabPanel
                            workKey={workKey}
                            value={selectedTab}
                            index={4}
                          >
                            {item["decision_information"]}
                          </TabPanel>
                        </AccordionDetails>
                      </Accordion>
                    );
                  })}
                </AccordionDetails>
              </Accordion>
            );
          })}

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
