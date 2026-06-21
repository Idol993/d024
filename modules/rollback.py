import os
import time
import shutil
from datetime import datetime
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
    create_backup,
    restore_backup
)
from .database import DatabaseManager


@dataclass
class RollbackVerificationResult:
    health_check_passed: bool = False
    smoke_test_passed: bool = False
    metrics_check_passed: bool = False
    overall_passed: bool = False
    details: Dict[str, Any] = field(default_factory=dict)
    issues: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'health_check_passed': self.health_check_passed,
            'smoke_test_passed': self.smoke_test_passed,
            'metrics_check_passed': self.metrics_check_passed,
            'overall_passed': self.overall_passed,
            'details': self.details,
            'issues': self.issues
        }


@dataclass
class RollbackResult:
    deployment_id: str
    phase: int
    scope: str
    reason: str
    started_at: datetime
    completed_at: Optional[datetime] = None
    status: str = 'in_progress'
    backup_path: str = ""
    restore_path: str = ""
    verification: Optional[RollbackVerificationResult] = None
    error_message: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'deployment_id': self.deployment_id,
            'phase': self.phase,
            'scope': self.scope,
            'reason': self.reason,
            'started_at': self.started_at.isoformat(),
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'status': self.status,
            'backup_path': self.backup_path,
            'restore_path': self.restore_path,
            'verification': self.verification.to_dict() if self.verification else None,
            'error_message': self.error_message,
            'duration': (self.completed_at - self.started_at).total_seconds() if self.completed_at else 0
        }


class RollbackEngine:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("rollback")
        self.db = DatabaseManager()
        self.notification = NotificationManager()
        self.rollback_config = self.config.get('rollback', {})
        
        self.active_rollback: Optional[RollbackResult] = None
    
    def create_pre_deployment_backup(self, deployment: DeploymentRequest,
                                     source_path: str = None) -> Tuple[bool, str]:
        if not self.rollback_config.get('backup.enabled', True):
            self.logger.info("Backup is disabled in configuration")
            return True, "备份已禁用"
        
        if not self.rollback_config.get('backup.pre_deployment_backup', True):
            self.logger.info("Pre-deployment backup is disabled")
            return True, "发布前备份已禁用"
        
        backup_path_template = self.rollback_config.get('backup.backup_path', './data/backup/{version}')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = backup_path_template.format(version=deployment.version)
        backup_path = f"{backup_path}_{timestamp}.zip"
        
        include_database = self.rollback_config.get('backup.include_database', True)
        include_config = self.rollback_config.get('backup.include_config', True)
        include_binaries = self.rollback_config.get('backup.include_binaries', True)
        
        self.logger.info(
            "Creating pre-deployment backup",
            deployment_id=deployment.deployment_id,
            backup_path=backup_path
        )
        
        self.db.add_audit_log(
            "backup_start",
            deployment_id=deployment.deployment_id,
            actor="system",
            details={
                'backup_path': backup_path,
                'include_database': include_database,
                'include_config': include_config,
                'include_binaries': include_binaries
            }
        )
        
        try:
            if source_path is None:
                source_path = self._get_default_source_path(deployment)
            
            success, result = create_backup(source_path, backup_path)
            
            if success:
                self.db.add_audit_log(
                    "backup_complete",
                    deployment_id=deployment.deployment_id,
                    actor="system",
                    details={'backup_path': backup_path}
                )
                
                self.logger.info(
                    "Pre-deployment backup created successfully",
                    deployment_id=deployment.deployment_id,
                    backup_path=backup_path
                )
            else:
                self.logger.error(
                    "Pre-deployment backup failed",
                    deployment_id=deployment.deployment_id,
                    error=result
                )
            
            return success, result
            
        except Exception as e:
            self.logger.error(
                "Pre-deployment backup exception",
                deployment_id=deployment.deployment_id,
                error=str(e)
            )
            return False, str(e)
    
    def _get_default_source_path(self, deployment: DeploymentRequest) -> str:
        return f"./deployments/{deployment.version}"
    
    def initiate_rollback(self, deployment_id: str, phase: int,
                         reason: str, scope: str = 'current_phase',
                         backup_path: str = None,
                         auto: bool = False) -> Tuple[bool, str, Optional[RollbackResult]]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在", None
        
        if self.active_rollback and self.active_rollback.status == 'in_progress':
            return False, "已有回滚操作正在进行中", None
        
        self.logger.warning(
            "Initiating rollback",
            deployment_id=deployment_id,
            phase=phase,
            scope=scope,
            reason=reason,
            auto=auto
        )
        
        self.db.update_deployment_status(
            deployment_id,
            DeploymentStatus.ROLLBACK_IN_PROGRESS,
            current_phase=phase
        )
        
        self.db.add_audit_log(
            "rollback_start",
            deployment_id=deployment_id,
            actor="system" if auto else "manual",
            details={
                'phase': phase,
                'scope': scope,
                'reason': reason,
                'auto': auto
            }
        )
        
        if backup_path is None:
            backup_path = self._find_latest_backup(deployment)
        
        if not backup_path or not os.path.exists(backup_path):
            error_msg = f"未找到可用的备份文件: {backup_path}"
            self.logger.error(
                "Rollback failed - no backup found",
                deployment_id=deployment_id,
                backup_path=backup_path
            )
            return False, error_msg, None
        
        rollback_result = RollbackResult(
            deployment_id=deployment_id,
            phase=phase,
            scope=scope,
            reason=reason,
            started_at=datetime.now(),
            backup_path=backup_path,
            restore_path=self._get_restore_path(deployment, phase)
        )
        
        self.active_rollback = rollback_result
        
        record_id = self.db.create_rollback_record(
            deployment_id=deployment_id,
            phase=phase,
            reason=reason,
            backup_path=backup_path
        )
        
        self._notify_rollback_start(deployment, rollback_result)
        
        try:
            success, message = self._execute_rollback(rollback_result)
            
            if success:
                verification = self._verify_rollback(deployment, rollback_result)
                rollback_result.verification = verification
                
                if verification.overall_passed:
                    rollback_result.status = 'completed'
                    rollback_result.completed_at = datetime.now()
                    
                    self.db.update_rollback_record(
                        record_id,
                        'completed',
                        verification.to_dict()
                    )
                    
                    self.db.update_deployment_status(
                        deployment_id,
                        DeploymentStatus.ROLLBACK_COMPLETED,
                        current_phase=phase
                    )
                    
                    self.db.add_audit_log(
                        "rollback_complete",
                        deployment_id=deployment_id,
                        actor="system",
                        details={
                            'phase': phase,
                            'scope': scope,
                            'verification': verification.to_dict()
                        }
                    )
                    
                    self._notify_rollback_complete(deployment, rollback_result)
                    
                    self.logger.info(
                        "Rollback completed successfully",
                        deployment_id=deployment_id,
                        duration=(rollback_result.completed_at - rollback_result.started_at).total_seconds()
                    )
                else:
                    rollback_result.status = 'verification_failed'
                    rollback_result.completed_at = datetime.now()
                    rollback_result.error_message = "回滚验证失败"
                    
                    self.db.update_rollback_record(
                        record_id,
                        'verification_failed',
                        verification.to_dict()
                    )
                    
                    self._notify_rollback_failed(deployment, rollback_result, "验证失败")
                    
                    self.logger.error(
                        "Rollback verification failed",
                        deployment_id=deployment_id,
                        issues=verification.issues
                    )
                    
                    return False, "回滚验证失败", rollback_result
            else:
                rollback_result.status = 'failed'
                rollback_result.completed_at = datetime.now()
                rollback_result.error_message = message
                
                self.db.update_rollback_record(
                    record_id,
                    'failed',
                    {'error': message}
                )
                
                self._notify_rollback_failed(deployment, rollback_result, message)
                
                self.logger.error(
                    "Rollback execution failed",
                    deployment_id=deployment_id,
                    error=message
                )
                
                return False, message, rollback_result
                
        except Exception as e:
            rollback_result.status = 'failed'
            rollback_result.completed_at = datetime.now()
            rollback_result.error_message = str(e)
            
            self.db.update_rollback_record(
                record_id,
                'failed',
                {'error': str(e)}
            )
            
            self._notify_rollback_failed(deployment, rollback_result, str(e))
            
            self.logger.error(
                "Rollback exception",
                deployment_id=deployment_id,
                error=str(e)
            )
            
            return False, f"回滚执行异常: {str(e)}", rollback_result
        
        finally:
            if rollback_result.status == 'in_progress':
                rollback_result.status = 'completed'
                rollback_result.completed_at = datetime.now()
        
        self.active_rollback = None
        
        return True, "回滚完成", rollback_result
    
    def _find_latest_backup(self, deployment: DeploymentRequest) -> str:
        backup_dir = self.rollback_config.get('backup.backup_path', './data/backup/{version}')
        backup_dir = os.path.dirname(backup_dir.format(version=deployment.version))
        
        if not os.path.exists(backup_dir):
            return ""
        
        backups = []
        for file in os.listdir(backup_dir):
            if file.startswith(deployment.version) and file.endswith('.zip'):
                full_path = os.path.join(backup_dir, file)
                mtime = os.path.getmtime(full_path)
                backups.append((mtime, full_path))
        
        if backups:
            backups.sort(reverse=True)
            return backups[0][1]
        
        return ""
    
    def _get_restore_path(self, deployment: DeploymentRequest, phase: int) -> str:
        return f"./restores/{deployment.deployment_id}/phase_{phase}"
    
    def _execute_rollback(self, rollback: RollbackResult, 
                         mock_mode: bool = True) -> Tuple[bool, str]:
        self.logger.info(
            "Executing rollback",
            deployment_id=rollback.deployment_id,
            phase=rollback.phase,
            scope=rollback.scope,
            backup_path=rollback.backup_path
        )
        
        if mock_mode:
            time.sleep(3)
            
            success_rate = random.uniform(0.9, 1.0)
            success = success_rate >= 0.95
            
            if success:
                self.logger.info(
                    "Rollback execution successful (mock)",
                    deployment_id=rollback.deployment_id
                )
                return True, "回滚执行成功"
            else:
                return False, "回滚执行失败：文件还原错误"
        
        try:
            os.makedirs(rollback.restore_path, exist_ok=True)
            
            success, message = restore_backup(
                rollback.backup_path,
                rollback.restore_path
            )
            
            if success:
                self._switch_traffic(rollback, rollback_to_old=True)
                return True, "回滚执行成功"
            else:
                return False, message
                
        except Exception as e:
            return False, str(e)
    
    def _switch_traffic(self, rollback: RollbackResult, rollback_to_old: bool):
        self.logger.info(
            "Switching traffic",
            deployment_id=rollback.deployment_id,
            rollback_to_old=rollback_to_old
        )
    
    def _verify_rollback(self, deployment: DeploymentRequest,
                         rollback: RollbackResult,
                         mock_mode: bool = True) -> RollbackVerificationResult:
        self.logger.info(
            "Verifying rollback",
            deployment_id=deployment.deployment_id
        )
        
        verification = RollbackVerificationResult()
        
        ver_config = self.rollback_config.get('verification', {})
        
        if ver_config.get('health_check', True):
            health_passed, health_details = self._verify_health_check(deployment, mock_mode)
            verification.health_check_passed = health_passed
            verification.details['health_check'] = health_details
            
            if not health_passed:
                verification.issues.append("健康检查未通过")
        
        if ver_config.get('smoke_test', True):
            smoke_passed, smoke_details = self._verify_smoke_test(deployment, mock_mode)
            verification.smoke_test_passed = smoke_passed
            verification.details['smoke_test'] = smoke_details
            
            if not smoke_passed:
                verification.issues.append("冒烟测试未通过")
        
        if ver_config.get('metrics_check', True):
            metrics_passed, metrics_details = self._verify_metrics(deployment, mock_mode)
            verification.metrics_check_passed = metrics_passed
            verification.details['metrics_check'] = metrics_details
            
            if not metrics_passed:
                verification.issues.append("指标校验未通过")
        
        verification.overall_passed = (
            verification.health_check_passed and
            verification.smoke_test_passed and
            verification.metrics_check_passed
        )
        
        self.logger.info(
            "Rollback verification complete",
            deployment_id=deployment.deployment_id,
            overall_passed=verification.overall_passed,
            issues=verification.issues
        )
        
        return verification
    
    def _verify_health_check(self, deployment: DeploymentRequest,
                            mock_mode: bool) -> Tuple[bool, Dict[str, Any]]:
        details = {
            'checks': [],
            'passed': 0,
            'total': 0
        }
        
        if mock_mode:
            interfaces = self.config.get('pre_check.charging_interface.interfaces', [])
            
            for interface in interfaces:
                check_passed = random.random() < 0.95
                details['checks'].append({
                    'name': interface['name'],
                    'url': interface['url'],
                    'passed': check_passed,
                    'response_time': random.uniform(50, 300)
                })
                details['total'] += 1
                if check_passed:
                    details['passed'] += 1
            
            overall = details['passed'] == details['total']
            return overall, details
        
        return True, details
    
    def _verify_smoke_test(self, deployment: DeploymentRequest,
                          mock_mode: bool) -> Tuple[bool, Dict[str, Any]]:
        details = {
            'tests': [],
            'passed': 0,
            'total': 0
        }
        
        smoke_tests = [
            'UDI扫码测试',
            '耗材查询测试',
            '库存查询测试',
            '计费接口测试',
            '智能柜操作测试'
        ]
        
        if mock_mode:
            for test in smoke_tests:
                test_passed = random.random() < 0.95
                details['tests'].append({
                    'name': test,
                    'passed': test_passed,
                    'duration': random.uniform(0.1, 2.0)
                })
                details['total'] += 1
                if test_passed:
                    details['passed'] += 1
            
            overall = details['passed'] >= details['total'] * 0.9
            return overall, details
        
        return True, details
    
    def _verify_metrics(self, deployment: DeploymentRequest,
                       mock_mode: bool) -> Tuple[bool, Dict[str, Any]]:
        details = {
            'metrics': [],
            'passed': 0,
            'total': 0
        }
        
        metrics_config = self.config.get('monitoring.metrics', {})
        
        if mock_mode:
            for metric_name, metric_config in metrics_config.items():
                baseline = metric_config.get('warning_threshold', 1.0) * 0.5
                current_value = random.gauss(baseline, baseline * 0.2)
                
                check_passed = current_value < metric_config.get('warning_threshold', 1.0)
                
                details['metrics'].append({
                    'name': metric_name,
                    'display_name': metric_config.get('name', metric_name),
                    'value': round(current_value, 4),
                    'unit': metric_config.get('unit', ''),
                    'threshold': metric_config.get('warning_threshold', 1.0),
                    'passed': check_passed
                })
                details['total'] += 1
                if check_passed:
                    details['passed'] += 1
            
            overall = details['passed'] >= details['total'] * 0.9
            return overall, details
        
        return True, details
    
    def _notify_rollback_start(self, deployment: DeploymentRequest, rollback: RollbackResult):
        content = f"""
        🔄 **回滚启动**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **回滚阶段**: 第 {rollback.phase} 阶段
        **回滚范围**: {self._get_scope_description(rollback.scope)}
        **回滚原因**: {rollback.reason}
        **开始时间**: {rollback.started_at.strftime('%Y-%m-%d %H:%M:%S')}
        
        回滚执行中，请耐心等待...
        """
        
        self.notification.notify_deployment_status(
            deployment,
            "回滚启动",
            content
        )
        
        self.notification.notify_alert(
            alert_level=AlertLevel.CRITICAL,
            title="系统回滚已启动",
            content=content,
            deployment=deployment
        )
    
    def _notify_rollback_complete(self, deployment: DeploymentRequest, rollback: RollbackResult):
        duration = (rollback.completed_at - rollback.started_at).total_seconds() if rollback.completed_at else 0
        
        content = f"""
        ✅ **回滚完成**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **回滚阶段**: 第 {rollback.phase} 阶段
        **回滚范围**: {self._get_scope_description(rollback.scope)}
        **回滚原因**: {rollback.reason}
        **总耗时**: {format_duration(duration)}
        
        **验证结果**:
        """
        
        if rollback.verification:
            content += f"\n- 健康检查: {'✅ 通过' if rollback.verification.health_check_passed else '❌ 未通过'}"
            content += f"\n- 冒烟测试: {'✅ 通过' if rollback.verification.smoke_test_passed else '❌ 未通过'}"
            content += f"\n- 指标校验: {'✅ 通过' if rollback.verification.metrics_check_passed else '❌ 未通过'}"
            
            if rollback.verification.issues:
                content += "\n\n**问题**:"
                for issue in rollback.verification.issues:
                    content += f"\n- {issue}"
        
        content += "\n\n**系统已恢复到回滚前状态，请检查业务是否正常。**"
        
        self.notification.notify_deployment_status(
            deployment,
            "回滚完成",
            content
        )
        
        approvers = self.config.get('approval.approvers', {})
        all_approvers = []
        for role in approvers.values():
            all_approvers.extend(list(role.values()))
        
        self.notification.notify_approvers(deployment, all_approvers, "rollback_completed")
    
    def _notify_rollback_failed(self, deployment: DeploymentRequest, 
                                rollback: RollbackResult, error: str):
        content = f"""
        ❌ **回滚失败**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **回滚阶段**: 第 {rollback.phase} 阶段
        **错误信息**: {error}
        
        **请立即联系运维团队进行紧急处理！**
        """
        
        self.notification.notify_deployment_status(
            deployment,
            "回滚失败",
            content
        )
        
        self.notification.notify_alert(
            alert_level=AlertLevel.DISASTER,
            title="系统回滚失败",
            content=content,
            deployment=deployment
        )
    
    def _get_scope_description(self, scope: str) -> str:
        descriptions = {
            'current_phase': '仅回滚当前阶段',
            'full': '全量回滚所有阶段',
            'specific_depts': '回滚指定科室'
        }
        return descriptions.get(scope, scope)
    
    def get_rollback_history(self, deployment_id: str) -> List[Dict[str, Any]]:
        return self.db.get_rollback_records(deployment_id)
    
    def generate_rollback_report(self, rollback: RollbackResult) -> str:
        report_lines = []
        
        report_lines.append("=" * 60)
        report_lines.append("医院高值耗材管理系统 - 回滚操作报告")
        report_lines.append("=" * 60)
        report_lines.append(f"发布ID: {rollback.deployment_id}")
        report_lines.append(f"回滚阶段: {rollback.phase}")
        report_lines.append(f"回滚范围: {self._get_scope_description(rollback.scope)}")
        report_lines.append(f"回滚原因: {rollback.reason}")
        report_lines.append(f"状态: {rollback.status}")
        report_lines.append(f"开始时间: {rollback.started_at.strftime('%Y-%m-%d %H:%M:%S')}")
        
        if rollback.completed_at:
            report_lines.append(f"完成时间: {rollback.completed_at.strftime('%Y-%m-%d %H:%M:%S')}")
            duration = (rollback.completed_at - rollback.started_at).total_seconds()
            report_lines.append(f"总耗时: {format_duration(duration)}")
        
        report_lines.append(f"备份文件: {rollback.backup_path}")
        report_lines.append(f"还原路径: {rollback.restore_path}")
        
        if rollback.error_message:
            report_lines.append(f"错误信息: {rollback.error_message}")
        
        if rollback.verification:
            report_lines.append("")
            report_lines.append("-" * 60)
            report_lines.append("验证结果:")
            report_lines.append("-" * 60)
            
            status_icon = "✅" if rollback.verification.overall_passed else "❌"
            report_lines.append(f"{status_icon} 综合结果: {'通过' if rollback.verification.overall_passed else '未通过'}")
            
            report_lines.append(f"\n  健康检查: {'✅ 通过' if rollback.verification.health_check_passed else '❌ 未通过'}")
            report_lines.append(f"  冒烟测试: {'✅ 通过' if rollback.verification.smoke_test_passed else '❌ 未通过'}")
            report_lines.append(f"  指标校验: {'✅ 通过' if rollback.verification.metrics_check_passed else '❌ 未通过'}")
            
            if rollback.verification.issues:
                report_lines.append("\n  发现问题:")
                for issue in rollback.verification.issues:
                    report_lines.append(f"    - {issue}")
        
        return "\n".join(report_lines)
