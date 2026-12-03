# Switching an environment to the v2 date engine

The date engine is set per environment by `phaseEngine` in the API's Helm values (`PHASE_ENGINE`). Switch dev first, then test, then prod.

v2 counts each phase by its own day basis, so a Day One phase's start day is day 1. v1 planned every running work's END the Day Zero way, a day later than v2 would. `flask replan-works` re-plans those planned dates before the switch, so a work closing on its planned END isn't counted as a day over.

## What the re-plan changes

For each running work (`IN_PROGRESS`, not deleted), with the phases in order:

- **Day One ENDs:** a planned END on its Day Zero deadline (START + time limit + dated extensions + suspended days) moves a day earlier.
- **Phase starts:** a planned START moves to the day after the previous END, and the rest of the phase's planned milestones move with it, so there are no gaps or overlaps.
- **Milestones outside their phase:** a planned one moves to the phase's nearer end.
- **Children and calendar entries** follow the milestones they're dated from.
- **Stored phase dates** (`work_phases.start_date` and `end_date`) are rewritten from the START and END milestones.

**What it doesn't change:**
- No actual date moves, and completed phases aren't touched.
- If the result would put a recorded milestone outside its phase, the work is left as it is, and the output says why.
- A gap whose closing would move planned dates from today or later into the past is left as it is, usually a work that paused. Its milestones would otherwise show as overdue, on the 30-60-90 among others.
- What only a Lead can fix is listed as "Left for the Lead": a recorded START that isn't the day after the previous END, a gap left for the reason above, or a phase that ends before it starts.

Running it again changes nothing.

## Steps

Run the commands in the API pod: `oc exec deploy/<api deployment> -- sh -c 'cd /opt/app-root && FLASK_APP=manage.py flask <command>'`.

1. Deploy a release with these commands. The environment is still on v1.
2. Backfill: `flask backfill-works` brings every work's v2 settings, then its outcome effects, up to date. The re-plan reads the settings, such as each phase's day basis, and the backfill moves no dates.
3. Preview: `flask replan-works`. It lists each date that would change, by Lead and work, with the rule that moves it, and writes nothing. `--work-ids 1,2` limits it to some works. Share the preview with the Leads if they want to review it.
4. Apply: `flask replan-works --apply`, and keep the output. It's the record of the old dates, along with the `_history` tables. Each work is saved in its own transaction, and its changes are sent to DEMI.
5. Switch: set `phaseEngine: v2` in the environment's values, and roll out.
6. Preview again. It should show nothing to re-plan: a date v1 saved between steps 4 and 5 may have planned a new Day Zero END, and `--apply` fixes it.

## Telling users

Under v2, a completed Day One phase counts its start day too, so it shows one more day taken than under v1. A few completed legislated phases show as over their time limit for the first time.

## Switching back

Set `phaseEngine: v1` and roll out. The re-planned dates are a day inside v1's Day Zero deadlines, so nothing needs undoing.
