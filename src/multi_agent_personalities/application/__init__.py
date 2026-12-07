"""Framework-independent application services."""

from multi_agent_personalities.application.translation_service import (
    TranslationError, TranslationResult, translate_conversation,
)

from multi_agent_personalities.application.conversation_service import (
    ConversationResult,
    run_conversation,
    run_mock_conversation,
)

from multi_agent_personalities.application.evaluation_service import (
    PilotPreparationResult,
    prepare_technical_pilot,
)
from multi_agent_personalities.application.investigation_service import (
    GroupDiscussionResult,
    GroupDecisionResult,
    FinalizationResult,
    IndependentAnalysesResult,
    MAX_DISCUSSION_TURNS,
    create_group_decision,
    finalize_investigation,
    reveal_clue,
    run_group_discussion,
    run_independent_analyses,
)
from multi_agent_personalities.application.investigation_ids import (
    DeterministicInvestigationIdFactory,
)
from multi_agent_personalities.application.investigation_visit_service import (
    LeadDiscussionResult,
    LeadFinalizationResult,
    CaseLeadVisitResult,
    CurrentCaseLeadConflictError,
    InvalidCaseLeadReferenceError,
    UnknownCaseLeadReferenceError,
    MAX_LEAD_DISCUSSION_TURNS,
    build_lead_discussion_context,
    continue_lead_discussion,
    create_session,
    finalize_lead_investigation,
    project_lead_conversation,
    resolve_case_lead,
    reveal_information,
    record_group_decision,
    record_hypothesis,
    record_visit_analysis,
    rename_lead,
    visit_lead,
    visit_case_lead,
    visit_playable_case_lead,
    disclose_case_sections,
    pending_case_interaction,
    complete_case_interaction,
    revisit_playable_case_lead,
    supported_case_lead_modes,
    reveal_manual_information,
    GameplayConflictError,
    InvalidGameplayModeError,
    LockedGameplayNodeError,
    ClosedGameplayNodeError,
    GameplayBudgetError,
    ManualRevealForbiddenError,
)
from multi_agent_personalities.application.investigation_mock import (
    HERCULE_POIROT_ID,
    INVESTIGATION_FIXTURE_FILES,
    SHERLOCK_HOLMES_ID,
    InvestigationMockBindings,
    InvestigationMockTask,
    build_investigation_mock_bindings,
)
from multi_agent_personalities.application.investigation_mock_runtime import (
    InvestigationMockCapabilities,
    InvestigationMockRuntime,
    build_investigation_mock_runtime,
    investigation_mock_capabilities,
)
from multi_agent_personalities.application.investigation_tasks import (
    investigation_analysis_task_name,
    investigation_decision_task_name,
    investigation_discussion_task_name,
    investigation_final_theory_task_name,
    investigation_lead_discussion_task_name,
    investigation_lead_final_theory_task_name,
)
from multi_agent_personalities.application.investigation_prompts import (
    InvestigationPromptError,
    InvestigationPromptName,
    InvestigationPromptTemplate,
    load_investigation_prompt,
    render_analyses,
    render_decisions,
    render_discussion_messages,
    render_hypotheses,
    render_investigation_prompt,
    render_persona_context,
    render_visible_clues,
)
from multi_agent_personalities.application.investigation_structured_output import (
    GeneratedAnalysisPayload,
    GeneratedDecisionPayload,
    GeneratedFinalTheoryPayload,
    GeneratedHypothesisPayload,
    StructuredGenerationResult,
    StructuredOutputError,
    parse_structured_generation,
)
from multi_agent_personalities.application.official_conclusion_service import (
    AnswerDraftProvider, ConclusionConflictError, DeterministicAnswerDraftProvider,
    DraftGenerationResult, build_safe_answer_context, confirm_official_score,
    generate_official_answer_drafts, lock_official_answers,
    reveal_official_answer_elements, reveal_official_solution,
    start_official_conclusion, update_official_answer,
)
from multi_agent_personalities.application.resource_consultation_service import (
    ConsultationClosedError, ConsultationConflictError, PlayerOnlyResourceError, ResourceConsultationError,
    UnknownConsultationResourceError, consult_case_resource,
    render_consulted_resource_context, resolved_resource_context,
)

__all__ = [
    "TranslationError", "TranslationResult", "translate_conversation",
    "ConversationResult", "DeterministicInvestigationIdFactory",
    "GeneratedAnalysisPayload", "GeneratedDecisionPayload",
    "GeneratedFinalTheoryPayload", "GeneratedHypothesisPayload",
    # Round result types remain importable only for the legacy Sprint 7 module.
    "HERCULE_POIROT_ID", "INVESTIGATION_FIXTURE_FILES",
    "InvestigationPromptError", "InvestigationPromptName",
    "InvestigationPromptTemplate", "InvestigationMockBindings",
    "InvestigationMockCapabilities", "InvestigationMockRuntime",
    "InvestigationMockTask", "LeadDiscussionResult", "LeadFinalizationResult",
    "CaseLeadVisitResult", "CurrentCaseLeadConflictError",
    "InvalidCaseLeadReferenceError", "UnknownCaseLeadReferenceError",
    "MAX_LEAD_DISCUSSION_TURNS", "PilotPreparationResult",
    "SHERLOCK_HOLMES_ID",
    "StructuredGenerationResult", "StructuredOutputError",
    "create_session", "continue_lead_discussion",
    "finalize_lead_investigation",
    "build_investigation_mock_runtime",
    "investigation_mock_capabilities",
    "build_investigation_mock_bindings", "investigation_analysis_task_name",
    "investigation_decision_task_name", "investigation_discussion_task_name",
    "investigation_final_theory_task_name",
    "investigation_lead_discussion_task_name",
    "investigation_lead_final_theory_task_name",
    "load_investigation_prompt", "parse_structured_generation",
    "prepare_technical_pilot", "render_analyses", "render_decisions",
    "render_discussion_messages", "render_hypotheses",
    "render_investigation_prompt", "render_persona_context",
    "render_visible_clues", "reveal_information",
    "record_group_decision", "record_hypothesis", "record_visit_analysis",
    "rename_lead",
    "project_lead_conversation",
    "resolve_case_lead", "visit_case_lead",
    "visit_playable_case_lead", "disclose_case_sections",
    "pending_case_interaction", "complete_case_interaction",
    "revisit_playable_case_lead",
    "supported_case_lead_modes", "reveal_manual_information",
    "GameplayConflictError", "InvalidGameplayModeError",
    "LockedGameplayNodeError", "ClosedGameplayNodeError",
    "GameplayBudgetError", "ManualRevealForbiddenError",
    "build_lead_discussion_context", "visit_lead",
    "run_conversation", "run_mock_conversation",
    "AnswerDraftProvider", "ConclusionConflictError",
    "DeterministicAnswerDraftProvider", "DraftGenerationResult",
    "build_safe_answer_context", "confirm_official_score",
    "generate_official_answer_drafts", "lock_official_answers",
    "reveal_official_answer_elements", "reveal_official_solution",
    "start_official_conclusion", "update_official_answer",
    "ConsultationClosedError", "ConsultationConflictError", "PlayerOnlyResourceError",
    "ResourceConsultationError", "UnknownConsultationResourceError",
    "consult_case_resource", "render_consulted_resource_context",
    "resolved_resource_context",
]

# These names intentionally remain module attributes until the deferred Sprint 7
# UI rewrite. They are excluded from the authoritative public export contract.
LEGACY_ROUND_APPLICATION_NAMES = (
    "reveal_clue",
    "run_independent_analyses",
    "run_group_discussion",
    "create_group_decision",
    "finalize_investigation",
)
