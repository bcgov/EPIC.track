"""Classes for specific report types."""

from datetime import datetime, timedelta
from io import BytesIO
from os import path
from typing import Dict, List, Optional
import copy

from operator import attrgetter
from dateutil import parser
from flask import current_app
from pytz import utc
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import NextPageTemplate, Paragraph, Table, TableStyle
from reportlab.platypus.doctemplate import BaseDocTemplate, PageTemplate
from reportlab.platypus.frames import Frame
from sqlalchemy import and_, Exists, func, not_, or_, select
from sqlalchemy.dialects.postgresql import INTERVAL
from sqlalchemy.orm import aliased

from api.models import Event, Project, Work, WorkStatus, WorkType, db
from api.models.event_category import EventCategoryEnum
from api.models.event_configuration import EventConfiguration
from api.models.event_type import EventTypeEnum
from api.models.phase_code import PhaseVisibilityEnum
from api.models.special_field import EntityEnum, SpecialField
from api.models.staleness_settings import StalenessSettings, StalenessTypeEnum
from api.models.work import WorkStateEnum
from api.models.work_issues import WorkIssues
from api.models.work_issue_updates import WorkIssueUpdates
from api.models.work_phase import WorkPhase
from api.services.special_field import SpecialFieldService
from api.services.work_issues import WorkIssuesService
from api.schemas import response as res
from api.utils.constants import CANADA_TIMEZONE
from api.utils.enums import StalenessEnum
from api.utils.util import process_data
from api.utils.draftjs_extractor import draftjs_extractor

from .event_rules import DELEGATIONS, thirty_sixty_ninety_decisions, thirty_sixty_ninety_referrals
from .report_factory import ReportFactory


# pylint:disable=not-callable,no-member


class ThirtySixtyNinetyReport(ReportFactory):
    """EA 30-60-90 Report Generator"""

    def __init__(self, filters, color_intensity):
        """Initialize the ReportFactory"""
        data_keys = [
            "actual_date",
            "anticipated_decision_date",
            "decision_information",
            "event_configuration_id",
            "event_date",
            "event_description",
            "event_id",
            "event_title",
            "event_type_id",
            "milestone_id",
            "pecp_explanation",
            "project_id",
            "project_name",
            "status_date_updated",
            "work_id",
            "work_report_title",
            "work_short_description",
            "work_status_text",
        ]
        group_by = "work_id"
        self.event_order = {
            "decision_referral": 1,
            "work_issue": 2,
            "pcp": 3,
            "other": 4,
        }
        super().__init__(
            color_intensity=color_intensity,
            filters=filters,
            data_keys=data_keys,
            group_by=group_by,
            template_name=None
                        )
        self.report_date = None
        self.report_title = "30-60-90"
        self.pecp_configuration_ids = (
            db.session.execute(
                select(EventConfiguration.id).where(
                    EventConfiguration.event_category_id == EventCategoryEnum.PCP.value,
                )
            )
            .scalars()
            .all()
        )
        self.decision_configuration_ids = (
            db.session.execute(
                select(EventConfiguration.id).where(thirty_sixty_ninety_decisions())
            )
            .scalars()
            .all()
        )
        self.high_profile_work_issue_work_ids = (
            db.session.execute(
                select(WorkIssues.work_id).where(
                    WorkIssues.is_active.is_(True),
                    WorkIssues.is_deleted.is_(False),
                    WorkIssues.is_high_priority.is_(True),
                    WorkIssues.is_resolved.is_(False)
                )
            )
            .scalars()
            .all()
        )

    def _fetch_data(self, report_date, include_first_phase):
        """Fetches the relevant data for EA 30-60-90 Report"""
        report_date = report_date.astimezone(CANADA_TIMEZONE)
        max_date = report_date + timedelta(days=93)
        next_pecp_query = self._get_next_pcp_query(report_date, max_date)
        valid_event_ids = self._get_valid_event_ids(report_date, include_first_phase)
        work_issue_work_ids = self._get_valid_work_issue_work_ids()
        latest_status_updates = self._get_latest_status_update_query()
        sh_project_name = aliased(SpecialField)

        results_qry = (
            Work.query.filter(
                Work.is_active.is_(True),
                Work.is_deleted.is_(False),
                Work.work_state.in_(
                    [WorkStateEnum.IN_PROGRESS.value, WorkStateEnum.SUSPENDED.value]
                ),
            )
            .join(Project, Work.project)
            # special history project name
            .outerjoin(sh_project_name, and_(
                sh_project_name.entity_id == Work.project_id,
                sh_project_name.entity == EntityEnum.PROJECT.value,
                sh_project_name.time_range.contains(report_date),
                sh_project_name.field_name == "name"
            ))
            .join(WorkType, Work.work_type)
            .outerjoin(
                Event,
                and_(
                    Event.work,
                    Event.id.in_(valid_event_ids),
                ),)
            .outerjoin(EventConfiguration, EventConfiguration.id == Event.event_configuration_id)
            .outerjoin(latest_status_updates, latest_status_updates.c.work_id == Work.id)
            .outerjoin(next_pecp_query, next_pecp_query.c.work_id == Work.id)
            .outerjoin(WorkStatus, WorkStatus.work_id == Work.id)
            .filter(
                or_(
                    # Include Works with valid work issues
                    Work.id.in_(work_issue_work_ids),
                    # Include Works with valid events
                    and_(
                        Event.id.isnot(None),
                        Event.id.in_(valid_event_ids),
                    ),
                )
            )
            .add_columns(
                func.coalesce(sh_project_name.field_value, Project.name).label("project_name"),
                WorkType.report_title.label("work_report_title"),
                (
                    Event.anticipated_date
                    + func.cast(func.concat(func.coalesce(Event.number_of_days, 0), " DAYS"), INTERVAL)
                ).label("anticipated_decision_date"),
                Event.actual_date.label("actual_date"),
                Work.report_description.label("work_short_description"),
                Event.notes.label("decision_information"),
                Event.description.label("event_description"),
                next_pecp_query.c.topic.label("pecp_explanation"),
                latest_status_updates.c.posted_date.label("status_date_updated"),
                latest_status_updates.c.description.label("work_status_text"),
                Work.id.label("work_id"),
                Event.id.label("event_id"),
                Event.name.label("event_title"),
                func.coalesce(Event.actual_date, Event.anticipated_date).label(
                    "event_date"
                ),
                EventConfiguration.id.label("event_configuration_id"),
                EventConfiguration.event_type_id.label("event_type_id"),
                EventConfiguration.event_category_id.label("milestone_id"),
                Project.id.label("project_id"),
            )
        )

        return results_qry.all()

    def _format_data(self, data: List[Dict], report_title: Optional[str] = None) -> Dict:
        """
        Formats and categorizes event data into 30-, 60-, and 90-day intervals based on event dates.

        This method processes the provided data by:
        1. Resolving multiple events using `_resolve_multiple_events`.
        2. Updating work issues for the first event using `_update_work_issues`.
        3. Categorizing the formatted events into 30-, 60-, and 90-day intervals relative to the report date.
        4. Retrieving and applying project-specific history to the earliest event in each interval.
        """
        data = super()._format_data(data)
        data = self._update_work_issues(data)
        data = self._resolve_multiple_events(data)
        data = self._format_notes(data)
        # Initialize response buckets and get first events for project history lookup
        response = {"30": [], "60": [], "90": []}
        works = [group["items"][0] for group in data]
        project_special_history = self._get_project_special_history(works)

        # Interval cutoffs in days
        intervals = [
            (30, "30"),
            (60, "60"),
            (93, "90")
        ]

        for group in data:
            first_event = group["items"][0]
            event_date = first_event["event_date"]

            for cutoff, label in intervals:
                if event_date <= self.report_date + timedelta(days=cutoff):
                    special_history = self._get_project_special_history_id(
                        first_event["project_id"],
                        project_special_history[int(label)],
                        event_date
                    )
                    if special_history:
                        first_event["project_name"] = special_history.field_value
                    response[label].append(group)
                    break  # Stop after the first matching bucket

        # Sort each group by event date
        for groups in response.values():
            groups.sort(key=lambda work: work["items"][0]["event_date"])

        return response

    def _update_work_issues(self, data) -> List[WorkIssues]:
        """Combine the result with work issues"""
        work_ids = set((work["group"] for work in data))
        work_issues = WorkIssuesService.find_work_issues_by_work_ids(work_ids)
        for group in data:
            result_item = group["items"][0]
            issue_per_work = [
                issue
                for issue in work_issues
                if issue.work_id == result_item.get("work_id")
                and issue.is_high_priority is True
            ]
            for issue in issue_per_work:
                approved_updates = [
                    issue_update
                    for issue_update in issue.updates
                    if issue_update.is_approved
                ]
                if approved_updates:
                    latest_update = max(approved_updates, key=attrgetter("posted_date"))
                    setattr(issue, "latest_update", latest_update)
                else:
                    setattr(issue, "latest_update", {})

            issues = res.WorkIssuesLatestUpdateResponseSchema(many=True).dump(
                issue_per_work
            )
            # An issue without approved updates dumps latest_update as {"staleness": None}, not {}.
            dates = [
                parser.isoparse(issue["latest_update"]["posted_date"])
                for issue in issues
                if (issue.get("latest_update") or {}).get("posted_date") and not issue.get("is_resolved", False)
            ]
            status_date_updated = result_item.get("status_date_updated")
            if status_date_updated:
                dates.append(status_date_updated)
            result_item["oldest_update"] = min(dates) if dates else None

            result_item["work_issues"] = issues
            # Update all works with the work issues
            for work in group["items"][1:]:
                work["work_issues"] = result_item["work_issues"]
                work["oldest_update"] = result_item["oldest_update"]
        return data

    def _setup_pdf_styles(self):
        """Setup and return PDF styles."""
        current_directory = path.dirname(path.abspath(__file__))
        font_path = path.join(current_directory, "report_templates", "2023_01_01_BCSans-Regular_2f.ttf")
        bold_font_path = path.join(current_directory, "report_templates", "2023_01_01_BCSans-Bold_2f.ttf")
        pdfmetrics.registerFont(TTFont('BCSans', font_path))
        pdfmetrics.registerFont(TTFont('BCSans-Bold', bold_font_path))
        stylesheet = getSampleStyleSheet()
        normal_style = stylesheet["Normal"]
        normal_style.fontSize = 6.5
        normal_style.fontName = 'BCSans'
        subheading_style = ParagraphStyle(
            "subheadings",
            parent=normal_style,
            fontName="BCSans-Bold",
            fontSize=9
        )
        title_style = stylesheet["Heading2"]
        title_style.fontName = 'BCSans'
        title_style.alignment = TA_CENTER
        heading_style = stylesheet["Heading3"]
        heading_style.fontName = 'BCSans'
        heading_style.alignment = TA_CENTER
        return heading_style, normal_style, subheading_style, title_style

    def _setup_pdf_document(self, pdf_stream):
        """Setup and return PDF document."""
        doc = BaseDocTemplate(pdf_stream, pagesize=A4)
        doc.page_width = doc.width + doc.leftMargin * 2
        doc.page_height = doc.height + doc.bottomMargin * 2
        page_table_frame = Frame(
            doc.leftMargin,
            doc.bottomMargin,
            doc.width,
            doc.height,
            id="large_table",
        )
        page_template = PageTemplate(
            id="LaterPages", frames=[page_table_frame], onPage=self.add_default_info
        )
        doc.addPageTemplates(page_template)
        return doc

    def generate_report(
        self, report_date: datetime, return_type, include_first_phase
    ):  # pylint: disable=too-many-locals
        """Generates a report and returns it"""
        self.report_date = report_date.astimezone(utc)
        data = self._fetch_data(report_date + timedelta(days=-3), include_first_phase)
        data = self._format_data(data)
        data = self._update_staleness(data, report_date)
        self._add_next_decisions_and_referrals(data, report_date, include_first_phase)
        if return_type == "json" or not data:
            return process_data(data, return_type)
        pdf_stream = BytesIO()
        heading_style, normal_style, subheading_style, title_style = self._setup_pdf_styles()

        doc = self._setup_pdf_document(pdf_stream)

        story = [NextPageTemplate(["*", "LaterPages"])]
        story.append(Paragraph("30-60-90", title_style))
        story.append(Paragraph("Environmental Assessment Office", heading_style))
        story.append(
            Paragraph(f"Submitted for: {report_date:%B %d, %Y}", heading_style)
        )
        table_data = [[Paragraph("Issue", subheading_style), Paragraph("Status/Next Steps", subheading_style)]]

        data, table_styles = self._get_table_data_and_styles(data, normal_style, subheading_style)
        table_data.extend(data)
        max_column_width = 4 * inch
        table = Table(table_data, colWidths=[None, max_column_width])
        table.setStyle(table_styles)
        story.append(table)
        doc.build(story)
        pdf_stream.seek(0)
        return pdf_stream.getvalue(), f"{self.report_title}_{report_date:%Y_%m_%d}.pdf"

    def add_default_info(self, canvas, doc):
        """Adds default information for each page."""
        canvas.saveState()
        last_updated = self.report_date + timedelta(days=-1)
        canvas.drawString(doc.leftMargin, doc.bottomMargin, "Draft and Confidential")
        canvas.drawRightString(
            doc.page_width - doc.rightMargin,
            doc.bottomMargin,
            f"Last updated: {last_updated:%B %d, %Y}",
        )
        canvas.restoreState()

    def _get_next_pcp_query(self, start_date, end_date):
        """Create and return the subquery for next PCP event based on start and end dates"""
        next_pcp_min_date_query = (
            db.session.query(
                Event.work_id,
                func.min(
                    func.coalesce(Event.actual_date, Event.anticipated_date)
                ).label("min_pcp_date"),
            )
            .filter(
                Event.is_active.is_(True),
                Event.is_deleted.is_(False),
                func.coalesce(Event.actual_date, Event.anticipated_date).between(
                    start_date.date(), end_date.date()
                ),
                Event.event_configuration_id.in_(self.pecp_configuration_ids),
            )
            .group_by(Event.work_id)
            .subquery()
        )

        next_pecp_query = (
            db.session.query(
                Event,
            )
            .join(
                next_pcp_min_date_query,
                and_(
                    next_pcp_min_date_query.c.work_id == Event.work_id,
                    func.coalesce(Event.actual_date, Event.anticipated_date)
                    == next_pcp_min_date_query.c.min_pcp_date,
                ),
            )
            .filter(
                Event.is_active.is_(True),
                Event.is_deleted.is_(False),
                Event.event_configuration_id.in_(self.pecp_configuration_ids),
            )
            .subquery()
        )
        return next_pecp_query

    def _get_valid_work_issue_work_ids(self):
        """Find the works with an open high profile issue that has an approved update, however old"""
        work_ids = (
            db.session.query(WorkIssues.work_id)
            .join(WorkIssueUpdates.work_issue)
            .filter(
                WorkIssues.is_active.is_(True),
                WorkIssues.is_deleted.is_(False),
                WorkIssues.is_high_priority.is_(True),
                WorkIssues.is_resolved.is_(False),
                WorkIssueUpdates.is_approved.is_(True),
                WorkIssueUpdates.posted_date.isnot(None),
            )
        )
        return [wid for (wid,) in work_ids.distinct().all()] or [-1]

    def _get_referral_exists_subquery(self) -> Exists:
        """Subquery to get referral events that have an anticipated date, but no actual (eg. Referral has not yet been made)"""
        return db.session.query(Event.id).filter(
            Event.work_id == Work.id,
            Event.is_active.is_(True),
            Event.is_deleted.is_(False),
            Event.event_configuration.has(event_type_id=EventTypeEnum.REFERRAL.value),
            Event.actual_date.is_(None)
        ).correlate(Work).exists()

    @staticmethod
    def _get_work_phase_filter(include_first_phase):
        """Join condition for an event's phase, leaving out hidden and deleted phases, and intake unless asked for"""
        work_phase_filters = [
            EventConfiguration.work_phase_id == WorkPhase.id,
            WorkPhase.visibility == PhaseVisibilityEnum.REGULAR.value,
            WorkPhase.is_active.is_(True),
            WorkPhase.is_deleted.is_(False),
        ]
        if not include_first_phase:
            work_phase_filters.append(not_(WorkPhase.is_intake))
        return and_(*work_phase_filters)

    def _get_valid_event_ids(self, report_date, include_first_phase) -> List[int]:
        """Find and return set of valid event ids"""
        start_date = report_date - timedelta(days=3)
        end_date = report_date + timedelta(days=93)

        referral_exists_subquery = self._get_referral_exists_subquery()

        minister_decision_late = and_(
            EventConfiguration.event_type_id == EventTypeEnum.MINISTER_DECISION.value,
            thirty_sixty_ninety_decisions(),
            Event.actual_date.is_(None),
            Event.anticipated_date.isnot(None),
            Event.anticipated_date < start_date.date(),
        )

        # A referral not yet made stays on the report after its date passes
        referral_late = and_(
            thirty_sixty_ninety_referrals(),
            Event.actual_date.is_(None),
            Event.anticipated_date.isnot(None),
            Event.anticipated_date < start_date.date(),
        )

        decision_pending_referral_made = and_(
            thirty_sixty_ninety_decisions(),
            Event.actual_date.is_(None),
            Event.anticipated_date.isnot(None),
            Event.anticipated_date.between(
                (report_date - timedelta(days=1600)).date(),
                end_date.date()
            ),
            ~referral_exists_subquery,
        )

        # High profile or milestone events
        relevant_events = and_(
            func.coalesce(Event.actual_date, Event.anticipated_date).isnot(None),
            func.coalesce(Event.actual_date, Event.anticipated_date).between(
                start_date.date(), end_date.date()
            ),
            or_(
                thirty_sixty_ninety_decisions(),
                and_(
                    Work.is_high_priority.is_(True),
                    EventConfiguration.event_category_id == EventCategoryEnum.PCP.value,
                    EventConfiguration.event_type_id == EventTypeEnum.COMMENT_PERIOD.value
                ),
                and_(
                    Work.is_high_priority.is_(True),
                    Event.high_priority.is_(True),
                    EventConfiguration.event_category_id.not_in([EventCategoryEnum.CALENDAR.value, EventCategoryEnum.FINANCE.value]),
                    EventConfiguration.name.notin_(DELEGATIONS),
                ),
                thirty_sixty_ninety_referrals()
            )
        )

        valid_events = (
            db.session.query(Event.id)
            .join(EventConfiguration, Event.event_configuration)
            .join(Work, Event.work)
            .join(WorkPhase, self._get_work_phase_filter(include_first_phase))
            .filter(
                Event.is_active.is_(True),
                Event.is_deleted.is_(False),
                or_(
                    minister_decision_late,
                    referral_late,
                    decision_pending_referral_made,
                    relevant_events
                ),
            )
        )

        return [e.id for e in valid_events.all()] or [-1]

    def _add_next_decisions_and_referrals(self, data, report_date, include_first_phase):
        """Give each work led by an issue the date and type of its next decision or referral, or None if it has none.

        An issue only leads a work with no decision or referral in the report window, so the date is past the window.
        """
        works = [group["items"][0] for groups in data.values() for group in groups]
        issue_led_works = [work for work in works if work["event_type"] == "work_issue"]
        if not issue_led_works:
            return
        next_events = (
            db.session.query(Event.work_id, Event.anticipated_date, EventConfiguration.event_type_id)
            .join(EventConfiguration, Event.event_configuration)
            .join(Work, Event.work)
            .join(WorkPhase, self._get_work_phase_filter(include_first_phase))
            .filter(
                Event.work_id.in_([work["work_id"] for work in issue_led_works]),
                Event.is_active.is_(True),
                Event.is_deleted.is_(False),
                Event.actual_date.is_(None),
                Event.anticipated_date >= report_date.date(),
                or_(thirty_sixty_ninety_decisions(), thirty_sixty_ninety_referrals()),
            )
            .distinct(Event.work_id)
            .order_by(Event.work_id, Event.anticipated_date, Event.id)
            .all()
        )
        next_by_work = {work_id: (date, event_type_id) for work_id, date, event_type_id in next_events}
        for work in issue_led_works:
            date, event_type_id = next_by_work.get(work["work_id"], (None, None))
            work["next_decision_referral_date"] = date
            work["next_decision_referral_type_id"] = event_type_id

    def _format_key_issues(self, events, style, heading_style):
        """Generates the Key Issues heading and the work's issues, or nothing if it has none"""
        issues = [event for event in events if event["event_type"] == "work_issue"]
        if not issues:
            return []
        tabbed_style = copy.deepcopy(style)
        tabbed_style.leftIndent = 8
        data = [Paragraph("Key Issues", heading_style)]
        for issue in issues:
            data.append(Paragraph(f"{issue['event_date']:%B %d, %Y} - {issue['event_title']}", style))
            if issue["event_description"]:
                data.append(Paragraph(f"Issue Description: {issue['event_description']}", tabbed_style))
        return data

    def _get_event_date_source(self, data):
        """Return the date source"""
        date_sources = {
            "decision_referral": "Decision",
            "pcp": "Comment Period",
            "other": "Milestone",
        }
        if data["event_type_id"] == EventTypeEnum.REFERRAL.value:
            return "Referral"
        return date_sources[data["event_type"]]

    def _format_work_date(self, work) -> str:
        """Return the left column's labelled date, which is never an issue's"""
        if work["event_type"] == "work_issue":
            if not work["next_decision_referral_date"]:
                return "Anticipated Decision/Referral Date: None upcoming"
            work = {
                "event_type": "decision_referral",
                "event_type_id": work["next_decision_referral_type_id"],
                "event_date": work["next_decision_referral_date"],
                "actual_date": None,
            }
        label = f"{self._get_event_date_source(work)} Date"
        if work["event_type"] == "decision_referral" and not work["actual_date"]:
            label = f"Anticipated {label}"
        # Non-breaking spaces, so the narrow column doesn't split the date
        date_text = f"{work['event_date']:%B %d, %Y}".replace(" ", "\N{NO-BREAK SPACE}")
        return f"{label}: {date_text}"

    def _format_table_data(self, period_data, row_index, style):
        """Generates styled table rows for the given period data"""
        # Define a bold style for labels
        style_bold = ParagraphStyle(
            "Bold-Labels",
            parent=style,
            fontName="BCSans-Bold",
        )
        data = []
        for group in period_data:
            events = group["items"]
            work = events[0]
            data.append(
                [
                    [
                        Paragraph(
                            f"{work['project_name']} - {work['work_report_title']}",
                            style_bold,
                        ),
                        Paragraph(self._format_work_date(work), style),
                    ],
                    [
                        Paragraph(
                            ("Description"), style_bold
                        ),
                        Paragraph(
                            (
                                work['work_short_description']
                                if work["work_short_description"]
                                else ""
                            ),
                            style,
                        ),
                        Paragraph(
                            ("Status"), style_bold
                        ),
                        Paragraph(
                            (
                                work['work_status_text']
                                if work["work_status_text"]
                                else ""
                            ),
                            style,
                        ),
                        *self._format_key_issues(events, style, style_bold),
                    ],
                ]
            )
            row_index += 1
        return data, row_index

    def _get_table_data_and_styles(self, data, normal_style, subheading_style):
        """Create and return table data and styles"""
        table_data = []
        styles = []
        row_index = 1
        for period, groups in data.items():
            table_data.append([Paragraph(f"{period} days", subheading_style)])
            styles.append(
                (
                    "SPAN",
                    (0, row_index),
                    (-1, row_index),
                )
            )
            styles.append(("ALIGN", (0, row_index), (-1, row_index), "LEFT"))
            styles.append(
                ("FONTNAME", (0, row_index), (-1, row_index), "BCSans-Bold"),
            )
            row_index += 1
            period_data, row_index = self._format_table_data(
                groups, row_index, normal_style
            )
            table_data.extend(period_data)
        table_style = TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.25, colors.black),
                    ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.black),
                    ("FONTSIZE", (0, 0), (-1, -1), 6.5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                    ("FONTNAME", (0, 2), (-1, -1), "BCSans"),
                    ("FONTNAME", (0, 0), (-1, 1), "BCSans-Bold"),
                    ("WORDWRAP", (0, 0), (-1, -1)),
                ]
                + styles
            )
        return table_data, table_style

    def _get_project_special_history_id(
        self, project_id: int, data: List[dict], date: datetime
    ) -> str:
        """Get the special field history value for project name for given period and date"""
        special_history = next(
            (
                sp_hist
                for sp_hist in data
                if sp_hist.entity_id == project_id and sp_hist.time_range.lower <= date
                and (sp_hist.time_range.upper is None or sp_hist.time_range.upper > date)
            ),
            None,
        )
        return special_history

    def _get_project_ids_by_period(self, data: List[dict]) -> Dict[int, List[int]]:
        """Finds project ids by that fall under 30/60/90 days from report date."""
        periods = {30: [], 60: [], 90: []}
        for index, period in enumerate(periods):
            periods[period] = [
                x.get("project_id")
                for x in data
                if x.get("anticipated_decision_date") is not None
                and x.get("anticipated_decision_date") <= self.report_date + timedelta(days=period)
                and x.get("anticipated_decision_date") >= self.report_date + timedelta(days=index * 30)
            ]
        return periods

    def _get_project_special_history(self, data: List[dict]) -> Dict[int, List]:
        """Find special field entry for given project ids valid for 30/60/90 days from report date."""
        project_ids_by_period = self._get_project_ids_by_period(data)
        periods = {30: [], 60: [], 90: []}
        for index, period in enumerate(periods):
            periods[period] = SpecialFieldService.find_special_history_by_date_range(
                entity=EntityEnum.PROJECT.value,
                field_name="name",
                from_date=self.report_date + timedelta(days=index * 30),
                to_date=self.report_date + timedelta(days=period),
                entity_ids=project_ids_by_period[period],
            )
        return periods

    def _categorize_event(self, event: dict) -> str:
        if event.get("event_configuration_id") in self.decision_configuration_ids or event.get("event_type_id") == EventTypeEnum.REFERRAL.value:
            return "decision_referral"
        if event.get("event_configuration_id") in self.pecp_configuration_ids:
            return "pcp"
        if event.get("event_configuration_id", None):
            return "other"
        return "work_issue"

    def _handle_work_issue_items(self, resolved_events: list, event: dict, work_id: int):
        """Add an item for each open high profile issue with an approved update, however old"""
        work_issues = event.get("work_issues", [])
        if not work_issues or work_id not in self.high_profile_work_issue_work_ids:
            return
        # An issue can lead its work, which goes in no section past the report's last day
        last_day = self.report_date + timedelta(days=93)

        for work_issue in work_issues:
            latest_update = work_issue.get("latest_update")
            if not latest_update:
                current_app.logger.warning(f"Work Issue: {work_issue} missing latest_update.")
                continue
            posted_date_str = latest_update.get("posted_date")
            if not posted_date_str:
                current_app.logger.warning(f"Invalid posted_date for issue latest_update: {latest_update}")
                continue
            try:
                posted_date = datetime.fromisoformat(posted_date_str)
            except ValueError:
                current_app.logger.warning(f"Invalid posted_date format: {posted_date_str}")
                continue
            if (
                not work_issue.get("is_resolved", True)
                and work_issue.get("is_active", False)
                and work_issue.get("is_high_priority", False)
                and posted_date <= last_day
            ):
                # Add this work issue separately
                work_issue_event = copy.deepcopy(event)
                work_issue_event["event_type"] = "work_issue"
                work_issue_event["event_id"] = None
                work_issue_event["event_configuration_id"] = None
                work_issue_event["event_date"] = posted_date
                work_issue_event["event_title"] = work_issue.get("title")
                work_issue_event["event_description"] = latest_update.get("description", "")
                resolved_events.append(work_issue_event)

    def _resolve_multiple_events(self, data: List[Dict]) -> List[Dict]:
        """
        Resolves duplicates and orders multiple events for each work.

        Processes a list of event groups, where each group contains a work_id (`group`) and
        associated events (`items`). Events are categorized and ordered and only one decision or referral is kept
        (see `_choose_decision_referral`). Events are sorted within each work_id group by type and anticipated date.
        """
        resolved_data = []
        for group in data:
            work_id = group['group']
            events = group['items']
            resolved_events = []
            work_issues_handled = False
            decision_referral_events = []
            for event in events:
                event_type = self._categorize_event(event)
                event["event_type"] = event_type
                # if work has both a high profile issue and event on the same report
                if event_type != "work_issue" and not work_issues_handled:
                    # Add issues as separate items in the same work
                    self._handle_work_issue_items(resolved_events, event, work_id)
                    work_issues_handled = True
                if event_type == "decision_referral":
                    decision_referral_events.append(event)
                    continue
                if event_type == "work_issue" and not work_issues_handled:
                    self._handle_work_issue_items(resolved_events, event, work_id)
                    work_issues_handled = True
                    continue
                resolved_events.append(event)

            if decision_referral_events:
                resolved_events.append(self._choose_decision_referral(decision_referral_events))

            if not resolved_events:
                continue
            # Sort the events for each work
            sorted_events = sorted(
                resolved_events,
                key=lambda x: (
                    self.event_order.get(x['event_type']),
                    x.get('event_date', datetime.max)
                )
            )
            resolved_data.append({
                'group': work_id,
                'items': sorted_events
            })
        return resolved_data

    @staticmethod
    def _choose_decision_referral(events: List[Dict]) -> Dict:
        """Return the work's next decision step, whatever order the rows came in.

        A referral not yet made comes first, then a decision not yet made, each the earliest;
        if every one is made, the latest. Ties go to the event id.
        """
        def is_referral(event):
            return event.get("event_type_id") == EventTypeEnum.REFERRAL.value

        def date_and_id(event):
            return event["event_date"], event.get("event_id") or 0

        unmade = [event for event in events if event.get("actual_date") is None]
        for candidates in ([event for event in unmade if is_referral(event)], unmade):
            if candidates:
                return min(candidates, key=date_and_id)
        return max(events, key=date_and_id)

    def _format_notes(self, data: List[Dict]) -> List[Dict]:
        for group in data:
            events = group['items']
            for event in events:
                event_notes = event.get("decision_information", "")
                if event_notes:
                    event["decision_information"] = draftjs_extractor(event_notes)
        return data

    def _update_staleness(self, data: dict, report_date: datetime) -> dict:
        """Calculate the staleness based on report date"""
        staleness_settings = db.session.query(StalenessSettings).filter_by(is_active=True, staleness_type=StalenessTypeEnum.STATUS).one_or_none()
        warning_length = getattr(staleness_settings, "warning_length", 7) or 7
        staleness_length = getattr(staleness_settings, "staleness_length", 10) or 10
        date = report_date.astimezone(CANADA_TIMEZONE)
        for _, work_type_data in data.items():
            for group in work_type_data:
                first_event = group["items"][0]
                if first_event["status_date_updated"]:
                    diff = (date - first_event["status_date_updated"]).days
                    if diff > staleness_length:
                        first_event["status_staleness"] = StalenessEnum.CRITICAL.value
                    elif diff > warning_length:
                        first_event["status_staleness"] = StalenessEnum.WARN.value
                    else:
                        first_event["status_staleness"] = StalenessEnum.GOOD.value
                else:
                    first_event["status_staleness"] = StalenessEnum.CRITICAL.value
        return data
