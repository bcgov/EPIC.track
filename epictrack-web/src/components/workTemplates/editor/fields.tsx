import React from "react";
import {
  Box,
  Checkbox,
  FormControl,
  FormControlLabel,
  FormHelperText,
  TextField,
} from "@mui/material";
import { TemplateProblem } from "models/workTemplate";
import { ETCaption2 } from "components/shared";

export interface Choice {
  value: string;
  label: string;
}

/** The messages for one field, and for the item as a whole (no field, or one not shown). */
export const placeProblems = (
  problems: TemplateProblem[],
  shown: string[],
) => ({
  of: (field: string) => problems.filter((problem) => problem.field === field),
  rest: problems.filter(
    (problem) => !problem.field || !shown.includes(problem.field),
  ),
});

const helper = (problems: TemplateProblem[] = []) =>
  problems.length
    ? { error: true, helperText: problems.map((p) => p.message).join(" ") }
    : {};

interface FieldProps<T> {
  name: string;
  label: string;
  value: T;
  onChange: (value: T) => void;
  problems?: TemplateProblem[];
}

export const TextSetting = ({
  name,
  label,
  value,
  onChange,
  problems,
}: FieldProps<string>) => (
  <TextField
    name={name}
    label={label}
    value={value}
    onChange={(event) => onChange(event.target.value)}
    size="small"
    fullWidth
    {...helper(problems)}
  />
);

const WHOLE_NUMBER = /^-?\d+$/;
const shown = (value?: number) => (value === undefined ? "" : String(value));

/** Keeps what's typed, so "-" can start a negative number; a blank commits `empty`. */
export const NumberSetting = ({
  name,
  label,
  value,
  onChange,
  problems,
  empty,
}: FieldProps<number | undefined> & { empty?: number }) => {
  const [text, setText] = React.useState(shown(value));
  const committed = React.useRef(value);
  React.useEffect(() => {
    if (value !== committed.current) {
      committed.current = value;
      setText(shown(value));
    }
  }, [value]);
  const commit = (next?: number) => {
    committed.current = next;
    onChange(next);
  };
  return (
    <TextField
      name={name}
      label={label}
      value={text}
      inputProps={{ inputMode: "numeric", maxLength: 7 }}
      onChange={(event) => {
        const typed = event.target.value;
        setText(typed);
        if (WHOLE_NUMBER.test(typed)) commit(Number(typed));
        else if (typed === "") commit(empty);
      }}
      onBlur={() => setText(shown(committed.current))}
      size="small"
      fullWidth
      {...helper(problems)}
    />
  );
};

export const SelectSetting = ({
  name,
  label,
  value,
  onChange,
  choices,
  problems,
}: FieldProps<string> & { choices: Choice[] }) => (
  <TextField
    select
    name={name}
    label={label}
    value={value}
    onChange={(event) => onChange(event.target.value)}
    SelectProps={{ native: true }}
    InputLabelProps={{ shrink: true }}
    inputProps={{ name }}
    size="small"
    fullWidth
    {...helper(problems)}
  >
    {choices.map((choice) => (
      <option key={choice.value} value={choice.value}>
        {choice.label}
      </option>
    ))}
  </TextField>
);

export const CheckSetting = ({
  name,
  label,
  value,
  onChange,
  problems = [],
}: FieldProps<boolean>) => (
  <FormControl error={problems.length > 0}>
    <FormControlLabel
      control={
        <Checkbox
          name={name}
          checked={value}
          onChange={(event) => onChange(event.target.checked)}
        />
      }
      label={label}
    />
    {problems.length > 0 && (
      <FormHelperText>
        {problems.map((p) => p.message).join(" ")}
      </FormHelperText>
    )}
  </FormControl>
);

export const ProblemList = ({ problems }: { problems: TemplateProblem[] }) =>
  problems.length ? (
    <Box
      component="ul"
      data-testid="problems"
      sx={{ m: 0, pl: 3, color: "error.main" }}
    >
      {problems.map((problem, index) => (
        <li key={`${index}-${problem.message}`}>{problem.message}</li>
      ))}
    </Box>
  ) : null;

/** Values the list doesn't offer still show, so a select never hides what's saved. */
export const withCurrent = (
  choices: Choice[],
  current: string,
  label = current,
) =>
  choices.some((choice) => choice.value === current)
    ? choices
    : [...choices, { value: current, label }];

/** Why an item can't be removed yet, naming what's dated from it. */
export const DatedFromIt = ({
  names,
  from,
}: {
  names: string[];
  from: string;
}) =>
  names.length ? (
    <ETCaption2 sx={{ display: "block" }}>
      {`${names.join(", ")} ${names.length === 1 ? "is" : "are"} dated from ${from}. Date ${
        names.length === 1 ? "it" : "them"
      } from something else before removing this one.`}
    </ETCaption2>
  ) : null;
