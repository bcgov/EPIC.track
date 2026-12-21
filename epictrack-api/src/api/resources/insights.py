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
"""Resource for Insight endpoints."""
from http import HTTPStatus

from flask import jsonify, request
from flask_restx import Namespace, Resource, cors

from api.schemas import request as req
from api.services.insights import InsightService
from api.utils import auth, profiletime
from api.utils.util import cors_preflight


API = Namespace("insights", description="Insights")


@cors_preflight("GET, POST")
@API.route("/works", methods=["GET", "POST", "OPTIONS"])
class Works(Resource):
    """Endpoint resource to return work insights"""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def post():
        """Return work insights based on group by param."""
        args = req.WorkInsightRequestQueryParameterSchema().load(request.json)
        staff_id = args.get("staff_id", None)
        work_insights = InsightService.fetch_work_insights(args["group_by"], args["filters"], staff_id)
        return jsonify(work_insights), HTTPStatus.OK


@cors_preflight("POST")
@API.route("/projects", methods=["POST", "OPTIONS"])
class Projects(Resource):
    """Endpoint resource to return project insights"""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def post():
        """Return project insights based on group by param."""
        args = req.ProjectInsightRequestQueryParameterSchema().load(request.json)
        staff_id = args.get("staff_id", None)
        project_insights = InsightService.fetch_project_insights(args["group_by"], args["filters"], staff_id)
        return jsonify(project_insights), HTTPStatus.OK


@cors_preflight("POST")
@API.route("/phases", methods=["POST", "OPTIONS"])
class Phases(Resource):
    """Endpoint resource to return phase insights"""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def post():
        """Return phase insights based on group by param."""
        args = req.PhaseInsightRequestQueryParameterSchema().load(request.json)
        phase_insights = InsightService.fetch_phase_insights(**args)
        return jsonify(phase_insights), HTTPStatus.OK


@cors_preflight("GET")
@API.route("/phase-time-limits", methods=["GET", "OPTIONS"])
class PhaseTimeLimits(Resource):
    """Endpoint resource to return each completed time limit, extended or not"""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def get():
        """Return each completed time limit, whether it went over, and whether an extension covered it."""
        args = req.PhaseTimeLimitInsightQueryParameterSchema().load(request.args)
        return jsonify(InsightService.fetch_phase_time_limits(args.get("staff_id"))), HTTPStatus.OK
