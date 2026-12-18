# Copyright © 2019 Province of British Columbia
#
# Licensed under the Apache License, Version 2.0 (the 'License');
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an 'AS IS' BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""Service to manage Insight."""
from flask import current_app

from api.insights import get_insight_generator
from api.insights.insight_protocol import InsightGenerator
from api.insights.phase_time_limits import phase_time_limits
from api.services import authorisation
from api.utils.roles import Role as KeycloakRole


class InsightService:  # pylint:disable=too-few-public-methods
    """Service to insights related operations"""

    @classmethod
    def fetch_work_insights(cls, group_by: str, filters: list = None, staff_id: int = None):
        """Fetch work insights"""
        cls._check_auth(one_of_roles=[KeycloakRole.VIEW])
        current_app.logger.debug(f"Fetch work insights {group_by=} {filters=} {staff_id=}")
        insight_generator: InsightGenerator = get_insight_generator(
            resource="works", group_by=group_by
        )
        insights = insight_generator().fetch_data(filters=filters, staff_id=staff_id)
        return insights

    @classmethod
    def fetch_assessment_work_insights(cls, group_by: str, staff_id: int = None):
        """Fetch assessment work insights"""
        cls._check_auth(one_of_roles=[KeycloakRole.VIEW])
        current_app.logger.debug(f"Fetch assessment work insights {group_by=}")
        insight_generator: InsightGenerator = get_insight_generator(
            resource="works", group_by=f"assessment_by_{group_by}"
        )
        insights = insight_generator().fetch_data(staff_id=staff_id)
        return insights

    @classmethod
    def fetch_project_insights(cls, group_by: str, filters: list = None, staff_id: int = None):
        """Fetch project insights"""
        cls._check_auth(one_of_roles=[KeycloakRole.VIEW])
        current_app.logger.debug(f"Fetch project insights {group_by=} {filters=} {staff_id=}")
        insight_generator: InsightGenerator = get_insight_generator(
            resource="projects", group_by=group_by
        )
        insights = insight_generator().fetch_data(filters=filters, staff_id=staff_id)
        return insights

    @classmethod
    # pylint: disable=too-many-arguments
    def fetch_phase_insights(cls, group_by: str, filters: list = None, staff_id: int = None, is_underage_toggled: bool = False):
        """Fetch phase insights"""
        cls._check_auth(one_of_roles=[KeycloakRole.VIEW])
        current_app.logger.debug(f"Fetch phase insights {group_by=} {filters=} {staff_id=} {is_underage_toggled=}")
        insight_generator: InsightGenerator = get_insight_generator(
            resource="phases", group_by=group_by
        )
        insights = insight_generator().fetch_data(filters=filters, staff_id=staff_id, is_underage_toggled=is_underage_toggled)
        return insights

    @classmethod
    def fetch_phase_time_limits(cls, staff_id: int = None):
        """Fetch each completed time limit, whether it went over, and whether an extension covered it."""
        cls._check_auth(one_of_roles=[KeycloakRole.VIEW])
        current_app.logger.debug(f"Fetch phase time limits {staff_id=}")
        return phase_time_limits(staff_id)

    @classmethod
    def _check_auth(cls, one_of_roles):
        """Check if user has one of the given roles"""
        authorisation.check_auth(one_of_roles=one_of_roles)
