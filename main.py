#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import sys
import time
import json
import argparse
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules import (
    Logger,
    ConfigLoader,
    NotificationManager,
    DatabaseManager,
    DeploymentRequest,
    DeploymentStatus,
    ApprovalStatus,
    AlertLevel,
    generate_deployment_id,
    format_duration,
    PreCheckEngine,
    ApprovalEngine,
    GrayscaleEngine,
    MonitoringEngine,
    RollbackEngine,
    AuditLogger,
    ComplianceChecker,
    ReportGenerator,
)


class DeploymentOrchestrator:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("orchestrator")
        self.db = DatabaseManager()
        self.notification = NotificationManager()

        self.pre_check_engine = PreCheckEngine()
        self.approval_engine = ApprovalEngine()
        self.grayscale_engine = GrayscaleEngine()
        self.monitoring_engine = MonitoringEngine()
        self.rollback_engine = RollbackEngine()
        self.audit_logger = AuditLogger()
        self.compliance_checker = ComplianceChecker()
        self.report_generator = ReportGenerator()

    def create_deployment_request(self, **kwargs) -> DeploymentRequest:
        version = kwargs.get('version')
        if not version:
            raise ValueError("version is required")

        deployment_id = generate_deployment_id(version)

        deployment = DeploymentRequest(
            deployment_id=deployment_id,
            version=version,
            title=kwargs.get('title', f"发布 {version}"),
            description=kwargs.get('description', ''),
            requester=kwargs.get('requester', 'system'),
            requester_email=kwargs.get('requester_email', 'system@hospital.com'),
            channel=kwargs.get('channel', 'normal'),
            emergency_reason=kwargs.get('emergency_reason'),
            change_type=kwargs.get('change_type', 'iteration'),
            affected_modules=kwargs.get('affected_modules', []),
            risk_level=kwargs.get('risk_level', 'medium'),
            test_report_url=kwargs.get('test_report_url'),
            rollback_plan=kwargs.get('rollback_plan', ''),
            metadata=kwargs.get('metadata', {}),
        )

        self.db.create_deployment(deployment)
        self.audit_logger.log_deployment_request(deployment)

        self.logger.info(
            "Deployment request created",
            deployment_id=deployment_id,
            version=version,
            title=deployment.title,
        )

        return deployment

    def run_pre_check(self, deployment_id: str,
                      mock_mode: bool = True) -> Tuple[bool, Any]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        self.db.update_deployment_status(
            deployment_id, DeploymentStatus.PRE_CHECK_IN_PROGRESS
        )
        self.audit_logger.log_pre_check_start(deployment_id)

        self.logger.info(
            "Starting pre-check",
            deployment_id=deployment_id,
            version=deployment.version,
        )

        summary = self.pre_check_engine.run_all_checks(
            deployment, mock_mode=mock_mode
        )

        for result in summary.results:
            self.db.save_pre_check_result(deployment_id, result)

        self.audit_logger.log_pre_check_result(
            deployment_id,
            summary.overall_passed,
            [r.to_dict() for r in summary.results],
        )

        if summary.overall_passed:
            self.db.update_deployment_status(
                deployment_id, DeploymentStatus.PRE_CHECK_PASSED
            )
            self.logger.info(
                "Pre-check passed",
                deployment_id=deployment_id,
                weighted_score=summary.overall_score,
            )
        else:
            self.db.update_deployment_status(
                deployment_id, DeploymentStatus.PRE_CHECK_FAILED
            )
            self.logger.warning(
                "Pre-check failed",
                deployment_id=deployment_id,
                failed_checks=[
                    r.check_name for r in summary.results if not r.passed
                ],
            )

            self.notification.notify_deployment_status(
                deployment,
                "前置校验失败",
                self.pre_check_engine.generate_check_report(summary),
            )

        return summary.overall_passed, summary

    def start_approval_flow(self, deployment_id: str) -> Any:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        if deployment.status not in [
            DeploymentStatus.PRE_CHECK_PASSED,
            DeploymentStatus.APPROVAL_PENDING,
        ]:
            raise ValueError(
                f"Invalid status for approval flow: {deployment.status}"
            )

        self.db.update_deployment_status(
            deployment_id, DeploymentStatus.APPROVAL_IN_PROGRESS
        )
        self.audit_logger.log_approval_start(deployment_id)

        self.logger.info(
            "Starting approval flow",
            deployment_id=deployment_id,
            channel=deployment.channel,
        )

        summary = self.approval_engine.initialize_approval_flow(deployment)

        self.db.update_deployment_status(
            deployment_id, DeploymentStatus.APPROVAL_PENDING
        )

        return summary

    def process_approval(self, deployment_id: str, approver_id: str,
                         action: str, comment: str = None,
                         is_post_signed: bool = False) -> Tuple[bool, Any]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        self.logger.info(
            "Processing approval",
            deployment_id=deployment_id,
            approver_id=approver_id,
            action=action,
        )

        if action == 'approve':
            success, summary = self.approval_engine.approve(
                deployment_id, approver_id, comment, is_post_signed
            )
        elif action == 'reject':
            success, summary = self.approval_engine.reject(
                deployment_id, approver_id, comment
            )
        elif action == 'delegate':
            success, summary = self.approval_engine.delegate(
                deployment_id, approver_id, comment
            )
        else:
            raise ValueError(f"Invalid action: {action}")

        approvals = self.db.get_approvals(deployment_id)
        approval = next(
            (a for a in approvals if a['approver_id'] == approver_id),
            None
        )
        if approval:
            self.audit_logger.log_approval_action(
                deployment_id,
                approval.get('step', 0),
                approval.get('role', ''),
                approver_id,
                action,
                comment,
                is_post_signed,
            )

        if success:
            if summary.all_approved:
                self.db.update_deployment_status(
                    deployment_id, DeploymentStatus.APPROVED
                )
                self.logger.info(
                    "All approvals received",
                    deployment_id=deployment_id,
                )
                self.notification.notify_deployment_status(
                    deployment, "审批全部通过", "可以开始灰度发布"
                )
            elif summary.any_rejected:
                self.db.update_deployment_status(
                    deployment_id, DeploymentStatus.REJECTED
                )
                self.logger.warning(
                    "Deployment rejected",
                    deployment_id=deployment_id,
                )
                self.notification.notify_deployment_status(
                    deployment, "审批被拒绝", f"拒绝原因: {comment}"
                )

        return success, summary

    def start_grayscale_release(self, deployment_id: str,
                                mock_mode: bool = True) -> Any:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        if deployment.status != DeploymentStatus.APPROVED:
            raise ValueError(
                f"Invalid status for grayscale release: {deployment.status}"
            )

        backup_path = self.rollback_engine.create_pre_deployment_backup(
            deployment
        )
        self.logger.info(
            "Pre-deployment backup created",
            deployment_id=deployment_id,
            backup_path=backup_path,
        )

        self.db.update_deployment_status(
            deployment_id, DeploymentStatus.GRAYSCALE_IN_PROGRESS
        )

        summary = self.grayscale_engine.initialize_grayscale(deployment)

        self.logger.info(
            "Grayscale release initialized",
            deployment_id=deployment_id,
            total_phases=summary.total_phases,
        )

        return summary

    def execute_grayscale_phase(self, deployment_id: str, phase_num: int,
                               mock_mode: bool = True) -> Tuple[bool, Any]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        self.logger.info(
            "Executing grayscale phase",
            deployment_id=deployment_id,
            phase=phase_num,
        )

        success, message, phase_result = self.grayscale_engine.execute_phase(
            deployment_id, phase_num, mock_mode=mock_mode
        )

        if success and phase_result:
            self.audit_logger.log_grayscale_start(
                deployment_id,
                phase_num,
                phase_result.departments,
            )

            self.db.update_deployment_status(
                deployment_id,
                DeploymentStatus.GRAYSCALE_IN_PROGRESS,
                current_phase=phase_num,
            )

        return success, phase_result

    def start_monitoring(self, deployment_id: str, phase: int,
                        interval: int = None) -> bool:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        def on_alert(metric_name: str, metric_value: float,
                     threshold: float, alert_level: AlertLevel):
            self.audit_logger.log_monitoring_alert(
                deployment_id, metric_name, metric_value,
                threshold, alert_level
            )

            if alert_level in [AlertLevel.CRITICAL, AlertLevel.DISASTER]:
                self.logger.critical(
                    "Monitoring alert triggered",
                    deployment_id=deployment_id,
                    metric=metric_name,
                    value=metric_value,
                    threshold=threshold,
                    level=alert_level.value,
                )

        def on_circuit_breaker(level: str, reason: str,
                               metrics_data: Dict[str, Any],
                               action: str):
            self.audit_logger.log_circuit_breaker(
                deployment_id, phase, level, reason, action
            )

            if action in ['rollback_current', 'full_rollback']:
                self.logger.warning(
                    "Auto rollback triggered by circuit breaker",
                    deployment_id=deployment_id,
                    level=level,
                    reason=reason,
                )

                scope = 'current_phase' if action == 'rollback_current' else 'full'
                success, message, rollback_result = self.initiate_rollback(
                    deployment_id, phase, reason, scope=scope, auto=True
                )

        self.monitoring_engine.set_alert_callback(on_alert)
        self.monitoring_engine.set_circuit_breaker_callback(on_circuit_breaker)

        success = self.monitoring_engine.start_monitoring(
            deployment_id, phase, interval
        )

        if success:
            self.logger.info(
                "Monitoring started",
                deployment_id=deployment_id,
                phase=phase,
                interval=interval or self.config.get('monitoring.interval', 300),
            )

        return success

    def stop_monitoring(self, deployment_id: str) -> bool:
        success = self.monitoring_engine.stop_monitoring(deployment_id)
        if success:
            self.logger.info(
                "Monitoring stopped",
                deployment_id=deployment_id,
            )
        return success

    def complete_grayscale_phase(self, deployment_id: str, phase: int,
                                 metrics: Dict[str, Any] = None) -> Tuple[bool, Any]:
        self.stop_monitoring(deployment_id)

        success, message, result = self.grayscale_engine.complete_phase(
            deployment_id, phase, metrics
        )

        if success and result:
            self.audit_logger.log_grayscale_phase_complete(
                deployment_id, phase, result.metrics_data
            )

            if result.is_final_phase:
                self.db.update_deployment_status(
                    deployment_id, DeploymentStatus.DEPLOYMENT_COMPLETED
                )

                duration = (datetime.now() - self.db.get_deployment(deployment_id).created_at).total_seconds()
                self.audit_logger.log_deployment_complete(
                    deployment_id, True, duration
                )

                self.logger.info(
                    "Deployment completed successfully",
                    deployment_id=deployment_id,
                )
                self.notification.notify_deployment_status(
                    self.db.get_deployment(deployment_id),
                    "发布成功",
                    f"所有灰度阶段已完成，发布成功。总耗时: {format_duration(duration)}",
                )

        return success, result

    def initiate_rollback(self, deployment_id: str, phase: int,
                         reason: str, scope: str = 'current_phase',
                         backup_path: str = None,
                         auto: bool = False) -> Tuple[bool, str, Any]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        self.stop_monitoring(deployment_id)

        self.db.update_deployment_status(
            deployment_id, DeploymentStatus.ROLLBACK_IN_PROGRESS
        )

        self.audit_logger.log_rollback_start(
            deployment_id, phase, reason, scope, auto
        )

        self.logger.warning(
            "Initiating rollback",
            deployment_id=deployment_id,
            phase=phase,
            reason=reason,
            scope=scope,
            auto=auto,
        )

        success, message, result = self.rollback_engine.initiate_rollback(
            deployment_id, phase, reason, scope, backup_path, auto
        )

        if success and result:
            self.audit_logger.log_rollback_complete(
                deployment_id, phase, result.success,
                result.verification_result.__dict__ if result.verification_result else {}
            )

            if result.success:
                self.db.update_deployment_status(
                    deployment_id, DeploymentStatus.ROLLBACK_COMPLETED
                )

                self.logger.info(
                    "Rollback completed successfully",
                    deployment_id=deployment_id,
                    scope=scope,
                )

                self.notification.notify_deployment_status(
                    deployment,
                    "回滚完成",
                    f"回滚原因: {reason}\n回滚范围: {scope}\n回滚状态: {'成功' if result.success else '失败'}",
                )
            else:
                self.logger.error(
                    "Rollback failed",
                    deployment_id=deployment_id,
                    error=message,
                )

                self.notification.notify_alert(
                    AlertLevel.CRITICAL,
                    "回滚失败",
                    f"发布 {deployment.title} v{deployment.version} 回滚失败: {message}",
                    deployment,
                )

        return success, message, result

    def run_full_deployment(self, deployment: DeploymentRequest,
                           mock_mode: bool = True,
                           auto_approve: bool = False) -> bool:
        self.logger.info(
            "Starting full deployment workflow",
            deployment_id=deployment.deployment_id,
            version=deployment.version,
        )

        try:
            self.logger.info("Step 1: Running pre-check...")
            pre_check_passed, pre_check_summary = self.run_pre_check(
                deployment.deployment_id, mock_mode=mock_mode
            )
            if not pre_check_passed:
                self.logger.error(
                    "Deployment failed at pre-check",
                    deployment_id=deployment.deployment_id,
                )
                return False

            self.logger.info("Step 2: Starting approval flow...")
            approval_summary = self.start_approval_flow(deployment.deployment_id)

            if auto_approve:
                self.logger.info("Auto-approving all steps...")
                for step in approval_summary.steps:
                    for voter in step.get('voters', []):
                        self.process_approval(
                            deployment.deployment_id,
                            voter['id'],
                            'approve',
                            '自动审批',
                        )

            deployment = self.db.get_deployment(deployment.deployment_id)
            while deployment.status == DeploymentStatus.APPROVAL_PENDING:
                self.logger.info("Waiting for approvals...")
                time.sleep(10)
                deployment = self.db.get_deployment(deployment.deployment_id)

            if deployment.status == DeploymentStatus.REJECTED:
                self.logger.error(
                    "Deployment rejected",
                    deployment_id=deployment.deployment_id,
                )
                return False

            if deployment.status != DeploymentStatus.APPROVED:
                self.logger.error(
                    "Unexpected status after approval",
                    deployment_id=deployment.deployment_id,
                    status=deployment.status.value,
                )
                return False

            self.logger.info("Step 3: Starting grayscale release...")
            grayscale_summary = self.start_grayscale_release(
                deployment.deployment_id, mock_mode=mock_mode
            )

            for phase_num in range(1, grayscale_summary.total_phases + 1):
                self.logger.info(
                    f"Step 3.{phase_num}: Executing grayscale phase {phase_num}..."
                )
                success, phase_result = self.execute_grayscale_phase(
                    deployment.deployment_id, phase_num, mock_mode=mock_mode
                )
                if not success or not phase_result:
                    self.logger.error(
                        f"Failed to execute grayscale phase {phase_num}",
                        deployment_id=deployment.deployment_id,
                    )
                    return False

                self.logger.info(
                    f"Step 3.{phase_num}.1: Starting monitoring for phase {phase_num}..."
                )
                self.start_monitoring(deployment.deployment_id, phase_num)

                phase_config = grayscale_summary.phases[phase_num - 1]
                duration = phase_config.get('duration', 3600)
                self.logger.info(
                    f"Step 3.{phase_num}.2: Monitoring for {format_duration(duration)}..."
                )
                time.sleep(min(duration, 60))

                deployment = self.db.get_deployment(deployment.deployment_id)
                if deployment.status == DeploymentStatus.ROLLBACK_COMPLETED:
                    self.logger.warning(
                        "Deployment rolled back during monitoring",
                        deployment_id=deployment.deployment_id,
                    )
                    return False

                self.logger.info(
                    f"Step 3.{phase_num}.3: Completing phase {phase_num}..."
                )
                metrics = self.monitoring_engine.get_current_metrics(
                    deployment.deployment_id
                )
                success, result = self.complete_grayscale_phase(
                    deployment.deployment_id, phase_num, metrics
                )
                if not success:
                    self.logger.error(
                        f"Failed to complete grayscale phase {phase_num}",
                        deployment_id=deployment.deployment_id,
                    )
                    return False

            self.logger.info(
                "Deployment workflow completed successfully",
                deployment_id=deployment.deployment_id,
            )
            return True

        except Exception as e:
            self.logger.error(
                "Deployment workflow failed",
                deployment_id=deployment.deployment_id,
                error=str(e),
            )

            try:
                current_deployment = self.db.get_deployment(deployment.deployment_id)
                if current_deployment and current_deployment.status not in [
                    DeploymentStatus.ROLLBACK_COMPLETED,
                    DeploymentStatus.DEPLOYMENT_COMPLETED,
                ]:
                    self.initiate_rollback(
                        deployment.deployment_id,
                        current_deployment.current_phase or 1,
                        f"发布流程异常: {str(e)}",
                        scope='full',
                    )
            except Exception as rb_e:
                self.logger.error(
                    "Failed to rollback after error",
                    error=str(rb_e),
                )

            return False

    def run_compliance_check(self, deployment_id: str) -> Any:
        self.logger.info(
            "Running compliance check",
            deployment_id=deployment_id,
        )
        return self.compliance_checker.run_compliance_check(deployment_id)

    def generate_report(self, report_type: str,
                        deployment_id: str = None, **kwargs) -> Any:
        self.logger.info(
            "Generating report",
            report_type=report_type,
            deployment_id=deployment_id,
        )

        if report_type == 'deployment_summary':
            if not deployment_id:
                raise ValueError("deployment_id is required for deployment_summary")
            return self.report_generator.generate_deployment_summary(deployment_id)

        elif report_type == 'compliance_audit':
            compliance_report = kwargs.get('compliance_report')
            if not compliance_report and deployment_id:
                compliance_report = self.run_compliance_check(deployment_id)
            return self.report_generator.generate_compliance_audit_report(
                compliance_report
            )

        elif report_type == 'post_mortem':
            if not deployment_id:
                raise ValueError("deployment_id is required for post_mortem")
            return self.report_generator.generate_post_mortem_report(
                deployment_id,
                kwargs.get('issue_description', ''),
                kwargs.get('root_cause', ''),
                kwargs.get('action_items', []),
                kwargs.get('impact'),
            )

        elif report_type == 'weekly_summary':
            return self.report_generator.generate_weekly_summary(
                kwargs.get('start_date'),
                kwargs.get('end_date'),
            )

        else:
            raise ValueError(f"Unknown report type: {report_type}")

    def list_deployments(self, status: str = None, limit: int = 100) -> List[DeploymentRequest]:
        return self.db.list_deployments(status=status, limit=limit)

    def get_deployment(self, deployment_id: str) -> Optional[DeploymentRequest]:
        return self.db.get_deployment(deployment_id)

    def get_audit_trail(self, deployment_id: str = None,
                        limit: int = 500) -> List[Dict[str, Any]]:
        return self.audit_logger.get_audit_trail(deployment_id=deployment_id, limit=limit)


def main():
    parser = argparse.ArgumentParser(
        description="医院高值耗材管理系统版本发布与智能回滚自动化平台"
    )

    subparsers = parser.add_subparsers(dest='command', help='Available commands')

    create_parser = subparsers.add_parser('create', help='创建发布申请')
    create_parser.add_argument('--version', required=True, help='版本号')
    create_parser.add_argument('--title', help='发布标题')
    create_parser.add_argument('--description', help='发布描述')
    create_parser.add_argument('--requester', default='system', help='申请人')
    create_parser.add_argument('--requester-email', default='system@hospital.com', help='申请人邮箱')
    create_parser.add_argument('--channel', choices=['normal', 'hotfix'], default='normal', help='发布通道')
    create_parser.add_argument('--emergency-reason', help='紧急原因（hotfix时需要）')
    create_parser.add_argument('--risk-level', choices=['low', 'medium', 'high'], default='medium', help='风险等级')
    create_parser.add_argument('--affected-modules', nargs='*', default=[], help='受影响模块')

    precheck_parser = subparsers.add_parser('precheck', help='执行前置校验')
    precheck_parser.add_argument('--deployment-id', required=True, help='发布ID')
    precheck_parser.add_argument('--no-mock', action='store_true', help='关闭模拟模式')

    approve_parser = subparsers.add_parser('approve', help='处理审批')
    approve_parser.add_argument('--deployment-id', required=True, help='发布ID')
    approve_parser.add_argument('--approver-id', required=True, help='审批人ID')
    approve_parser.add_argument('--action', choices=['approve', 'reject', 'delegate'], required=True, help='审批动作')
    approve_parser.add_argument('--comment', help='审批意见')
    approve_parser.add_argument('--post-signed', action='store_true', help='事后补签')

    deploy_parser = subparsers.add_parser('deploy', help='执行完整发布流程')
    deploy_parser.add_argument('--version', required=True, help='版本号')
    deploy_parser.add_argument('--title', help='发布标题')
    deploy_parser.add_argument('--channel', choices=['normal', 'hotfix'], default='normal', help='发布通道')
    deploy_parser.add_argument('--requester', default='system', help='申请人')
    deploy_parser.add_argument('--requester-email', default='system@hospital.com', help='申请人邮箱')
    deploy_parser.add_argument('--auto-approve', action='store_true', help='自动审批')
    deploy_parser.add_argument('--no-mock', action='store_true', help='关闭模拟模式')

    grayscale_parser = subparsers.add_parser('grayscale', help='灰度发布管理')
    grayscale_parser.add_argument('--deployment-id', required=True, help='发布ID')
    grayscale_parser.add_argument('--action', choices=['start', 'phase', 'complete'], required=True, help='操作')
    grayscale_parser.add_argument('--phase', type=int, help='阶段编号')
    grayscale_parser.add_argument('--no-mock', action='store_true', help='关闭模拟模式')

    rollback_parser = subparsers.add_parser('rollback', help='执行回滚')
    rollback_parser.add_argument('--deployment-id', required=True, help='发布ID')
    rollback_parser.add_argument('--phase', type=int, default=1, help='当前阶段')
    rollback_parser.add_argument('--reason', required=True, help='回滚原因')
    rollback_parser.add_argument('--scope', choices=['current_phase', 'full', 'specific_depts'], default='current_phase', help='回滚范围')

    report_parser = subparsers.add_parser('report', help='生成报表')
    report_parser.add_argument('--type', choices=['deployment_summary', 'compliance_audit', 'post_mortem', 'weekly_summary'], required=True, help='报表类型')
    report_parser.add_argument('--deployment-id', help='发布ID')
    report_parser.add_argument('--start-date', help='开始日期 YYYY-MM-DD')
    report_parser.add_argument('--end-date', help='结束日期 YYYY-MM-DD')

    list_parser = subparsers.add_parser('list', help='列出发布')
    list_parser.add_argument('--status', help='状态过滤')
    list_parser.add_argument('--limit', type=int, default=100, help='返回数量')

    audit_parser = subparsers.add_parser('audit', help='审计日志')
    audit_parser.add_argument('--deployment-id', help='发布ID')
    audit_parser.add_argument('--limit', type=int, default=500, help='返回数量')
    audit_parser.add_argument('--export', help='导出到文件')

    compliance_parser = subparsers.add_parser('compliance', help='合规检查')
    compliance_parser.add_argument('--deployment-id', required=True, help='发布ID')

    args = parser.parse_args()

    orchestrator = DeploymentOrchestrator()

    try:
        if args.command == 'create':
            deployment = orchestrator.create_deployment_request(
                version=args.version,
                title=args.title,
                description=args.description,
                requester=args.requester,
                requester_email=args.requester_email,
                channel=args.channel,
                emergency_reason=args.emergency_reason,
                risk_level=args.risk_level,
                affected_modules=args.affected_modules,
            )
            print(f"✅ 发布申请创建成功")
            print(f"   发布ID: {deployment.deployment_id}")
            print(f"   版本: {deployment.version}")
            print(f"   标题: {deployment.title}")
            print(f"   状态: {deployment.status.value}")

        elif args.command == 'precheck':
            mock_mode = not args.no_mock
            passed, summary = orchestrator.run_pre_check(
                args.deployment_id, mock_mode=mock_mode
            )
            print(f"{'✅' if passed else '❌'} 前置校验 {'通过' if passed else '失败'}")
            print(f"   加权得分: {summary.overall_score:.2f}")
            for result in summary.results:
                status = '✅' if result.passed else '❌'
                print(f"   {status} {result.check_name}: {result.score:.2f}/{result.threshold}")
                if not result.passed and result.suggestions:
                    for sug in result.suggestions:
                        print(f"      建议: {sug}")

        elif args.command == 'approve':
            success, summary = orchestrator.process_approval(
                args.deployment_id,
                args.approver_id,
                args.action,
                args.comment,
                args.post_signed,
            )
            print(f"{'✅' if success else '❌'} 审批操作 {'成功' if success else '失败'}")
            if summary:
                print(f"   全部通过: {summary.all_approved}")
                print(f"   存在拒绝: {summary.any_rejected}")

        elif args.command == 'deploy':
            deployment = orchestrator.create_deployment_request(
                version=args.version,
                title=args.title,
                channel=args.channel,
                requester=args.requester,
                requester_email=args.requester_email,
            )
            mock_mode = not args.no_mock
            success = orchestrator.run_full_deployment(
                deployment,
                mock_mode=mock_mode,
                auto_approve=args.auto_approve,
            )
            print(f"\n{'✅' if success else '❌'} 完整发布流程 {'成功' if success else '失败'}")
            print(f"   发布ID: {deployment.deployment_id}")

        elif args.command == 'grayscale':
            if args.action == 'start':
                mock_mode = not args.no_mock
                summary = orchestrator.start_grayscale_release(
                    args.deployment_id, mock_mode=mock_mode
                )
                print(f"✅ 灰度发布已初始化")
                print(f"   总阶段数: {summary.total_phases}")
                for phase in summary.phases:
                    print(f"   阶段 {phase['phase']}: {phase['name']} - {', '.join(phase['departments'])}")

            elif args.action == 'phase':
                if not args.phase:
                    print("❌ 请指定 --phase 参数")
                    return
                mock_mode = not args.no_mock
                success, result = orchestrator.execute_grayscale_phase(
                    args.deployment_id, args.phase, mock_mode=mock_mode
                )
                print(f"{'✅' if success else '❌'} 灰度阶段 {args.phase} 执行 {'成功' if success else '失败'}")
                if result:
                    print(f"   科室: {', '.join(result.departments)}")
                    print(f"   流量: {result.traffic_percentage}%")
                    orchestrator.start_monitoring(args.deployment_id, args.phase)
                    print(f"   监控已启动")

            elif args.action == 'complete':
                if not args.phase:
                    print("❌ 请指定 --phase 参数")
                    return
                success, result = orchestrator.complete_grayscale_phase(
                    args.deployment_id, args.phase
                )
                print(f"{'✅' if success else '❌'} 灰度阶段 {args.phase} 完成 {'成功' if success else '失败'}")

        elif args.command == 'rollback':
            success, message, result = orchestrator.initiate_rollback(
                args.deployment_id,
                args.phase,
                args.reason,
                args.scope,
            )
            print(f"{'✅' if success else '❌'} 回滚 {'成功' if success else '失败'}")
            print(f"   消息: {message}")
            if result:
                print(f"   验证通过: {result.success}")

        elif args.command == 'report':
            report_kwargs = {}
            if args.start_date:
                report_kwargs['start_date'] = datetime.strptime(args.start_date, '%Y-%m-%d')
            if args.end_date:
                report_kwargs['end_date'] = datetime.strptime(args.end_date, '%Y-%m-%d')

            report = orchestrator.generate_report(
                args.type,
                deployment_id=args.deployment_id,
                **report_kwargs,
            )
            print(f"✅ 报表已生成")
            print(f"   标题: {report.title}")
            print(f"   摘要: {report.summary}")
            if report.file_paths:
                print(f"   文件路径:")
                for path in report.file_paths:
                    print(f"     - {path}")

        elif args.command == 'list':
            deployments = orchestrator.list_deployments(
                status=args.status, limit=args.limit
            )
            print(f"共找到 {len(deployments)} 条发布记录:")
            for d in deployments:
                print(f"  {d.deployment_id} | {d.version} | {d.title} | {d.status.value} | {d.created_at.strftime('%Y-%m-%d %H:%M')}")

        elif args.command == 'audit':
            logs = orchestrator.get_audit_trail(
                deployment_id=args.deployment_id, limit=args.limit
            )
            print(f"共找到 {len(logs)} 条审计日志:")
            for log in logs:
                details = log.get('details') or {}
                description = details.get('description', '') if isinstance(details, dict) else ''
                actor = log.get('actor') or 'N/A'
                print(f"  {log['created_at']} | {log['event_type']:30s} | {actor:15s} | {description[:50]}")

            if args.export:
                success, path = orchestrator.audit_logger.export_audit_logs(
                    output_path=args.export
                )
                if success:
                    print(f"\n✅ 审计日志已导出到: {path}")

        elif args.command == 'compliance':
            report = orchestrator.run_compliance_check(args.deployment_id)
            print(f"{'✅' if report.overall_passed else '❌'} 合规检查 {'通过' if report.overall_passed else '发现问题'}")
            print(f"   风险等级: {report.risk_level}")
            print(f"   摘要: {report.summary}")
            for check in report.checks:
                status = '✅' if check.passed else '❌'
                print(f"   {status} {check.check_name}")
                if not check.passed:
                    for issue in check.issues:
                        print(f"      - 问题: {issue}")
                    for rec in check.recommendations:
                        print(f"      - 建议: {rec}")

        else:
            parser.print_help()

    except Exception as e:
        print(f"❌ 执行失败: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
