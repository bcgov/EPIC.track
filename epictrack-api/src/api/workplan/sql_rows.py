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
"""Plain SQL reads for the version 1 builder and the backfills, which migrations run before the models match."""
from typing import Iterable, List, Optional, Tuple

import sqlalchemy as sa


def query_rows(connection, sql: str, **params) -> List[dict]:
    """Run the query and return its rows as dicts."""
    return [dict(row) for row in connection.execute(sa.text(sql), params).mappings()]


# A later version's works have no legacy rows: their settings and effects come from their version.
_ON_VERSION_ONE = (" AND NOT EXISTS (SELECT 1 FROM work_template_versions v"
                   " WHERE v.id = w.template_version_id AND v.version > 1)")


def only_works(work_ids: Optional[Iterable[int]]) -> Tuple[str, dict]:
    """A condition keeping these works (alias w), or every work, that the backfills bring up to date."""
    if work_ids is None:
        return _ON_VERSION_ONE, {}
    return _ON_VERSION_ONE + " AND w.id = ANY(:ids)", {"ids": list(work_ids)}
