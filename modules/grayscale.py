import time
import random
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field

from .utils import (
    ConfigLoader,
    Logger,
    DeploymentRequest,
    DeploymentStatus,
    NotificationManager,
    AlertLevel,
    format_duration,
    create_backup
)
from .database import DatabaseManager


@dataclass
class GrayscalePhaseResult:
    phase: int
    phase_name: str
    departments: List[str]
    traffic_percentage: int
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    deployment_success: bool = False
    metrics_check_passed: bool = False
    metrics_data: Dict[str, Any] = field(default_factory=dict)
    issues: List[Dict[str, Any]] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'phase': self.phase,
            'phase_name': self.phase_name,
            'departments': self.departments,
            'traffic_percentage': self.traffic_percentage,
            'status': self.status,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'deployment_success': self.deployment_success,
            'metrics_check_passed': self.metrics_check_passed,
            'metrics_data': self.metrics_data,
            'issues': self.issues
        }


@dataclass
class GrayscaleSummary:
    deployment_id: str
    strategy_name: str
    phases: List[GrayscalePhaseResult]
    current_phase: int
    total_phases: int
    overall_status: str
    auto_proceed: bool
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'deployment_id': self.deployment_id,
            'strategy_name': self.strategy_name,
            'current_phase': self.current_phase,
            'total_phases': self.total_phases,
            'overall_status': self.overall_status,
            'auto_proceed': self.auto_proceed,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'phases': [p.to_dict() for p in self.phases]
        }


class GrayscaleEngine:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("grayscale")
        self.db = DatabaseManager()
        self.notification = NotificationManager()
        self.grayscale_config = self.config.get('grayscale', {})
    
    def initialize_grayscale(self, deployment: DeploymentRequest) -> GrayscaleSummary:
        self.logger.info(
            "Initializing grayscale release",
            deployment_id=deployment.deployment_id
        )
        
        self.db.update_deployment_status(
            deployment.deployment_id,
            DeploymentStatus.GRAYSCALE_IN_PROGRESS,
            current_phase=0
        )
        
        self.db.add_audit_log(
            "grayscale_start",
            deployment_id=deployment.deployment_id,
            actor="system",
            details={'version': deployment.version}
        )
        
        strategy_name = self.grayscale_config.get('default_strategy', 'department_level')
        strategy_config = self.grayscale_config.get('strategies', {}).get(strategy_name, {})
        phases_config = strategy_config.get('phases', [])
        
        phases = []
        for phase_config in phases_config:
            phase = GrayscalePhaseResult(
                phase=phase_config['phase'],
                phase_name=phase_config['name'],
                departments=phase_config.get('departments', []),
                traffic_percentage=phase_config.get('traffic_percentage', 100),
                status='pending'
            )
            phases.append(phase)
            
            self.db.create_grayscale_phase(
                deployment_id=deployment.deployment_id,
                phase=phase.phase,
                phase_name=phase.phase_name,
                departments=phase.departments,
                traffic_percentage=phase.traffic_percentage
            )
        
        summary = GrayscaleSummary(
            deployment_id=deployment.deployment_id,
            strategy_name=strategy_name,
            phases=phases,
            current_phase=0,
            total_phases=len(phases),
            overall_status='initialized',
            auto_proceed=strategy_config.get('auto_proceed', True),
            started_at=datetime.now()
        )
        
        self._notify_grayscale_start(deployment, summary)
        
        return summary
    
    def execute_phase(self, deployment_id: str, phase_num: int,
                    mock_mode: bool = True) -> Tuple[bool, str, Optional[GrayscalePhaseResult]]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在", None
        
        summary = self.get_grayscale_summary(deployment_id)
        phase_result = next((p for p in summary.phases if p.phase == phase_num), None)
        if not phase_result:
            return False, f"灰度阶段 {phase_num} 不存在", None
        
        if phase_result.status not in ['pending', 'paused']:
            return False, f"灰度阶段 {phase_num} 状态为 {phase_result.status}，无法执行", None
        
        self.logger.info(
            "Executing grayscale phase",
            deployment_id=deployment_id,
            phase=phase_num,
            phase_name=phase_result.phase_name
        )
        
        phase_db_id = self._get_phase_db_id(deployment_id, phase_num)
        if phase_db_id:
            self.db.update_grayscale_phase_status(phase_db_id, 'in_progress')
        
        phase_result.status = 'in_progress'
        phase_result.started_at = datetime.now()
        
        self.db.update_deployment_status(
            deployment_id,
            DeploymentStatus.GRAYSCALE_IN_PROGRESS,
            current_phase=phase_num
        )
        
        self.db.add_audit_log(
            "grayscale_phase_start",
            deployment_id=deployment_id,
            actor="system",
            details={
                'phase': phase_num,
                'phase_name': phase_result.phase_name,
                'departments': phase_result.departments
            }
        )
        
        self._notify_phase_start(deployment, phase_result)
        
        try:
            success, message = self._deploy_to_departments(
                deployment, phase_result, mock_mode)
            
            phase_result.deployment_success = success
            
            if success:
                phase_result.status = 'deployed'
                
                if phase_db_id:
                    self.db.update_grayscale_phase_status(phase_db_id, 'deployed')
                
                self.logger.info(
                    "Phase deployment successful",
                    deployment_id=deployment_id,
                    phase=phase_num
                )
            else:
                phase_result.status = 'failed'
                phase_result.issues.append({
                    'type': 'deployment_failed',
                    'message': message,
                    'timestamp': datetime.now().isoformat()
                })
                
                if phase_db_id:
                    self.db.update_grayscale_phase_status(phase_db_id, 'failed')
                
                self.logger.error(
                    "Phase deployment failed",
                    deployment_id=deployment_id,
                    phase=phase_num,
                    error=message
                )
                
                return False, message, phase_result
                
        except Exception as e:
            phase_result.status = 'failed'
            phase_result.issues.append({
                'type': 'exception',
                'message': str(e),
                'timestamp': datetime.now().isoformat()
            })
            
            if phase_db_id:
                self.db.update_grayscale_phase_status(phase_db_id, 'failed')
            
            self.logger.error(
                "Phase deployment exception",
                deployment_id=deployment_id,
                phase=phase_num,
                error=str(e)
            )
            
            return False, f"发布执行异常: {str(e)}", phase_result
        
        return True, "阶段发布完成，等待监控验证", phase_result
    
    def _deploy_to_departments(self, deployment: DeploymentRequest,
                              phase: GrayscalePhaseResult,
                              mock_mode: bool) -> Tuple[bool, str]:
        self.logger.info(
            "Deploying to departments",
            departments=phase.departments,
            traffic_percentage=phase.traffic_percentage
        )
        
        if mock_mode:
            time.sleep(random.uniform(2, 5))
            
            success_rate = random.uniform(0.95, 1.0)
            success = success_rate >= 0.98
            
            deploy_details = []
            for dept in phase.departments:
                dept_config = self.grayscale_config.get('department_config', {}).get(dept, {})
                dept_success = random.random() < 0.99
                
                deploy_details.append({
                    'department': dept,
                    'level': dept_config.get('level', 'medium'),
                    'success': dept_success,
                    'duration': round(random.uniform(0.5, 2.0), 2),
                    'traffic_percentage': phase.traffic_percentage,
                    'high_value_consumption': dept_config.get('high_value_consumption', 0.5),
                    'is_critical': dept_config.get('critical', False)
                })
                
                if not dept_success:
                    phase.issues.append({
                        'type': 'deployment_warning',
                        'department': dept,
                        'message': f"{dept} 发布过程中出现警告",
                        'timestamp': datetime.now().isoformat()
                    })
            
            phase.metrics_data['deployment_details'] = deploy_details
            
            if success:
                return True, f"成功发布到 {len(phase.departments)} 个科室"
            else:
                return False, "部分科室发布失败"
        
        return True, "发布完成"
    
    def check_phase_metrics(self, deployment_id: str, phase_num: int,
                         metrics_data: Dict[str, Any]) -> Tuple[bool, str, Optional[GrayscalePhaseResult]]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在", None
        
        summary = self.get_grayscale_summary(deployment_id)
        phase_result = next((p for p in summary.phases if p.phase == phase_num), None)
        if not phase_result:
            return False, f"灰度阶段 {phase_num} 不存在", None
        
        if phase_result.status != 'deployed':
            return False, f"灰度阶段 {phase_num} 状态为 {phase_result.status}，无法验证", None
        
        self.logger.info(
            "Checking phase metrics",
            deployment_id=deployment_id,
            phase=phase_num
        )
        
        phase_result.metrics_data.update(metrics_data)
        
        monitoring_config = self.config.get('monitoring.metrics', {})
        
        metrics_pass = True
        failed_metrics = []
        
        for metric_name, metric_data in metrics_data.items():
            metric_config = monitoring_config.get(metric_name, {})
            if not metric_config:
                continue
            
            warning_threshold = metric_config.get('warning_threshold')
            critical_threshold = metric_config.get('critical_threshold')
            direction = metric_config.get('direction', 'upper')
            
            value = metric_data.get('value', 0)
            
            if direction == 'upper':
                if value >= critical_threshold:
                    metrics_pass = False
                    failed_metrics.append({
                        'metric': metric_name,
                        'value': value,
                        'threshold': critical_threshold,
                        'level': 'critical'
                    })
                elif value >= warning_threshold:
                    phase_result.issues.append({
                        'type': 'metric_warning',
                        'metric': metric_name,
                        'value': value,
                        'threshold': warning_threshold,
                        'message': f"{metric_name} 超过预警阈值"
                    })
        
        phase_result.metrics_check_passed = metrics_pass
        
        phase_db_id = self._get_phase_db_id(deployment_id, phase_num)
        if phase_db_id:
            self.db.update_grayscale_phase_status(
                phase_db_id,
                'completed' if metrics_pass else 'failed',
                phase_result.metrics_data
            )
        
        if metrics_pass:
            phase_result.status = 'completed'
            phase_result.completed_at = datetime.now()
            
            self.db.add_audit_log(
                "grayscale_phase_complete",
                deployment_id=deployment_id,
                actor="system",
                details={
                    'phase': phase_num,
                    'phase_name': phase_result.phase_name,
                    'metrics_passed': True
                }
            )
            
            self._notify_phase_complete(deployment, phase_result)
            
            return True, "指标验证通过", phase_result
        else:
            phase_result.status = 'failed'
            phase_result.issues.append({
                'type': 'metrics_failed',
                'failed_metrics': failed_metrics,
                'message': "关键指标未通过验证"
            })
            
            self.logger.warning(
                "Phase metrics check failed",
                deployment_id=deployment_id,
                phase=phase_num,
                failed_metrics=failed_metrics
            )
            
            return False, f"指标验证失败: {[m['metric'] for m in failed_metrics]}", phase_result
    
    def complete_phase(self, deployment_id: str, phase_num: int,
                        proceed: bool = True) -> Tuple[bool, str]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在"
        
        summary = self.get_grayscale_summary(deployment_id)
        phase_result = next((p for p in summary.phases if p.phase == phase_num), None)
        if not phase_result:
            return False, f"灰度阶段 {phase_num} 不存在", None
        
        if phase_result.status != 'completed':
            return False, f"灰度阶段 {phase_num} 状态为 {phase_result.status}，无法完成", None
        
        self.logger.info(
            "Completing grayscale phase",
            deployment_id=deployment_id,
            phase=phase_num,
            proceed=proceed
        )
        
        summary.current_phase = phase_num + 1
        
        if summary.current_phase > summary.total_phases:
            summary.overall_status = 'completed'
            summary.completed_at = datetime.now()
            
            self.db.update_deployment_status(
                deployment_id,
                DeploymentStatus.DEPLOYMENT_COMPLETED
            )
            
            self.db.add_audit_log(
                "deployment_complete",
                deployment_id=deployment_id,
                actor="system",
                details={'all_phases_completed': True}
            )
            
            self._notify_full_complete(deployment, summary)
            
            return True, "所有灰度阶段已完成，发布成功"
        
        if proceed and summary.auto_proceed:
            next_phase = summary.current_phase
            self.logger.info(
                "Auto proceeding to next phase",
                deployment_id=deployment_id,
                next_phase=next_phase
            )
            
            return True, f"将自动进入下一阶段: {next_phase}"
        
        return True, f"阶段 {phase_num} 已完成，等待进入下一阶段"
    
    def pause_grayscale(self, deployment_id: str, reason: str) -> Tuple[bool, str]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在"
        
        self.db.update_deployment_status(
            deployment_id,
            DeploymentStatus.GRAYSCALE_PAUSED
        )
        
        self.db.add_audit_log(
            "grayscale_paused",
            deployment_id=deployment_id,
            actor="system",
            details={'reason': reason}
        )
        
        self.logger.warning(
            "Grayscale paused",
            deployment_id=deployment_id,
            reason=reason
        )
        
        summary = self.get_grayscale_summary(deployment_id)
        self._notify_paused(deployment, summary, reason)
        
        return True, "灰度发布已暂停"
    
    def get_grayscale_summary(self, deployment_id: str) -> GrayscaleSummary:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")
        
        strategy_name = self.grayscale_config.get('default_strategy', 'department_level')
        strategy_config = self.grayscale_config.get('strategies', {}).get(strategy_name, {})
        
        db_phases = self.db.get_grayscale_phases(deployment_id)
        
        phases = []
        current_phase = 0
        
        for db_phase in db_phases:
            phase = GrayscalePhaseResult(
                phase=db_phase['phase'],
                phase_name=db_phase['phase_name'],
                departments=db_phase['departments'],
                traffic_percentage=db_phase['traffic_percentage'],
                status=db_phase['status'],
                metrics_data=db_phase.get('metrics_data', {})
            )
            
            if db_phase.get('started_at'):
                phase.started_at = db_phase['started_at']
            if db_phase.get('completed_at'):
                phase.completed_at = db_phase['completed_at']
            
            if phase.status in ['in_progress', 'deployed']:
                current_phase = phase.phase
            elif phase.status == 'completed':
                current_phase = phase.phase + 1
            
            phases.append(phase)
        
        overall_status = deployment.status.value
        
        summary = GrayscaleSummary(
            deployment_id=deployment_id,
            strategy_name=strategy_name,
            phases=phases,
            current_phase=current_phase,
            total_phases=len(phases),
            overall_status=overall_status,
            auto_proceed=strategy_config.get('auto_proceed', True)
        )
        
        return summary
    
    def _get_phase_db_id(self, deployment_id: str, phase_num: int) -> Optional[int]:
        db_phases = self.db.get_grayscale_phases(deployment_id)
        for db_phase in db_phases:
            if db_phase['phase'] == phase_num:
                return db_phase['id']
        return None
    
    def _notify_grayscale_start(self, deployment: DeploymentRequest, summary: GrayscaleSummary):
        content = f"""
        🚀 **灰度发布启动**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **发布策略**: {summary.strategy_name}
        **灰度阶段**: 共 {summary.total_phases} 个阶段
        
        **阶段规划**:
        """
        
        for phase in summary.phases:
            dept_list = '、'.join(phase.departments)
            content += f"\n- **阶段 {phase.phase}**: {phase.phase_name} ({phase.traffic_percentage}%)"
            content += f"\n  涉及科室: {dept_list}"
        
        content += "\n\n**灰度发布过程中会持续监控业务指标，请关注发布进展。**"
        
        self.notification.notify_deployment_status(
            deployment,
            "灰度发布启动",
            content
        )
    
    def _notify_phase_start(self, deployment: DeploymentRequest, phase: GrayscalePhaseResult):
        dept_list = '、'.join(phase.departments)
        
        content = f"""
        📢 **灰度阶段 {phase.phase} 启动**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **阶段名称**: {phase.phase_name}
        **流量比例**: {phase.traffic_percentage}%
        **涉及科室**: {dept_list}
        
        **开始时间**: {phase.started_at.strftime('%Y-%m-%d %H:%M:%S') if phase.started_at else ''}
        
        发布执行中，请耐心等待...
        """
        
        self.notification.notify_deployment_status(
            deployment,
            f"灰度阶段{phase.phase}启动",
            content
        )
    
    def _notify_phase_complete(self, deployment: DeploymentRequest, phase: GrayscalePhaseResult):
        dept_list = '、'.join(phase.departments)
        duration = (phase.completed_at - phase.started_at).total_seconds() if phase.completed_at and phase.started_at else 0
        
        content = f"""
        ✅ **灰度阶段 {phase.phase} 完成**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **阶段名称**: {phase.phase_name}
        **涉及科室**: {dept_list}
        **持续时间**: {format_duration(duration)}
        
        **指标验证结果**:
        """
        
        for metric_name, metric_data in phase.metrics_data.items():
            if isinstance(metric_data, dict) and 'value' in metric_data:
                content += f"\n- {metric_name}: {metric_data['value']} {metric_data.get('unit', '')}"
        
        if phase.issues:
            content += "\n\n**注意事项**:"
            for issue in phase.issues:
                content += f"\n- ⚠️  {issue.get('message', '')}"
        
        content += "\n\n**阶段验证通过，准备进入下一阶段。**"
        
        self.notification.notify_deployment_status(
            deployment,
            f"灰度阶段{phase.phase}完成",
            content
        )
    
    def _notify_full_complete(self, deployment: DeploymentRequest, summary: GrayscaleSummary):
        total_duration = (summary.completed_at - summary.started_at).total_seconds() if summary.completed_at and summary.started_at else 0
        
        content = f"""
        🎉 **灰度发布全部完成**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **总时长**: {format_duration(total_duration)}
        **完成阶段**: {summary.total_phases} / {summary.total_phases}
        
        **发布已成功发布到所有科室！**
        """
        
        self.notification.notify_deployment_status(
            deployment,
            "发布完成",
            content
        )
        
        approvers = self.config.get('approval.approvers', {})
        all_approvers = []
        for role in approvers.values():
            all_approvers.extend(list(role.values()))
        
        self.notification.notify_approvers(deployment, all_approvers, "completed")
    
    def _notify_paused(self, deployment: DeploymentRequest, summary: GrayscaleSummary, reason: str):
        content = f"""
        ⏸️ **灰度发布已暂停**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **暂停原因**: {reason}
        **当前阶段**: {summary.current_phase} / {summary.total_phases}
        
        请排查问题后可手动恢复发布或触发回滚。
        """
        
        self.notification.notify_deployment_status(
            deployment,
            "灰度暂停",
            content
        )
        
        self.notification.notify_alert(
            alert_level=AlertLevel.WARNING,
            title="灰度发布暂停",
            content=content,
            deployment=deployment
        )
    
    def generate_deployment_plan(self, summary: GrayscaleSummary) -> str:
        report_lines = []
        
        report_lines.append("=" * 60)
        report_lines.append("医院高值耗材管理系统 - 灰度发布执行计划")
        report_lines.append("=" * 60)
        report_lines.append(f"发布ID: {summary.deployment_id}")
        report_lines.append(f"发布策略: {summary.strategy_name}")
        report_lines.append(f"当前进度: 阶段 {summary.current_phase} / {summary.total_phases}")
        report_lines.append(f"自动推进: {'是' if summary.auto_proceed else '否'}")
        report_lines.append("")
        
        status_text = {
            'pending': '⏳ 待执行',
            'in_progress': '🔄 执行中',
            'deployed': '📦 已发布',
            'completed': '✅ 已完成',
            'failed': '❌ 失败',
            'paused': '⏸️ 已暂停'
        }
        
        report_lines.append("-" * 60)
        report_lines.append("阶段详情:")
        report_lines.append("-" * 60)
        
        for phase in summary.phases:
            dept_list = '、'.join(phase.departments)
            
            report_lines.append(f"\n阶段 {phase.phase}: {phase.phase_name}")
            report_lines.append(f"  状态: {status_text.get(phase.status, '未知')}")
            report_lines.append(f"  流量: {phase.traffic_percentage}%")
            report_lines.append(f"  科室: {dept_list}")
            
            if phase.started_at:
                report_lines.append(f"  开始时间: {phase.started_at.strftime('%Y-%m-%d %H:%M:%S')}")
            if phase.completed_at:
                report_lines.append(f"  完成时间: {phase.completed_at.strftime('%Y-%m-%d %H:%M:%S')}")
            
            if phase.issues:
                report_lines.append("  问题:")
                for issue in phase.issues:
                    report_lines.append(f"    - [{issue.get('type')}] {issue.get('message', '')}")
        
        return "\n".join(report_lines)
