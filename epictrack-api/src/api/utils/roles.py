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
"""Role definitions."""
from enum import Enum


class Role(Enum):
    """User Role."""

    # Keycloak Based roles
    VIEW = 'view'
    LIMITED_VIEW = 'limited_view'
    CREATE = 'create'
    DELETE = 'delete'
    EDIT = 'edit'
    EXTENDED_EDIT = 'extended_edit'
    CORRECT_DATES = 'correct_dates'
    MANAGE_USERS = 'manage_users'
    MANAGE_TEMPLATES = 'manage_templates'


class Membership(Enum):
    """User Position/Roles in EAO"""

    EPD = 1
    LEAD = 2
    ANALYST = 3
    FNCAIRT = 4
    OTHER = 5
    TEAM_CO_LEAD = 6
    TEAM_MEMBER = 'TEAM_MEMBER'


class ElevatedRole(Enum):
    """User Elevated Role"""

    MANAGE_FIRST_NATIONS = 1
