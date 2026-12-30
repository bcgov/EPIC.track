import { Box, Stack } from "@mui/material";
import { ETCaption2, ETParagraph } from "components/shared";

export interface Setting {
  label: string;
  value: string;
}

const SettingsList = ({ settings }: { settings: Setting[] }) => (
  <Stack spacing={1}>
    {settings.map(({ label, value }) => (
      <Box
        key={label}
        data-testid="setting"
        sx={{ display: "flex", gap: 2, alignItems: "baseline" }}
      >
        <ETCaption2 bold sx={{ flex: "0 0 18rem" }}>
          {label}
        </ETCaption2>
        <ETParagraph sx={{ flex: 1 }}>{value}</ETParagraph>
      </Box>
    ))}
  </Stack>
);

export default SettingsList;
