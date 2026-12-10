"""Work model schema"""
from flask_marshmallow import Schema
from marshmallow import EXCLUDE, fields, pre_dump

from api.models import Staff, Work, WorkIssues, WorkIssueUpdates, WorkPhase, WorkStatus
from api.models.staleness_settings import StalenessTypeEnum
from api.schemas import PositionSchema, RoleSchema
from api.schemas.base import AutoSchemaBase
from api.schemas.ea_act import EAActSchema
from api.schemas.eao_team import EAOTeamSchema
from api.schemas.federal_involvement import FederalInvolvementSchema
from api.schemas.ministry import MinistrySchema
from api.schemas.response.list_type_response import ListTypeResponseSchema
from api.schemas.response.phase_response import PhaseResponseSchema
from api.schemas.response.project_response import ProjectResponseSchema
from api.schemas.response.staff_response import StaffResponseSchema
from api.schemas.staff import StaffSchema
from api.schemas.substitution_act import SubstitutionActSchema
from api.schemas.work_type import WorkTypeSchema
from api.schemas.response.phase_overage_responsibility_response import PhaseOverageResponsibilityResponseSchema
from api.utils.staleness import get_staleness_policy


class WorkPhaseResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Work phase model schema class"""

    class Meta(AutoSchemaBase.Meta):
        """Meta information"""

        model = WorkPhase
        include_fk = True
        unknown = EXCLUDE

    phase = fields.Nested(PhaseResponseSchema)

    visibility = fields.Method("get_visibility")

    requires_overage_responsibility = fields.Boolean(dump_only=True)

    time_limit_kind = fields.Method("get_time_limit_kind")

    day_basis = fields.Method("get_day_basis")

    def get_visibility(self, obj: WorkPhase) -> str:
        """Return value for the visibility"""
        return obj.visibility if isinstance(obj.visibility, str) else obj.visibility.value

    def get_time_limit_kind(self, obj: WorkPhase) -> str:
        """Return the time limit kind's name."""
        return obj.time_limit_kind.value if obj.time_limit_kind else None

    def get_day_basis(self, obj: WorkPhase) -> str:
        """Return the day basis's name."""
        return obj.day_basis.value if obj.day_basis else None


class IndigenousWorkResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Indigenous Work model schema class"""

    class Meta:
        """Meta information"""

        fields = ['id', 'name']

    name = fields.Method("get_name")

    def get_name(self, obj: WorkPhase) -> str:
        """Return the name of the indigenous nation"""
        return obj.indigenous_nation.name if obj.indigenous_nation else ""


class WorkResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Work model schema class"""

    class Meta(AutoSchemaBase.Meta):
        """Meta information"""

        model = Work
        include_fk = True
        unknown = EXCLUDE
        exclude = ("created_by", "updated_at", "updated_by", "is_deleted")

    project = fields.Nested(
        ProjectResponseSchema(exclude=("created_by", "updated_at", "updated_by", "is_deleted")), dump_only=True)
    ministry = fields.Nested(MinistrySchema, dump_only=True)
    eao_team = fields.Nested(EAOTeamSchema, dump_only=True)
    ea_act = fields.Nested(EAActSchema, dump_only=True)
    federal_involvement = fields.Nested(FederalInvolvementSchema, dump_only=True)
    responsible_epd = fields.Nested(StaffSchema, exclude=("position",), dump_only=True)
    work_lead = fields.Nested(StaffSchema, exclude=("position",), dump_only=True)
    work_type = fields.Nested(WorkTypeSchema, dump_only=True)
    current_work_phase = fields.Nested(
        WorkPhaseResponseSchema, dump_only=True
    )
    substitution_act = fields.Nested(SubstitutionActSchema, dump_only=True)
    eac_decision_by = fields.Nested(StaffSchema, exclude=("position",), dump_only=True)
    decision_by = fields.Nested(StaffSchema, exclude=("position",), dump_only=True)
    work_state = fields.Method("get_work_state")
    indigenous_works = fields.List(fields.Nested(IndigenousWorkResponseSchema, dump_only=True))
    rel_staff = fields.List(fields.Nested(StaffSchema, exclude=("position",), dump_only=True))
    anticipated_referral_date = fields.Method("get_anticipated_referral_date")
    title = fields.Method("get_title")

    def get_work_state(self, obj: Work) -> str:
        """Return the work state"""
        return obj.work_state.value if obj.work_state else None

    def get_title(self, obj: Work) -> str:
        """Return the title"""
        return obj.title

    def get_anticipated_referral_date(self, obj) -> str:
        """Return the referral date"""
        dates = self.context.get("referral_dates", {})
        if obj.id in dates:
            return dates[obj.id]
        return obj.anticipated_referral_date

    @pre_dump(pass_many=True)
    def load_referral_dates(self, works, many, **_kwargs):
        """Batch this computed field only when the response actually includes it."""
        if many and "anticipated_referral_date" in self.dump_fields:
            works = list(works)
            self.context["referral_dates"] = Work.anticipated_referral_dates([work.id for work in works])
        return works


class WorkSummaryResponseSchema(Schema):
    """A work, without the staff, team and internal fields the full work response carries"""

    id = fields.Int(metadata={"description": "The id of the work."})
    title = fields.Str(metadata={"description": "Title of the work."})
    simple_title = fields.Str(metadata={"description": "Title of the work without the project and work type."})
    work_type = fields.Nested(ListTypeResponseSchema, metadata={"description": "Type of the work."})
    work_state = fields.Method("get_work_state")
    current_work_phase = fields.Nested(
        ListTypeResponseSchema, metadata={"description": "Phase the work is currently in."}
    )
    start_date = fields.DateTime(metadata={"description": "Start date of the work."})
    decision_date = fields.DateTime(metadata={"description": "Decision date of the work."})
    work_decision_date = fields.DateTime(metadata={"description": "Date the work was decided."})
    report_description = fields.Str(metadata={"description": "Description of the work for reports."})
    epic_description = fields.Str(metadata={"description": "Description of the work for EPIC."})
    decision = fields.Str(metadata={"description": "Outcome of the work's latest decision milestone."})

    def get_work_state(self, obj: Work) -> str:
        """Return the work state"""
        return obj.work_state.value if obj.work_state else None


class WorkStaffRoleResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Schema for allocated staff for work"""

    class Meta(
        AutoSchemaBase.Meta
    ):  # pylint: disable=too-many-ancestors,too-few-public-methods
        """Meta information"""

        model = Staff
        include_fk = True
        unknown = EXCLUDE

    full_name = fields.Method("get_full_name", dump_only=True)
    position = fields.Nested(PositionSchema(), dump_only=True)

    def get_full_name(self, instance):
        """Get the full name"""
        return f"{instance['last_name']}, {instance['first_name']}"

    role = fields.Nested(RoleSchema)

    @pre_dump()
    def convert(self, instance, many):  # pylint: disable=unused-argument
        """Convert the incoming object in to json"""
        staff = StaffResponseSchema().dump(instance.Staff)
        if staff:
            staff["role"] = instance.Role
        return staff


class WorkResourceResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Schema for work"""

    class Meta(
        AutoSchemaBase.Meta
    ):  # pylint: disable=too-many-ancestors,too-few-public-methods
        """Meta information"""

        model = Work
        include_fk = False
        unknown = EXCLUDE

    project = fields.Nested(ProjectResponseSchema(only=("id", "name")))
    eao_team = fields.Nested(EAOTeamSchema, dump_only=True)
    responsible_epd = fields.Nested(StaffSchema, exclude=("position",), dump_only=True)
    work_lead = fields.Nested(StaffSchema, exclude=("position",), dump_only=True)
    staff = fields.Nested(WorkStaffRoleResponseSchema(many=True), dump_default=[])
    title = fields.Str()
    work_state = fields.Method("get_work_state")

    def get_work_state(self, obj: Work) -> str:
        """Return the work state"""
        return obj.work_state.value if obj.work_state else None


class WorkPhaseByIdResponseSchema(Schema):
    """Schema for additional work phase details"""

    work_phase = fields.Nested(WorkPhaseResponseSchema, dump_only=True)


class WorkPhaseEndEventResponseSchema(
    Schema
):
    """Workphase END event model schema class"""

    name = fields.Str(required=True, metadata={"description": "Name of the end milestone event"})
    actual_date = fields.DateTime(allow_none=True, metadata={"description": "Actual date of the event"})
    anticipated_date = fields.DateTime(allow_none=True, metadata={"description": "Anticipated date of the event"})


class WorkPhaseAdditionalInfoResponseSchema(Schema):
    """Schema for additional work phase details"""

    work_phase = fields.Nested(WorkPhaseResponseSchema, dump_only=True)
    total_number_of_days = fields.Number(
        metadata={"description": "Total number of days in the phase"}, required=True
    )
    end_milestone = fields.Nested(
        WorkPhaseEndEventResponseSchema, dump_only=True, metadata={"description": "End milestone of the phase"}
    )
    current_milestone = fields.Str(metadata={"description": "Current milestone in the phase"})
    next_milestone = fields.Str(metadata={"description": "Next milestone in the phase"})
    next_milestone_date = fields.DateTime(metadata={"description": "Anticipated date of the next milestone"})
    milestone_progress = fields.Number(metadata={"description": "Milestone progress"})
    decision_milestone = fields.Str(metadata={"description": "Last completed decision milestone in the phase"})
    decision = fields.Str(metadata={"description": "Decision taken in the decision milestone"})
    decision_milestone_date = fields.DateTime(
        metadata={"description": "Actual date of last completed decision milestone in the phase"}
    )
    is_last_phase = fields.Number(metadata={"description": "Indicate if this the last phase of the work"})
    days_left = fields.Number(
        metadata={"description": "Number of days left in the phase"}
    )
    days_taken = fields.Number(
        metadata={"description": "Number of days taken in the phase"}
    )
    extension_days_needed = fields.Number(
        metadata={"description": "Days of Time Limit Extension a legislated phase still needs to close if it ended today"}
    )
    pending_extension_days = fields.Number(
        metadata={"description": "Days of Time Limit Extension in the phase awaiting approval, with no actual date yet"}
    )
    days_over_limit = fields.Number(
        metadata={"description": "Days taken beyond the phase's original time limit, whatever its extensions allow"}
    )
    extension_days = fields.Number(
        metadata={"description": "Days of dated Time Limit Extensions, across the phases sharing the time limit"}
    )
    awaiting_extension_days = fields.Number(
        metadata={"description": "Days of Time Limit Extensions awaiting approval, across the phases sharing the "
                                 "time limit"}
    )
    time_limit_ends = fields.Date(
        allow_none=True,
        metadata={"description": "For a legislated phase, the last day its time limit's closing phase can end "
                                 "without another Time Limit Extension"}
    )
    planned_extension_days = fields.Number(
        metadata={"description": "Days of Time Limit Extension the time limit needs if its closing phase ends on its "
                                 "planned end, less those awaiting approval"}
    )
    overage_responsibility_needed = fields.Boolean(
        metadata={"description": "Whether the phase needs an Overage Responsibility to close, if it ended today"}
    )
    extension_awaiting_approval = fields.Boolean(
        metadata={"description": "On the work's last phase, whether a Time Limit Extension in the work still awaits "
                                 "approval, which stops the work completing"}
    )
    shares_time_limit_with = fields.List(
        fields.Str(), metadata={"description": "The other phases sharing the phase's legislated time limit"}
    )
    shared_time_limit = fields.Number(
        allow_none=True,
        metadata={"description": "The time limit the phases share, their limits added up, when the phase shares one"}
    )
    overage_responsibility = fields.Nested(
        PhaseOverageResponsibilityResponseSchema(many=True),
        metadata={"description": "Responsibility for any overage in the phase"}
    )


class WorkPhaseTemplateAvailableResponse(Schema):
    """Schema for work phase template available response"""

    template_available = fields.Boolean(
        metadata={"description": "Is template available"}, required=True
    )
    task_added = fields.Boolean(
        metadata={"description": "Is task added already"}, required=True
    )


class WorkStatusResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Work status model schema class"""

    class Meta(AutoSchemaBase.Meta):
        """Meta information"""

        model = WorkStatus
        include_fk = True
        unknown = EXCLUDE

    staleness = fields.Method("get_staleness", dump_only=True)

    def get_staleness(self, obj: WorkStatus) -> str:
        """Return the staleness of the work status"""
        if not obj:
            return None
        return get_staleness_policy(StalenessTypeEnum.STATUS).classify(obj.posted_date)


class WorkIssueUpdatesResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Work Issues model schema class"""

    class Meta(AutoSchemaBase.Meta):
        """Meta information"""

        model = WorkIssueUpdates
        include_fk = True
        unknown = EXCLUDE

    staleness = fields.Method("get_staleness", dump_only=True)

    def get_staleness(self, obj: WorkIssueUpdates) -> str:
        """Return the staleness of the work issue update"""
        if not obj:
            return None
        return get_staleness_policy(StalenessTypeEnum.ISSUES).classify(obj.posted_date)


class WorkIssuesResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Work Issues model schema class"""

    class Meta(AutoSchemaBase.Meta):
        """Meta information"""

        model = WorkIssues
        include_fk = True
        unknown = EXCLUDE

    updates = fields.Nested(WorkIssueUpdatesResponseSchema(many=True), dump_default=[])


class WorkIssuesLatestUpdateResponseSchema(
    AutoSchemaBase
):  # pylint: disable=too-many-ancestors,too-few-public-methods
    """Work Issues model schema class"""

    class Meta(AutoSchemaBase.Meta):
        """Meta information"""

        model = WorkIssues
        include_fk = True
        unknown = EXCLUDE

    latest_update = fields.Nested(WorkIssueUpdatesResponseSchema(), dump_default=[])
