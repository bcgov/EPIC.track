import { useState, FC } from "react";
import dayjs from "dayjs";
import { Alert, Box, Button, FormLabel, Grid, Tooltip } from "@mui/material";
import InfoIcon from "@mui/icons-material/Info";
import { dateUtils } from "../../../../utils";
import { ETFormLabel } from "components/shared";
import { CustomSwitch } from "components/shared/CustomSwitch";
import TrackDatePicker from "components/shared/DatePicker";
import Icons from "components/icons";
import { IconProps } from "components/icons/type";
import { Palette } from "styles/theme";

const GenerateIcon: FC<IconProps> = Icons["GenerateIcon"];
const DownloadIcon: FC<IconProps> = Icons["DownloadIcon"];

const ReportHeader = ({ ...props }) => {
  const [showAlert, setShowAlert] = useState<boolean>(false);

  const STALE_DATE_BANNER =
    "Currently EPIC.track only contains EA Act (2018) data and can't produce reports dated before January 2020";

  const validateDate = (callback: () => void) => {
    if (!props.reportDate) {
      setShowAlert(true);
      return;
    }
    setShowAlert(false);
    callback();
  };

  return (
    <>
      <Grid
        component="form"
        onSubmit={(e) => e.preventDefault()}
        container
        spacing={2}
        sx={{
          marginTop: "5px",
          bgcolor: Palette.neutral.bg.light,
          padding: "2.5rem",
          borderBottom: `2px solid ${Palette.neutral.bg.dark}`,
          alignItems: "center",
        }}
      >
        <Grid item sm={1}>
          <FormLabel>Report Date</FormLabel>
        </Grid>
        <Grid item sm={2}>
          <TrackDatePicker
            value={props.reportDate ? dayjs(props.reportDate) : null}
            onChange={(dateVal: any) => {
              const formattedDate = dateVal
                ? dateUtils.formatDate(dateVal.$d)
                : "";
              props.setReportDate(formattedDate);
              if (formattedDate) setShowAlert(false);
            }}
            slotProps={{
              textField: {
                id: "ReportDate",
              },
            }}
            sx={{ width: "90%" }}
          />
        </Grid>
        <Grid item xs={3} sx={{ alignContent: "center", paddingLeft: "4rem" }}>
          <CustomSwitch
            checked={props.includeFirstPhase}
            name="include_first_phase"
            onChange={(e) => {
              const checked = e.target.checked;
              props.setIncludeFirstPhase(checked);
            }}
            sx={{ paddingLeft: "0px", marginRight: "10px" }}
          />
          <ETFormLabel id="include_first_phase">Show Intake Phase</ETFormLabel>
          <Tooltip sx={{ paddingLeft: "2px" }} title="Show Works in Phase Zero">
            <Box
              component={"span"}
              sx={{
                display: "inline-flex",
                alignItems: "center",
              }}
            >
              <InfoIcon
                sx={{
                  fontSize: "16px",
                  color: "text.secondary",
                  marginLeft: "5px",
                }}
              />
            </Box>
          </Tooltip>
        </Grid>
        <Grid item sm={2}>
          <Button
            variant="contained"
            type="submit"
            onClick={() => validateDate(props.fetchReportData)}
            disabled={Boolean(props.loading)}
            sx={{ float: "right" }}
            endIcon={<GenerateIcon />}
          >
            Generate
          </Button>
        </Grid>
        <Grid item sm={2}>
          <Button
            variant="contained"
            onClick={() => validateDate(props.downloadPDFReport)}
            endIcon={<DownloadIcon />}
          >
            Download
          </Button>
        </Grid>
      </Grid>
      {props.showReportDateBanner && (
        <Alert severity="warning">{STALE_DATE_BANNER}</Alert>
      )}
      {showAlert && (
        <Alert
          aria-live="assertive"
          severity="error"
          sx={{ marginTop: "10px" }}
        >
          Please select a date before generating the report.
        </Alert>
      )}
    </>
  );
};

export default ReportHeader;
