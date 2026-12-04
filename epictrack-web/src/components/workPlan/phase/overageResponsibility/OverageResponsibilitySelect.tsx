import TrackSelect from "components/shared/TrackSelect";
import { OptionType } from "components/shared/filterSelect/type";
import { OverageResponsibilityEnum } from "models/phaseOverageResponsibilities";

const OPTIONS = Object.values(OverageResponsibilityEnum).map((value) => ({
  value,
  label: value,
}));

interface OverageResponsibilitySelectProps {
  value: OverageResponsibilityEnum[];
  onChange: (value: OverageResponsibilityEnum[]) => void;
  disabled?: boolean;
  error?: boolean;
  helperText?: string;
}

/** Who made the phase go past its original time limit: the cause of its extensions too. */
const OverageResponsibilitySelect = ({
  value,
  onChange,
  disabled,
  error,
  helperText,
}: OverageResponsibilitySelectProps) => (
  <TrackSelect
    isMulti
    options={OPTIONS}
    value={OPTIONS.filter((option) => value?.includes(option.value))}
    onChange={(selected) =>
      onChange(
        ((selected as OptionType[]) ?? []).map(
          (option) => option.value as OverageResponsibilityEnum,
        ),
      )
    }
    isSearchable={false}
    disabled={disabled}
    error={error}
    helperText={helperText}
    fullWidth
  />
);

export default OverageResponsibilitySelect;
