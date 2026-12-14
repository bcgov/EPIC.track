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
"""Meta information about the service.

Currently this only provides API versioning information
"""
from flask import current_app, jsonify
from flask_restx import Namespace, Resource, cors

from api.utils.run_version import get_run_version
from api.utils.util import cors_preflight


API = Namespace('Meta', description='Metadata')


@cors_preflight('GET')
@API.route('/info', methods=['GET', 'OPTIONS'])
class Info(Resource):
    """Meta information about the overall service."""

    @staticmethod
    @cors.crossdomain(origin='*')
    def get():
        """Return a JSON object with meta information about the Service."""
        version = get_run_version()
        return jsonify(API=f'epictrack_api/{version}', phase_engine=current_app.config["PHASE_ENGINE"])
