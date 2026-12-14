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

"""Test suite for meta endpoints."""
from http import HTTPStatus
from urllib.parse import urljoin


API_BASE_URL = '/api/v1/'


def test_get_info(client):
    """Test get meta info."""
    url = urljoin(API_BASE_URL, 'meta/info')
    result = client.get(url)
    assert result.status_code == HTTPStatus.OK


def test_a_browser_may_send_its_token_for_info(client):
    """The web sends its token, so the browser asks first whether it may."""
    url = urljoin(API_BASE_URL, 'meta/info')
    result = client.options(url, headers={
        'Origin': 'https://track.example',
        'Access-Control-Request-Method': 'GET',
        'Access-Control-Request-Headers': 'authorization',
    })
    assert result.status_code == HTTPStatus.OK
    assert 'GET' in result.headers.get('Access-Control-Allow-Methods', '')
    assert 'authorization' in result.headers.get('Access-Control-Allow-Headers', '').lower()
