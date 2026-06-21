import os
import json
import csv
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field, asdict
from pathlib import Path

from .utils import (
    ConfigLoader,
    Logger,
    DeploymentRequest,
    DeploymentStatus,
    ApprovalStatus,
    AlertLevel,
    format_duration,
)
from .database import DatabaseManager
from .audit import ComplianceReport


@dataclass
class ReportSection:
    title: str
    content: Dict[str, Any] = field(default_factory=dict)
    format: str = "markdown"


@dataclass
class GeneratedReport:
    report_type: str
    title: str
    version: str
    generated_at: datetime
    sections: List[ReportSection] = field(default_factory=list)
    file_paths: List[str] = field(default_factory=list)
    summary: str = ""


class ReportGenerator:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("reporting")
        self.db = DatabaseManager()
        self.enabled = self.config.get('reporting.enabled', True)
        self.output_path = self.config.get('reporting.output_path', './reports')
        os.makedirs(self.output_path, exist_ok=True)

    def generate_deployment_summary(self, deployment_id: str) -> GeneratedReport:
        self.logger.info("Generating deployment summary report", deployment_id=deployment_id)

        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        pre_check_results = self.db.get_pre_check_results(deployment_id)
        approvals = self.db.get_approvals(deployment_id)
        grayscale_phases = self.db.get_grayscale_phases(deployment_id)
        metrics = self.db.get_monitoring_metrics(deployment_id)
        circuit_breakers = self.db.get_circuit_breaker_events(deployment_id)
        rollbacks = self.db.get_rollback_records(deployment_id)
        audit_logs = self.db.get_audit_logs(deployment_id=deployment_id, limit=1000)

        report = GeneratedReport(
            report_type="deployment_summary",
            title=f"发布总结报告 - {deployment.title}",
            version=deployment.version,
            generated_at=datetime.now(),
        )

        overview = self._build_overview_section(deployment, pre_check_results,
                                                approvals, grayscale_phases,
                                                rollbacks, metrics)
        report.sections.append(overview)

        pre_check_section = self._build_pre_check_section(pre_check_results)
        report.sections.append(pre_check_section)

        approval_section = self._build_approval_section(approvals, deployment.channel)
        report.sections.append(approval_section)

        grayscale_section = self._build_grayscale_section(grayscale_phases, circuit_breakers)
        report.sections.append(grayscale_section)

        monitoring_section = self._build_monitoring_section(metrics)
        report.sections.append(monitoring_section)

        issues_section = self._build_issues_section(circuit_breakers, rollbacks, audit_logs)
        report.sections.append(issues_section)

        report.summary = self._generate_deployment_summary_text(deployment, overview)

        file_paths = self._save_report(report, deployment)
        report.file_paths = file_paths

        return report

    def generate_compliance_audit_report(self, compliance_report: ComplianceReport,
                                         deployment: DeploymentRequest = None) -> GeneratedReport:
        self.logger.info(
            "Generating compliance audit report",
            deployment_id=compliance_report.deployment_id,
        )

        if not deployment:
            deployment = self.db.get_deployment(compliance_report.deployment_id)

        report = GeneratedReport(
            report_type="compliance_audit",
            title=f"合规审计报告 - {compliance_report.title}",
            version=compliance_report.version,
            generated_at=datetime.now(),
        )

        overview = ReportSection(title="审计概览")
        overview.content = {
            "deployment_id": compliance_report.deployment_id,
            "version": compliance_report.version,
            "title": compliance_report.title,
            "check_time": compliance_report.check_time.isoformat(),
            "overall_passed": compliance_report.overall_passed,
            "risk_level": compliance_report.risk_level,
            "summary": compliance_report.summary,
            "total_checks": len(compliance_report.checks),
            "passed_checks": sum(1 for c in compliance_report.checks if c.passed),
            "failed_checks": sum(1 for c in compliance_report.checks if not c.passed),
        }
        report.sections.append(overview)

        for check in compliance_report.checks:
            section = ReportSection(title=f"检查项: {check.check_name}")
            section.content = {
                "description": check.description,
                "passed": check.passed,
                "issues": check.issues,
                "recommendations": check.recommendations,
                "details": check.details,
            }
            report.sections.append(section)

        if deployment:
            audit_logs = self.db.get_audit_logs(deployment_id=deployment.deployment_id, limit=500)
            audit_section = ReportSection(title="审计日志")
            audit_section.content = {"logs": audit_logs}
            report.sections.append(audit_section)

        report.summary = compliance_report.summary

        file_paths = self._save_report(report, deployment)
        report.file_paths = file_paths

        return report

    def generate_post_mortem_report(self, deployment_id: str,
                                    issue_description: str,
                                    root_cause: str,
                                    action_items: List[Dict[str, Any]],
                                    impact: Dict[str, Any] = None) -> GeneratedReport:
        self.logger.info("Generating post-mortem report", deployment_id=deployment_id)

        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")

        rollbacks = self.db.get_rollback_records(deployment_id)
        circuit_breakers = self.db.get_circuit_breaker_events(deployment_id)
        metrics = self.db.get_monitoring_metrics(deployment_id)
        audit_logs = self.db.get_audit_logs(deployment_id=deployment_id, limit=1000)

        report = GeneratedReport(
            report_type="post_mortem",
            title=f"故障复盘报告 - {deployment.title}",
            version=deployment.version,
            generated_at=datetime.now(),
        )

        issue_section = ReportSection(title="问题描述")
        issue_section.content = {
            "description": issue_description,
            "deployment_id": deployment_id,
            "version": deployment.version,
            "title": deployment.title,
            "requester": deployment.requester,
            "channel": deployment.channel,
            "detected_at": self._find_issue_start_time(audit_logs, circuit_breakers),
        }
        report.sections.append(issue_section)

        timeline = self._build_timeline(deployment, audit_logs, circuit_breakers, rollbacks)
        timeline_section = ReportSection(title="时间线")
        timeline_section.content = {"events": timeline}
        report.sections.append(timeline_section)

        root_cause_section = ReportSection(title="根因分析")
        root_cause_section.content = {"root_cause": root_cause}
        report.sections.append(root_cause_section)

        impact_section = ReportSection(title="影响范围")
        impact_section.content = impact or {
            "affected_departments": self._get_affected_departments(circuit_breakers),
            "estimated_downtime": self._calculate_impact_duration(timeline),
            "business_impact": "待评估",
            "user_impact": "待评估",
        }
        report.sections.append(impact_section)

        action_section = ReportSection(title="改进措施")
        action_section.content = {
            "action_items": action_items,
            "metrics_data": self._summarize_metrics(metrics),
        }
        report.sections.append(action_section)

        report.summary = (
            f"故障复盘: {deployment.title} v{deployment.version} | "
            f"根因: {root_cause[:50]}... | "
            f"改进措施: {len(action_items)} 项"
        )

        file_paths = self._save_report(report, deployment)
        report.file_paths = file_paths

        return report

    def generate_weekly_summary(self, start_date: datetime = None,
                                end_date: datetime = None) -> GeneratedReport:
        self.logger.info("Generating weekly summary report")

        if not start_date or not end_date:
            end_date = datetime.now()
            start_date = end_date - timedelta(days=7)

        deployments = self.db.list_deployments(limit=1000)
        deployments = [
            d for d in deployments
            if start_date <= d.created_at <= end_date
        ]

        stats = self.db.get_statistics(start_date=start_date, end_date=end_date)

        report = GeneratedReport(
            report_type="weekly_summary",
            title="周度发布汇总报告",
            version=f"{start_date.strftime('%Y%m%d')}-{end_date.strftime('%Y%m%d')}",
            generated_at=datetime.now(),
        )

        overview = ReportSection(title="周期概览")
        overview.content = {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "total_deployments": stats.get('total_deployments', 0),
            "success_rate": round(stats.get('success_rate', 0), 2),
            "rollback_count": stats.get('rollback_count', 0),
            "status_counts": stats.get('status_counts', {}),
            "channel_distribution": self._get_channel_distribution(deployments),
        }
        report.sections.append(overview)

        deployments_section = ReportSection(title="发布详情")
        deployments_section.content = {
            "deployments": [
                {
                    "deployment_id": d.deployment_id,
                    "version": d.version,
                    "title": d.title,
                    "requester": d.requester,
                    "channel": d.channel,
                    "status": d.status.value,
                    "created_at": d.created_at.isoformat(),
                    "risk_level": d.risk_level,
                }
                for d in deployments
            ]
        }
        report.sections.append(deployments_section)

        metrics_trend = self._build_metrics_trend(deployments)
        metrics_section = ReportSection(title="指标趋势")
        metrics_section.content = metrics_trend
        report.sections.append(metrics_section)

        issues_section = ReportSection(title="问题汇总")
        issues = self._collect_weekly_issues(deployments)
        issues_section.content = {"issues": issues}
        report.sections.append(issues_section)

        report.summary = (
            f"周度汇总: {start_date.strftime('%Y-%m-%d')} 至 {end_date.strftime('%Y-%m-%d')} | "
            f"发布 {stats.get('total_deployments', 0)} 次 | "
            f"成功率 {round(stats.get('success_rate', 0), 2)}% | "
            f"回滚 {stats.get('rollback_count', 0)} 次"
        )

        file_paths = self._save_report(report, None)
        report.file_paths = file_paths

        return report

    def _build_overview_section(self, deployment: DeploymentRequest,
                                pre_check_results: List[Any],
                                approvals: List[Dict],
                                grayscale_phases: List[Dict],
                                rollbacks: List[Dict],
                                metrics: List[Dict]) -> ReportSection:
        section = ReportSection(title="发布概览")

        total_duration = None
        if deployment.created_at and (deployment.status in [
            DeploymentStatus.DEPLOYMENT_COMPLETED,
            DeploymentStatus.ROLLBACK_COMPLETED,
        ]):
            total_duration = (datetime.now() - deployment.created_at).total_seconds()

        pre_check_passed = all(r.passed for r in pre_check_results) if pre_check_results else None
        pre_check_score = (
            sum(r.score * r.weight for r in pre_check_results) / sum(r.weight for r in pre_check_results)
            if pre_check_results else 0
        )

        approval_passed = all(
            a['status'] == ApprovalStatus.APPROVED.value
            for a in approvals
        ) if approvals else None

        grayscale_completed = all(
            p.get('status') == 'completed'
            for p in grayscale_phases
        ) if grayscale_phases else None

        section.content = {
            "deployment_id": deployment.deployment_id,
            "version": deployment.version,
            "title": deployment.title,
            "description": deployment.description,
            "requester": deployment.requester,
            "requester_email": deployment.requester_email,
            "channel": deployment.channel,
            "emergency_reason": deployment.emergency_reason,
            "change_type": deployment.change_type,
            "affected_modules": deployment.affected_modules,
            "risk_level": deployment.risk_level,
            "status": deployment.status.value,
            "created_at": deployment.created_at.isoformat(),
            "total_duration_seconds": total_duration,
            "total_duration_formatted": format_duration(total_duration) if total_duration else "N/A",
            "pre_check": {
                "total_checks": len(pre_check_results),
                "passed": pre_check_passed,
                "weighted_score": round(pre_check_score, 2),
            },
            "approval": {
                "total_steps": len(set(a['step'] for a in approvals)),
                "passed": approval_passed,
            },
            "grayscale": {
                "total_phases": len(grayscale_phases),
                "completed": grayscale_completed,
            },
            "rollback": {
                "count": len(rollbacks),
                "last_rollback": rollbacks[0] if rollbacks else None,
            },
            "monitoring": {
                "total_metrics": len(metrics),
                "alerts_count": sum(1 for m in metrics if m.get('is_alert')),
            },
        }

        return section

    def _build_pre_check_section(self, pre_check_results: List[Any]) -> ReportSection:
        section = ReportSection(title="前置校验结果")

        checks = []
        for result in pre_check_results:
            checks.append({
                "check_name": result.check_name,
                "passed": result.passed,
                "score": result.score,
                "threshold": result.threshold,
                "weight": result.weight,
                "critical": result.critical,
                "message": result.message,
                "details": result.details,
                "suggestions": result.suggestions,
                "duration_seconds": result.duration,
                "duration_formatted": format_duration(result.duration),
            })

        total_weight = sum(r.weight for r in pre_check_results) if pre_check_results else 1
        weighted_score = (
            sum(r.score * r.weight for r in pre_check_results) / total_weight
            if pre_check_results else 0
        )

        section.content = {
            "overall_passed": all(r.passed for r in pre_check_results) if pre_check_results else False,
            "weighted_score": round(weighted_score, 2),
            "total_weight": total_weight,
            "checks": checks,
        }

        return section

    def _build_approval_section(self, approvals: List[Dict],
                                channel: str) -> ReportSection:
        section = ReportSection(title="审批流程")

        steps = {}
        for approval in approvals:
            step = approval['step']
            if step not in steps:
                steps[step] = []
            steps[step].append(approval)

        formatted_steps = []
        for step_num in sorted(steps.keys()):
            step_approvals = steps[step_num]
            formatted_steps.append({
                "step": step_num,
                "role": step_approvals[0].get('role', ''),
                "approvers": [
                    {
                        "approver_id": a['approver_id'],
                        "approver_name": a['approver_name'],
                        "status": a['status'],
                        "comment": a.get('comment'),
                        "is_post_signed": bool(a.get('is_post_signed')),
                        "is_delegated": bool(a.get('is_delegated')),
                        "delegated_from": a.get('delegated_from'),
                        "created_at": a.get('created_at'),
                        "updated_at": a.get('updated_at'),
                    }
                    for a in step_approvals
                ],
                "all_approved": all(
                    a['status'] == ApprovalStatus.APPROVED.value
                    for a in step_approvals
                ),
                "any_rejected": any(
                    a['status'] == ApprovalStatus.REJECTED.value
                    for a in step_approvals
                ),
            })

        section.content = {
            "channel": channel,
            "total_steps": len(steps),
            "steps": formatted_steps,
            "overall_approved": all(
                a['status'] == ApprovalStatus.APPROVED.value
                for a in approvals
            ) if approvals else False,
        }

        return section

    def _build_grayscale_section(self, grayscale_phases: List[Dict],
                                 circuit_breakers: List[Dict]) -> ReportSection:
        section = ReportSection(title="灰度发布")

        phases = []
        for phase in grayscale_phases:
            phase_breakers = [
                cb for cb in circuit_breakers
                if cb.get('phase') == phase.get('phase')
            ]

            duration = None
            if phase.get('started_at') and phase.get('completed_at'):
                try:
                    start = datetime.fromisoformat(phase['started_at']) if isinstance(phase['started_at'], str) else phase['started_at']
                    end = datetime.fromisoformat(phase['completed_at']) if isinstance(phase['completed_at'], str) else phase['completed_at']
                    duration = (end - start).total_seconds()
                except:
                    pass

            phases.append({
                "phase": phase.get('phase'),
                "phase_name": phase.get('phase_name'),
                "departments": phase.get('departments', []),
                "traffic_percentage": phase.get('traffic_percentage'),
                "status": phase.get('status'),
                "started_at": phase.get('started_at'),
                "completed_at": phase.get('completed_at'),
                "duration_seconds": duration,
                "duration_formatted": format_duration(duration) if duration else "N/A",
                "circuit_breakers": phase_breakers,
                "metrics_data": phase.get('metrics_data', {}),
            })

        section.content = {
            "total_phases": len(grayscale_phases),
            "completed_phases": sum(1 for p in grayscale_phases if p.get('status') == 'completed'),
            "phases": phases,
        }

        return section

    def _build_monitoring_section(self, metrics: List[Dict]) -> ReportSection:
        section = ReportSection(title="监控指标")

        metric_groups = {}
        for metric in metrics:
            name = metric['metric_name']
            if name not in metric_groups:
                metric_groups[name] = []
            metric_groups[name].append(metric)

        summary = {}
        for name, values in metric_groups.items():
            numeric_values = [v['metric_value'] for v in values]
            summary[name] = {
                "count": len(values),
                "unit": values[0].get('unit', ''),
                "min": min(numeric_values),
                "max": max(numeric_values),
                "avg": sum(numeric_values) / len(numeric_values),
                "alerts_count": sum(1 for v in values if v.get('is_alert')),
                "threshold": values[0].get('threshold'),
            }

        section.content = {
            "total_metrics": len(metrics),
            "total_alerts": sum(1 for m in metrics if m.get('is_alert')),
            "metric_summary": summary,
            "raw_metrics": metrics,
        }

        return section

    def _build_issues_section(self, circuit_breakers: List[Dict],
                              rollbacks: List[Dict],
                              audit_logs: List[Dict]) -> ReportSection:
        section = ReportSection(title="问题与事件")

        alerts = [
            log for log in audit_logs
            if log.get('event_type') == 'monitoring_alert'
        ]

        section.content = {
            "circuit_breakers": circuit_breakers,
            "rollbacks": rollbacks,
            "monitoring_alerts": alerts,
            "total_circuit_breakers": len(circuit_breakers),
            "total_rollbacks": len(rollbacks),
            "total_alerts": len(alerts),
            "has_issues": len(circuit_breakers) > 0 or len(rollbacks) > 0 or len(alerts) > 0,
        }

        return section

    def _generate_deployment_summary_text(self, deployment: DeploymentRequest,
                                          overview: ReportSection) -> str:
        status_text = {
            DeploymentStatus.DEPLOYMENT_COMPLETED: "发布成功",
            DeploymentStatus.ROLLBACK_COMPLETED: "已回滚",
            DeploymentStatus.CANCELLED: "已取消",
            DeploymentStatus.PRE_CHECK_FAILED: "前置校验失败",
            DeploymentStatus.REJECTED: "审批被拒绝",
        }.get(deployment.status, deployment.status.value)

        pre_check = overview.content.get('pre_check', {})
        rollback = overview.content.get('rollback', {})

        return (
            f"发布{status_text}: {deployment.title} v{deployment.version} | "
            f"前置校验得分: {pre_check.get('weighted_score', 0)} | "
            f"回滚次数: {rollback.get('count', 0)} | "
            f"总耗时: {overview.content.get('total_duration_formatted', 'N/A')}"
        )

    def _build_timeline(self, deployment: DeploymentRequest,
                        audit_logs: List[Dict],
                        circuit_breakers: List[Dict],
                        rollbacks: List[Dict]) -> List[Dict]:
        events = []

        events.append({
            "time": deployment.created_at.isoformat(),
            "type": "deployment_created",
            "description": f"发布申请创建: {deployment.title}",
        })

        for log in audit_logs:
            events.append({
                "time": log.get('created_at'),
                "type": log.get('event_type'),
                "actor": log.get('actor'),
                "description": self._format_audit_event(log),
            })

        for cb in circuit_breakers:
            events.append({
                "time": cb.get('created_at'),
                "type": "circuit_breaker",
                "level": cb.get('level'),
                "description": f"熔断触发 ({cb.get('level')}): {cb.get('reason')} -> {cb.get('action_taken')}",
            })

        for rb in rollbacks:
            events.append({
                "time": rb.get('rollback_started_at'),
                "type": "rollback",
                "description": f"回滚开始: {rb.get('reason')}",
            })
            if rb.get('rollback_completed_at'):
                events.append({
                    "time": rb.get('rollback_completed_at'),
                    "type": "rollback_completed",
                    "description": f"回滚完成, 状态: {rb.get('status')}",
                })

        events.sort(key=lambda x: x.get('time', '') or '')

        return events

    def _format_audit_event(self, log: Dict) -> str:
        event_type = log.get('event_type', '')
        details = log.get('details', {})

        format_map = {
            "deployment_request": lambda d: f"发布申请: {d.get('version', '')}",
            "pre_check_result": lambda d: f"前置校验: {'通过' if d.get('passed') else '失败'}",
            "approval_action": lambda d: f"审批动作: {d.get('action', '')} (步骤 {d.get('step', '')})",
            "grayscale_start": lambda d: f"灰度开始: 阶段 {d.get('phase', '')}",
            "grayscale_phase_complete": lambda d: f"灰度阶段完成: {d.get('phase', '')}",
            "monitoring_alert": lambda d: f"监控告警: {d.get('metric_name', '')} = {d.get('metric_value', '')}",
            "circuit_breaker_triggered": lambda d: f"熔断: {d.get('level', '')} - {d.get('action', '')}",
            "rollback_start": lambda d: f"回滚开始: {d.get('reason', '')}",
            "rollback_complete": lambda d: f"回滚完成: {'成功' if d.get('success') else '失败'}",
            "deployment_complete": lambda d: f"发布完成: {'成功' if d.get('success') else '失败'}",
        }

        formatter = format_map.get(event_type, lambda d: event_type)
        return formatter(details)

    def _find_issue_start_time(self, audit_logs: List[Dict],
                               circuit_breakers: List[Dict]) -> str:
        all_events = []

        for log in audit_logs:
            if log.get('event_type') in ['monitoring_alert', 'circuit_breaker_triggered']:
                all_events.append(log.get('created_at'))

        for cb in circuit_breakers:
            all_events.append(cb.get('created_at'))

        if all_events:
            all_events.sort()
            return all_events[0]

        return datetime.now().isoformat()

    def _get_affected_departments(self, circuit_breakers: List[Dict]) -> List[str]:
        departments = set()
        for cb in circuit_breakers:
            metrics = cb.get('metrics_data', {})
            if 'departments' in metrics:
                departments.update(metrics['departments'])
        return list(departments)

    def _calculate_impact_duration(self, timeline: List[Dict]) -> str:
        if len(timeline) < 2:
            return "N/A"

        try:
            start = timeline[0].get('time')
            end = timeline[-1].get('time')
            if start and end:
                start_dt = datetime.fromisoformat(start) if isinstance(start, str) else start
                end_dt = datetime.fromisoformat(end) if isinstance(end, str) else end
                duration = (end_dt - start_dt).total_seconds()
                return format_duration(duration)
        except:
            pass

        return "N/A"

    def _summarize_metrics(self, metrics: List[Dict]) -> Dict[str, Any]:
        if not metrics:
            return {}

        groups = {}
        for m in metrics:
            name = m['metric_name']
            if name not in groups:
                groups[name] = []
            groups[name].append(m['metric_value'])

        summary = {}
        for name, values in groups.items():
            summary[name] = {
                "avg": sum(values) / len(values),
                "max": max(values),
                "min": min(values),
                "count": len(values),
            }

        return summary

    def _get_channel_distribution(self, deployments: List[DeploymentRequest]) -> Dict[str, int]:
        dist = {}
        for d in deployments:
            channel = d.channel
            dist[channel] = dist.get(channel, 0) + 1
        return dist

    def _build_metrics_trend(self, deployments: List[DeploymentRequest]) -> Dict[str, Any]:
        trend = {
            "success_rate": [],
            "deployment_count": [],
            "rollback_count": [],
        }

        daily_stats = {}
        for d in deployments:
            date_key = d.created_at.strftime('%Y-%m-%d')
            if date_key not in daily_stats:
                daily_stats[date_key] = {"total": 0, "success": 0, "rollback": 0}
            daily_stats[date_key]["total"] += 1
            if d.status == DeploymentStatus.DEPLOYMENT_COMPLETED:
                daily_stats[date_key]["success"] += 1

        for deployment in deployments:
            rollbacks = self.db.get_rollback_records(deployment.deployment_id)
            date_key = deployment.created_at.strftime('%Y-%m-%d')
            daily_stats[date_key]["rollback"] += len(rollbacks)

        for date_key in sorted(daily_stats.keys()):
            stats = daily_stats[date_key]
            trend["deployment_count"].append({"date": date_key, "value": stats["total"]})
            trend["rollback_count"].append({"date": date_key, "value": stats["rollback"]})
            success_rate = (stats["success"] / stats["total"] * 100) if stats["total"] > 0 else 0
            trend["success_rate"].append({"date": date_key, "value": round(success_rate, 2)})

        return trend

    def _collect_weekly_issues(self, deployments: List[DeploymentRequest]) -> List[Dict]:
        issues = []

        for d in deployments:
            circuit_breakers = self.db.get_circuit_breaker_events(d.deployment_id)
            rollbacks = self.db.get_rollback_records(d.deployment_id)

            for cb in circuit_breakers:
                issues.append({
                    "type": "circuit_breaker",
                    "deployment_id": d.deployment_id,
                    "version": d.version,
                    "title": d.title,
                    "level": cb.get('level'),
                    "reason": cb.get('reason'),
                    "action": cb.get('action_taken'),
                    "time": cb.get('created_at'),
                })

            for rb in rollbacks:
                issues.append({
                    "type": "rollback",
                    "deployment_id": d.deployment_id,
                    "version": d.version,
                    "title": d.title,
                    "reason": rb.get('reason'),
                    "status": rb.get('status'),
                    "time": rb.get('rollback_started_at'),
                })

            if d.status == DeploymentStatus.PRE_CHECK_FAILED:
                issues.append({
                    "type": "pre_check_failed",
                    "deployment_id": d.deployment_id,
                    "version": d.version,
                    "title": d.title,
                    "time": d.created_at.isoformat(),
                })

            if d.status == DeploymentStatus.REJECTED:
                issues.append({
                    "type": "approval_rejected",
                    "deployment_id": d.deployment_id,
                    "version": d.version,
                    "title": d.title,
                    "time": d.created_at.isoformat(),
                })

        return issues

    def _save_report(self, report: GeneratedReport,
                     deployment: Optional[DeploymentRequest]) -> List[str]:
        if not self.enabled:
            return []

        file_paths = []

        template_config = self.config.get(f'reporting.templates.{report.report_type}', {})
        formats = template_config.get('format', ['markdown'])

        for fmt in formats:
            if fmt == 'markdown':
                path = self._save_markdown_report(report, deployment)
            elif fmt == 'json':
                path = self._save_json_report(report)
            elif fmt == 'csv':
                path = self._save_csv_report(report)
            else:
                self.logger.warning(f"Unsupported report format: {fmt}")
                continue

            if path:
                file_paths.append(path)

        return file_paths

    def _save_markdown_report(self, report: GeneratedReport,
                              deployment: Optional[DeploymentRequest]) -> str:
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{report.report_type}_{report.version}_{timestamp}.md"
            file_path = os.path.join(self.output_path, filename)

            content = f"# {report.title}\n\n"
            content += f"**生成时间**: {report.generated_at.strftime('%Y-%m-%d %H:%M:%S')}\n"
            content += f"**版本**: {report.version}\n\n"
            content += f"## 摘要\n\n{report.summary}\n\n"

            for section in report.sections:
                content += f"## {section.title}\n\n"
                content += self._dict_to_markdown(section.content, depth=2)
                content += "\n"

            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)

            self.logger.info("Markdown report saved", file_path=file_path)
            return file_path
        except Exception as e:
            self.logger.error("Failed to save markdown report", error=str(e))
            return ""

    def _dict_to_markdown(self, data: Any, depth: int = 1) -> str:
        lines = []

        if isinstance(data, dict):
            for key, value in data.items():
                display_key = key.replace('_', ' ').title()

                if isinstance(value, dict):
                    lines.append(f"{'##' * depth} {display_key}\n")
                    lines.append(self._dict_to_markdown(value, depth + 1))
                elif isinstance(value, list):
                    lines.append(f"{'##' * depth} {display_key}\n")
                    lines.append(self._list_to_markdown(value, depth + 1))
                else:
                    lines.append(f"- **{display_key}**: {self._format_value(value)}")

        elif isinstance(data, list):
            lines.append(self._list_to_markdown(data, depth))

        else:
            lines.append(str(data))

        return "\n".join(lines) + "\n"

    def _list_to_markdown(self, data: List[Any], depth: int = 1) -> str:
        lines = []

        for i, item in enumerate(data):
            if isinstance(item, dict):
                lines.append(f"{'-' * depth} **项 {i + 1}:**")
                for k, v in item.items():
                    display_k = k.replace('_', ' ').title()
                    if isinstance(v, (dict, list)):
                        lines.append(f"  {'-' * depth} **{display_k}:**")
                        lines.append(f"    {self._format_value(v)}")
                    else:
                        lines.append(f"  {'-' * depth} **{display_k}**: {self._format_value(v)}")
            else:
                lines.append(f"{'-' * depth} {self._format_value(item)}")

        return "\n".join(lines)

    def _format_value(self, value: Any) -> str:
        if isinstance(value, bool):
            return "是" if value else "否"
        elif isinstance(value, datetime):
            return value.strftime('%Y-%m-%d %H:%M:%S')
        elif value is None:
            return "N/A"
        else:
            return str(value)

    def _save_json_report(self, report: GeneratedReport) -> str:
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{report.report_type}_{report.version}_{timestamp}.json"
            file_path = os.path.join(self.output_path, filename)

            data = {
                "report_type": report.report_type,
                "title": report.title,
                "version": report.version,
                "generated_at": report.generated_at.isoformat(),
                "summary": report.summary,
                "sections": [
                    {
                        "title": s.title,
                        "content": s.content,
                    }
                    for s in report.sections
                ],
            }

            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2, default=str)

            self.logger.info("JSON report saved", file_path=file_path)
            return file_path
        except Exception as e:
            self.logger.error("Failed to save JSON report", error=str(e))
            return ""

    def _save_csv_report(self, report: GeneratedReport) -> str:
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{report.report_type}_{report.version}_{timestamp}.csv"
            file_path = os.path.join(self.output_path, filename)

            with open(file_path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(['字段', '值'])
                writer.writerow(['报告类型', report.report_type])
                writer.writerow(['标题', report.title])
                writer.writerow(['版本', report.version])
                writer.writerow(['生成时间', report.generated_at.isoformat()])
                writer.writerow(['摘要', report.summary])
                writer.writerow([])

                for section in report.sections:
                    writer.writerow([f"=== {section.title} ===", ""])
                    self._write_dict_to_csv(writer, section.content)
                    writer.writerow([])

            self.logger.info("CSV report saved", file_path=file_path)
            return file_path
        except Exception as e:
            self.logger.error("Failed to save CSV report", error=str(e))
            return ""

    def _write_dict_to_csv(self, writer: csv.writer, data: Any, prefix: str = ""):
        if isinstance(data, dict):
            for key, value in data.items():
                new_prefix = f"{prefix}.{key}" if prefix else key
                if isinstance(value, (dict, list)):
                    self._write_dict_to_csv(writer, value, new_prefix)
                else:
                    writer.writerow([new_prefix, self._format_value(value)])
        elif isinstance(data, list):
            for i, item in enumerate(data):
                new_prefix = f"{prefix}[{i}]"
                if isinstance(item, (dict, list)):
                    self._write_dict_to_csv(writer, item, new_prefix)
                else:
                    writer.writerow([new_prefix, self._format_value(item)])
