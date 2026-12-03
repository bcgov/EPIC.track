# Copyright © 2019 Province of British Columbia
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Test suite for EAAnticipatedScheduleReport."""
import os
from collections import namedtuple
from datetime import datetime
from unittest.mock import patch

import pytest
from flask import g
from pytz import utc

from api.reports.anticipated_schedule_report import EAAnticipatedScheduleReport
from tests.utilities.factory_scenarios import TestJwtClaims, TestWorkIssueUpdatesInfo, TestWorkIssuesInfo
from tests.utilities.factory_utils import (
    factory_work_issue_updates_model, factory_work_issues_model, factory_work_model)


REPORT_DATE = datetime(2026, 12, 3, tzinfo=utc)
CDOGS_SETTINGS = ("CDOGS_API_ENDPOINT", "CDOGS_TOKEN_END_POINT", "CDOGS_CLIENT_ID", "CDOGS_CLIENT_SECRET")


def _add_issue(work, title, updates=(), **fields):
    """Add a high profile issue to the work with the given (posted date, approved, text) updates; fields override the issue's."""
    issue = factory_work_issues_model(work.id, {
        **TestWorkIssuesInfo.issue1.value, "title": title, "is_high_priority": True,
    })
    for field, value in fields.items():
        setattr(issue, field, value)
    issue.save()
    for posted_date, approved, description in updates:
        factory_work_issue_updates_model(issue.id, {
            **TestWorkIssueUpdatesInfo.update1.value,
            "posted_date": posted_date,
            "is_approved": approved,
            "description": description,
        })
    return issue


def _item(report, work, group):
    """A row as _fetch_data returns it, for the work in the group."""
    keys = [key for key in report.data_keys if key not in ("work_issues", "notes")]
    values = dict.fromkeys(keys)
    values.update(
        work_id=work.id,
        group=group,
        project_name=f"Project {work.id}",
        referral_date=datetime(2027, 1, 15, tzinfo=utc),
        next_pecp_number_of_days=0,
    )
    return namedtuple("Item", keys)(**values)


def _generate(report, items):
    """Generate the report's JSON with _fetch_data returning the given rows."""
    with patch.object(report, "_fetch_data", return_value=items):
        result, _ = report.generate_report(REPORT_DATE, "json", include_first_phase=False)
    return result


class TestExcludeGroups:
    """The exclude filter names groups to leave out, as the web's Hide types picker sets them."""

    GROUPS = ["EA Certificate Referrals", "Amendment Decisions", "Exemption Order Decisions"]

    def _names(self, filters):
        report = EAAnticipatedScheduleReport(filters=filters, color_intensity=None)
        data = [{"group": name, "items": []} for name in self.GROUPS]
        return [group["group"] for group in report._exclude_groups(data)]

    def test_drops_the_named_groups_and_keeps_the_order(self, app, db):
        """Only the named groups go, and the rest keep their order."""
        with app.app_context():
            assert self._names({"exclude": ["Amendment Decisions"]}) == [
                "EA Certificate Referrals", "Exemption Order Decisions",
            ]

    def test_keeps_every_group_without_an_exclude_filter(self, app, db):
        """No filters, or an empty exclude, leave every group."""
        with app.app_context():
            assert self._names(None) == self.GROUPS
            assert self._names({}) == self.GROUPS
            assert self._names({"exclude": []}) == self.GROUPS

    def test_drops_every_group_when_all_are_named(self, app, db):
        """Naming every group leaves none."""
        with app.app_context():
            assert not self._names({"exclude": self.GROUPS})


class TestGetWorkIssues:
    """A work's issues are its open ones, each described by its latest approved update."""

    def test_only_open_issues(self, app, db):
        """Resolved, inactive and deleted issues, and other works' issues, are left out."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            update = [(datetime(2026, 11, 1, tzinfo=utc), True, "Text")]
            open_issue = _add_issue(work, "Open", update)
            _add_issue(work, "Resolved", update, is_resolved=True)
            _add_issue(work, "Inactive", update, is_active=False)
            _add_issue(work, "Deleted", update, is_deleted=True)
            _add_issue(factory_work_model(), "Other work", update)

            report = EAAnticipatedScheduleReport(filters=None, color_intensity=None)

            assert [issue.id for issue in report._get_work_issues(work.id)] == [open_issue.id]

    def test_description_is_the_latest_approved_update_by_posted_date(self, app, db):
        """The latest approved update by posted date gives the text, even when an older one was saved after it."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            _add_issue(work, "Issue", [
                (datetime(2026, 11, 1, tzinfo=utc), True, "Latest"),
                (datetime(2026, 10, 1, tzinfo=utc), True, "Older, saved later"),
                (datetime(2026, 11, 20, tzinfo=utc), False, "Not approved"),
            ])

            report = EAAnticipatedScheduleReport(filters=None, color_intensity=None)
            [issue] = report._get_work_issues(work.id)

            assert issue.description == "Latest"

    def test_an_issue_without_an_approved_update_has_no_description(self, app, db):
        """An issue with only unapproved updates is listed without a description."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            _add_issue(work, "Issue", [(datetime(2026, 11, 1, tzinfo=utc), False, "Not approved")])

            report = EAAnticipatedScheduleReport(filters=None, color_intensity=None)
            [issue] = report._get_work_issues(work.id)

            assert getattr(issue, "description", None) is None


class TestGenerateReport:
    """The report's notes and groups."""

    def test_notes_list_open_high_profile_issues_with_an_approved_update(self, app, db):
        """Notes leave out issues that are ordinary, resolved or have no approved update."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            update = [(datetime(2026, 11, 1, tzinfo=utc), True, "Text")]
            listed = _add_issue(work, "Listed", update)
            no_update = _add_issue(work, "No update")
            ordinary = _add_issue(work, "Ordinary", update, is_high_priority=False)
            _add_issue(work, "Resolved", update, is_resolved=True)

            report = EAAnticipatedScheduleReport(filters=None, color_intensity=None)
            result = _generate(report, [_item(report, work, "EA Certificate Referrals")])

            [item] = result["data"][0]["items"]
            assert item["notes"] == "Listed: Text "
            assert sorted(issue["id"] for issue in item["work_issues"]) == sorted(
                [listed.id, no_update.id, ordinary.id]
            )

    def test_excluded_groups_are_left_out(self, app, db):
        """A group named in the exclude filter is not in the report."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            referral, amendment = factory_work_model(), factory_work_model()

            report = EAAnticipatedScheduleReport(
                filters={"exclude": ["Amendment Decisions"]}, color_intensity=None
            )
            result = _generate(report, [
                _item(report, referral, "EA Certificate Referrals"),
                _item(report, amendment, "Amendment Decisions"),
            ])

            assert [group["group"] for group in result["data"]] == ["EA Certificate Referrals"]

    def test_no_data_when_every_group_is_excluded(self, app, db):
        """Excluding every group leaves nothing, so the API sends no content."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()

            report = EAAnticipatedScheduleReport(
                filters={"exclude": ["EA Certificate Referrals"]}, color_intensity=None
            )

            assert _generate(report, [_item(report, work, "EA Certificate Referrals")]) == {}


class TestGenerateReportFile:
    """The PDF, which the common document generation service (CDOGS) builds."""

    def test_returns_the_pdf_under_the_report_name(self, app, db):
        """The PDF comes back with the file name the web saves it under."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            report = EAAnticipatedScheduleReport(filters=None, color_intensity=None)

            with patch.object(report, "_fetch_data", return_value=[_item(report, work, "EA Certificate Referrals")]), \
                    patch("api.reports.anticipated_schedule_report.CDOGClient") as client:
                client.return_value.generate_document.return_value = b"%PDF"
                result = report.generate_report(REPORT_DATE, "file", include_first_phase=False)

            assert result == (b"%PDF", "Anticipated EA Referral Schedule_2026_12_03.pdf")

    def test_a_pdf_without_the_service_settings_is_an_error(self, app, db):
        """Without the CDOGS settings the report raises, so the API answers with an error, not "no content"."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            report = EAAnticipatedScheduleReport(filters=None, color_intensity=None)

            with patch.dict(os.environ, dict.fromkeys(CDOGS_SETTINGS, "")), \
                    patch.object(report, "_fetch_data", return_value=[_item(report, work, "EA Certificate Referrals")]), \
                    pytest.raises(EnvironmentError):
                report.generate_report(REPORT_DATE, "file", include_first_phase=False)
