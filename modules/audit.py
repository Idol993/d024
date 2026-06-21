import os
import json
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field, asdict

from .utils import (
    ConfigLoader,
    Logger,
    DeploymentRequest,
    DeploymentStatus,
    ApprovalStatus,
    AlertLevel,
    NotificationManager,
)
from .database import DatabaseManager


@dataclass
class AuditEvent:
    event_type: str
    deployment_id: Optional[str] = None
    actor: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class ComplianceCheckResult:
    check_name: str
    passed: bool
    description: str
    details: Dict[str, Any] = field(default_factory=dict)
    issues: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)


@dataclass
class ComplianceReport:
    deployment_id: str
    version: str
    title: str
    check_time: datetime
    overall_passed: bool
    checks: List[ComplianceCheckResult]
    summary: str
    risk_level: str = "low"


class AuditLogger:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("audit")
        self.db = DatabaseManager()
        self.notification = NotificationManager()
        self.enabled = self.config.get('audit.enabled', True)
        self.audit_events = self.config.get('audit.events', [])

    def log_event(self, event: AuditEvent) -> int:
        if not self.enabled:
            return 0

        if self.audit_events and event.event_type not in self.audit_events:
            return 0

        try:
            log_id = self.db.add_audit_log(
                event_type=event.event_type,
                deployment_id=event.deployment_id,
                actor=event.actor,
                details=event.details,
                ip_address=event.ip_address,
                user_agent=event.user_agent,
            )

            self.logger.info(
                "Audit event logged",
                event_type=event.event_type,
                deployment_id=event.deployment_id,
                actor=event.actor,
                log_id=log_id,
            )

            return log_id
        except Exception as e:
            self.logger.error("Failed to log audit event", error=str(e))
            return 0

    def log_deployment_request(self, deployment: DeploymentRequest, actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="deployment_request",
                deployment_id=deployment.deployment_id,
                actor=actor or deployment.requester,
                details={
                    "version": deployment.version,
                    "title": deployment.title,
                    "channel": deployment.channel,
                    "risk_level": deployment.risk_level,
                    "affected_modules": deployment.affected_modules,
                },
            )
        )

    def log_pre_check_start(self, deployment_id: str, actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="pre_check_start",
                deployment_id=deployment_id,
                actor=actor,
            )
        )

    def log_pre_check_result(self, deployment_id: str, passed: bool,
                             results: List[Dict[str, Any]], actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="pre_check_result",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "passed": passed,
                    "checks": [
                        {
                            "name": r.get("check_name"),
                            "passed": r.get("passed"),
                            "score": r.get("score"),
                            "threshold": r.get("threshold"),
                        }
                        for r in results
                    ],
                },
            )
        )

    def log_approval_start(self, deployment_id: str, actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="approval_start",
                deployment_id=deployment_id,
                actor=actor,
            )
        )

    def log_approval_action(self, deployment_id: str, step: int, role: str,
                            approver: str, action: str, comment: str = None,
                            is_post_signed: bool = False) -> int:
        return self.log_event(
            AuditEvent(
                event_type="approval_action",
                deployment_id=deployment_id,
                actor=approver,
                details={
                    "step": step,
                    "role": role,
                    "action": action,
                    "comment": comment,
                    "is_post_signed": is_post_signed,
                },
            )
        )

    def log_grayscale_start(self, deployment_id: str, phase: int,
                            departments: List[str], actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="grayscale_start",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "phase": phase,
                    "departments": departments,
                },
            )
        )

    def log_grayscale_phase_complete(self, deployment_id: str, phase: int,
                                     metrics: Dict[str, Any], actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="grayscale_phase_complete",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "phase": phase,
                    "metrics": metrics,
                },
            )
        )

    def log_monitoring_alert(self, deployment_id: str, metric_name: str,
                             metric_value: float, threshold: float,
                             alert_level: AlertLevel, actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="monitoring_alert",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "metric_name": metric_name,
                    "metric_value": metric_value,
                    "threshold": threshold,
                    "alert_level": alert_level.value,
                },
            )
        )

    def log_circuit_breaker(self, deployment_id: str, phase: int,
                            level: str, reason: str, action: str,
                            actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="circuit_breaker_triggered",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "phase": phase,
                    "level": level,
                    "reason": reason,
                    "action": action,
                },
            )
        )

    def log_rollback_start(self, deployment_id: str, phase: int,
                           reason: str, scope: str, auto: bool = False,
                           actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="rollback_start",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "phase": phase,
                    "reason": reason,
                    "scope": scope,
                    "auto": auto,
                },
            )
        )

    def log_rollback_complete(self, deployment_id: str, phase: int,
                              success: bool, verification: Dict[str, Any],
                              actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="rollback_complete",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "phase": phase,
                    "success": success,
                    "verification": verification,
                },
            )
        )

    def log_deployment_complete(self, deployment_id: str, success: bool,
                                duration: float, actor: str = None) -> int:
        return self.log_event(
            AuditEvent(
                event_type="deployment_complete",
                deployment_id=deployment_id,
                actor=actor,
                details={
                    "success": success,
                    "duration_seconds": duration,
                },
            )
        )

    def get_audit_trail(self, deployment_id: str = None,
                        event_type: str = None, limit: int = 500) -> List[Dict[str, Any]]:
        return self.db.get_audit_logs(deployment_id=deployment_id,
                                      event_type=event_type,
                                      limit=limit)

    def export_audit_logs(self, start_date: datetime = None,
                          end_date: datetime = None,
                          output_path: str = None) -> Tuple[bool, str]:
        try:
            logs = self.db.get_audit_logs(limit=10000)

            if start_date:
                logs = [l for l in logs if l['created_at'] >= start_date]
            if end_date:
                logs = [l for l in logs if l['created_at'] <= end_date]

            output_path = output_path or f"./reports/audit_log_{datetime.now().strftime('%Y%m%d')}.json"
            os.makedirs(os.path.dirname(output_path), exist_ok=True)

            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(logs, f, ensure_ascii=False, indent=2, default=str)

            self.logger.info("Audit logs exported", output_path=output_path, count=len(logs))
            return True, output_path
        except Exception as e:
            self.logger.error("Failed to export audit logs", error=str(e))
            return False, str(e)


class ComplianceChecker:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("compliance")
        self.db = DatabaseManager()
        self.audit_logger = AuditLogger()
        self.checks_config = self.config.get('audit.compliance_checks', [])

    def run_compliance_check(self, deployment_id: str) -> ComplianceReport:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        self.logger.info("Starting compliance check", deployment_id=deployment_id)

        check_results: List[ComplianceCheckResult] = []

        for check_config in self.checks_config:
            if not check_config.get('enabled', True):
                continue

            check_name = check_config['name']
            check_func = self._get_check_function(check_name)

            if check_func:
                try:
                    result = check_func(deployment)
                    check_results.append(result)
                    self.logger.info(
                        "Compliance check completed",
                        check_name=check_name,
                        passed=result.passed,
                        deployment_id=deployment_id,
                    )
                except Exception as e:
                    self.logger.error(
                        "Compliance check failed",
                        check_name=check_name,
                        error=str(e),
                    )
                    check_results.append(ComplianceCheckResult(
                        check_name=check_name,
                        passed=False,
                        description=check_config.get('description', ''),
                        issues=[f"检查执行异常: {str(e)}"],
                        recommendations=["请联系系统管理员排查"],
                    ))

        all_passed = all(c.passed for c in check_results)
        failed_checks = [c for c in check_results if not c.passed]

        risk_level = "low"
        if failed_checks:
            critical_failures = [c for c in failed_checks if any("严重" in i or "critical" in i.lower() for i in c.issues)]
            if critical_failures:
                risk_level = "high"
            else:
                risk_level = "medium"

        summary = self._generate_summary(deployment, check_results, all_passed)

        report = ComplianceReport(
            deployment_id=deployment_id,
            version=deployment.version,
            title=deployment.title,
            check_time=datetime.now(),
            overall_passed=all_passed,
            checks=check_results,
            summary=summary,
            risk_level=risk_level,
        )

        if not all_passed:
            self._notify_non_compliance(deployment, report)

        return report

    def _get_check_function(self, check_name: str):
        check_map = {
            "审批流程完整性": self._check_approval_completeness,
            "灰度策略执行": self._check_grayscale_execution,
            "回滚操作合规性": self._check_rollback_compliance,
            "数据备份完整性": self._check_backup_integrity,
        }
        return check_map.get(check_name)

    def _check_approval_completeness(self, deployment: DeploymentRequest) -> ComplianceCheckResult:
        result = ComplianceCheckResult(
            check_name="审批流程完整性",
            passed=True,
            description="检查审批流程是否完整执行",
        )

        approvals = self.db.get_approvals(deployment.deployment_id)
        channel_config = self.config.get(f'approval.channels.{deployment.channel}', {})
        flow_config = channel_config.get('flow', [])

        required_steps = [step for step in flow_config if step.get('required', True)]

        if not approvals:
            result.passed = False
            result.issues.append("未找到审批记录")
            result.recommendations.append("请确保审批流程已正确初始化")
            return result

        for step_config in required_steps:
            step_num = step_config['step']
            step_approvals = [a for a in approvals if a['step'] == step_num]

            if not step_approvals:
                result.passed = False
                result.issues.append(f"步骤 {step_num} ({step_config.get('name', '')}) 未找到审批记录")
                continue

            min_approve = step_config.get('min_approve', 1)
            approved_count = sum(1 for a in step_approvals if a['status'] == ApprovalStatus.APPROVED.value)

            if approved_count < min_approve:
                result.passed = False
                result.issues.append(
                    f"步骤 {step_num} ({step_config.get('name', '')}) 审批人数不足: "
                    f"需要 {min_approve} 人，实际 {approved_count} 人"
                )

            post_signed = [a for a in step_approvals if a.get('is_post_signed') == 1]
            if post_signed and deployment.channel != 'hotfix':
                result.passed = False
                result.issues.append(
                    f"步骤 {step_num} 存在事后补签，但发布通道非紧急热修复"
                )
                result.recommendations.append(
                    "非紧急发布不允许事后补签，请重新走正常审批流程"
                )

            result.details[f"step_{step_num}"] = {
                "name": step_config.get('name', ''),
                "total_approvals": len(step_approvals),
                "approved_count": approved_count,
                "min_approve": min_approve,
                "post_signed_count": len(post_signed),
            }

        if deployment.channel == 'hotfix' and not deployment.emergency_reason:
            result.passed = False
            result.issues.append("紧急发布未填写紧急原因")
            result.recommendations.append("请补充紧急原因和偏差报告")

        if result.passed:
            result.details["total_steps"] = len(required_steps)
            result.details["approved_steps"] = len(required_steps)
        else:
            result.recommendations.append(
                "请审批人及时完成审批，确保审批流程完整"
            )

        return result

    def _check_grayscale_execution(self, deployment: DeploymentRequest) -> ComplianceCheckResult:
        result = ComplianceCheckResult(
            check_name="灰度策略执行",
            passed=True,
            description="检查灰度发布策略是否按计划执行",
        )

        phases = self.db.get_grayscale_phases(deployment.deployment_id)

        if not phases:
            if deployment.status in [DeploymentStatus.DEPLOYMENT_COMPLETED,
                                    DeploymentStatus.ROLLBACK_COMPLETED]:
                result.passed = False
                result.issues.append("未找到灰度发布记录，但发布已完成")
                result.recommendations.append("请确认是否跳过了灰度发布流程")
            return result

        strategy_config = self.config.get('grayscale.strategies.department_level', {})
        expected_phases = strategy_config.get('phases', [])

        for i, phase_config in enumerate(expected_phases):
            phase_num = phase_config['phase']
            actual_phase = next((p for p in phases if p['phase'] == phase_num), None)

            if not actual_phase:
                if i == 0 or (i > 0 and phases[i - 1].get('status') == 'completed'):
                    result.passed = False
                    result.issues.append(f"灰度阶段 {phase_num} ({phase_config.get('name', '')}) 未执行")
                continue

            if actual_phase.get('status') == 'completed':
                expected_departments = set(phase_config.get('departments', []))
                actual_departments = set(actual_phase.get('departments', []))

                if expected_departments != actual_departments:
                    missing = expected_departments - actual_departments
                    extra = actual_departments - expected_departments
                    if missing:
                        result.passed = False
                        result.issues.append(
                            f"灰度阶段 {phase_num} 缺少科室: {', '.join(missing)}"
                        )
                    if extra:
                        result.issues.append(
                            f"灰度阶段 {phase_num} 包含额外科室: {', '.join(extra)}"
                        )

                expected_traffic = phase_config.get('traffic_percentage')
                actual_traffic = actual_phase.get('traffic_percentage')
                if expected_traffic and actual_traffic and expected_traffic != actual_traffic:
                    result.passed = False
                    result.issues.append(
                        f"灰度阶段 {phase_num} 流量比例不符: 预期 {expected_traffic}%, 实际 {actual_traffic}%"
                    )

            result.details[f"phase_{phase_num}"] = {
                "name": phase_config.get('name', ''),
                "expected_departments": phase_config.get('departments', []),
                "actual_departments": actual_phase.get('departments', []),
                "expected_traffic": phase_config.get('traffic_percentage'),
                "actual_traffic": actual_phase.get('traffic_percentage'),
                "status": actual_phase.get('status'),
            }

        circuit_breakers = self.db.get_circuit_breaker_events(deployment.deployment_id)
        if circuit_breakers:
            result.details["circuit_breaker_count"] = len(circuit_breakers)
            result.details["circuit_breaker_levels"] = [e.get('level') for e in circuit_breakers]

        return result

    def _check_rollback_compliance(self, deployment: DeploymentRequest) -> ComplianceCheckResult:
        result = ComplianceCheckResult(
            check_name="回滚操作合规性",
            passed=True,
            description="检查回滚操作是否符合规范",
        )

        rollbacks = self.db.get_rollback_records(deployment.deployment_id)

        if not rollbacks:
            result.details["rollback_performed"] = False
            return result

        result.details["rollback_performed"] = True
        result.details["rollback_count"] = len(rollbacks)

        for i, rollback in enumerate(rollbacks):
            rollback_id = rollback.get('id')
            verification = rollback.get('verification_result', {})

            if rollback.get('status') != 'completed':
                result.passed = False
                result.issues.append(f"回滚记录 #{rollback_id} 未完成")
                continue

            if not verification.get('overall_passed', False):
                result.passed = False
                result.issues.append(
                    f"回滚记录 #{rollback_id} 验证未通过: "
                    f"健康检查={verification.get('health_check_passed')}, "
                    f"冒烟测试={verification.get('smoke_test_passed')}, "
                    f"指标检查={verification.get('metrics_check_passed')}"
                )

            audit_logs = self.db.get_audit_logs(
                deployment_id=deployment.deployment_id,
                event_type="rollback_start",
                limit=100,
            )
            related_log = next(
                (log for log in audit_logs if log.get('details', {}).get('phase') == rollback.get('phase')),
                None
            )

            if related_log and related_log.get('details', {}).get('auto', False):
                circuit_breakers = self.db.get_circuit_breaker_events(deployment.deployment_id)
                related_cb = next(
                    (cb for cb in circuit_breakers if cb.get('phase') == rollback.get('phase')),
                    None
                )
                if not related_cb:
                    result.issues.append(
                        f"自动回滚 #{rollback_id} 未找到对应的熔断触发事件"
                    )

            result.details[f"rollback_{rollback_id}"] = {
                "phase": rollback.get('phase'),
                "reason": rollback.get('reason'),
                "status": rollback.get('status'),
                "backup_path": rollback.get('backup_path'),
                "verification_passed": verification.get('overall_passed'),
                "started_at": rollback.get('rollback_started_at'),
                "completed_at": rollback.get('rollback_completed_at'),
            }

        return result

    def _check_backup_integrity(self, deployment: DeploymentRequest) -> ComplianceCheckResult:
        result = ComplianceCheckResult(
            check_name="数据备份完整性",
            passed=True,
            description="检查备份数据是否完整可用",
        )

        backup_config = self.config.get('rollback.backup', {})
        if not backup_config.get('enabled', True):
            result.details["backup_enabled"] = False
            return result

        result.details["backup_enabled"] = True

        backup_path = backup_config.get('backup_path', './data/backup/{version}')
        backup_path = backup_path.format(version=deployment.version)

        if not os.path.exists(backup_path):
            result.passed = False
            result.issues.append(f"备份目录不存在: {backup_path}")
            result.recommendations.append("请检查备份配置和备份执行情况")
            return result

        try:
            backup_files = []
            for root, dirs, files in os.walk(backup_path):
                for file in files:
                    file_path = os.path.join(root, file)
                    file_size = os.path.getsize(file_path)
                    backup_files.append({
                        "file": os.path.relpath(file_path, backup_path),
                        "size_bytes": file_size,
                        "size_mb": round(file_size / (1024 * 1024), 2),
                    })

            result.details["backup_path"] = backup_path
            result.details["backup_files"] = backup_files
            result.details["total_files"] = len(backup_files)
            result.details["total_size_mb"] = round(sum(f["size_mb"] for f in backup_files), 2)

            required_files = []
            if backup_config.get('include_database', True):
                required_files.append(("database", "db"))
            if backup_config.get('include_config', True):
                required_files.append(("config", "yaml"))
            if backup_config.get('include_binaries', True):
                required_files.append(("binaries", "zip"))

            for label, ext in required_files:
                matching = [f for f in backup_files if ext in f['file'].lower()]
                if not matching:
                    result.passed = False
                    result.issues.append(f"缺少 {label} 备份文件")
                else:
                    if all(f["size_bytes"] == 0 for f in matching):
                        result.passed = False
                        result.issues.append(f"{label} 备份文件为空")

            if not backup_files:
                result.passed = False
                result.issues.append("备份目录为空")
                result.recommendations.append("请重新执行发布前备份")
            elif result.passed:
                for bf in backup_files:
                    if bf["size_bytes"] == 0:
                        result.issues.append(f"备份文件为空: {bf['file']}")

        except Exception as e:
            result.passed = False
            result.issues.append(f"检查备份时发生错误: {str(e)}")
            result.recommendations.append("请检查备份目录权限和文件完整性")

        return result

    def _generate_summary(self, deployment: DeploymentRequest,
                          checks: List[ComplianceCheckResult],
                          all_passed: bool) -> str:
        total = len(checks)
        passed = sum(1 for c in checks if c.passed)
        failed = total - passed

        if all_passed:
            return (
                f"合规检查通过 | 发布 {deployment.version} | "
                f"{passed}/{total} 项检查通过 | "
                f"风险等级: {self._get_risk_level_text('low')}"
            )
        else:
            failed_names = [c.check_name for c in checks if not c.passed]
            return (
                f"合规检查发现问题 | 发布 {deployment.version} | "
                f"{passed}/{total} 项检查通过 | "
                f"未通过: {', '.join(failed_names)}"
            )

    def _get_risk_level_text(self, level: str) -> str:
        risk_map = {
            "low": "低风险",
            "medium": "中风险",
            "high": "高风险",
        }
        return risk_map.get(level, level)

    def _notify_non_compliance(self, deployment: DeploymentRequest,
                               report: ComplianceReport):
        subject = f"【合规告警】{report.risk_level.upper()} - {deployment.title} v{deployment.version}"

        failed_checks = [c for c in report.checks if not c.passed]

        content = f"""
        🚨 **合规检查未通过**

        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **风险等级**: {self._get_risk_level_text(report.risk_level)}
        **检查时间**: {report.check_time.strftime('%Y-%m-%d %H:%M:%S')}

        **未通过检查项**:
        """

        for check in failed_checks:
            content += f"\n- **{check.check_name}**"
            for issue in check.issues:
                content += f"\n  - {issue}"
            if check.recommendations:
                content += f"\n  - 建议: {'; '.join(check.recommendations)}"

        content += f"\n\n**建议措施**: 请立即处理上述问题，确保发布符合合规要求。"

        approvers = self.config.get('approval.approvers.it_department', {})
        emails = [v.get('email') for v in approvers.values() if v.get('email')]

        if report.risk_level == "high":
            self.notification.send_email(emails, subject, content, is_html=True)
            self.notification.send_wechat(content)

        self.logger.warning(
            "Non-compliance detected",
            deployment_id=deployment.deployment_id,
            risk_level=report.risk_level,
            failed_checks=[c.check_name for c in failed_checks],
        )

    def batch_compliance_check(self, start_date: datetime = None,
                               end_date: datetime = None) -> List[ComplianceReport]:
        deployments = self.db.list_deployments(limit=1000)

        if start_date:
            deployments = [d for d in deployments if d.created_at >= start_date]
        if end_date:
            deployments = [d for d in deployments if d.created_at <= end_date]

        reports = []
        for deployment in deployments:
            if deployment.status in [DeploymentStatus.DEPLOYMENT_COMPLETED,
                                    DeploymentStatus.ROLLBACK_COMPLETED,
                                    DeploymentStatus.CANCELLED]:
                try:
                    report = self.run_compliance_check(deployment.deployment_id)
                    reports.append(report)
                except Exception as e:
                    self.logger.error(
                        "Compliance check failed for deployment",
                        deployment_id=deployment.deployment_id,
                        error=str(e),
                    )

        return reports
