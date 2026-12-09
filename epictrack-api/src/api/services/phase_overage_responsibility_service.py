"""Service to manage Phase Overages Responsibility operations"""
from api.exceptions import ResourceNotFoundError
from api.models import WorkPhase, db
from api.models.phase_overage_responsibility import PhaseOverageResponsibility as PhaseOverageResponsibilityModel, OverageResponsibilityEnum
from api.utils.roles import Role as KeycloakRole, Membership
from api.services import authorisation
from api.workplan.shared_limits import sharing_phases


class PhaseOverageResponsibilityService:
    """Service to manage Phase Overages Responsibilities"""

    @classmethod
    def find_all(cls):
        """Find all staff elevated roles"""
        return PhaseOverageResponsibilityModel.find_all(default_filters=False)

    @classmethod
    def find_by_id(cls, identifier: int, is_deleted=False):
        """Find responsibility by ID"""
        item = PhaseOverageResponsibilityModel.find_by_id(identifier, include_deleted=is_deleted)
        if not item:
            raise ResourceNotFoundError(f"PhaseOveragesResponsibility with id '{identifier}' not found")
        return item

    @classmethod
    def find_by_work_phase_id(cls, work_phase_id: int, is_deleted=False):
        """Find the responsibilities for the phase's time limit: on the phase, or on a phase sharing the limit."""
        work_phase = db.session.get(WorkPhase, work_phase_id)
        ids = [phase.id for phase in sharing_phases(work_phase)] if work_phase else [work_phase_id]
        return PhaseOverageResponsibilityModel.query.filter(
            PhaseOverageResponsibilityModel.work_phase_id.in_(ids),
            PhaseOverageResponsibilityModel.is_deleted.is_(is_deleted),
        ).all()

    @staticmethod
    def find_by_work_id(work_id: int, is_deleted=False):
        """Find the responsibilities on every phase of the work."""
        return PhaseOverageResponsibilityModel.query.join(
            WorkPhase, WorkPhase.id == PhaseOverageResponsibilityModel.work_phase_id,
        ).filter(
            WorkPhase.work_id == work_id,
            PhaseOverageResponsibilityModel.is_deleted.is_(is_deleted),
        ).order_by(PhaseOverageResponsibilityModel.id).all()

    @classmethod
    def create(cls, data: dict):
        """Create a new phase overage responsibility"""
        cls._check_auth(data.pop("work_id", None))
        if "responsibility" in data and isinstance(data["responsibility"], str):
            data["responsibility"] = OverageResponsibilityEnum[data["responsibility"]]

        new_item = PhaseOverageResponsibilityModel(**data)
        db.session.add(new_item)
        db.session.commit()
        db.session.refresh(new_item)
        return new_item

    @classmethod
    def update(cls, identifier: int, data: dict):
        """Update an existing responsibility"""
        cls._check_auth(data.pop("work_id", None))
        item = cls.find_by_id(identifier, is_deleted=False)

        has_changes = False
        for key, value in data.items():
            if getattr(item, key) != value:
                setattr(item, key, value)
                has_changes = True

        if has_changes:
            item.save()
        return item

    @classmethod
    def delete(cls, identifier: int, work_id: int):
        """Soft-delete a responsibility"""
        cls._check_auth(work_id=work_id)
        item = cls.find_by_id(identifier)
        item.is_deleted = True
        return item.save()

    @classmethod
    def _check_auth(cls, work_id: int = None):
        """Check if user has extended edit role or is team member"""
        one_of_roles = (
            KeycloakRole.EXTENDED_EDIT.value, Membership.TEAM_MEMBER.value
        )
        authorisation.check_auth(one_of_roles=one_of_roles, work_id=work_id)
