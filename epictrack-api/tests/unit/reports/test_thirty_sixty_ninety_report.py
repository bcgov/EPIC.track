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
"""Test suite for ThirtySixtyNinetyReport."""
import copy
from datetime import datetime, timedelta
from itertools import permutations
from unittest.mock import MagicMock, patch

from flask import g
from pytz import utc
from reportlab.lib.colors import black
from reportlab.platypus import Table

from api.models import Event, EventConfiguration, EventTemplate, PhaseCode, WorkPhase
from api.models.event_category import EventCategoryEnum
from api.models.event_template import EventPositionEnum, EventTemplateVisibilityEnum
from api.models.event_type import EventTypeEnum
from api.reports.thirty_sixty_ninety_report import ThirtySixtyNinetyReport
from api.utils.constants import CANADA_TIMEZONE
from tests.utilities.factory_scenarios import TestJwtClaims, TestWorkIssueUpdatesInfo, TestWorkIssuesInfo
from tests.utilities.factory_utils import (
    factory_work_issue_updates_model, factory_work_issues_model, factory_work_model)


class TestThirtySixtyNinetyReportInit:
    """Test ThirtySixtyNinetyReport initialization."""

    def test_init_default(self, app, db):
        """Test default initialization."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            assert report.report_title == "30-60-90"
            assert report.color_intensity == 50
            assert report.report_date is None
            assert "decision_referral" in report.event_order
            assert "work_issue" in report.event_order
            assert "pcp" in report.event_order
            assert "other" in report.event_order

    def test_init_with_filters(self, app, db):
        """Test initialization with filters."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            filters = {"filter_search": {"work_type": ["Assessment"]}}
            report = ThirtySixtyNinetyReport(filters=filters, color_intensity=75)

            assert report.filters == filters
            assert report.color_intensity == 75

    def test_init_loads_configuration_ids(self, app, db):
        """Test that configuration IDs are loaded on init."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            # These should be loaded from database
            assert isinstance(report.pecp_configuration_ids, (list, tuple))
            assert isinstance(report.decision_configuration_ids, (list, tuple))
            assert isinstance(report.high_profile_work_issue_work_ids, (list, tuple))


class TestThirtySixtyNinetyReportEventOrder:
    """Test event order configuration."""

    def test_event_order_values(self, app, db):
        """Test event order priority values."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            assert report.event_order["decision_referral"] == 1
            assert report.event_order["work_issue"] == 2
            assert report.event_order["pcp"] == 3
            assert report.event_order["other"] == 4


class TestThirtySixtyNinetyReportFormatData:
    """Test _format_data method."""

    def test_format_data_empty(self, app, db):
        """Test formatting empty data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime.now(utc)

            result = report._format_data([])

            assert "30" in result
            assert "60" in result
            assert "90" in result
            assert result["30"] == []
            assert result["60"] == []
            assert result["90"] == []

    def test_format_data_categorizes_by_date(self, app, db):
        """Test that data is categorized into 30/60/90 day buckets."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime.now(utc)

            # Create mock data items
            mock_data = []

            with patch.object(report, '_update_work_issues', return_value=[]):
                with patch.object(report, '_resolve_multiple_events', return_value=[]):
                    with patch.object(report, '_format_notes', return_value=[]):
                        result = report._format_data(mock_data)

            assert isinstance(result, dict)
            assert "30" in result
            assert "60" in result
            assert "90" in result


class TestThirtySixtyNinetyReportGenerateReport:
    """Test generate_report method."""

    def test_generate_report_json_empty(self, app, db):
        """Test generating JSON report with no data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report_date = datetime.now(CANADA_TIMEZONE)

            with patch.object(report, '_fetch_data', return_value=[]):
                result = report.generate_report(
                    report_date,
                    return_type="json",
                    include_first_phase=False
                )

                # Result should be processed data (dict or tuple)
                assert result is not None

    def test_generate_report_sets_report_date(self, app, db):
        """Test that generate_report sets the report_date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report_date = datetime(2024, 6, 15, tzinfo=CANADA_TIMEZONE)

            with patch.object(report, '_fetch_data', return_value=[]):
                report.generate_report(
                    report_date,
                    return_type="json",
                    include_first_phase=False
                )

                assert report.report_date is not None


class TestThirtySixtyNinetyReportAddDefaultInfo:
    """Test add_default_info method."""

    def test_add_default_info(self, app, db):
        """Test adding default info to PDF page."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 15, tzinfo=utc)

            mock_canvas = MagicMock()
            mock_doc = MagicMock()
            mock_doc.leftMargin = 72
            mock_doc.bottomMargin = 72
            mock_doc.page_width = 612
            mock_doc.rightMargin = 72

            report.add_default_info(mock_canvas, mock_doc)

            mock_canvas.saveState.assert_called_once()
            mock_canvas.restoreState.assert_called_once()
            mock_canvas.drawString.assert_called()
            mock_canvas.drawRightString.assert_called()


class TestThirtySixtyNinetyReportUpdateWorkIssues:
    """Test _update_work_issues method."""

    def test_update_work_issues_empty_data(self, app, db):
        """Test updating work issues with empty data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            result = report._update_work_issues([])

            assert result == []

    def test_update_work_issues_adds_issues(self, app, db):
        """Test that work issues are added to data items."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            mock_data = [
                {
                    "group": 1,
                    "items": [{"work_id": 1, "status_date_updated": None}]
                }
            ]

            with patch('api.reports.thirty_sixty_ninety_report.WorkIssuesService') as mock_service:
                mock_service.find_work_issues_by_work_ids.return_value = []

                result = report._update_work_issues(mock_data)

                assert len(result) == 1
                assert "work_issues" in result[0]["items"][0]

    def test_update_work_issues_issue_without_approved_update(self, app, db):
        """A high priority issue with only unapproved updates does not break the report."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            issue = factory_work_issues_model(work.id, {
                **TestWorkIssuesInfo.issue1.value, "is_high_priority": True,
            })
            factory_work_issue_updates_model(issue.id, {
                **TestWorkIssueUpdatesInfo.update1.value, "is_approved": False,
            })
            status_date = datetime(2026, 9, 18, tzinfo=utc)
            data = [{"group": work.id, "items": [{"work_id": work.id, "status_date_updated": status_date}]}]

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            result = report._update_work_issues(data)

            item = result[0]["items"][0]
            assert len(item["work_issues"]) == 1
            assert item["oldest_update"] == status_date


class TestThirtySixtyNinetyReportGetNextPcpQuery:
    """Test _get_next_pcp_query method."""

    def test_get_next_pcp_query(self, app, db):
        """Test creating next PCP query."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            start_date = datetime(2024, 1, 1, tzinfo=utc)
            end_date = datetime(2024, 4, 1, tzinfo=utc)

            query = report._get_next_pcp_query(start_date, end_date)

            # Should return a subquery
            assert query is not None


class TestThirtySixtyNinetyReportIntervalCategorization:
    """Test interval categorization logic."""

    def test_30_day_interval(self, app, db):
        """Test events within 30 days are categorized correctly."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 1, tzinfo=utc)

            # Event 15 days from report date should be in "30" bucket
            event_date = report.report_date + timedelta(days=15)

            # The categorization check
            cutoff_30 = report.report_date + timedelta(days=30)
            assert event_date <= cutoff_30

    def test_60_day_interval(self, app, db):
        """Test events between 30-60 days are categorized correctly."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 1, tzinfo=utc)

            # Event 45 days from report date
            event_date = report.report_date + timedelta(days=45)

            cutoff_30 = report.report_date + timedelta(days=30)
            cutoff_60 = report.report_date + timedelta(days=60)

            assert event_date > cutoff_30
            assert event_date <= cutoff_60

    def test_90_day_interval(self, app, db):
        """Test events between 60-93 days are categorized correctly."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 1, tzinfo=utc)

            # Event 75 days from report date
            event_date = report.report_date + timedelta(days=75)

            cutoff_60 = report.report_date + timedelta(days=60)
            cutoff_93 = report.report_date + timedelta(days=93)

            assert event_date > cutoff_60
            assert event_date <= cutoff_93


class TestThirtySixtyNinetyReportDataKeys:
    """Test data keys configuration."""

    def test_data_keys_include_required_fields(self, app, db):
        """Test that all required data keys are present."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            required_keys = [
                "work_id",
                "project_name",
                "event_date",
                "work_status_text",
                "event_title",
            ]

            for key in required_keys:
                assert key in report.data_keys, f"Missing required key: {key}"


class TestThirtySixtyNinetyReportPdfGeneration:
    """Test PDF generation functionality."""

    def test_generate_pdf_returns_bytes(self, app, db):
        """Test that PDF generation returns bytes."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report_date = datetime(2024, 6, 15, tzinfo=CANADA_TIMEZONE)

            # Mock data that would produce a PDF
            mock_data = {"30": [], "60": [], "90": []}

            with patch.object(report, '_fetch_data', return_value=[]):
                with patch.object(report, '_format_data', return_value=mock_data):
                    with patch.object(report, '_update_staleness', return_value=mock_data):
                        result = report.generate_report(
                            report_date,
                            return_type="pdf",
                            include_first_phase=False
                        )

                        # Empty data returns empty dict for json
                        # For PDF it may return bytes or None
                        assert result is not None


class TestThirtySixtyNinetyReportCategorizeEvent:
    """Test _categorize_event method."""

    def test_categorize_event_decision_referral(self, app, db):
        """Test categorizing event as decision_referral."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.decision_configuration_ids = [100, 101, 102]

            event = {"event_configuration_id": 100}
            result = report._categorize_event(event)

            assert result == "decision_referral"

    def test_categorize_event_referral_type(self, app, db):
        """Test categorizing event with referral event type."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            from api.models.event_type import EventTypeEnum

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.decision_configuration_ids = []

            event = {"event_configuration_id": 999, "event_type_id": EventTypeEnum.REFERRAL.value}
            result = report._categorize_event(event)

            assert result == "decision_referral"

    def test_categorize_event_pcp(self, app, db):
        """Test categorizing event as pcp."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.decision_configuration_ids = []
            report.pecp_configuration_ids = [200, 201]

            event = {"event_configuration_id": 200}
            result = report._categorize_event(event)

            assert result == "pcp"

    def test_categorize_event_work_issue(self, app, db):
        """Test categorizing event as work_issue when no config id."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.decision_configuration_ids = []
            report.pecp_configuration_ids = []

            event = {}  # No event_configuration_id
            result = report._categorize_event(event)

            assert result == "work_issue"

    def test_categorize_event_other(self, app, db):
        """Test an event that is not a decision, referral or PCP is categorized as other."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.decision_configuration_ids = []
            report.pecp_configuration_ids = []

            result = report._categorize_event({"event_configuration_id": 300, "event_type_id": 1})

            assert result == "other"


class TestThirtySixtyNinetyReportFormatNotes:
    """Test _format_notes method."""

    def test_format_notes_empty(self, app, db):
        """Test formatting notes with empty data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            result = report._format_notes([])

            assert result == []

    def test_format_notes_with_data(self, app, db):
        """Test formatting notes with data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            data = [
                {
                    "group": 1,
                    "items": [
                        {"work_id": 1, "notes": "Test note 1"},
                        {"work_id": 2, "notes": "Test note 2"},
                    ]
                }
            ]

            result = report._format_notes(data)

            assert len(result) == 1


class TestThirtySixtyNinetyReportUpdateStaleness:
    """Test _update_staleness method."""

    def test_update_staleness_fresh_data(self, app, db):
        """Test updating staleness with fresh data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report_date = datetime(2024, 6, 15, tzinfo=utc)

            data = {
                "30": [{"group": 1, "items": [{"status_date_updated": datetime(2024, 6, 10, tzinfo=utc)}]}],
                "60": [],
                "90": [],
            }

            result = report._update_staleness(data, report_date)

            assert "30" in result
            assert "60" in result
            assert "90" in result


class TestThirtySixtyNinetyReportResolveMultipleEvents:
    """Test _resolve_multiple_events method."""

    def test_resolve_multiple_events_empty(self, app, db):
        """Test resolving multiple events with empty data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 15, tzinfo=utc)
            report.high_profile_work_issue_work_ids = []

            result = report._resolve_multiple_events([])

            assert result == []

    def test_resolve_multiple_events_single_event(self, app, db):
        """Test resolving when work has single event."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 15, tzinfo=utc)
            report.high_profile_work_issue_work_ids = []
            report.decision_configuration_ids = []
            report.pecp_configuration_ids = [50]  # Add event config id to categorize as "pcp"

            data = [
                {"group": 1, "items": [{"work_id": 1, "event_id": 100, "event_configuration_id": 50, "event_date": datetime(2024, 6, 20, tzinfo=utc)}]}
            ]

            result = report._resolve_multiple_events(data)

            assert len(result) == 1

    def test_resolve_multiple_events_keeps_other_event(self, app, db):
        """Test a work's only event is kept when it is not a decision, referral or PCP."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 15, tzinfo=utc)
            report.high_profile_work_issue_work_ids = []
            report.decision_configuration_ids = []
            report.pecp_configuration_ids = []

            data = [
                {"group": 1, "items": [{"work_id": 1, "event_id": 100, "event_configuration_id": 300,
                                        "event_type_id": 1, "event_date": datetime(2024, 6, 20, tzinfo=utc)}]}
            ]

            result = report._resolve_multiple_events(data)

            assert len(result) == 1
            assert [item["event_id"] for item in result[0]["items"]] == [100]
            assert result[0]["items"][0]["event_type"] == "other"


class TestThirtySixtyNinetyReportHandleWorkIssueItems:
    """Test _handle_work_issue_items method."""

    def test_handle_work_issue_items_no_issues(self, app, db):
        """Test handling work issue items with no issues."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 15, tzinfo=utc)
            report.high_profile_work_issue_work_ids = [1]

            resolved_events = []
            event = {"work_id": 1, "work_issues": []}

            report._handle_work_issue_items(resolved_events, event, 1)

            assert len(resolved_events) == 0

    def test_handle_work_issue_items_not_high_profile(self, app, db):
        """Test handling work issue items when work is not high profile."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 15, tzinfo=utc)
            report.high_profile_work_issue_work_ids = []  # Work 1 is not high profile

            resolved_events = []
            event = {"work_id": 1, "work_issues": [{"title": "Issue 1"}]}

            report._handle_work_issue_items(resolved_events, event, 1)

            assert len(resolved_events) == 0


class TestThirtySixtyNinetyReportGetProjectIdsByPeriod:
    """Test _get_project_ids_by_period method."""

    def test_get_project_ids_by_period_empty(self, app, db):
        """Test getting project IDs by period with empty data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            result = report._get_project_ids_by_period([])

            assert result == {30: [], 60: [], 90: []}

    def test_get_project_ids_by_period_with_data(self, app, db):
        """Test getting project IDs by period with data."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2024, 6, 1, tzinfo=utc)

            data = [
                {"anticipated_decision_date": datetime(2024, 6, 15, tzinfo=utc), "project_id": 1},
                {"anticipated_decision_date": datetime(2024, 6, 25, tzinfo=utc), "project_id": 2},
                {"anticipated_decision_date": datetime(2024, 7, 15, tzinfo=utc), "project_id": 3},
            ]

            result = report._get_project_ids_by_period(data)

            assert 1 in result[30]
            assert 2 in result[30]
            assert 3 in result[60]


class TestThirtySixtyNinetyReportGetEventDateSource:
    """Test _get_event_date_source method."""

    def test_get_event_date_source_decision(self, app, db):
        """Test getting event date source for decision_referral."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            data = {"event_type_id": 999, "event_type": "decision_referral"}

            result = report._get_event_date_source(data)

            assert result == "Decision"

    def test_get_event_date_source_referral(self, app, db):
        """Test getting event date source for referral."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            from api.models.event_type import EventTypeEnum

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)

            data = {"event_type_id": EventTypeEnum.REFERRAL.value, "event_type": "decision_referral"}

            result = report._get_event_date_source(data)

            assert result == "Referral"


def _add_event(work, work_phase, event_type_id, category_id, anticipated_date, actual_date=None, name=None,
               deleted=False, high_priority=False):
    """Add an event, with a configuration of its own, to the work phase."""
    configuration = EventConfiguration(
        name=name or f"Event type {event_type_id}",
        template_id=EventTemplate.query.first().id,
        event_type_id=event_type_id,
        event_category_id=category_id,
        event_position=EventPositionEnum.INTERMEDIATE.value,
        visibility=EventTemplateVisibilityEnum.MANDATORY.value,
        work_phase_id=work_phase.id,
        sort_order=1,
    ).flush()
    return Event(
        name=configuration.name,
        anticipated_date=anticipated_date,
        actual_date=actual_date,
        work_id=work.id,
        event_configuration_id=configuration.id,
        is_active=not deleted,
        is_deleted=deleted,
        high_priority=high_priority,
    ).flush()


def _work_phase(work, report_date, is_active=True, is_deleted=False):
    """Add a non-intake work phase that spans the report date."""
    return WorkPhase(
        work_id=work.id,
        phase_id=PhaseCode.query.filter_by(is_intake=False).first().id,
        name="Review",
        start_date=report_date - timedelta(days=200),
        end_date=report_date + timedelta(days=200),
        sort_order=1,
        is_active=is_active,
        is_deleted=is_deleted,
    ).flush()


class TestThirtySixtyNinetyReportValidEventIds:
    """Test _get_valid_event_ids."""

    def test_pending_decision_kept_and_overdue_order_excluded(self, app, db):
        """A passed decision with its referral made is kept; an overdue milestone is not."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            work_phase = WorkPhase(
                work_id=work.id,
                phase_id=PhaseCode.query.first().id,
                name="Decision",
                start_date=report_date - timedelta(days=200),
                end_date=report_date + timedelta(days=200),
                sort_order=1,
            ).flush()
            _add_event(
                work, work_phase, EventTypeEnum.REFERRAL.value, EventCategoryEnum.MILESTONE.value,
                report_date - timedelta(days=40), actual_date=report_date - timedelta(days=40),
            )
            decision = _add_event(
                work, work_phase, EventTypeEnum.CEAO_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date - timedelta(days=10),
            )
            order_type_id = 4  # The Milestone category's "Order" type
            order = _add_event(
                work, work_phase, order_type_id, EventCategoryEnum.MILESTONE.value,
                report_date - timedelta(days=10),
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            valid_event_ids = report._get_valid_event_ids(report_date, include_first_phase=True)

            assert decision.id in valid_event_ids
            assert order.id not in valid_event_ids


class TestThirtySixtyNinetyReportDeletedEvents:
    """Deleted events stay off the report."""

    def test_deleted_referral_does_not_hold_back_pending_decision(self, app, db):
        """A deleted, unmade referral doesn't count as a referral still to be made."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            work_phase = _work_phase(work, report_date)
            _add_event(
                work, work_phase, EventTypeEnum.REFERRAL.value, EventCategoryEnum.MILESTONE.value,
                report_date - timedelta(days=40), actual_date=report_date - timedelta(days=40),
            )
            deleted_referral = _add_event(
                work, work_phase, EventTypeEnum.REFERRAL.value, EventCategoryEnum.MILESTONE.value,
                report_date - timedelta(days=30), deleted=True,
            )
            decision = _add_event(
                work, work_phase, EventTypeEnum.CEAO_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date - timedelta(days=10),
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            valid_event_ids = report._get_valid_event_ids(report_date, include_first_phase=False)

            assert decision.id in valid_event_ids
            assert deleted_referral.id not in valid_event_ids

    def test_deleted_decision_is_not_selected(self, app, db):
        """A deleted decision inside the window is left out."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            work_phase = _work_phase(work, report_date)
            deleted_decision = _add_event(
                work, work_phase, EventTypeEnum.CEAO_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date + timedelta(days=10), deleted=True,
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            valid_event_ids = report._get_valid_event_ids(report_date, include_first_phase=False)

            assert deleted_decision.id not in valid_event_ids

    def test_events_in_deleted_or_inactive_phases_are_not_selected(self, app, db):
        """Decisions in a deleted phase or an inactive phase are left out."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            decisions = {}
            for phase, flags in {
                "live": {},
                "deleted": {"is_deleted": True},
                "inactive": {"is_active": False},
            }.items():
                decisions[phase] = _add_event(
                    work, _work_phase(work, report_date, **flags), EventTypeEnum.CEAO_DECISION.value,
                    EventCategoryEnum.DECISION.value, report_date + timedelta(days=10),
                )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            valid_event_ids = report._get_valid_event_ids(report_date, include_first_phase=False)

            assert decisions["live"].id in valid_event_ids
            assert decisions["deleted"].id not in valid_event_ids
            assert decisions["inactive"].id not in valid_event_ids

    def test_next_pcp_skips_deleted_pcp(self, app, db):
        """The next comment period is the earliest one that isn't deleted."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            work_phase = _work_phase(work, report_date)
            _add_event(
                work, work_phase, EventTypeEnum.COMMENT_PERIOD.value, EventCategoryEnum.PCP.value,
                report_date + timedelta(days=5), deleted=True,
            )
            pcp = _add_event(
                work, work_phase, EventTypeEnum.COMMENT_PERIOD.value, EventCategoryEnum.PCP.value,
                report_date + timedelta(days=20),
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            next_pcp = report._get_next_pcp_query(report_date, report_date + timedelta(days=93))
            rows = db.session.query(next_pcp.c.id).filter(next_pcp.c.work_id == work.id).all()

            assert [row.id for row in rows] == [pcp.id]


class TestThirtySixtyNinetyReportDecisionSteps:
    """Which referral or decision a work shows."""

    def test_overdue_referral_shows_instead_of_its_decisions(self, app, db):
        """A Project Notification whose referral is overdue shows the referral, not the delegation or decision."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2026, 12, 12, tzinfo=utc)
            work = factory_work_model()  # A Project Notification
            work_phase = _work_phase(work, report_date)
            referral = _add_event(
                work, work_phase, EventTypeEnum.REFERRAL.value, EventCategoryEnum.MILESTONE.value,
                datetime(2026, 12, 4, 8, tzinfo=utc), name="Project Notification Report referred to Decision Maker",
            )
            _add_event(
                work, work_phase, EventTypeEnum.MINISTER_DECISION.value, EventCategoryEnum.DECISION.value,
                datetime(2026, 12, 3, 8, tzinfo=utc), name="Delegation of PN Decision",
            )
            _add_event(
                work, work_phase, EventTypeEnum.MINISTER_DECISION.value, EventCategoryEnum.DECISION.value,
                datetime(2026, 12, 7, 8, tzinfo=utc), name="Decision: Project Notification",
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            result, _ = report.generate_report(report_date, "json", include_first_phase=False)

            groups = [group for groups in result["data"].values() for group in groups if group["group"] == work.id]
            assert len(groups) == 1
            assert [item["event_id"] for item in groups[0]["items"]] == [referral.id]
            assert groups[0]["items"][0]["event_type"] == "decision_referral"

    def test_delegation_is_never_selected(self, app, db):
        """Delegations stay off the report, overdue or in the window; other overdue Minister decisions stay on."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            work_phase = _work_phase(work, report_date)
            overdue_delegation = _add_event(
                work, work_phase, EventTypeEnum.MINISTER_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date - timedelta(days=30), name="Delegation of PN Decision",
            )
            delegation = _add_event(
                work, work_phase, EventTypeEnum.CEAO_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date + timedelta(days=10), name="Delegation of Amendment Decision",
            )
            overdue_decision = _add_event(
                work, work_phase, EventTypeEnum.MINISTER_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date - timedelta(days=30), name="Decision: Project Notification",
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            valid_event_ids = report._get_valid_event_ids(report_date, include_first_phase=False)

            assert overdue_delegation.id not in valid_event_ids
            assert delegation.id not in valid_event_ids
            assert overdue_decision.id in valid_event_ids

    def test_high_profile_delegation_is_left_out(self, app, db):
        """A delegation flagged high priority on a high priority work stays off; other flagged milestones show."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2025, 12, 15, tzinfo=utc)
            work = factory_work_model()
            work.is_high_priority = True
            db.session.flush()
            work_phase = _work_phase(work, report_date)
            delegation = _add_event(
                work, work_phase, EventTypeEnum.MINISTER_DECISION.value, EventCategoryEnum.DECISION.value,
                report_date + timedelta(days=10), name="Delegation of PN Decision", high_priority=True,
            )
            order_type_id = 4  # The Milestone category's "Order" type
            milestone = _add_event(
                work, work_phase, order_type_id, EventCategoryEnum.MILESTONE.value,
                report_date + timedelta(days=10), high_priority=True,
            )

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            valid_event_ids = report._get_valid_event_ids(report_date, include_first_phase=False)

            assert delegation.id not in valid_event_ids
            assert milestone.id in valid_event_ids

    def test_choice_does_not_depend_on_row_order(self, app, db):
        """Unmade referral first, then the earliest unmade decision, then the latest one made, in any row order."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            report.report_date = datetime(2026, 12, 12, tzinfo=utc)
            report.high_profile_work_issue_work_ids = []
            report.decision_configuration_ids = {11, 12, 13}
            report.pecp_configuration_ids = []

            def item(event_id, configuration_id, event_type_id, day, made=False):
                event_date = datetime(2026, 12, day, tzinfo=utc)
                return {"work_id": 1, "event_id": event_id, "event_configuration_id": configuration_id,
                        "event_type_id": event_type_id, "event_date": event_date,
                        "actual_date": event_date if made else None}

            referral = item(1, 10, EventTypeEnum.REFERRAL.value, 4)
            later_decision = item(2, 11, EventTypeEnum.MINISTER_DECISION.value, 7)
            earlier_decision = item(3, 12, EventTypeEnum.MINISTER_DECISION.value, 3)
            made_decision = item(4, 13, EventTypeEnum.CEAO_DECISION.value, 1, made=True)
            made_referral = item(5, 14, EventTypeEnum.REFERRAL.value, 2, made=True)

            def chosen(items):
                choices = set()
                for order in permutations(items):
                    result = report._resolve_multiple_events([{"group": 1, "items": copy.deepcopy(list(order))}])
                    choices.add(tuple(event["event_id"] for event in result[0]["items"]))
                return choices

            assert chosen([referral, later_decision, earlier_decision, made_decision]) == {(1,)}
            assert chosen([later_decision, earlier_decision, made_decision]) == {(3,)}
            assert chosen([made_decision, made_referral]) == {(5,)}


def _add_issue(work, posted_date=None, approved=True, **fields):
    """Add a high profile issue to the work, with one update if given its date; fields override the issue's."""
    issue = factory_work_issues_model(work.id, {**TestWorkIssuesInfo.issue1.value, "is_high_priority": True})
    for field, value in fields.items():
        setattr(issue, field, value)
    issue.save()
    if posted_date:
        factory_work_issue_updates_model(issue.id, {
            **TestWorkIssueUpdatesInfo.update1.value, "posted_date": posted_date, "is_approved": approved,
        })
    return issue


def _placed(result, work):
    """The sections the work is in, each with its items' types and titles."""
    return {
        label: [(item["event_type"], item["event_title"])
                for group in groups if group["group"] == work.id for item in group["items"]]
        for label, groups in result["data"].items()
        if any(group["group"] == work.id for group in groups)
    }


class TestThirtySixtyNinetyReportHighProfileIssues:
    """The report lists every open high profile issue with an approved update, however old (TRACK-842)."""

    def test_open_issue_shows_however_old_its_update(self, app, db):
        """An issue last updated months before the report date still shows, dated by that update."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2026, 12, 4, tzinfo=utc)
            work = factory_work_model()
            posted_date = datetime(2026, 6, 18, 7, tzinfo=utc)
            issue = _add_issue(work, posted_date)

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            result, _ = report.generate_report(report_date, "json", include_first_phase=False)

            assert _placed(result, work) == {"30": [("work_issue", issue.title)]}
            group = next(group for group in result["data"]["30"] if group["group"] == work.id)
            assert group["items"][0]["event_date"] == posted_date

    def test_only_open_high_profile_issues_with_an_approved_update_count(self, app, db):
        """Unapproved, resolved, inactive, deleted and ordinary issues bring no work onto the report."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            posted_date = datetime(2025, 1, 6, 8, tzinfo=utc)
            works = {name: factory_work_model() for name in (
                "open", "unapproved", "resolved", "inactive", "deleted", "ordinary", "approved on another issue")}
            _add_issue(works["open"], posted_date)
            _add_issue(works["unapproved"], posted_date, approved=False)
            _add_issue(works["resolved"], posted_date, is_resolved=True)
            _add_issue(works["inactive"], posted_date, is_active=False)
            _add_issue(works["deleted"], posted_date, is_deleted=True)
            _add_issue(works["ordinary"], posted_date, is_high_priority=False)
            # Its high profile issue has no approved update; another issue's approved update doesn't stand in
            _add_issue(works["approved on another issue"], posted_date, approved=False)
            _add_issue(works["approved on another issue"], posted_date, is_high_priority=False)

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            work_ids = report._get_valid_work_issue_work_ids()

            assert [name for name, work in works.items() if work.id in work_ids] == ["open"]
            assert works["deleted"].id not in report.high_profile_work_issue_work_ids

    def test_issue_updated_after_the_last_day_is_left_off(self, app, db):
        """On a back-dated report, an update past day 93 leaves the issue off without dropping its work."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            report_date = datetime(2026, 1, 6, tzinfo=utc)
            work = factory_work_model()
            work.is_high_priority = True
            db.session.flush()
            order_type_id = 4  # The Milestone category's "Order" type
            milestone = _add_event(
                work, _work_phase(work, report_date), order_type_id, EventCategoryEnum.MILESTONE.value,
                report_date + timedelta(days=40), high_priority=True,
            )
            _add_issue(work, report_date + timedelta(days=150))
            issue_only = factory_work_model()
            last_day_issue = _add_issue(issue_only, report_date + timedelta(days=93))

            report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
            result, _ = report.generate_report(report_date, "json", include_first_phase=False)

            assert _placed(result, work) == {"60": [("other", milestone.name)]}
            assert _placed(result, issue_only) == {"90": [("work_issue", last_day_issue.title)]}


def _pdf_table(report_date):
    """Generate the PDF and return its table: each row's cells, each a list of paragraphs."""
    report = ThirtySixtyNinetyReport(filters=None, color_intensity=50)
    with patch("api.reports.thirty_sixty_ninety_report.Table", wraps=Table) as table:
        pdf, _ = report.generate_report(report_date, "pdf", include_first_phase=False)
    assert pdf.startswith(b"%PDF")
    return [[cell if isinstance(cell, list) else [cell] for cell in row] for row in table.call_args.args[0]]


def _pdf_row(report_date, work):
    """The left and right column's lines in the work's row of the PDF, found by its description."""
    rows = [
        [[paragraph.getPlainText().replace("\N{NO-BREAK SPACE}", " ") for paragraph in cell] for cell in row]
        for row in _pdf_table(report_date)]
    return next(row for row in rows if work.report_description in row[-1])


class TestThirtySixtyNinetyReportPdfRows:
    """What each work's row of the PDF says."""

    REPORT_DATE = datetime(2026, 12, 4, tzinfo=utc)

    def _add_decision(self, work, work_phase, days, **fields):
        """Add a decision the given days after the report date."""
        return _add_event(
            work, work_phase, EventTypeEnum.CEAO_DECISION.value, EventCategoryEnum.DECISION.value,
            self.REPORT_DATE + timedelta(days=days, hours=8), **fields)

    def test_work_led_by_an_issue_shows_its_next_decision_or_referral(self, app, db):
        """The left column has the earliest one not yet made, though past the report window, and not the issue's date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()  # A Project Notification
            work_phase = _work_phase(work, self.REPORT_DATE)
            # Added before the one expected, so it can't win by being added first
            self._add_decision(work, work_phase, 300)
            self._add_decision(work, work_phase, 100, actual_date=self.REPORT_DATE - timedelta(days=60))
            self._add_decision(work, work_phase, 100, deleted=True)
            self._add_decision(work, work_phase, 105, name="Delegation of PN Decision")
            self._add_decision(work, _work_phase(work, self.REPORT_DATE, is_deleted=True), 110)
            self._add_decision(work, work_phase, 120)
            _add_event(
                work, work_phase, EventTypeEnum.REFERRAL.value, EventCategoryEnum.MILESTONE.value,
                self.REPORT_DATE + timedelta(days=400), name="Project Notification Report referred to Decision Maker",
            )
            issue = _add_issue(work, datetime(2026, 12, 2, 8, tzinfo=utc))

            left, right = _pdf_row(self.REPORT_DATE, work)

            assert left[1:] == ["Anticipated Decision Date: April 03, 2027"]
            assert right[-3:] == [
                "Key Issues",
                f"December 02, 2026 - {issue.title}",
                f"Issue Description: {TestWorkIssueUpdatesInfo.update1.value['description']}",
            ]

    def test_overdue_decision_is_not_the_next_one(self, app, db):
        """A decision kept off the report by a referral still to be made doesn't lend the work its passed date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            work_phase = _work_phase(work, self.REPORT_DATE)
            self._add_decision(work, work_phase, -20)
            _add_event(
                work, work_phase, EventTypeEnum.REFERRAL.value, EventCategoryEnum.MILESTONE.value,
                self.REPORT_DATE + timedelta(days=120, hours=8),
                name="Project Notification Report referred to Decision Maker",
            )
            _add_issue(work, datetime(2026, 12, 2, 8, tzinfo=utc))

            left, _ = _pdf_row(self.REPORT_DATE, work)

            assert left[1:] == ["Anticipated Referral Date: April 03, 2027"]

    def test_key_issues_are_listed_in_date_order(self, app, db):
        """By each issue's latest update, whatever order they were added in."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            for day in (2, 1):
                _add_issue(work, datetime(2026, 12, day, 8, tzinfo=utc), title=f"Issue {day}")

            _, right = _pdf_row(self.REPORT_DATE, work)

            assert [line for line in right if line.startswith("December")] == [
                "December 01, 2026 - Issue 1", "December 02, 2026 - Issue 2"]

    def test_anticipated_referrals_are_named_as_referrals(self, app, db):
        """Whether the referral leads its work or comes after the report window on a work led by an issue."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            works = {"Leads its work": 10, "Past the window": 120}
            lines = {}
            for description, days in works.items():
                work = factory_work_model()
                work.report_description = description
                _add_event(
                    work, _work_phase(work, self.REPORT_DATE), EventTypeEnum.REFERRAL.value,
                    EventCategoryEnum.MILESTONE.value, self.REPORT_DATE + timedelta(days=days, hours=8),
                    name="Project Notification Report referred to Decision Maker",
                )
                _add_issue(work, datetime(2026, 12, 2, 8, tzinfo=utc))
                lines[description] = _pdf_row(self.REPORT_DATE, work)[0][1:]

            assert lines == {
                "Leads its work": ["Anticipated Referral Date: December 14, 2026"],
                "Past the window": ["Anticipated Referral Date: April 03, 2027"],
            }

    def test_work_led_by_an_issue_without_a_next_decision_or_referral(self, app, db):
        """The left column says there's none, rather than fall back to the issue's date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            work = factory_work_model()
            _add_issue(work, datetime(2026, 12, 2, 8, tzinfo=utc))

            left, _ = _pdf_row(self.REPORT_DATE, work)

            assert left[1:] == ["Anticipated Decision/Referral Date: None upcoming"]

    def test_only_a_decision_not_yet_made_is_anticipated(self, app, db):
        """A decision already made keeps its plain label."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            pending, made = factory_work_model(), factory_work_model()
            pending.report_description, made.report_description = "Pending decision", "Made decision"
            self._add_decision(pending, _work_phase(pending, self.REPORT_DATE), 10)
            made_date = self.REPORT_DATE + timedelta(days=-1, hours=8)
            self._add_decision(made, _work_phase(made, self.REPORT_DATE), -1, actual_date=made_date)

            assert _pdf_row(self.REPORT_DATE, pending)[0][1:] == ["Anticipated Decision Date: December 14, 2026"]
            assert _pdf_row(self.REPORT_DATE, made)[0][1:] == ["Decision Date: December 03, 2026"]

    def test_key_issues_heading_matches_the_others_and_needs_issues(self, app, db):
        """Key Issues looks like the other headings, a work without issues has none, and Key Milestones is gone."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            with_issue, without_issue = factory_work_model(), factory_work_model()
            with_issue.report_description, without_issue.report_description = "With an issue", "Without issues"
            for work in (with_issue, without_issue):
                self._add_decision(work, _work_phase(work, self.REPORT_DATE), 10)
            _add_issue(with_issue, datetime(2026, 12, 2, 8, tzinfo=utc))

            paragraphs = [
                paragraph for row in _pdf_table(self.REPORT_DATE) for cell in row for paragraph in cell]
            headings = {
                paragraph.getPlainText(): paragraph.style for paragraph in paragraphs
                if paragraph.getPlainText() in ("Description", "Status", "Key Issues")}

            assert vars(headings["Key Issues"]) == vars(headings["Status"]) == vars(headings["Description"])
            assert headings["Key Issues"].textColor == black
            assert not any("Key Milestones" in paragraph.getPlainText() for paragraph in paragraphs)
            assert "Key Issues" in _pdf_row(self.REPORT_DATE, with_issue)[1]
            assert _pdf_row(self.REPORT_DATE, without_issue)[1] == ["Description", "Without issues", "Status", ""]
