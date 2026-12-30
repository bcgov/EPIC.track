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

Run each command in a one-off pod with the API's image and settings, not in the serving API pod:

```sh
oc debug deploy/epictrack-api -n <namespace> -- sh -c 'cd /opt/app-root && FLASK_APP=manage.py flask <command>'
```

A command run with `oc exec` shares the API container's memory limit: on dev, `backfill-works` ran it out of memory and restarted the API. The debug pod isn't behind the service, and it's removed when the command ends. It first runs the API's `pre-hook` init container (`flask db upgrade`), so start one only once step 1's deploy has migrated the database.

1. Deploy a release with these commands. The environment is still on v1.
2. Before anything is written:
   - Take a `pg_dump` of the database.
   - Check whether the DEMI push is on. It needs all three of:
     - `DEMI_PUSH_URL` and `DEMI_PUSH_KEY` among the deployment's settings (`oc get deploy/epictrack-api -n <namespace> -o jsonpath='{.spec.template.spec.containers[0].env[*].name}'`);
     - a `DEMI_PUSH_URL` in the `epictrack-api` configmap that isn't empty;
     - a `DEMI_PUSH_KEY` in the `demi-api-details` secret, which is made by hand (`oc get secret demi-api-details -n <namespace> -o jsonpath='{.data.DEMI_PUSH_KEY}' | wc -c` counts it without printing it, and is above 0 when it's there).

     If it's on, the apply sends each re-planned work to DEMI. If not, nothing goes to DEMI.
   - Check that the `correct_dates` role exists in Keycloak (realm `eao-epic`), defined the way `extended_edit` is, and is given to the users who fix recorded dates. Under v2 only they can correct a recorded date or delete a dated milestone: `extended_edit` alone no longer allows either.
3. Backfill: `flask backfill-works` brings every work's v2 settings, then its outcome effects, up to date. It skips works from a template version after version 1, which take both from their version. The re-plan reads the settings, such as each phase's day basis, and the backfill moves no dates.
4. Preview: `flask replan-works`. It lists each date that would change, by Lead and work, with the rule that moves it, and writes nothing. `--work-ids 1,2` limits it to some works. Share the preview with the Leads if they want to review it.
5. Apply: `flask replan-works --apply`, with what `oc debug` prints saved to a file on your machine (`oc debug ... > apply.out 2>&1`). It's the record of the old dates, along with the `_history` tables. Each work is saved in its own transaction, so if the run is cut off, run it again: the works already saved have nothing left to change.
6. Switch: check where the API gets `PHASE_ENGINE`.
   - If the `epictrack-api` configmap has it (`oc get configmap epictrack-api -n <namespace> -o jsonpath='{.data.PHASE_ENGINE}'`), set `phaseEngine: v2` in the environment's Helm values, upgrade the release, and restart the API (`oc rollout restart deploy/epictrack-api -n <namespace>`): a changed configmap doesn't restart it.
   - If it doesn't, the release predates the setting and the code's default (v1) applies. Set it on the deployment: `oc set env deploy/epictrack-api -n <namespace> PHASE_ENGINE=v2`. Before that release's next Helm upgrade, set `phaseEngine: v2` in its values and remove this setting (`oc set env deploy/epictrack-api -n <namespace> PHASE_ENGINE-`). The chart reads `PHASE_ENGINE` from the configmap, and Kubernetes refuses a setting that has both a value and a configmap reference. Removing it rolls the API out on v1 until the upgrade lands, so do it right before the upgrade, and run step 7 again after.

   Once the API has rolled out, check `/api/v1/meta/info` says `"phase_engine": "v2"`.
7. Preview again. It should show nothing to re-plan: a date v1 saved between steps 5 and 6 may have planned a new Day Zero END, and `--apply` fixes it.

## Environments already on v2 before the Day Zero correction

Migration `4b7e0d92c6a1` corrects the templates for Early Engagement (Assessment and Exemption Order), Process Planning, and Effects Assessment & Recommendation. Their Day Zero is the decision the day before they start, so their START is day 1 and their deadlines are a day earlier. New works follow it once it's deployed. Running works keep the old count until steps 2 to 5 and step 7 are run again.

Run the backfill and `replan-works --apply` close together. In between, these phases' planned ENDs are a day past their deadlines, and an extension doesn't move them.

The backfill also moves one review phase to Day Zero: in Project Notification and Minister's Designation works whose Intake was skipped by a "Direct Submission" outcome. Its deadline becomes a day later, but the re-plan leaves its planned END a day short of it and doesn't list it. No time limit is broken. Tell the Leads of any work still in that review, who can move the END a day later.

## Telling users

Under v2, a completed Day One phase counts its start day too, so it shows one more day taken than under v1. A few completed legislated phases show as over their time limit for the first time.

The web asks for the engine when a work plan's milestones are shown, so a work plan that was open before the switch needs reopening, or a page reload, to offer v2's corrections and deletions to `correct_dates` users.

## Switching back

Set `PHASE_ENGINE` back to v1 the way it was set to v2, and roll out. The re-planned dates are a day inside v1's Day Zero deadlines, so nothing needs undoing.

This only holds while every work is on version 1 of its template. A work created from a later version, which only the template builder makes, has no legacy actions, so v1 would save its outcomes without doing anything: a withdrawal would leave the work in progress. Once such a work exists, don't switch back.
