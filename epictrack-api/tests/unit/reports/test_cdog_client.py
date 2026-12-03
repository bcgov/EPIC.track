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
"""Test suite for CDOGClient."""
import json
import os
from unittest.mock import patch

import pytest
import requests

from api.reports.cdog_client import CDOGClient


SETTINGS = {
    "CDOGS_API_ENDPOINT": "https://cdogs.example/api/v2",
    "CDOGS_TOKEN_END_POINT": "https://login.example/token",
    "CDOGS_CLIENT_ID": "client",
    "CDOGS_CLIENT_SECRET": "<CLIENT_SECRET>",
}


def _response(status_code, content):
    """A response from CDOGS or its token endpoint."""
    response = requests.Response()
    response.status_code = status_code
    response._content = content  # pylint: disable=protected-access
    response.url = "https://cdogs.example/api/v2/template/render"
    return response


TOKEN = _response(200, json.dumps({"access_token": "token"}).encode())


def _generate(render_response):
    """Generate a document with CDOGS answering the render with the given response."""
    with patch.dict(os.environ, SETTINGS), \
            patch("api.reports.cdog_client.requests.post", side_effect=[TOKEN, render_response]):
        return CDOGClient().generate_document("Report", {"data": []}, "template")


def test_returns_the_rendered_pdf():
    """A rendered document comes back as its bytes."""
    assert _generate(_response(200, b"%PDF")) == b"%PDF"


@pytest.mark.parametrize("status_code", [401, 500])
def test_a_refused_render_is_an_error(status_code):
    """A refused render raises, so its error text is never saved as the PDF."""
    with pytest.raises(requests.HTTPError):
        _generate(_response(status_code, b'{"detail": "Unauthorized"}'))
