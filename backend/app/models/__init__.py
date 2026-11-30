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
    from app.models.device import Device, DeviceLease
    from app.models.apk import Apk
    from app.models.suite import TestSuite, SuiteRun
    from app.models.notification import NotificationConfig, NotificationDelivery
    from app.models.mock import MockRule
    from app.models.bug_tracker import BugTracker
    from app.models.defect import Defect, DefectRunLink
    from app.models.defect_external import DefectExternalLink
    from app.models.configuration_revision import ConfigurationRevision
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
    )
    from app.models.global_variable import GlobalVariable
    from app.models.dashboard_alert import DashboardAlertRule, DashboardAlertEvent
    from app.models.healing_feedback import HealingFeedbackAggregate
    from app.models.healing_prompt_example import HealingPromptExample
    from app.models.performance import PerformanceTest, PerformanceRun, PerformanceMetricSample
    from app.models.performance_node import PerformanceNode
    from app.models.dataset import TestDataset, TestDatasetVersion
    from app.models.web_assets import WebElementAsset, WebPageObject, WebVisualBaseline
    from app.models.recording_record import RecordingRecord
    from app.models.api_schema import ApiSchemaAsset
    from app.models.api_contract_asset import ApiContractAsset
    from app.models.ios import IosApp, IosDevice, IosDeviceLease
    from app.models.device_agent import RemoteAgent, RemoteAgentDevice
    from app.models.desktop_client import ClientDispatchJob, ClientIdempotencyRecord, ClientNode

    _ = (
        HermesAction,
        ExecutionDispatch,
        GroupRunChild,
        RemoteAgent,
        RemoteAgentDevice,
        ClientNode,
        ClientDispatchJob,
        ClientIdempotencyRecord,
        User,
        UserRole,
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
        DeviceLease,
        Apk,
        TestSuite,
        SuiteRun,
        NotificationConfig,
        NotificationDelivery,
        MockRule,
        BugTracker,
        Defect,
        DefectRunLink,
        DefectExternalLink,
        ConfigurationRevision,
        SystemSetting,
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
        GlobalVariable,
        DashboardAlertRule,
        DashboardAlertEvent,
        HealingFeedbackAggregate,
        HealingPromptExample,
        PerformanceTest,
        PerformanceRun,
        PerformanceMetricSample,
        PerformanceNode,
        TestDataset,
        TestDatasetVersion,
        WebElementAsset,
        WebPageObject,
        WebVisualBaseline,
        RecordingRecord,
        ApiSchemaAsset,
        ApiContractAsset,
        IosApp,
        IosDevice,
        IosDeviceLease,
    )
