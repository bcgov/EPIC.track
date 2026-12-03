import { ReactNode } from "react";
import { Box, Stack, Typography } from "@mui/material";
import { DISPLAY_DATE_FORMAT } from "../../../../constants/application-constant";
import { dateUtils } from "../../../../utils";
import { staleLevel } from "utils/uiUtils";

export const formatDate = (date: string) =>
  dateUtils.formatDate(date, DISPLAY_DATE_FORMAT);

// Wide enough for "Anticipated Comment Period Date" on one line
export const LABEL_WIDTH = 240;
// The dot's 10px plus the 8px gap, so lines under a dotted heading line up with its text
const DOT_INDENT = "18px";

interface DetailProps {
  label: string;
  children: ReactNode;
}

/** One labelled row of a card's details. */
export const Detail = ({ label, children }: DetailProps) => (
  <>
    <Typography component="dt" fontWeight="bold">
      {label}
    </Typography>
    <Box component="dd" sx={{ m: 0 }}>
      {children}
    </Box>
  </>
);

export const Muted = ({ children }: { children: ReactNode }) => (
  <Typography color="text.secondary">{children}</Typography>
);

/** Text that keeps the line breaks it was written with. */
export const Text = ({ children }: { children: ReactNode }) => (
  <Typography sx={{ whiteSpace: "pre-line" }}>{children}</Typography>
);

/** A coloured dot for an update's staleness, named for screen readers. */
export const StalenessDot = ({ staleness }: { staleness: string }) => (
  <Box
    role="img"
    aria-label={`Staleness: ${staleness.toLowerCase()}`}
    sx={{
      width: 10,
      height: 10,
      borderRadius: "50%",
      flexShrink: 0,
      ...staleLevel(staleness),
    }}
  />
);

interface DottedEntryProps {
  staleness: string;
  heading: ReactNode;
  children?: ReactNode;
}

/** A heading line led by a staleness dot centred on it, with any further lines indented under its text. */
export const DottedEntry = ({
  staleness,
  heading,
  children,
}: DottedEntryProps) => (
  <Box>
    <Stack direction="row" spacing={1} alignItems="center">
      <StalenessDot staleness={staleness} />
      {heading}
    </Stack>
    {children && <Box sx={{ pl: DOT_INDENT }}>{children}</Box>}
  </Box>
);
