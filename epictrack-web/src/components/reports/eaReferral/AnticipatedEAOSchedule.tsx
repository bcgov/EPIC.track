import React from "react";
import { Container } from "@mui/system";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  Autocomplete,
  Box,
  Chip,
  FormLabel,
  Grid,
  Skeleton,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import ArrowForwardIosSharpIcon from "@mui/icons-material/ArrowForwardIosSharp";
import ReportService from "../../../services/reportService";
import {
  RESULT_STATUS,
  REPORT_TYPE,
  DISPLAY_DATE_FORMAT,
  COMMON_ERROR_MESSAGE,
} from "../../../constants/application-constant";
import { dateUtils } from "../../../utils";
import ReportHeader from "../shared/report-header/ReportHeader";
import { ETReportContainer } from "../../shared";
import { staleLevel } from "utils/uiUtils";
import { Palette } from "styles/theme";
import { isDecisionCategory } from "api/events";
import { showNotification } from "components/shared/notificationProvider";

const NO_RECORDS_MESSAGE = "No records to download";

interface Group {
  group: string;
  items: any[];
}

interface ReportData {
  data: Group[];
}

export default function AnticipatedEAOSchedule() {
  const [includeFirstPhase, setIncludeFirstPhase] =
    React.useState<boolean>(false);
  const [reports, setReports] = React.useState<Group[]>([]);
  const [showReportDateBanner, setShowReportDateBanner] =
    React.useState<boolean>(false);
  const [selectedTab, setSelectedTab] = React.useState(0);
  // Today, so a report for today needs only Generate
  const [reportDate, setReportDate] = React.useState<string>(() =>
    dateUtils.formatDate(new Date().toISOString()),
  );
  const [resultStatus, setResultStatus] = React.useState<string>();
  const [typeFilter, setTypeFilter] = React.useState<string[]>([]);
  const [selectedTypes, setSelectedTypes] = React.useState<string[]>([]);

  React.useEffect(() => {
    const diff = dateUtils.diff(
      reportDate || "",
      new Date(2019, 11, 19).toISOString(),
      "days",
    );
    setShowReportDateBanner(diff < 0 && !Number.isNaN(diff));
  }, [reportDate]);

  React.useEffect(() => {
    if (reports) {
      const filterTypes: string[] = reports.map((report) => report.group);
      setTypeFilter(filterTypes);
    }
  }, [reports]);

  const fetchReportData = React.useCallback(async () => {
    setResultStatus(RESULT_STATUS.LOADING);
    try {
      const reportData = await ReportService.fetchReportData(
        REPORT_TYPE.EA_REFERRAL,
        {
          report_date: reportDate,
          first_phase: includeFirstPhase,
        },
      );
      setResultStatus(RESULT_STATUS.LOADED);
      if (reportData.status === 200) {
        const reports = reportData.data as ReportData;
        setReports(reports.data);
      }

      if (reportData.status === 204) {
        setResultStatus(RESULT_STATUS.NO_RECORD);
      }
    } catch (error) {
      setResultStatus(RESULT_STATUS.ERROR);
    }
  }, [reportDate, includeFirstPhase]);

  const downloadPDFReport = React.useCallback(async () => {
    try {
      const binaryResponse = await ReportService.downloadPDF(
        REPORT_TYPE.EA_REFERRAL,
        {
          report_date: reportDate,
          // The API leaves the hidden types out of the PDF
          filters: selectedTypes.length > 0 ? { exclude: selectedTypes } : {},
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
  }, [includeFirstPhase, reportDate, selectedTypes]);

  const handleTabChange = (event: React.SyntheticEvent, newValue: number) => {
    setSelectedTab(newValue);
  };
  interface TabPanelProps {
    children?: React.ReactNode;
    dir?: string;
    index: number;
    value: number;
  }

  function TabPanel(props: TabPanelProps) {
    const { children, value, index, ...other } = props;

    return (
      <div
        role="tabpanel"
        hidden={value !== index}
        id={`full-width-tabpanel-${index}`}
        aria-labelledby={`full-width-tab-${index}`}
        {...other}
      >
        {value === index && (
          <Box sx={{ p: 3 }}>
            <Typography>{children}</Typography>
          </Box>
        )}
      </div>
    );
  }
  return (
    <ETReportContainer
      direction="row"
      justifyContent="flex-start"
      alignItems="flex-start"
      container
      columnSpacing={2}
      rowSpacing={2}
    >
      <Grid item sm={12}>
        {" "}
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
      {reports && reports.length > 0 && (
        <>
          <Grid
            item
            sm={0.95}
            sx={{ margin: ".5rem 0 0 2.5rem ", alignContent: "center" }}
          >
            <FormLabel>Select Type to Hide</FormLabel>
          </Grid>
          <Grid item sm={1.75}>
            <Autocomplete
              sx={{
                [`& .MuiInputBase-root`]: {
                  padding: "5px",
                  border: "2px solid",
                  borderColor: Palette.neutral.accent.light,
                  borderRadius: "4px",
                },
              }}
              autoFocus
              multiple
              value={selectedTypes}
              onChange={(e, value) => {
                setSelectedTypes(value);
              }}
              options={typeFilter}
              renderInput={(params) => (
                <TextField
                  {...params}
                  variant="standard"
                  InputProps={{
                    ...params.InputProps,
                    disableUnderline: true,
                  }}
                />
              )}
            />
          </Grid>
        </>
      )}
      <Grid item sm={12}>
        {resultStatus === RESULT_STATUS.LOADED &&
          reports &&
          reports
            .filter((report) => {
              const groupName = report.group;
              return !selectedTypes.includes(groupName);
            })
            .map((group, index) => {
              const groupName = group.group;
              const items = group.items;
              return (
                <>
                  <Accordion
                    key={index}
                    sx={{ mt: "15px", bgcolor: "rgba(0, 0, 0, .03)" }}
                    square
                    disableGutters
                    defaultExpanded
                    expanded
                    elevation={0}
                  >
                    <AccordionSummary expandIcon={<ArrowForwardIosSharpIcon />}>
                      <Typography>{groupName}</Typography>
                    </AccordionSummary>
                    <AccordionDetails>
                      {items.map((item, itemIndex) => {
                        return (
                          <Accordion key={itemIndex} elevation={0}>
                            <AccordionSummary
                              expandIcon={<ArrowForwardIosSharpIcon />}
                            >
                              <Typography>
                                <Chip
                                  style={{
                                    marginRight: "0.5rem",
                                    borderRadius: "4px",
                                    fontSize: "12px",
                                    width: "100px",
                                    ...staleLevel(item["staleness"]),
                                  }}
                                  label={
                                    <>
                                      <b>
                                        {item["date_updated"]
                                          ? dateUtils.formatDate(
                                              item["date_updated"],
                                              DISPLAY_DATE_FORMAT,
                                            )
                                          : "Needs Status"}
                                      </b>
                                    </>
                                  }
                                />
                                {item["project_name"]}
                              </Typography>
                            </AccordionSummary>
                            <AccordionDetails>
                              <Tabs
                                id={itemIndex.toString()}
                                onChange={handleTabChange}
                                value={selectedTab}
                              >
                                <Tab label="Basic" />
                                <Tab label="Project Description" />
                                <Tab label="Anticipated Referral Date/Next PCP/Status" />
                              </Tabs>
                              <TabPanel value={selectedTab} index={0}>
                                <Table>
                                  <TableBody>
                                    {item["proponent"] && (
                                      <TableRow>
                                        <TableCell>Proponent</TableCell>
                                        <TableCell>
                                          {item["proponent"]}
                                        </TableCell>
                                      </TableRow>
                                    )}
                                    <TableRow>
                                      <TableCell>Region</TableCell>
                                      <TableCell>{item["region"]}</TableCell>
                                    </TableRow>
                                    <TableRow>
                                      <TableCell>Location</TableCell>
                                      <TableCell>{item["location"]}</TableCell>
                                    </TableRow>
                                    <TableRow>
                                      <TableCell>EA Type</TableCell>
                                      <TableCell>{item["ea_type"]}</TableCell>
                                    </TableRow>
                                    <TableRow>
                                      <TableCell>
                                        Decision to be made by
                                      </TableCell>
                                      <TableCell>
                                        {isDecisionCategory(
                                          item["category_type"],
                                        ) && item["minister"]
                                          ? item["decision_by"] +
                                            ", " +
                                            item["minister"]
                                          : item["decision_by"]}
                                      </TableCell>
                                    </TableRow>
                                  </TableBody>
                                </Table>
                              </TabPanel>
                              <TabPanel value={selectedTab} index={1}>
                                {item["report_description"] && (
                                  <>
                                    <b>Work Description:</b>{" "}
                                    {item["report_description"]}
                                    <Box sx={{ height: 20 }} />
                                  </>
                                )}
                                <b>Project Description:</b>{" "}
                                {item["project_description"]}
                              </TabPanel>
                              <TabPanel value={selectedTab} index={2}>
                                <Table>
                                  <TableBody>
                                    <TableRow>
                                      <TableCell>
                                        {item["anticipated_date_label"]}
                                      </TableCell>
                                      <TableCell>
                                        {dateUtils.formatDate(
                                          item["referral_date"],
                                          DISPLAY_DATE_FORMAT,
                                        )}
                                      </TableCell>
                                    </TableRow>
                                    <TableRow>
                                      <TableCell>Updated Date</TableCell>
                                      <TableCell>
                                        {item["date_updated"]
                                          ? dateUtils.formatDate(
                                              item["date_updated"],
                                              DISPLAY_DATE_FORMAT,
                                            )
                                          : ""}
                                      </TableCell>
                                    </TableRow>
                                    {item["next_pecp_date"] && (
                                      <TableRow>
                                        <TableCell>Next PECP Date</TableCell>
                                        <TableCell>
                                          {dateUtils.formatDate(
                                            item["next_pecp_date"],
                                            DISPLAY_DATE_FORMAT,
                                          )}
                                        </TableCell>
                                      </TableRow>
                                    )}
                                    {item["next_pecp_title"] && (
                                      <TableRow>
                                        <TableCell>PECP Title</TableCell>
                                        <TableCell>
                                          {item["next_pecp_title"]}
                                        </TableCell>
                                      </TableRow>
                                    )}
                                    {item["next_pecp_short_description"] !==
                                      null && (
                                      <TableRow>
                                        <TableCell>PECP Description</TableCell>
                                        <TableCell>
                                          {item["next_pecp_short_description"]}
                                        </TableCell>
                                      </TableRow>
                                    )}
                                    <TableRow>
                                      <TableCell>Status</TableCell>
                                      <TableCell>
                                        {item["additional_info"]}
                                      </TableCell>
                                    </TableRow>
                                    {item["work_issues"] &&
                                      (item["work_issues"] as any[]).map(
                                        (issue, issueIndex) => {
                                          if (issue.is_high_priority) {
                                            return (
                                              <TableRow key={issueIndex}>
                                                <TableCell>
                                                  High Profile Issue
                                                </TableCell>
                                                <TableCell>
                                                  <b>{issue.title}</b>:
                                                  {issue.description}
                                                </TableCell>
                                              </TableRow>
                                            );
                                          }
                                          return null;
                                        },
                                      )}
                                  </TableBody>
                                </Table>
                              </TabPanel>
                            </AccordionDetails>
                          </Accordion>
                        );
                      })}
                    </AccordionDetails>
                  </Accordion>
                </>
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
