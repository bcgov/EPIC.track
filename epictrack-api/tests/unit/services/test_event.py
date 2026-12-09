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
"""Test suite for EventService."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
import pytz
from flask import g

from api.exceptions import ResourceNotFoundError, UnprocessableEntityError
from api.models import Event, WorkPhase
from api.models.event_template import EventPositionEnum
from api.services.event import EventService
from api.services.work_phase import WorkPhaseService
from tests.utilities.factory_scenarios import TestJwtClaims


class TestEventServiceInit:
    """Test EventService class initialization."""

    def test_service_exists(self, app):
        """Test that EventService class exists and is importable."""
        with app.app_context():
            assert EventService is not None


class TestEventServiceFindMilestoneEvent:
    """Test find_milestone_event method."""

    @patch("api.services.event.authorisation.check_auth")
    def test_find_milestone_event_not_found(self, mock_check_auth, app, db):
        """Test finding non-existent milestone event raises error."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with pytest.raises(ResourceNotFoundError) as exc_info:
                EventService.find_milestone_event(999999)

            assert "not found or inactive" in str(exc_info.value)

    @patch("api.services.event.authorisation.check_auth")
    def test_find_milestone_event_inactive(self, mock_check_auth, app, db, ):
        """Test finding inactive milestone event raises error."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'find_by_id') as mock_find:
                mock_event = MagicMock()
                mock_event.is_active = False
                mock_find.return_value = mock_event

                with pytest.raises(ResourceNotFoundError):
                    EventService.find_milestone_event(1)

    @patch("api.services.event.authorisation.check_auth")
    def test_find_milestone_event_success(self, mock_check_auth, app, db):
        """Test finding active milestone event succeeds."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'find_by_id') as mock_find:
                mock_event = MagicMock()
                mock_event.is_active = True
                mock_find.return_value = mock_event

                result = EventService.find_milestone_event(1)

                assert result == mock_event


class TestEventServiceIsStartEvent:
    """Test _is_start_event method."""

    def test_is_start_event_true(self, app):
        """Test returns True for start event."""
        with app.app_context():
            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.START.value

            result = EventService._is_start_event(mock_event)

            assert result is True

    def test_is_start_event_false_intermediate(self, app):
        """Test returns False for intermediate event."""
        with app.app_context():
            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.INTERMEDIATE.value

            result = EventService._is_start_event(mock_event)

            assert result is False

    def test_is_start_event_false_end(self, app):
        """Test returns False for end event."""
        with app.app_context():
            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.END.value

            result = EventService._is_start_event(mock_event)

            assert result is False


class TestEventServiceIsStartPhase:
    """Test _is_start_phase method."""

    def test_is_start_phase_true(self, app):
        """Test returns True when current phase is first phase."""
        with app.app_context():
            mock_phase1 = MagicMock()
            mock_phase1.id = 1
            mock_phase2 = MagicMock()
            mock_phase2.id = 2

            all_phases = [mock_phase1, mock_phase2]

            result = EventService._is_start_phase(mock_phase1, all_phases)

            assert result is True

    def test_is_start_phase_false(self, app):
        """Test returns False when current phase is not first phase."""
        with app.app_context():
            mock_phase1 = MagicMock()
            mock_phase1.id = 1
            mock_phase2 = MagicMock()
            mock_phase2.id = 2

            all_phases = [mock_phase1, mock_phase2]

            result = EventService._is_start_phase(mock_phase2, all_phases)

            assert result is False


class TestEventServiceIsLastPhase:
    """Test _is_last_phase method."""

    def test_is_last_phase_true(self, app):
        """Test returns True when current phase is last phase."""
        with app.app_context():
            mock_phase1 = MagicMock()
            mock_phase1.id = 1
            mock_phase2 = MagicMock()
            mock_phase2.id = 2

            all_phases = [mock_phase1, mock_phase2]

            result = EventService._is_last_phase(mock_phase2, all_phases)

            assert result is True

    def test_is_last_phase_false(self, app):
        """Test returns False when current phase is not last phase."""
        with app.app_context():
            mock_phase1 = MagicMock()
            mock_phase1.id = 1
            mock_phase2 = MagicMock()
            mock_phase2.id = 2

            all_phases = [mock_phase1, mock_phase2]

            result = EventService._is_last_phase(mock_phase1, all_phases)

            assert result is False


class TestEventServiceFindMilestoneProgress:
    """Test find_milestone_progress_by_work_phase_id method."""

    @patch("api.services.event.authorisation.check_auth")
    def test_find_milestone_progress_no_events(self, mock_check_auth, app, db):
        """Test returns 0 or error when no events exist."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            # Create a mock that returns 0 for count
            with patch.object(Event, 'query') as mock_query:
                mock_filtered = MagicMock()
                mock_filtered.count.return_value = 0
                mock_query.join.return_value.count.return_value = 0
                mock_query.join.return_value.filter.return_value.count.return_value = 0

                # Will cause division by zero, which is expected behavior
                try:
                    EventService.find_milestone_progress_by_work_phase_id(999999)
                except ZeroDivisionError:
                    # Expected when there are no events
                    pass


class TestEventServiceFindMilestoneEventsByWorkPhase:
    """Test find_milestone_events_by_work_phase method."""

    def test_find_milestone_events_by_work_phase(self, app, db):
        """Test finding milestone events by work phase."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'find_milestone_events_by_work_phase') as mock_find:
                mock_find.return_value = []

                result = EventService.find_milestone_events_by_work_phase(1)

                mock_find.assert_called_once_with(1)
                assert result == []


class TestEventServiceSerializeEvent:
    """Test _serialize_event method."""

    def test_serialize_event_full(self, app):
        """Test serializing event with all fields."""
        with app.app_context():
            mock_event = MagicMock()
            mock_event.work.title = "Test Work"
            mock_event.work_id = 1
            mock_event.event_configuration.work_phase.name = "Phase 1"
            mock_event.event_configuration.work_phase_id = 1

            with patch('api.services.event.EventResponseSchema') as mock_schema:
                mock_schema.return_value.dump.return_value = {"id": 1}

                result = EventService._serialize_event(mock_event)

                assert result["work_name"] == "Test Work"
                assert result["work_id"] == 1
                assert result["phase_name"] == "Phase 1"
                assert result["phase_id"] == 1
                assert "event" in result

    def test_serialize_event_no_work(self, app):
        """Test serializing event without work."""
        with app.app_context():
            mock_event = MagicMock()
            mock_event.work = None
            mock_event.event_configuration.work_phase.name = "Phase 1"
            mock_event.event_configuration.work_phase_id = 1

            with patch('api.services.event.EventResponseSchema') as mock_schema:
                mock_schema.return_value.dump.return_value = {"id": 1}

                result = EventService._serialize_event(mock_event)

                assert result["work_name"] is None
                assert result["work_id"] is None


class TestEventServiceValidateDates:
    """Test _validate_dates method."""

    def test_validate_dates_actual_date_too_early(self, app, db):
        """Test raises error when actual date is before minimum."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.actual_date = datetime(2020, 1, 1, tzinfo=pytz.utc)
            mock_event.anticipated_date = None
            mock_event.event_configuration.event_position.value = EventPositionEnum.INTERMEDIATE.value

            mock_work_phase = MagicMock()
            mock_work_phase.id = 1
            mock_work_phase.start_date = datetime(2024, 1, 1, tzinfo=pytz.utc)

            all_phases = [mock_work_phase]

            with pytest.raises(UnprocessableEntityError) as exc_info:
                EventService._validate_dates(mock_event, mock_work_phase, all_phases)

            assert "Actual date should be greater than" in str(exc_info.value)


class TestEventServiceCheckEvent:
    """Test check_event method."""

    def test_check_event_skip_logic(self, app, db):
        """Test check_event when SKIP_EVENT_LOGIC is True."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.dict(app.config, {"SKIP_EVENT_LOGIC": True}):
                result = EventService.check_event({"work_id": 1})

                assert result["subsequent_event_push_required"] is False
                assert result["phase_end_push_required"] is False
                assert result["days_pushed"] == 0


class TestEventServiceFindWorkPhaseEvents:
    """Test _find_work_phase_events method."""

    def test_find_work_phase_events(self, app):
        """Test filtering events by work phase id."""
        with app.app_context():
            from datetime import datetime

            mock_event1 = MagicMock()
            mock_event1.event_configuration.work_phase_id = 1
            mock_event1.actual_date = datetime(2024, 1, 15)
            mock_event1.anticipated_date = datetime(2024, 1, 10)
            mock_event1.id = 1

            mock_event2 = MagicMock()
            mock_event2.event_configuration.work_phase_id = 2
            mock_event2.actual_date = datetime(2024, 2, 15)
            mock_event2.anticipated_date = datetime(2024, 2, 10)
            mock_event2.id = 2

            mock_event3 = MagicMock()
            mock_event3.event_configuration.work_phase_id = 1
            mock_event3.actual_date = datetime(2024, 3, 15)
            mock_event3.anticipated_date = datetime(2024, 3, 10)
            mock_event3.id = 3

            all_events = [mock_event1, mock_event2, mock_event3]

            result = EventService._find_work_phase_events(all_events, 1)

            assert len(result) == 2
            assert all(e.event_configuration.work_phase_id == 1 for e in result)


class TestEventServiceFindEvents:
    """Test find_events method."""

    def test_find_events_with_work_phase(self, app, db):
        """Test finding events with work_phase_id filter."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'query') as mock_query:
                mock_query.join.return_value.filter.return_value.all.return_value = []

                from api.models import PRIMARY_CATEGORIES
                result = EventService.find_events(
                    work_id=1,
                    work_phase_id=1,
                    event_categories=PRIMARY_CATEGORIES
                )

                assert isinstance(result, list)


class TestEventServiceWillActionAddPhase:
    """Test _will_action_add_a_phase method."""

    def test_will_action_add_phase_no_actual_date(self, app, db):
        """Test returns False when event has no actual date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.actual_date = None

            result = EventService._will_action_add_a_phase(mock_event)

            assert result is False


PHASE_START = datetime(2026, 1, 1, tzinfo=pytz.utc)


def _milestone(position=EventPositionEnum.INTERMEDIATE, role=None, actual_date=None, number_of_days=0, **columns):
    """A phase event as the END-date checks read it."""
    event = MagicMock(
        event_position=position.value, actual_date=actual_date, number_of_days=number_of_days, **columns)
    event.event_configuration.work_phase_id = 1
    event.event_configuration.event_position = position
    event.event_configuration.role = role
    return event


class TestEventServiceUpdateEvent:
    """Test update_event method."""

    def test_update_event_not_found(self, app, db):
        """Test updating non-existent event raises error."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'find_by_id', return_value=None):
                with pytest.raises(ResourceNotFoundError):
                    EventService.update_event({}, 999999, push_events=False)

    def test_update_event_inactive(self, app, db):
        """Test updating inactive event raises error."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.is_active = False
            mock_event.as_dict_snapshot.return_value = {}

            mock_work_phase = MagicMock()
            mock_work_phase.work_id = 1

            mock_event.event_configuration.work_phase_id = 1

            with patch.object(Event, 'find_by_id', return_value=mock_event):
                with patch.object(WorkPhase, 'find_by_id', return_value=mock_work_phase):
                    with patch.object(EventService, 'find_events', return_value=[]):
                        with patch('api.services.event.authorisation.check_auth', return_value=True):
                            with pytest.raises(UnprocessableEntityError) as exc_info:
                                EventService.update_event(
                                    {"name": "Updated"},
                                    1,
                                    push_events=False
                                )

                            assert "inactive" in str(exc_info.value)

    @pytest.mark.parametrize("requires_responsibility", [True, False])
    def test_end_date_over_time_needs_responsibility_when_phase_requires_one(
        self, app, db, requires_responsibility
    ):  # pylint: disable=unused-argument
        """An END date on a non-legislated phase over its time is refused only when the phase requires one."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            start = datetime(2026, 1, 1, tzinfo=pytz.utc)

            phase = MagicMock(
                id=1, work_id=1, legislated=False, number_of_days=10, is_completed=False, is_suspended=False,
                requires_overage_responsibility=requires_responsibility,
            )
            start_event = _milestone(EventPositionEnum.START, actual_date=start)
            end_event = _milestone(EventPositionEnum.END, is_active=True)
            end_event.as_dict_snapshot.return_value = {}
            end_event.update.side_effect = RuntimeError("past the overage check")

            with patch.object(Event, 'find_by_id', return_value=end_event), \
                    patch.object(WorkPhase, 'find_by_id', return_value=phase), \
                    patch.object(EventService, 'find_events', return_value=[start_event, end_event]), \
                    patch.object(EventService, '_completes_work', return_value=False), \
                    patch('api.services.event.authorisation.check_auth', return_value=True), \
                    patch('api.services.event.PhaseOverageResponsibilityService.find_by_work_phase_id',
                          return_value=[]):
                expected = UnprocessableEntityError if requires_responsibility else RuntimeError
                with pytest.raises(expected):
                    EventService.update_event(
                        {"actual_date": start + timedelta(days=20)}, 1, push_events=False
                    )

    @pytest.mark.parametrize(
        "end_day, extension_days, suspended_days, resumed, has_responsibility, message",
        [
            (20, 0, 0, True, False, "at least 10 days"),
            (20, 0, 0, True, True, "at least 10 days"),
            (20, 9, 0, True, True, "at least 1 day first"),
            (20, 10, 0, True, False, "without an Overage Responsibility"),
            (20, 10, 0, True, True, None),
            (25, 0, 15, True, False, None),
            (27, 0, 15, True, False, "at least 2 days"),
            (25, 0, 15, False, False, "at least 15 days"),
        ],
    )
    def test_end_date_over_time_limit_needs_an_extension_in_a_legislated_phase(
        self, app, db, end_day, extension_days, suspended_days, resumed, has_responsibility, message
    ):  # pylint: disable=unused-argument,too-many-arguments,too-many-locals
        """A legislated phase over its 10 days, not counting resumed suspensions, needs extensions covering it.

        A responsibility isn't enough, and over its original 10 days an extension isn't either.
        """
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            phase, end_event, events = _legislated_phase(extension_days, suspended_days, resumed)
            phase.requires_overage_responsibility = True
            end_event.is_active = True
            end_event.as_dict_snapshot.return_value = {}
            end_event.update.side_effect = RuntimeError("past the overage check")

            with patch.object(Event, 'find_by_id', return_value=end_event), \
                    patch.object(WorkPhase, 'find_by_id', return_value=phase), \
                    patch.object(EventService, 'find_events', return_value=events), \
                    patch.object(EventService, '_completes_work', return_value=False), \
                    patch('api.services.event.authorisation.check_auth', return_value=True), \
                    patch('api.services.event.PhaseOverageResponsibilityService.find_by_work_phase_id',
                          return_value=[MagicMock()] if has_responsibility else []):
                expected = UnprocessableEntityError if message else RuntimeError
                with pytest.raises(expected) as exc_info:
                    EventService.update_event(
                        {"actual_date": PHASE_START + timedelta(days=end_day)}, 1, push_events=False
                    )
                if message:
                    assert message in str(exc_info.value)


def _legislated_phase(extension_days, suspended_days, resumed, extension_dated=True):
    """A 10-day legislated phase started on PHASE_START, with an extension, a suspension and an END."""
    phase = MagicMock(id=1, work_id=1, legislated=True, number_of_days=10, is_completed=False, is_suspended=False,
                      requires_overage_responsibility=False)
    events = [
        _milestone(EventPositionEnum.START, actual_date=PHASE_START),
        _milestone(role="TIME_LIMIT_EXTENSION", number_of_days=extension_days,
                   actual_date=PHASE_START + timedelta(days=2) if extension_dated else None),
        _milestone(role="TIME_LIMIT_RESUMPTION", number_of_days=suspended_days,
                   actual_date=PHASE_START + timedelta(days=3 + suspended_days) if resumed else None),
        _milestone(EventPositionEnum.END),
    ]
    return phase, events[-1], events


class TestEventServiceExtensionDaysRequired:
    """Test the date check's extension_days_required."""

    @pytest.mark.parametrize(
        "end_day, extension_days, suspended_days, resumed, expected",
        [
            (5, 0, 0, True, 0),
            (20, 0, 0, True, 10),
            (20, 9, 0, True, 1),
            (20, 10, 0, True, 0),
            (25, 0, 15, True, 0),
            (27, 0, 15, True, 2),
            (25, 0, 15, False, 15),
        ],
    )
    def test_gives_the_days_the_end_date_gate_asks_for(
        self, app, end_day, extension_days, suspended_days, resumed, expected
    ):  # pylint: disable=too-many-arguments
        """The same cases as the legislated END gate, which names these days in its refusal."""
        with app.app_context():
            phase, end_event, events = _legislated_phase(extension_days, suspended_days, resumed)
            with patch.object(EventService, 'find_events', return_value=events), \
                    patch.object(EventService, '_completes_work', return_value=False):
                assert EventService._closing_needs(  # pylint: disable=protected-access
                    end_event, {}, PHASE_START + timedelta(days=end_day), phase
                )["extension_days_required"] == expected

    @pytest.mark.parametrize("pending_days, expected", [(10, 0), (7, 3)])
    def test_an_extension_awaiting_approval_counts_toward_the_end(self, app, pending_days, expected):
        """An extension with no actual date is awaiting approval, and covers its days of the overage."""
        with app.app_context():
            phase, end_event, events = _legislated_phase(pending_days, 0, True, extension_dated=False)
            with patch.object(EventService, 'find_events', return_value=events), \
                    patch.object(EventService, '_completes_work', return_value=False):
                assert EventService._closing_needs(  # pylint: disable=protected-access
                    end_event, {}, PHASE_START + timedelta(days=20), phase
                )["extension_days_required"] == expected

    @pytest.mark.parametrize(
        "legislated, position, old_actual, new_actual",
        [
            (False, EventPositionEnum.END, None, True),
            (True, EventPositionEnum.INTERMEDIATE, None, True),
            (True, EventPositionEnum.END, PHASE_START, True),
            (True, EventPositionEnum.END, None, False),
        ],
        ids=["not legislated", "not the end", "end already happened", "no actual date"],
    )
    def test_asks_for_nothing_unless_a_legislated_end_is_being_completed(
        self, app, legislated, position, old_actual, new_actual
    ):  # pylint: disable=too-many-arguments
        """Only an END getting its first actual date can need an extension."""
        with app.app_context():
            phase, end_event, events = _legislated_phase(0, 0, True)
            phase.legislated = legislated
            end_event.event_position = position.value
            with patch.object(EventService, 'find_events', return_value=events), \
                    patch.object(EventService, '_completes_work', return_value=False):
                assert EventService._closing_needs(  # pylint: disable=protected-access
                    end_event, {"actual_date": old_actual}, PHASE_START + timedelta(days=20) if new_actual else None, phase
                )["extension_days_required"] == 0


class TestEventServiceValidateNoExtensionRequiredToCompleteWork:
    """Test the overage check when a work's last phase closes."""

    @pytest.mark.parametrize("resumed, expected", [(True, True), (False, False)])
    def test_the_last_phase_s_suspensions_aren_t_overage(self, app, resumed, expected):
        """A 10-day last phase closed on day 25 isn't over when 15 of those days were a resumed suspension."""
        with app.app_context():
            phase, end_event, events = _legislated_phase(0, 15, resumed)
            end_event.actual_date = PHASE_START + timedelta(days=25)
            with patch.object(EventService, '_is_last_phase', return_value=True), \
                    patch.object(EventService, '_will_action_add_a_phase', return_value=False), \
                    patch.object(WorkPhaseService, 'find_work_phases_status', return_value=[{"work_phase": phase}]), \
                    patch.object(EventService, 'find_events', return_value=events):
                assert EventService._validate_no_extension_required_to_complete_work(  # pylint: disable=protected-access
                    end_event, phase, [phase], throw_error=False) is expected


class TestEventServiceFindAllCalendarEvents:
    """Test find_all_calendar_events method."""

    def test_find_all_calendar_events(self, app, db):
        """Test finding all calendar events."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            from api.models.dashboard_search_options import EventCalendarSearchOptions

            mock_search_options = MagicMock(spec=EventCalendarSearchOptions)

            with patch.object(EventService, '_serialize_event', return_value={"id": 1}):
                with patch('api.models.Work.fetch_all_works_by_calendar_search_criteria') as mock_works:
                    mock_works.return_value = ([], 0)

                    with patch('api.models.Event.fetch_all_events_by_calendar_search_criteria') as mock_events:
                        mock_events.return_value = ([], 0)

                        result = EventService.find_all_calendar_events(mock_search_options)

                        assert "items" in result
                        assert "total" in result
                        assert result["total"] == 0


class TestEventServiceFindAnticipatedDateMin:
    """Test _find_anticipated_date_min method."""

    def test_find_anticipated_date_min_start_event_start_phase(self, app, db):
        """Test returns MIN_WORK_START_DATE for start event in start phase."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.START.value

            mock_phase = MagicMock()
            mock_phase.id = 1
            mock_phase.work.start_date = datetime(2024, 1, 1, tzinfo=pytz.utc)

            all_phases = [mock_phase]

            result = EventService._find_anticipated_date_min(mock_event, mock_phase, all_phases)

            from api.application_constants import MIN_WORK_START_DATE
            expected = datetime.strptime(MIN_WORK_START_DATE, "%Y-%m-%d").replace(tzinfo=pytz.utc)
            assert result == expected

    def test_find_anticipated_date_min_not_start(self, app, db):
        """Test returns work start date for non-start event."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.INTERMEDIATE.value

            work_start = datetime(2024, 1, 1, tzinfo=pytz.utc)
            mock_phase = MagicMock()
            mock_phase.id = 1
            mock_phase.work.start_date = work_start

            all_phases = [mock_phase]

            result = EventService._find_anticipated_date_min(mock_event, mock_phase, all_phases)

            assert result == work_start


class TestEventServiceFindActualDateMin:
    """Test _find_actual_date_min method."""

    def test_find_actual_date_min_start_event_start_phase(self, app, db):
        """Test returns MIN_WORK_START_DATE for start event in start phase."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.START.value

            mock_phase = MagicMock()
            mock_phase.id = 1
            mock_phase.start_date = datetime(2024, 1, 1, tzinfo=pytz.utc)

            all_phases = [mock_phase]

            result = EventService._find_actual_date_min(mock_event, mock_phase, all_phases)

            from api.application_constants import MIN_WORK_START_DATE
            expected = datetime.strptime(MIN_WORK_START_DATE, "%Y-%m-%d").replace(tzinfo=pytz.utc)
            assert result == expected

    def test_find_actual_date_min_not_start(self, app, db):
        """Test returns phase start date for non-start event."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.event_configuration.event_position.value = EventPositionEnum.INTERMEDIATE.value

            phase_start = datetime(2024, 1, 1, tzinfo=pytz.utc)
            mock_phase = MagicMock()
            mock_phase.id = 2
            mock_phase.start_date = phase_start

            mock_first_phase = MagicMock()
            mock_first_phase.id = 1

            all_phases = [mock_first_phase, mock_phase]

            result = EventService._find_actual_date_min(mock_event, mock_phase, all_phases)

            assert result == phase_start


class TestEventServiceGetNumberOfDaysToBePushed:
    """Test _get_number_of_days_to_be_pushed method."""

    def test_get_number_of_days_extension_no_actual(self, app, db):
        """Test extension event returns 0 when no actual date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            from api.models.event_category import EventCategoryEnum

            mock_event = MagicMock()
            mock_event.actual_date = None
            mock_event.anticipated_date = datetime(2024, 2, 1)
            mock_event.number_of_days = 30
            mock_event.event_configuration.event_category_id = EventCategoryEnum.EXTENSION.value

            mock_work_phase = MagicMock()

            result = EventService._get_number_of_days_to_be_pushed(mock_event, None, mock_work_phase)

            assert result == 0

    @pytest.mark.parametrize("phase_completed, expected", [(False, 30), (True, 0)])
    def test_get_number_of_days_extension_with_actual(self, app, db, phase_completed, expected):
        """A dated extension pushes its days, unless its phase is complete: approved late, it only adds time allowed."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            from api.models.event_category import EventCategoryEnum

            mock_event = MagicMock()
            mock_event.actual_date = datetime(2024, 2, 1)
            mock_event.anticipated_date = datetime(2024, 2, 1)
            mock_event.number_of_days = 30
            mock_event.event_configuration.event_category_id = EventCategoryEnum.EXTENSION.value

            mock_work_phase = MagicMock(is_completed=phase_completed)

            result = EventService._get_number_of_days_to_be_pushed(mock_event, None, mock_work_phase)

            assert result == expected

    def test_get_number_of_days_suspension_time_limit(self, app, db):
        """Test suspension time limit returns 0."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role
            from api.models.event_category import EventCategoryEnum
            from api.models.event_type import EventTypeEnum

            mock_event = MagicMock()
            mock_event.actual_date = datetime(2024, 2, 1)
            mock_event.anticipated_date = datetime(2024, 2, 1)
            mock_event.number_of_days = 30
            mock_event.event_configuration.event_category_id = EventCategoryEnum.SUSPENSION.value
            mock_event.event_configuration.event_type_id = EventTypeEnum.TIME_LIMIT_SUSPENSION.value

            mock_work_phase = MagicMock()

            result = EventService._get_number_of_days_to_be_pushed(mock_event, None, mock_work_phase)

            assert result == 0


class TestEventServicePushEvents:
    """Test _push_events method."""

    def test_push_events_skips_locked(self, app, db):
        """Test pushing events skips locked milestones."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            source_event = MagicMock()
            source_event.id = 1

            # Event with actual date (locked)
            locked_event = MagicMock()
            locked_event.id = 2
            locked_event.actual_date = datetime(2024, 1, 15)
            locked_event.anticipated_date = datetime(2024, 1, 15)

            # Event without actual date (unlocked)
            unlocked_event = MagicMock()
            unlocked_event.id = 3
            unlocked_event.actual_date = None
            unlocked_event.anticipated_date = datetime(2024, 2, 15)

            phase_events = [source_event, locked_event, unlocked_event]

            with patch.object(EventService, '_handle_child_events'):
                EventService._push_events(phase_events, 10, source_event, [])

            # Locked event should not be modified
            assert locked_event.anticipated_date == datetime(2024, 1, 15)
            # Unlocked event should be pushed
            assert unlocked_event.anticipated_date == datetime(2024, 2, 25)


class TestEventServicePushSubsequentEvents:
    """Test _push_subsequent_events method."""

    @staticmethod
    def _event(event_id, work_phase_id, position, anticipated, actual=None):
        event = MagicMock()
        event.id = event_id
        event.anticipated_date = anticipated
        event.actual_date = actual
        event.event_position = position.value
        event.event_configuration.work_phase_id = work_phase_id
        event.event_configuration.event_position.value = position.value
        event.event_configuration.event_category_id = None
        return event

    @staticmethod
    def _push(event, work_phases, all_work_events, current_work_phase, delta, old_data):
        with patch(
            "api.services.event.EventConfigurationService.find_all_configurations_by_work",
            return_value=[],
        ), patch.object(EventService, "_handle_child_events"):
            EventService._push_subsequent_events(
                event, work_phases, all_work_events, 0, current_work_phase, delta, old_data,
            )

    @pytest.mark.parametrize("legislated", [False, True])
    def test_end_event_actual_date_keeps_current_phase_end(self, app, legislated):
        """Test a late END actual date with push does not push the completed phase end date."""
        with app.app_context():
            old_anticipated = datetime(2025, 12, 18, tzinfo=pytz.utc)
            new_actual = datetime(2026, 10, 15, tzinfo=pytz.utc)
            delta = (new_actual - old_anticipated).days

            # _handle_work_phase_for_end_phase_end_event has already completed the phase
            current_phase = WorkPhase(
                id=1, start_date=datetime(2025, 11, 18, tzinfo=pytz.utc),
                end_date=new_actual, legislated=legislated, is_completed=True,
            )
            next_phase = WorkPhase(
                id=2, start_date=datetime(2026, 1, 1, tzinfo=pytz.utc),
                end_date=datetime(2026, 2, 1, tzinfo=pytz.utc), legislated=False,
            )
            start = self._event(
                1, 1, EventPositionEnum.START, datetime(2025, 11, 18, tzinfo=pytz.utc),
                datetime(2025, 11, 18, tzinfo=pytz.utc),
            )
            end = self._event(2, 1, EventPositionEnum.END, new_actual, new_actual)
            next_start = self._event(3, 2, EventPositionEnum.START, datetime(2026, 1, 1, tzinfo=pytz.utc))

            self._push(
                end, [current_phase, next_phase], [start, end, next_start], current_phase, delta,
                {"anticipated_date": old_anticipated, "actual_date": None},
            )

            assert current_phase.end_date == new_actual
            assert next_phase.start_date == datetime(2026, 1, 1, tzinfo=pytz.utc) + timedelta(days=delta)
            assert next_phase.end_date == datetime(2026, 2, 1, tzinfo=pytz.utc) + timedelta(days=delta)
            assert next_start.anticipated_date == datetime(2026, 1, 1, tzinfo=pytz.utc) + timedelta(days=delta)
            assert end.actual_date == new_actual
            assert end.anticipated_date == new_actual

    @pytest.mark.parametrize("legislated", [False, True])
    def test_end_event_anticipated_date_pushes_current_phase_end(self, app, legislated):
        """Test moving the END anticipated date of a phase that is not completed shifts the phase end date."""
        with app.app_context():
            old_anticipated = datetime(2026, 2, 1, tzinfo=pytz.utc)
            new_anticipated = datetime(2026, 3, 1, tzinfo=pytz.utc)
            delta = (new_anticipated - old_anticipated).days

            current_phase = WorkPhase(
                id=1, start_date=datetime(2026, 1, 1, tzinfo=pytz.utc),
                end_date=old_anticipated, legislated=legislated, is_completed=False,
            )
            next_phase = WorkPhase(
                id=2, start_date=datetime(2026, 2, 2, tzinfo=pytz.utc),
                end_date=datetime(2026, 4, 1, tzinfo=pytz.utc), legislated=False,
            )
            start = self._event(
                1, 1, EventPositionEnum.START, datetime(2026, 1, 1, tzinfo=pytz.utc),
                datetime(2026, 1, 1, tzinfo=pytz.utc),
            )
            end = self._event(2, 1, EventPositionEnum.END, new_anticipated)
            next_start = self._event(3, 2, EventPositionEnum.START, datetime(2026, 2, 2, tzinfo=pytz.utc))

            self._push(
                end, [current_phase, next_phase], [start, end, next_start], current_phase, delta,
                {"anticipated_date": old_anticipated, "actual_date": None},
            )

            assert current_phase.end_date == new_anticipated
            assert next_phase.start_date == datetime(2026, 2, 2, tzinfo=pytz.utc) + timedelta(days=delta)
            assert next_phase.end_date == datetime(2026, 4, 1, tzinfo=pytz.utc) + timedelta(days=delta)
            assert end.anticipated_date == new_anticipated
            assert end.actual_date is None

    def test_moved_event_pushes_events_it_passes(self, app):
        """Test moving a milestone past later milestones still pushes them."""
        with app.app_context():
            old_date = datetime(2026, 1, 10, tzinfo=pytz.utc)
            new_date = datetime(2026, 3, 20, tzinfo=pytz.utc)
            delta = (new_date - old_date).days

            phase = WorkPhase(
                id=1, start_date=datetime(2026, 1, 1, tzinfo=pytz.utc),
                end_date=datetime(2026, 6, 1, tzinfo=pytz.utc), legislated=False,
            )
            start = self._event(1, 1, EventPositionEnum.START, datetime(2026, 1, 1, tzinfo=pytz.utc))
            moved = self._event(2, 1, EventPositionEnum.INTERMEDIATE, new_date)
            feb = self._event(3, 1, EventPositionEnum.INTERMEDIATE, datetime(2026, 2, 1, tzinfo=pytz.utc))
            mar = self._event(4, 1, EventPositionEnum.INTERMEDIATE, datetime(2026, 3, 1, tzinfo=pytz.utc))

            self._push(
                moved, [phase], [start, moved, feb, mar], phase, delta,
                {"anticipated_date": old_date, "actual_date": None},
            )

            assert feb.anticipated_date == datetime(2026, 2, 1, tzinfo=pytz.utc) + timedelta(days=delta)
            assert mar.anticipated_date == datetime(2026, 3, 1, tzinfo=pytz.utc) + timedelta(days=delta)
            assert start.anticipated_date == datetime(2026, 1, 1, tzinfo=pytz.utc)
            assert moved.anticipated_date == new_date
            assert phase.end_date == datetime(2026, 6, 1, tzinfo=pytz.utc) + timedelta(days=delta)


class TestEventServiceFindEventIndex:
    """Test find_event_index method."""

    def test_find_event_index_found(self, app, db):
        """Test finding event index when event exists."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.id = 100
            mock_event.actual_date = datetime(2024, 1, 15)
            mock_event.anticipated_date = datetime(2024, 1, 10)
            mock_event.event_configuration.work_phase_id = 1

            mock_phase = MagicMock()
            mock_phase.id = 1

            result = EventService.find_event_index([mock_event], mock_event, mock_phase)

            assert result == 0

    def test_find_event_index_not_found(self, app, db):
        """Test finding event index when event doesn't exist at start."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event1 = MagicMock()
            mock_event1.id = 100
            mock_event1.actual_date = datetime(2024, 1, 15)
            mock_event1.anticipated_date = datetime(2024, 1, 10)
            mock_event1.event_configuration.work_phase_id = 1

            mock_event2 = MagicMock()
            mock_event2.id = 200
            mock_event2.actual_date = None
            mock_event2.anticipated_date = datetime(2024, 2, 15)
            mock_event2.event_configuration.work_phase_id = 1

            mock_phase = MagicMock()
            mock_phase.id = 1

            result = EventService.find_event_index([mock_event1], mock_event2, mock_phase)

            # Event gets added to array, so result should be >= 0
            assert result >= 0


class TestEventServiceFindEventIndexInArray:
    """Test _find_event_index_in_array method."""

    def test_find_event_index_in_array_found(self, app):
        """Test finding event index in array when found."""
        with app.app_context():
            mock_event1 = MagicMock()
            mock_event1.id = 1
            mock_event2 = MagicMock()
            mock_event2.id = 2
            mock_event3 = MagicMock()
            mock_event3.id = 3

            events = [mock_event1, mock_event2, mock_event3]

            result = EventService._find_event_index_in_array(events, mock_event2)

            assert result == 1

    def test_find_event_index_in_array_not_found(self, app):
        """Test finding event index in array when not found."""
        with app.app_context():
            mock_event1 = MagicMock()
            mock_event1.id = 1
            mock_event2 = MagicMock()
            mock_event2.id = 2
            target_event = MagicMock()
            target_event.id = 99

            events = [mock_event1, mock_event2]

            result = EventService._find_event_index_in_array(events, target_event)

            assert result == -1


class TestEventServiceCreateEvent:
    """Test create_event method."""

    def test_create_event_invalid_work(self, app, db):
        """Test creating event with invalid work raises error."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            from api.services.work import WorkService

            with patch.object(WorkService, 'find_by_id', return_value=None):
                with pytest.raises(Exception):
                    EventService.create_event({
                        "work_id": 999,
                        "anticipated_date": "2024-01-15",
                    })


class TestEventServiceDeleteEvent:
    """Test delete_event method."""

    def test_delete_event_not_found(self, app, db):
        """Test deleting non-existent event raises error."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'find_by_id', return_value=None):
                with pytest.raises(Exception):
                    EventService.delete_event(999)


class TestEventServiceBulkDeleteMilestones:
    """Test bulk_delete_milestones method."""

    def test_bulk_delete_milestones_empty_list(self, app, db):
        """Test bulk delete with empty list returns success message."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            result = EventService.bulk_delete_milestones([])

            assert result == "Deleted successfully"


class TestEventServiceFindNextMilestoneEvent:
    """Test find_next_milestone_event_by_work_phase_id method."""

    def test_find_next_milestone_event_none(self, app, db):
        """Test finding next milestone when none exists."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'query') as mock_query:
                mock_query.join.return_value.filter.return_value.order_by.return_value.first.return_value = None

                result = EventService.find_next_milestone_event_by_work_phase_id(999)

                assert result is None


class TestEventServiceFindStartAtValue:
    """Test _find_start_at_value method."""

    def test_find_start_at_value_zero(self, app):
        """Test finding start_at value for 0."""
        with app.app_context():
            result = EventService._find_start_at_value("0", 30)
            assert result == 0

    def test_find_start_at_value_number(self, app):
        """Test finding start_at value for numeric string."""
        with app.app_context():
            result = EventService._find_start_at_value("30", 30)
            assert result == 30

    def test_find_start_at_value_expression(self, app):
        """Test finding start_at value for expression."""
        with app.app_context():
            result = EventService._find_start_at_value("number_of_days / 2", 30)
            # Should evaluate to 15
            assert result == 15


class TestEventServiceProcessActions:
    """Test _process_actions method."""

    def test_process_actions_no_actual_date(self, app, db):
        """Test processing actions when event has no actual date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            mock_event = MagicMock()
            mock_event.actual_date = None
            mock_event.event_configuration.actions = []

            # Should not raise
            EventService._process_actions(mock_event)


class TestEventServiceFindEventsByDate:
    """Test find_events_by_date method."""

    def test_find_events_by_date(self, app, db):
        """Test finding events by date."""
        with app.app_context():
            g.jwt_oidc_token_info = TestJwtClaims.staff_admin_role

            with patch.object(Event, 'query') as mock_query:
                mock_query.filter.return_value.filter.return_value.all.return_value = []

                result = EventService.find_events_by_date(datetime.now())

                assert isinstance(result, list)
