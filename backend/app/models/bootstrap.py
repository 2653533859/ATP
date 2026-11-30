def load_all_models() -> None:
    """Import every mapped model so SQLAlchemy metadata is complete before use."""
    from app.models.user import User, UserRole
    from app.models.system_setting import SystemSetting
    from app.models.hermes_action import HermesAction
    from app.models.execution_dispatch import ExecutionDispatch
    from app.models.group_run_child import GroupRunChild
    from app.models.project import Project, Module
    from app.models.case import TestCase, CaseStep, TestRun, StepResult, CaseSnapshot
    from app.models.environment import Environment, EnvVariable
    from app.models.device import Device, DeviceGroup, DeviceLease, DevicePackageSnapshot
    from app.models.apk import Apk
    from app.models.suite import TestSuite, SuiteRun
    from app.models.notification import NotificationConfig, NotificationDelivery
    from app.models.mock import MockRule
    from app.models.mock_snapshot import MockRuleSnapshot
    from app.models.bug_tracker import BugTracker
    from app.models.defect import Defect, DefectRunLink
    from app.models.defect_external import DefectExternalLink
    from app.models.audit import AuditLog
    from app.models.execution_command import ExecutionCommand
    from app.models.execution_run_lease import ExecutionRunLease
    from app.models.plan import TestPlan, PlanRun
    from app.models.mobile_special import (
        MobileSpecialTask,
        MobileSpecialRun,
        MobileMetricSample,
        MobileIncident,
        MobileRunArtifact,
        MobileRunEvent,
    )
    from app.models.global_variable import GlobalVariable
    from app.models.storage_policy import StoragePolicy
    from app.models.ai_llm_config import AILLMConfig
    from app.models.dataset import TestDataset, TestDatasetVersion
    from app.models.user_project import UserProject, ProjectRole
    from app.models.dashboard_alert import DashboardAlertRule, DashboardAlertEvent
    from app.models.healing_feedback import HealingFeedbackAggregate
    from app.models.healing_prompt_example import HealingPromptExample
    from app.models.user_setting import UserSetting
    from app.models.performance import PerformanceTest, PerformanceRun, PerformanceMetricSample
    from app.models.performance_node import PerformanceNode
    from app.models.web_assets import WebElementAsset, WebPageObject, WebVisualBaseline
    from app.models.recording_record import RecordingRecord
    from app.models.requirement import TestRequirement, RequirementCaseLink
    from app.models.knowledge import KnowledgeEntry
    from app.models.configuration_revision import ConfigurationRevision
    from app.models.ios import IosApp, IosDevice, IosDeviceLease
    from app.models.hermes import HermesSession
    from app.models.device_agent import RemoteAgent, RemoteAgentDevice
    from app.models.api_key import ApiKey
    from app.models.cloud_sync import CloudRunSummaryModel
    from app.models.remote_node_grant import RemoteNodeGrant
    from app.models.api_schema import ApiSchemaAsset
    from app.models.api_contract_asset import ApiContractAsset
    from app.models.android_agent import (
        AndroidAgentCommand,
        AndroidAgentDraft,
        AndroidAgentEvent,
        AndroidAgentReplay,
        AndroidAgentSession,
    )
    from app.models.workbench import WorkbenchTodoSnooze, WorkbenchArchivedTask
    from app.models.compat_page_set import CompatPageResult, CompatPageSet, CompatVisualRun
    from app.models.desktop_client import ClientDispatchJob, ClientIdempotencyRecord, ClientNode

    _ = (
        User,
        UserRole,
        SystemSetting,
        HermesAction,
        ExecutionDispatch,
        GroupRunChild,
        RemoteAgent,
        RemoteAgentDevice,
        RemoteNodeGrant,
        ApiKey,
        CloudRunSummaryModel,
        ApiSchemaAsset,
        ApiContractAsset,
        Project,
        Module,
        TestCase,
        CaseStep,
        TestRun,
        StepResult,
        CaseSnapshot,
        Environment,
        EnvVariable,
        Device,
        DeviceGroup,
        DeviceLease,
        DevicePackageSnapshot,
        Apk,
        TestSuite,
        SuiteRun,
        NotificationConfig,
        NotificationDelivery,
        MockRule,
        MockRuleSnapshot,
        BugTracker,
        Defect,
        DefectRunLink,
        DefectExternalLink,
        AuditLog,
        ExecutionCommand,
        ExecutionRunLease,
        TestPlan,
        PlanRun,
        MobileSpecialTask,
        MobileSpecialRun,
        MobileMetricSample,
        MobileIncident,
        MobileRunArtifact,
        MobileRunEvent,
        GlobalVariable,
        StoragePolicy,
        AILLMConfig,
        TestDataset,
        TestDatasetVersion,
        UserProject,
        ProjectRole,
        DashboardAlertRule,
        DashboardAlertEvent,
        HealingFeedbackAggregate,
        HealingPromptExample,
        UserSetting,
        PerformanceTest,
        PerformanceRun,
        PerformanceMetricSample,
        PerformanceNode,
        WebElementAsset,
        WebPageObject,
        WebVisualBaseline,
        RecordingRecord,
        TestRequirement,
        RequirementCaseLink,
        KnowledgeEntry,
        ConfigurationRevision,
        IosApp,
        IosDevice,
        IosDeviceLease,
        HermesSession,
        AndroidAgentSession,
        AndroidAgentEvent,
        AndroidAgentCommand,
        AndroidAgentDraft,
        AndroidAgentReplay,
        WorkbenchTodoSnooze,
        WorkbenchArchivedTask,
        CompatPageSet,
        CompatVisualRun,
        CompatPageResult,
        ClientNode,
        ClientDispatchJob,
        ClientIdempotencyRecord,
    )
