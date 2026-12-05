from __future__ import annotations

from functools import cached_property

from app.agents import RecruitmentReActAgent
from app.config import Settings, get_settings
from app.database import SupabaseProvider
from app.repositories import CandidateRepository, ConversationRepository, EmailCandidateRepository, EmployeeRepository, KnowledgeRepository, RecruitmentRepository
from app.services.candidate_chat_service import CandidateChatService
from app.services import (
    CandidateService,
    AuthService,
    ConversationService,
    ConsultantInboxService,
    EmailService,
    EmailWorkflowService,
    R2StorageService,
    CVTextService,
    FacebookMessengerService,
    KnowledgeService,
    KnowledgeAdminService,
    KnowledgeIngestionService,
    LLMService,
    MessengerService,
    PromptService,
    TestUserService,
)
from app.tools.load_candidate import LoadCandidateTool
from app.tools.handoff_consultant import HandoffToConsultantTool
from app.tools.prompt_task import (
    DraftEmailTool,
    ExtractCVTool,
    InspectRecruitmentEmailTool,
    MatchCandidateTool,
    ValidateResponseTool,
)
from app.tools.read_email import ReadUnreadEmailTool
from app.tools.record_interaction import RecordInteractionTool
from app.tools.registry import ToolRegistry
from app.tools.retrieve_knowledge import RetrieveKnowledgeTool
from app.tools.send_email import SendEmailTool
from app.tools.schedule_interview import ScheduleInterviewTool
from app.tools.update_candidate import UpdateCandidateTool
from app.tools.update_job_interest import UpdateJobInterestTool


class Container:
    """Small composition root; domain modules do not construct dependencies."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @cached_property
    def llm(self) -> LLMService:
        return LLMService(self.settings)

    @cached_property
    def prompts(self) -> PromptService:
        return PromptService(self.settings.prompt_dir)

    @cached_property
    def database(self) -> SupabaseProvider:
        return SupabaseProvider(self.settings)

    @cached_property
    def recruitment_repository(self) -> RecruitmentRepository:
        return RecruitmentRepository(self.database.client)

    @cached_property
    def auth_service(self) -> AuthService:
        return AuthService(
            EmployeeRepository(self.database.client),
            self.settings.app_auth_secret,
            self.settings.auth_session_hours,
        )

    @cached_property
    def facebook_messenger_service(self) -> FacebookMessengerService:
        return FacebookMessengerService(self.settings)

    @cached_property
    def candidate_service(self) -> CandidateService:
        return CandidateService(
            CandidateRepository(self.database.client),
            ConversationRepository(self.database.client),
            self.recruitment_repository,
        )

    @cached_property
    def conversation_service(self) -> ConversationService:
        return ConversationService(
            ConversationRepository(self.database.client),
            self.recruitment_repository,
        )

    @cached_property
    def consultant_inbox_service(self) -> ConsultantInboxService:
        return ConsultantInboxService(
            ConversationRepository(self.database.client),
            EmployeeRepository(self.database.client),
            CandidateRepository(self.database.client),
            self.facebook_messenger_service,
            self.recruitment_repository,
        )

    @cached_property
    def messenger_service(self) -> MessengerService:
        return MessengerService(
            self.agent,
            CandidateRepository(self.database.client),
            ConversationRepository(self.database.client),
            EmployeeRepository(self.database.client),
            self.facebook_messenger_service,
        )

    @cached_property
    def candidate_chat_service(self) -> CandidateChatService:
        return CandidateChatService(self.messenger_service, self.conversation_service, self.settings.app_auth_secret)

    @cached_property
    def test_user_service(self) -> TestUserService:
        return TestUserService(
            CandidateRepository(self.database.client),
            ConversationRepository(self.database.client),
        )

    @cached_property
    def knowledge_service(self) -> KnowledgeService:
        return KnowledgeService(
            KnowledgeRepository(self.database.client), self.llm, self.settings
        )

    @cached_property
    def knowledge_admin_service(self) -> KnowledgeAdminService:
        repository = KnowledgeRepository(self.database.client)
        ingestion = KnowledgeIngestionService(
            repository,
            self.llm,
            self.settings.gemini_embedding_model,
            self.settings.knowledge_dir.parent,
            self.recruitment_repository,
        )
        return KnowledgeAdminService(repository, ingestion, self.settings.knowledge_dir)

    @cached_property
    def email_service(self) -> EmailService:
        return EmailService(self.settings)

    @cached_property
    def email_workflow_service(self) -> EmailWorkflowService:
        return EmailWorkflowService(
            self.email_service,
            R2StorageService(self.settings),
            CVTextService(),
            EmailCandidateRepository(self.database.client),
            self.llm,
            self.prompts,
        )

    @cached_property
    def tools(self) -> ToolRegistry:
        email_service = self.email_service
        return ToolRegistry(
            [
                LoadCandidateTool(self.candidate_service),
                RetrieveKnowledgeTool(self.knowledge_service),
                UpdateCandidateTool(self.candidate_service),
                UpdateJobInterestTool(self.candidate_service),
                RecordInteractionTool(self.conversation_service),
                ScheduleInterviewTool(self.candidate_service, self.conversation_service),
                HandoffToConsultantTool(self.conversation_service),
                InspectRecruitmentEmailTool(self.llm, self.prompts),
                ExtractCVTool(self.llm, self.prompts),
                MatchCandidateTool(self.llm, self.prompts),
                DraftEmailTool(self.llm, self.prompts),
                ValidateResponseTool(self.llm, self.prompts),
                ReadUnreadEmailTool(email_service),
                SendEmailTool(email_service),
            ]
        )

    @cached_property
    def agent(self) -> RecruitmentReActAgent:
        return RecruitmentReActAgent(
            self.llm,
            self.prompts,
            self.tools,
            max_steps=self.settings.max_agent_steps,
        )


container = Container()
