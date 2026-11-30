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
"""Resource for the kinds of extension and suspension."""
from http import HTTPStatus

from flask import request
from flask_restx import Namespace, Resource, cors

from api.schemas.request.interruption_kind_request import InterruptionKindQueryParameterSchema
from api.schemas.response.interruption_kind_response import InterruptionKindResponseSchema
from api.services.interruption_kind import InterruptionKindService
from api.utils import auth, profiletime
from api.utils.util import cors_preflight


API = Namespace("interruption-kinds", description="Kinds of extension and suspension")


@cors_preflight("GET")
@API.route("", methods=["GET", "OPTIONS"])
@API.doc(params={"work_type_id": "The work type whose rule set's kinds to return"})
class InterruptionKinds(Resource):
    """Endpoint resource for interruption kinds."""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def get():
        """Return the kinds of extension and suspension for a work type."""
        args = InterruptionKindQueryParameterSchema().load(request.args)
        kinds = InterruptionKindService.find_by_work_type(args["work_type_id"])
        return InterruptionKindResponseSchema(many=True).dump(kinds), HTTPStatus.OK
