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
"""Fixtures for the work plan tests."""
import pytest

from api.models.history import versioned_session
from api.workplan import engine


@pytest.fixture
def history(session):
    """Write history rows in the test's session, as the app's session does. The session fixture doesn't."""
    versioned_session(session)
    return session


@pytest.fixture
def v2(app):
    """Run the v2 engine for one test."""
    app.config["PHASE_ENGINE"] = engine.V2
    yield
    app.config["PHASE_ENGINE"] = engine.V1


@pytest.fixture(params=[engine.V1, engine.V2])
def phase_engine(app, request):
    """Run the test under each engine."""
    app.config["PHASE_ENGINE"] = request.param
    yield request.param
    app.config["PHASE_ENGINE"] = engine.V1
