# Import all models here so Alembic's env.py picks them up via Base.metadata
from app.models.abuse import AbuseBan
from app.models.acquisition import UserAcquisition
from app.models.activity import UserActivityDay
from app.models.admissions import Activity, Honor
from app.models.applications import (
    AidOffer,
    AidOfferLine,
    ApplicationDocument,
    AuthorshipEvent,
    DocumentVersion,
    Recommender,
    ReviewAssignment,
    ReviewComment,
    ShortlistItem,
)
from app.models.catalog import CalendarEvent, Institution, Program, Scholarship
from app.models.consent import UserConsent
from app.models.content_view import ContentView
from app.models.credit_transaction import CreditTransaction
from app.models.discussion import DiscussionPost, DiscussionThread, PostConfirmation, PostVote
from app.models.example_resume import ExampleResume
from app.models.feedback import Feedback
from app.models.interview_question import InterviewQuestion, InterviewQuestionDetail
from app.models.invite_code import InviteCode
from app.models.job import Job
from app.models.journey import CourseEntitlement, GuardianLink, JourneyProfile, JourneyWaitlist
from app.models.learning import (
    CompanyGuide,
    LearningLesson,
    LearningModule,
    LearningTrack,
    PracticeProblem,
    PracticeSubmission,
    UserProgress,
)
from app.models.moderation import ContentReport, UserBlock
from app.models.newsletter import NewsletterIssue, NewsletterSubscriber
from app.models.pathwise_kb import PathwiseKBEntry
from app.models.pillar import Pillar, PillarEntry, PillarLink
from app.models.platform_usage import PlatformUsage
from app.models.points import ContentUnlock, PointsTransaction, ReviewVote
from app.models.question_solution import QuestionSolution
from app.models.research import AdvisorWatchlist, CitationCheck, ExternalApiCache, OutreachDraft
from app.models.resume import Resume, ResumeSnapshot
from app.models.signup_event import SignupEvent
from app.models.user import User, UserProfile
from app.models.user_role import UserRole

__all__ = [
    "User",
    "UserProfile",
    "UserRole",
    "ContentView",
    "CreditTransaction",
    "InviteCode",
    "Resume",
    "ResumeSnapshot",
    "PathwiseKBEntry",
    "InterviewQuestion",
    "InterviewQuestionDetail",
    "QuestionSolution",
    "LearningTrack",
    "LearningModule",
    "LearningLesson",
    "UserProgress",
    "PracticeProblem",
    "PracticeSubmission",
    "CompanyGuide",
    "Job",
    "PlatformUsage",
    "ExampleResume",
    "NewsletterSubscriber",
    "NewsletterIssue",
    "UserConsent",
    "ContentReport",
    "UserBlock",
    "AbuseBan",
    "Feedback",
    "PointsTransaction",
    "ContentUnlock",
    "ReviewVote",
    "DiscussionThread",
    "DiscussionPost",
    "PostVote",
    "PostConfirmation",
    "Pillar",
    "PillarEntry",
    "PillarLink",
    "SignupEvent",
    "UserActivityDay",
    "UserAcquisition",
    "JourneyProfile",
    "JourneyWaitlist",
    "GuardianLink",
    "CourseEntitlement",
    "Institution",
    "Program",
    "Scholarship",
    "CalendarEvent",
    "ExternalApiCache",
    "AdvisorWatchlist",
    "OutreachDraft",
    "CitationCheck",
    "ShortlistItem",
    "ApplicationDocument",
    "DocumentVersion",
    "AuthorshipEvent",
    "ReviewAssignment",
    "ReviewComment",
    "Recommender",
    "AidOffer",
    "AidOfferLine",
    "Activity",
    "Honor",
]
