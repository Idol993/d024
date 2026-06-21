import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field

from .utils import (
    ConfigLoader,
    Logger,
    DeploymentRequest,
    DeploymentStatus,
    ApprovalStatus,
    NotificationManager
)
from .database import DatabaseManager


@dataclass
class ApprovalStep:
    step: int
    role: str
    name: str
    description: str
    timeout: int
    required: bool
    voters: List[str]
    min_approve: int
    can_delegate: bool = False
    status: ApprovalStatus = ApprovalStatus.PENDING
    approvals: List[Dict[str, Any]] = field(default_factory=list)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    def is_complete(self) -> bool:
        if self.status != ApprovalStatus.PENDING:
            return self.status == ApprovalStatus.APPROVED
        
        approved_count = sum(
            1 for a in self.approvals 
            if a['status'] == ApprovalStatus.APPROVED.value
        )
        return approved_count >= self.min_approve
    
    def is_rejected(self) -> bool:
        return any(
            a['status'] == ApprovalStatus.REJECTED.value 
            for a in self.approvals
        )
    
    def is_timeout(self) -> bool:
        if not self.started_at or self.timeout <= 0:
            return False
        return datetime.now() > self.started_at + timedelta(hours=self.timeout)


@dataclass
class ApprovalSummary:
    deployment_id: str
    channel: str
    current_step: int
    total_steps: int
    steps: List[ApprovalStep]
    overall_status: ApprovalStatus = ApprovalStatus.PENDING
    allow_parallel: bool = False
    allow_post_sign: bool = False
    post_sign_deadline: Optional[datetime] = None
    emergency_reason: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'deployment_id': self.deployment_id,
            'channel': self.channel,
            'current_step': self.current_step,
            'total_steps': self.total_steps,
            'overall_status': self.overall_status.value,
            'allow_parallel': self.allow_parallel,
            'allow_post_sign': self.allow_post_sign,
            'post_sign_deadline': self.post_sign_deadline.isoformat() if self.post_sign_deadline else None,
            'emergency_reason': self.emergency_reason,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'steps': [
                {
                    'step': s.step,
                    'role': s.role,
                    'name': s.name,
                    'status': s.status.value,
                    'is_complete': s.is_complete(),
                    'is_rejected': s.is_rejected(),
                    'is_timeout': s.is_timeout(),
                    'approvals': s.approvals
                }
                for s in self.steps
            ]
        }


class ApprovalEngine:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("approval")
        self.db = DatabaseManager()
        self.notification = NotificationManager()
        self.approval_config = self.config.get('approval', {})
    
    def initialize_approval_flow(self, deployment: DeploymentRequest) -> ApprovalSummary:
        self.logger.info(
            "Initializing approval flow",
            deployment_id=deployment.deployment_id,
            channel=deployment.channel
        )
        
        self.db.update_deployment_status(
            deployment.deployment_id,
            DeploymentStatus.APPROVAL_PENDING
        )
        
        self.db.add_audit_log(
            "approval_start",
            deployment_id=deployment.deployment_id,
            actor=deployment.requester,
            details={'channel': deployment.channel}
        )
        
        channel = deployment.channel
        channel_config = self.approval_config.get('channels', {}).get(channel, {})
        flow_config = channel_config.get('flow', [])
        
        steps = []
        for step_config in flow_config:
            step = ApprovalStep(
                step=step_config['step'],
                role=step_config['role'],
                name=step_config['name'],
                description=step_config['description'],
                timeout=step_config['timeout'],
                required=step_config['required'],
                voters=step_config['voters'],
                min_approve=step_config.get('min_approve', 1),
                can_delegate=step_config.get('can_delegate', False),
                started_at=datetime.now() if step_config['step'] == 1 else None
            )
            steps.append(step)
            
            for voter_id in step.voters:
                approver_info = self._get_approver_info(step.role, voter_id)
                if approver_info:
                    self.db.create_approval(
                        deployment_id=deployment.deployment_id,
                        step=step.step,
                        role=step.role,
                        approver_id=voter_id,
                        approver_name=approver_info.get('name', voter_id)
                    )
        
        summary = ApprovalSummary(
            deployment_id=deployment.deployment_id,
            channel=channel,
            current_step=1,
            total_steps=len(steps),
            steps=steps,
            allow_parallel=channel_config.get('allow_parallel', False),
            allow_post_sign=channel_config.get('allow_post_sign', False),
            emergency_reason=deployment.emergency_reason,
            started_at=datetime.now()
        )
        
        if summary.allow_post_sign:
            post_sign_timeout = channel_config.get('post_sign_timeout', 24)
            summary.post_sign_deadline = datetime.now() + timedelta(hours=post_sign_timeout)
        
        if steps:
            steps[0].status = ApprovalStatus.PENDING
            steps[0].started_at = datetime.now()
            self._notify_step_approvers(deployment, steps[0])
        
        return summary
    
    def _get_approver_info(self, role: str, approver_id: str) -> Optional[Dict[str, Any]]:
        role_approvers = self.approval_config.get('approvers', {}).get(role, {})
        return role_approvers.get(approver_id)
    
    def _get_all_approvers_for_step(self, step: ApprovalStep) -> List[Dict[str, str]]:
        approvers = []
        for voter_id in step.voters:
            info = self._get_approver_info(step.role, voter_id)
            if info:
                approvers.append({
                    'id': voter_id,
                    'name': info.get('name', voter_id),
                    'email': info.get('email', ''),
                    'phone': info.get('phone', '')
                })
        return approvers
    
    def _notify_step_approvers(self, deployment: DeploymentRequest, step: ApprovalStep):
        approvers = self._get_all_approvers_for_step(step)
        
        self.logger.info(
            "Notifying approvers",
            deployment_id=deployment.deployment_id,
            step=step.step,
            role=step.role,
            approvers=[a['name'] for a in approvers]
        )
        
        self.notification.notify_approvers(deployment, approvers, "pending")
    
    def _notify_step_completion(self, deployment: DeploymentRequest, step: ApprovalStep, 
                                approved: bool):
        content = f"""
        {'✅' if approved else '❌'} **审批环节{ '通过' if approved else '驳回' }**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **审批环节**: {step.name} (第{step.step}步)
        
        **审批意见**:
        """
        
        for approval in step.approvals:
            status_icon = "✅ 同意" if approval['status'] == 'approved' else "❌ 驳回"
            content += f"\n- {approval.get('approver_name', approval.get('approver_id'))}: {status_icon}"
            if approval.get('comment'):
                content += f"\n  意见: {approval['comment']}"
        
        self.notification.notify_deployment_status(
            deployment,
            f"审批环节{step.step} {'通过' if approved else '驳回'}",
            content
        )
    
    def approve(self, deployment_id: str, step: int, approver_id: str,
                comment: str = None, is_post_signed: bool = False) -> Tuple[bool, str]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在"
        
        existing_approvals = self.db.get_approvals(deployment_id)
        step_approvals = [a for a in existing_approvals if a['step'] == step]
        
        approver_approval = next(
            (a for a in step_approvals if a['approver_id'] == approver_id),
            None
        )
        
        if not approver_approval:
            return False, "您没有该审批环节的权限"
        
        if approver_approval['status'] != 'pending':
            return False, f"该审批已{approver_approval['status']}"
        
        approver_info = self._get_approver_info(approver_approval['role'], approver_id)
        approver_name = approver_info.get('name', approver_id) if approver_info else approver_id
        
        self.db.update_approval(
            approval_id=approver_approval['id'],
            status=ApprovalStatus.APPROVED,
            comment=comment,
            is_post_signed=is_post_signed
        )
        
        self.db.add_audit_log(
            "approval_action",
            deployment_id=deployment_id,
            actor=approver_name,
            details={
                'step': step,
                'action': 'approve',
                'comment': comment or '',
                'is_post_signed': is_post_signed
            }
        )
        
        self.logger.info(
            "Approval submitted",
            deployment_id=deployment_id,
            step=step,
            approver=approver_name,
            action='approve'
        )
        
        return True, "审批已提交"
    
    def reject(self, deployment_id: str, step: int, approver_id: str,
               comment: str) -> Tuple[bool, str]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在"
        
        existing_approvals = self.db.get_approvals(deployment_id)
        step_approvals = [a for a in existing_approvals if a['step'] == step]
        
        approver_approval = next(
            (a for a in step_approvals if a['approver_id'] == approver_id),
            None
        )
        
        if not approver_approval:
            return False, "您没有该审批环节的权限"
        
        if approver_approval['status'] != 'pending':
            return False, f"该审批已{approver_approval['status']}"
        
        approver_info = self._get_approver_info(approver_approval['role'], approver_id)
        approver_name = approver_info.get('name', approver_id) if approver_info else approver_id
        
        self.db.update_approval(
            approval_id=approver_approval['id'],
            status=ApprovalStatus.REJECTED,
            comment=comment
        )
        
        self.db.update_deployment_status(deployment_id, DeploymentStatus.REJECTED)
        
        self.db.add_audit_log(
            "approval_action",
            deployment_id=deployment_id,
            actor=approver_name,
            details={
                'step': step,
                'action': 'reject',
                'comment': comment
            }
        )
        
        self.logger.info(
            "Approval rejected",
            deployment_id=deployment_id,
            step=step,
            approver=approver_name,
            action='reject'
        )
        
        self._notify_rejection(deployment, step, approver_name, comment)
        
        return True, "已驳回发布申请"
    
    def delegate(self, deployment_id: str, step: int, approver_id: str,
                 delegate_to: str, comment: str = None) -> Tuple[bool, str]:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            return False, "发布申请不存在"
        
        channel_config = self.approval_config.get('channels', {}).get(deployment.channel, {})
        flow_config = channel_config.get('flow', [])
        step_config = next((s for s in flow_config if s['step'] == step), None)
        
        if not step_config or not step_config.get('can_delegate', False):
            return False, "该审批环节不支持委托"
        
        existing_approvals = self.db.get_approvals(deployment_id)
        step_approvals = [a for a in existing_approvals if a['step'] == step]
        
        approver_approval = next(
            (a for a in step_approvals if a['approver_id'] == approver_id),
            None
        )
        
        if not approver_approval:
            return False, "您没有该审批环节的权限"
        
        delegate_info = self._get_approver_info(step_config['role'], delegate_to)
        if not delegate_info:
            return False, "被委托人没有该角色的审批权限"
        
        self.db.update_approval(
            approval_id=approver_approval['id'],
            status=ApprovalStatus.DELEGATED,
            comment=comment,
            is_delegated=True,
            delegated_from=approver_id
        )
        
        new_approval_id = self.db.create_approval(
            deployment_id=deployment_id,
            step=step,
            role=step_config['role'],
            approver_id=delegate_to,
            approver_name=delegate_info.get('name', delegate_to)
        )
        
        approver_info = self._get_approver_info(step_config['role'], approver_id)
        approver_name = approver_info.get('name', approver_id) if approver_info else approver_id
        
        self.db.add_audit_log(
            "approval_action",
            deployment_id=deployment_id,
            actor=approver_name,
            details={
                'step': step,
                'action': 'delegate',
                'delegate_to': delegate_to,
                'delegate_to_name': delegate_info.get('name', delegate_to),
                'comment': comment or ''
            }
        )
        
        self.logger.info(
            "Approval delegated",
            deployment_id=deployment_id,
            step=step,
            from_=approver_name,
            to=delegate_info.get('name', delegate_to)
        )
        
        delegate_notification = [delegate_info]
        self.notification.notify_approvers(deployment, delegate_notification, "delegated")
        
        return True, f"已委托给 {delegate_info.get('name', delegate_to)} 处理"
    
    def check_approval_status(self, deployment_id: str) -> ApprovalSummary:
        deployment = self.db.get_deployment(deployment_id)
        if not deployment:
            raise ValueError(f"Deployment {deployment_id} not found")
        
        channel_config = self.approval_config.get('channels', {}).get(deployment.channel, {})
        flow_config = channel_config.get('flow', [])
        db_approvals = self.db.get_approvals(deployment_id)
        
        steps = []
        current_step = 1
        overall_status = ApprovalStatus.PENDING
        
        for step_config in flow_config:
            step = ApprovalStep(
                step=step_config['step'],
                role=step_config['role'],
                name=step_config['name'],
                description=step_config['description'],
                timeout=step_config['timeout'],
                required=step_config['required'],
                voters=step_config['voters'],
                min_approve=step_config.get('min_approve', 1),
                can_delegate=step_config.get('can_delegate', False)
            )
            
            step_db_approvals = [a for a in db_approvals if a['step'] == step.step]
            step.approvals = [
                {
                    'id': a['id'],
                    'approver_id': a['approver_id'],
                    'approver_name': a['approver_name'],
                    'status': a['status'],
                    'comment': a['comment'],
                    'is_post_signed': bool(a['is_post_signed']),
                    'is_delegated': bool(a['is_delegated']),
                    'delegated_from': a['delegated_from'],
                    'created_at': a['created_at'],
                    'updated_at': a['updated_at']
                }
                for a in step_db_approvals
            ]
            
            step_approved = [
                a for a in step.approvals 
                if a['status'] == ApprovalStatus.APPROVED.value
            ]
            step_rejected = [
                a for a in step.approvals 
                if a['status'] == ApprovalStatus.REJECTED.value
            ]
            
            if step_rejected:
                step.status = ApprovalStatus.REJECTED
                overall_status = ApprovalStatus.REJECTED
            elif len(step_approved) >= step.min_approve:
                step.status = ApprovalStatus.APPROVED
                if current_step == step.step:
                    current_step = step.step + 1
            elif step.approvals:
                step.status = ApprovalStatus.PENDING
            
            steps.append(step)
        
        all_approved = all(s.status == ApprovalStatus.APPROVED for s in steps)
        if all_approved:
            overall_status = ApprovalStatus.APPROVED
        
        summary = ApprovalSummary(
            deployment_id=deployment_id,
            channel=deployment.channel,
            current_step=current_step,
            total_steps=len(steps),
            steps=steps,
            overall_status=overall_status,
            allow_parallel=channel_config.get('allow_parallel', False),
            allow_post_sign=channel_config.get('allow_post_sign', False),
            emergency_reason=deployment.emergency_reason
        )
        
        return summary
    
    def process_pending_approvals(self, deployment_id: str) -> Tuple[DeploymentStatus, str]:
        summary = self.check_approval_status(deployment_id)
        deployment = self.db.get_deployment(deployment_id)
        
        if not deployment:
            return DeploymentStatus.CANCELLED, "发布申请不存在"
        
        if summary.overall_status == ApprovalStatus.REJECTED:
            self.db.update_deployment_status(deployment_id, DeploymentStatus.REJECTED)
            return DeploymentStatus.REJECTED, "发布申请已被驳回"
        
        if summary.overall_status == ApprovalStatus.APPROVED:
            self.db.update_deployment_status(deployment_id, DeploymentStatus.APPROVED)
            
            self.db.add_audit_log(
                "approval_action",
                deployment_id=deployment_id,
                actor="system",
                details={'action': 'all_approved'}
            )
            
            self.logger.info(
                "All approvals received",
                deployment_id=deployment_id
            )
            
            self._notify_approval_complete(deployment, summary)
            return DeploymentStatus.APPROVED, "所有审批已通过"
        
        for i, step in enumerate(summary.steps):
            if step.status == ApprovalStatus.PENDING and step.is_timeout():
                self.logger.warning(
                    "Approval timeout",
                    deployment_id=deployment_id,
                    step=step.step,
                    timeout_hours=step.timeout
                )
                
                self._handle_timeout(deployment, step)
        
        current_step_obj = next(
            (s for s in summary.steps if s.step == summary.current_step),
            None
        )
        
        if current_step_obj and not current_step_obj.started_at:
            current_step_obj.started_at = datetime.now()
            current_step_obj.status = ApprovalStatus.PENDING
            self._notify_step_approvers(deployment, current_step_obj)
            
            self.logger.info(
                "Moving to next approval step",
                deployment_id=deployment_id,
                step=current_step_obj.step
            )
        
        self.db.update_deployment_status(deployment_id, DeploymentStatus.APPROVAL_IN_PROGRESS)
        
        return DeploymentStatus.APPROVAL_IN_PROGRESS, f"审批进行中，当前第{summary.current_step}步"
    
    def _handle_timeout(self, deployment: DeploymentRequest, step: ApprovalStep):
        channel = deployment.channel
        channel_config = self.approval_config.get('channels', {}).get(channel, {})
        
        if channel == 'hotfix':
            self.logger.info(
                "Hotfix approval timeout - auto approving",
                deployment_id=deployment.deployment_id,
                step=step.step
            )
            
            approvers = self._get_all_approvers_for_step(step)
            for approver in approvers:
                existing_approvals = self.db.get_approvals(deployment.deployment_id)
                step_approvals = [a for a in existing_approvals 
                                if a['step'] == step.step and a['approver_id'] == approver['id']]
                
                for approval in step_approvals:
                    if approval['status'] == 'pending':
                        self.db.update_approval(
                            approval_id=approval['id'],
                            status=ApprovalStatus.APPROVED,
                            comment="紧急发布超时自动通过（事后补签）",
                            is_post_signed=True
                        )
        else:
            self.notification.notify_alert(
                alert_level=NotificationManager.AlertLevel.WARNING,
                title=f"审批超时提醒 - 第{step.step}步 {step.name}",
                content=f"发布 {deployment.title} v{deployment.version} 的{step.name}审批已超时{step.timeout}小时，请及时处理。",
                deployment=deployment
            )
    
    def _notify_approval_complete(self, deployment: DeploymentRequest, summary: ApprovalSummary):
        content = f"""
        ✅ **所有审批已通过**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **发布通道**: {deployment.channel}
        
        **审批流程**:
        """
        
        for step in summary.steps:
            content += f"\n{'✅' if step.status == ApprovalStatus.APPROVED else '⏳'} **第{step.step}步 - {step.name}**"
            
            for approval in step.approvals:
                if approval['status'] == 'approved':
                    post_sign = "（事后补签）" if approval.get('is_post_signed') else ""
                    delegate = f"（委托自{approval.get('delegated_from')}）" if approval.get('is_delegated') else ""
                    content += f"\n   - {approval.get('approver_name')}: 同意{post_sign}{delegate}"
        
        content += "\n\n**即将进入灰度发布阶段，请关注发布进展。**"
        
        self.notification.notify_deployment_status(
            deployment,
            "审批全部通过",
            content
        )
    
    def _notify_rejection(self, deployment: DeploymentRequest, step: int,
                          approver_name: str, comment: str):
        content = f"""
        ❌ **发布申请已被驳回**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **驳回环节**: 第{step}步
        **驳回人**: {approver_name}
        **驳回意见**: {comment}
        
        请根据驳回意见修改后重新提交发布申请。
        """
        
        self.notification.notify_deployment_status(
            deployment,
            "申请被驳回",
            content
        )
    
    def get_pending_approvals(self, approver_id: str) -> List[Dict[str, Any]]:
        pending_list = self.db.get_pending_approvals(approver_id)
        
        result = []
        for item in pending_list:
            deployment = self.db.get_deployment(item['deployment_id'])
            if deployment:
                item['deployment'] = deployment.to_dict()
                
                channel_config = self.approval_config.get('channels', {}).get(deployment.channel, {})
                flow_config = channel_config.get('flow', [])
                step_config = next((s for s in flow_config if s['step'] == item['step']), None)
                item['step_info'] = step_config
                
                result.append(item)
        
        return result
    
    def get_approval_statistics(self, start_date: datetime = None,
                                end_date: datetime = None) -> Dict[str, Any]:
        stats = {
            'total_approvals': 0,
            'approved': 0,
            'rejected': 0,
            'pending': 0,
            'delegated': 0,
            'post_signed': 0,
            'avg_approval_time': 0.0,
            'timeout_count': 0,
            'by_role': {},
            'by_step': {}
        }
        
        audit_logs = self.db.get_audit_logs(event_type="approval_action")
        
        approval_times = []
        for log in audit_logs:
            if start_date and log['created_at'] < start_date:
                continue
            if end_date and log['created_at'] > end_date:
                continue
            
            details = log['details']
            action = details.get('action')
            
            stats['total_approvals'] += 1
            
            if action == 'approve':
                stats['approved'] += 1
                if details.get('is_post_signed'):
                    stats['post_signed'] += 1
            elif action == 'reject':
                stats['rejected'] += 1
            elif action == 'delegate':
                stats['delegated'] += 1
        
        return stats
    
    def generate_approval_report(self, summary: ApprovalSummary) -> str:
        report_lines = []
        
        report_lines.append("=" * 60)
        report_lines.append("医院高值耗材管理系统 - 审批流程报告")
        report_lines.append("=" * 60)
        report_lines.append(f"发布ID: {summary.deployment_id}")
        report_lines.append(f"发布通道: {summary.channel}")
        
        if summary.emergency_reason:
            report_lines.append(f"紧急原因: {summary.emergency_reason}")
        
        report_lines.append(f"当前进度: 第{summary.current_step}步 / 共{summary.total_steps}步")
        
        status_text = {
            ApprovalStatus.PENDING: "⏳ 审批中",
            ApprovalStatus.APPROVED: "✅ 已通过",
            ApprovalStatus.REJECTED: "❌ 已驳回",
            ApprovalStatus.DELEGATED: "🔄 已委托",
            ApprovalStatus.POST_SIGNED: "📝 事后补签"
        }
        
        report_lines.append(f"整体状态: {status_text.get(summary.overall_status, '未知')}")
        report_lines.append("")
        
        report_lines.append("-" * 60)
        report_lines.append("审批详情:")
        report_lines.append("-" * 60)
        
        for step in summary.steps:
            report_lines.append(f"\n第{step.step}步: {step.name}")
            report_lines.append(f"  角色: {step.role}")
            report_lines.append(f"  描述: {step.description}")
            report_lines.append(f"  状态: {status_text.get(step.status, '未知')}")
            report_lines.append(f"  最少同意数: {step.min_approve}")
            report_lines.append(f"  超时时间: {step.timeout}小时")
            
            if step.approvals:
                report_lines.append("  审批人:")
                for approval in step.approvals:
                    status_icon = {
                        'pending': '⏳',
                        'approved': '✅',
                        'rejected': '❌',
                        'delegated': '🔄'
                    }.get(approval['status'], '?')
                    
                    post_sign = "（事后补签）" if approval.get('is_post_signed') else ""
                    delegate = f"（委托自{approval.get('delegated_from')}）" if approval.get('is_delegated') else ""
                    
                    report_lines.append(
                        f"    {status_icon} {approval.get('approver_name')}: "
                        f"{approval.get('status')}{post_sign}{delegate}"
                    )
                    
                    if approval.get('comment'):
                        report_lines.append(f"      意见: {approval['comment']}")
        
        return "\n".join(report_lines)
