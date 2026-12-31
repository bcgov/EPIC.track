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
"""Resource for the work template endpoints."""
from http import HTTPStatus

from flask_restx import Namespace, Resource, cors
from marshmallow import ValidationError

from api.exceptions import BadRequestError
from api.schemas.request.work_template_request import WorkTemplateCheckSchema, WorkTemplateDraftSchema
from api.schemas.response.work_template_response import (
    WorkTemplateResponseSchema, WorkTemplateVersionSchema, change_list, problem_list, version_tree)
from api.services.work_template import WorkTemplateService
from api.utils import auth, profiletime
from api.utils.util import cors_preflight


API = Namespace("work-templates", description="Work templates")


@cors_preflight("GET")
@API.route("", methods=["GET", "OPTIONS"])
class WorkTemplates(Resource):
    """Endpoint resource for work templates."""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def get():
        """Return every work template and its versions."""
        return WorkTemplateResponseSchema(many=True).dump(WorkTemplateService.find_all()), HTTPStatus.OK


def _readable(messages, path=()) -> list:
    """Marshmallow's nested errors as lines such as "Phases 2 name: Length must be between 1 and 250."."""
    if isinstance(messages, dict):
        return [line for key, value in messages.items() for line in _readable(value, (*path, key))]
    place = " ".join(str(part + 1) if isinstance(part, int) else str(part).replace("_", " ") for part in path)
    return [f"{place[:1].upper()}{place[1:]}: {message}" for message in messages]


def _load(schema):
    try:
        return schema.load(API.payload)
    except ValidationError as err:
        raise BadRequestError(" ".join(_readable(err.messages))) from err


def _version(record, tree) -> dict:
    """A version with its phases, milestones, outcomes, effects and problems."""
    return {**WorkTemplateVersionSchema().dump(record), **version_tree(tree),
            "problems": problem_list(WorkTemplateService.problems(tree))}


@cors_preflight("POST")
@API.route("/<int:template_id>/drafts", methods=["POST", "OPTIONS"])
@API.doc(params={"template_id": "The work template's id"})
class WorkTemplateDrafts(Resource):
    """Endpoint resource for a work template's draft."""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def post(template_id):
        """Start a draft from the template's latest published version."""
        record, tree = WorkTemplateService.create_draft(template_id)
        return _version(record, tree), HTTPStatus.CREATED


@cors_preflight("GET, PUT, DELETE")
@API.route("/<int:template_id>/versions/<int:version>", methods=["GET", "PUT", "DELETE", "OPTIONS"])
@API.doc(params={"template_id": "The work template's id", "version": "The version number"})
class WorkTemplateVersion(Resource):
    """Endpoint resource for one version of a work template."""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def get(template_id, version):
        """Return a version with its phases, milestones, outcomes and effects."""
        record, tree = WorkTemplateService.find_version(template_id, version)
        return _version(record, tree), HTTPStatus.OK

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def put(template_id, version):
        """Save a draft, with any problems it still has."""
        record, tree = WorkTemplateService.save_draft(template_id, version, _load(WorkTemplateDraftSchema()))
        return _version(record, tree), HTTPStatus.OK

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def delete(template_id, version):
        """Discard a draft."""
        WorkTemplateService.delete_draft(template_id, version)
        return "", HTTPStatus.NO_CONTENT


@cors_preflight("POST")
@API.route("/<int:template_id>/versions/<int:version>/check", methods=["POST", "OPTIONS"])
@API.doc(params={"template_id": "The work template's id", "version": "The version number"})
class WorkTemplateVersionCheck(Resource):
    """Endpoint resource for checking a draft's unsaved tree."""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def post(template_id, version):
        """Return an unsaved tree's problems, a new work's planned dates, and its changes, saving nothing."""
        result = WorkTemplateService.check_draft(template_id, version, _load(WorkTemplateCheckSchema()))
        changes = result["changes"]
        return {**result, "problems": problem_list(result["problems"]),
                "changes": None if changes is None else change_list(changes)}, HTTPStatus.OK


@cors_preflight("GET")
@API.route("/<int:template_id>/options", methods=["GET", "OPTIONS"])
@API.doc(params={"template_id": "The work template's id"})
class WorkTemplateOptions(Resource):
    """Endpoint resource for what a template's versions can use."""

    @staticmethod
    @cors.crossdomain(origin="*")
    @auth.require
    @profiletime
    def get(template_id):
        """Return what the template's versions can use."""
        return WorkTemplateService.find_options(template_id), HTTPStatus.OK
