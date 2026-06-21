import time
import random
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple, Callable
from dataclasses import dataclass, field
from collections import deque

from .utils import (
    ConfigLoader,
    Logger,
    DeploymentRequest,
    DeploymentStatus,
    NotificationManager,
    AlertLevel,
    format_duration
)
from .database import DatabaseManager


@dataclass
class MetricPoint:
    timestamp: datetime
    value: float
    unit: str
    is_alert: bool = False
    alert_level: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'timestamp': self.timestamp.isoformat(),
            'value': self.value,
            'unit': self.unit,
            'is_alert': self.is_alert,
            'alert_level': self.alert_level
        }


@dataclass
class MetricWindow:
    metric_name: str
    display_name: str
    unit: str
    points: deque = field(default_factory=lambda: deque(maxlen=60))
    warning_threshold: float = 0.0
    critical_threshold: float = 0.0
    direction: str = 'upper'
    weight: int = 0
    aggregation: str = 'avg'
    
    def add_point(self, value: float, unit: str = None, 
                  timestamp: datetime = None) -> 'MetricPoint':
        timestamp = timestamp or datetime.now()
        unit = unit or self.unit
        
        is_alert = False
        alert_level = None
        
        if self.direction == 'upper':
            if value >= self.critical_threshold:
                is_alert = True
                alert_level = 'critical'
            elif value >= self.warning_threshold:
                is_alert = True
                alert_level = 'warning'
        else:
            if value <= self.critical_threshold:
                is_alert = True
                alert_level = 'critical'
            elif value <= self.warning_threshold:
                is_alert = True
                alert_level = 'warning'
        
        point = MetricPoint(
            timestamp=timestamp,
            value=value,
            unit=unit,
            is_alert=is_alert,
            alert_level=alert_level
        )
        
        self.points.append(point)
        return point
    
    def get_aggregated_value(self, window_seconds: int = 300) -> float:
        if not self.points:
            return 0.0
        
        cutoff = datetime.now() - timedelta(seconds=window_seconds)
        recent_points = [p for p in self.points if p.timestamp >= cutoff]
        
        if not recent_points:
            return 0.0
        
        values = [p.value for p in recent_points]
        
        if self.aggregation == 'avg':
            return sum(values) / len(values)
        elif self.aggregation == 'max':
            return max(values)
        elif self.aggregation == 'min':
            return min(values)
        elif self.aggregation == 'p95':
            sorted_values = sorted(values)
            idx = int(len(sorted_values) * 0.95)
            return sorted_values[min(idx, len(sorted_values) - 1)]
        else:
            return sum(values) / len(values)
    
    def has_alert(self, level: str = 'warning', 
                  consecutive_count: int = 1) -> bool:
        if not self.points:
            return False
        
        alerts = [p for p in reversed(self.points) if p.alert_level == level]
        return len(alerts) >= consecutive_count
    
    def get_alert_count(self, level: str = None) -> int:
        if level:
            return sum(1 for p in self.points if p.alert_level == level)
        return sum(1 for p in self.points if p.is_alert)


@dataclass
class CircuitBreakerState:
    level: str
    triggered: bool = False
    triggered_at: Optional[datetime] = None
    reason: str = ""
    metrics_data: Dict[str, Any] = field(default_factory=dict)
    action_taken: str = ""
    consecutive_failures: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'level': self.level,
            'triggered': self.triggered,
            'triggered_at': self.triggered_at.isoformat() if self.triggered_at else None,
            'reason': self.reason,
            'metrics_data': self.metrics_data,
            'action_taken': self.action_taken,
            'consecutive_failures': self.consecutive_failures
        }


class MonitoringEngine:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("monitoring")
        self.db = DatabaseManager()
        self.notification = NotificationManager()
        self.monitoring_config = self.config.get('monitoring', {})
        self.metrics_config = self.monitoring_config.get('metrics', {})
        
        self.metric_windows: Dict[str, MetricWindow] = {}
        self._initialize_metrics()
        
        self.is_running = False
        self.monitor_thread: Optional[threading.Thread] = None
        self.active_deployment: Optional[str] = None
        self.active_phase: int = 0
        
        self.on_alert_callback: Optional[Callable] = None
        self.on_circuit_breaker_callback: Optional[Callable] = None
    
    def _initialize_metrics(self):
        for metric_name, metric_config in self.metrics_config.items():
            window = MetricWindow(
                metric_name=metric_name,
                display_name=metric_config.get('name', metric_name),
                unit=metric_config.get('unit', ''),
                warning_threshold=metric_config.get('warning_threshold', 0.0),
                critical_threshold=metric_config.get('critical_threshold', 0.0),
                direction=metric_config.get('direction', 'upper'),
                weight=metric_config.get('weight', 0),
                aggregation=metric_config.get('aggregation', 'avg')
            )
            self.metric_windows[metric_name] = window
    
    def start_monitoring(self, deployment_id: str, phase: int,
                        interval: int = None) -> bool:
        if self.is_running:
            self.logger.warning("Monitoring is already running")
            return False
        
        self.active_deployment = deployment_id
        self.active_phase = phase
        self.is_running = True
        
        interval = interval or self.monitoring_config.get('interval', 300)
        
        self.logger.info(
            "Starting monitoring",
            deployment_id=deployment_id,
            phase=phase,
            interval=interval
        )
        
        self.db.add_audit_log(
            "monitoring_start",
            deployment_id=deployment_id,
            actor="system",
            details={'phase': phase, 'interval': interval}
        )
        
        self.monitor_thread = threading.Thread(
            target=self._monitor_loop,
            args=(interval,),
            daemon=True
        )
        self.monitor_thread.start()
        
        return True
    
    def stop_monitoring(self) -> bool:
        if not self.is_running:
            return False
        
        self.logger.info("Stopping monitoring")
        self.is_running = False
        
        if self.monitor_thread:
            self.monitor_thread.join(timeout=10)
        
        self.db.add_audit_log(
            "monitoring_stop",
            deployment_id=self.active_deployment,
            actor="system",
            details={'phase': self.active_phase}
        )
        
        self.active_deployment = None
        self.active_phase = 0
        
        return True
    
    def _monitor_loop(self, interval: int):
        self.logger.info("Monitoring loop started", interval=interval)
        
        while self.is_running:
            try:
                self._collect_metrics()
                self._evaluate_metrics()
                self._save_metrics()
                
            except Exception as e:
                self.logger.error("Monitoring loop error", error=str(e))
            
            time.sleep(interval)
        
        self.logger.info("Monitoring loop stopped")
    
    def _collect_metrics(self, mock_mode: bool = True) -> Dict[str, Any]:
        self.logger.debug("Collecting metrics")
        
        metrics_data = {}
        
        for metric_name, window in self.metric_windows.items():
            if mock_mode:
                value = self._generate_mock_metric_value(metric_name)
            else:
                value = self._get_real_metric_value(metric_name)
            
            point = window.add_point(value)
            
            metrics_data[metric_name] = {
                'value': value,
                'unit': window.unit,
                'is_alert': point.is_alert,
                'alert_level': point.alert_level,
                'warning_threshold': window.warning_threshold,
                'critical_threshold': window.critical_threshold
            }
            
            if point.is_alert:
                self.logger.warning(
                    "Metric alert detected",
                    metric=metric_name,
                    value=value,
                    level=point.alert_level
                )
        
        return metrics_data
    
    def _generate_mock_metric_value(self, metric_name: str) -> float:
        metric_config = self.metrics_config.get(metric_name, {})
        warning = metric_config.get('warning_threshold', 1.0)
        critical = metric_config.get('critical_threshold', 3.0)
        
        base_value = warning * 0.5
        variance = warning * 0.3
        
        value = random.gauss(base_value, variance)
        
        if random.random() < 0.05:
            value = warning + random.uniform(0, critical - warning)
        elif random.random() < 0.02:
            value = critical + random.uniform(0, critical * 0.5)
        
        return max(0, round(value, 4))
    
    def _get_real_metric_value(self, metric_name: str) -> float:
        return 0.0
    
    def _evaluate_metrics(self) -> List[Dict[str, Any]]:
        alerts = []
        
        for metric_name, window in self.metric_windows.items():
            if window.has_alert('critical', consecutive_count=1):
                alerts.append({
                    'metric': metric_name,
                    'level': 'critical',
                    'value': window.points[-1].value,
                    'threshold': window.critical_threshold,
                    'message': f"{window.display_name} 超过严重阈值"
                })
            elif window.has_alert('warning', consecutive_count=3):
                alerts.append({
                    'metric': metric_name,
                    'level': 'warning',
                    'value': window.points[-1].value,
                    'threshold': window.warning_threshold,
                    'message': f"{window.display_name} 连续超过预警阈值"
                })
        
        if alerts:
            self._process_alerts(alerts)
        
        return alerts
    
    def _process_alerts(self, alerts: List[Dict[str, Any]]):
        if not self.active_deployment:
            return
        
        critical_alerts = [a for a in alerts if a['level'] == 'critical']
        warning_alerts = [a for a in alerts if a['level'] == 'warning']
        
        self.db.add_audit_log(
            "monitoring_alert",
            deployment_id=self.active_deployment,
            actor="system",
            details={
                'phase': self.active_phase,
                'alerts': alerts
            }
        )
        
        deployment = self.db.get_deployment(self.active_deployment)
        
        if critical_alerts:
            title = f"【严重告警】灰度发布指标异常"
            content = "**严重告警 - 发布指标异常**\n\n"
            
            for alert in critical_alerts:
                content += f"\n🔴 **{alert['metric']}**: {alert['value']} (阈值: {alert['threshold']})"
                content += f"\n   {alert['message']}"
            
            for alert in warning_alerts:
                content += f"\n⚠️  **{alert['metric']}**: {alert['value']} (阈值: {alert['threshold']})"
            
            self.notification.notify_alert(
                alert_level=AlertLevel.CRITICAL,
                title=title,
                content=content,
                deployment=deployment
            )
        elif warning_alerts:
            title = f"【预警】灰度发布指标异常"
            content = "**预警 - 发布指标异常**\n\n"
            
            for alert in warning_alerts:
                content += f"\n⚠️  **{alert['metric']}**: {alert['value']} (阈值: {alert['threshold']})"
                content += f"\n   {alert['message']}"
            
            self.notification.notify_alert(
                alert_level=AlertLevel.WARNING,
                title=title,
                content=content,
                deployment=deployment
            )
        
        if self.on_alert_callback:
            try:
                self.on_alert_callback(alerts, self.active_deployment, self.active_phase)
            except Exception as e:
                self.logger.error("Alert callback failed", error=str(e))
    
    def _save_metrics(self):
        if not self.active_deployment:
            return
        
        for metric_name, window in self.metric_windows.items():
            if not window.points:
                continue
            
            latest_point = window.points[-1]
            
            self.db.save_monitoring_metric(
                deployment_id=self.active_deployment,
                phase=self.active_phase,
                metric_name=metric_name,
                metric_value=latest_point.value,
                unit=window.unit,
                threshold=window.critical_threshold,
                is_alert=latest_point.is_alert,
                alert_level=latest_point.alert_level
            )
    
    def get_current_metrics(self) -> Dict[str, Any]:
        result = {}
        
        for metric_name, window in self.metric_windows.items():
            result[metric_name] = {
                'display_name': window.display_name,
                'current_value': window.points[-1].value if window.points else 0.0,
                'unit': window.unit,
                'warning_threshold': window.warning_threshold,
                'critical_threshold': window.critical_threshold,
                'aggregated_value': window.get_aggregated_value(),
                'alert_count': window.get_alert_count(),
                'is_alert': window.points[-1].is_alert if window.points else False,
                'alert_level': window.points[-1].alert_level if window.points else None
            }
        
        return result
    
    def get_metric_history(self, metric_name: str, 
                          limit: int = 60) -> List[Dict[str, Any]]:
        window = self.metric_windows.get(metric_name)
        if not window:
            return []
        
        points = list(window.points)[-limit:]
        return [p.to_dict() for p in points]
    
    def collect_single_batch(self) -> Dict[str, Any]:
        return self._collect_metrics()


class CircuitBreaker:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("circuit_breaker")
        self.db = DatabaseManager()
        self.notification = NotificationManager()
        self.cb_config = self.config.get('circuit_breaker', {})
        
        self.states: Dict[str, CircuitBreakerState] = {}
        self._initialize_states()
        
        self.consecutive_failures = 0
        self.failure_window_start: Optional[datetime] = None
    
    def _initialize_states(self):
        levels_config = self.cb_config.get('levels', {})
        for level_name, level_config in levels_config.items():
            self.states[level_name] = CircuitBreakerState(
                level=level_name,
                action_taken=level_config.get('action', 'notify')
            )
    
    def evaluate(self, metrics_data: Dict[str, Any], 
                 deployment_id: str, phase: int) -> CircuitBreakerState:
        self.logger.info(
            "Evaluating circuit breaker",
            deployment_id=deployment_id,
            phase=phase
        )
        
        monitoring_config = self.config.get('monitoring.metrics', {})
        
        critical_count = 0
        warning_count = 0
        
        for metric_name, metric_data in metrics_data.items():
            alert_level = metric_data.get('alert_level')
            if alert_level == 'critical':
                critical_count += 1
            elif alert_level == 'warning':
                warning_count += 1
        
        levels_config = self.cb_config.get('levels', {})
        
        triggered_state = None
        trigger_reason = ""
        
        disaster_config = levels_config.get('disaster', {})
        if critical_count >= 2:
            triggered_state = self.states['disaster']
            trigger_reason = f"多个关键指标超过严重阈值 ({critical_count} 个)"
        
        if not triggered_state and critical_count >= 1:
            triggered_state = self.states['critical']
            trigger_reason = f"关键指标超过严重阈值"
        
        if not triggered_state and warning_count >= 3:
            triggered_state = self.states['warning']
            trigger_reason = f"多个指标连续超过预警阈值 ({warning_count} 个)"
        
        if triggered_state:
            self._trigger(
                triggered_state,
                trigger_reason,
                metrics_data,
                deployment_id,
                phase
            )
        
        return triggered_state or self.states.get('warning', CircuitBreakerState(level='none'))
    
    def _trigger(self, state: CircuitBreakerState, reason: str,
                 metrics_data: Dict[str, Any], deployment_id: str, phase: int):
        state.triggered = True
        state.triggered_at = datetime.now()
        state.reason = reason
        state.metrics_data = metrics_data
        
        self.consecutive_failures += 1
        
        if self.failure_window_start is None:
            self.failure_window_start = datetime.now()
        
        evaluation_window = self.cb_config.get('evaluation_window', 900)
        max_consecutive = self.cb_config.get('consecutive_failures', 3)
        
        if (datetime.now() - self.failure_window_start).total_seconds() > evaluation_window:
            self.consecutive_failures = 1
            self.failure_window_start = datetime.now()
        
        state.consecutive_failures = self.consecutive_failures
        
        if self.consecutive_failures >= max_consecutive:
            self.logger.critical(
                "Circuit breaker max consecutive failures reached",
                deployment_id=deployment_id,
                consecutive=self.consecutive_failures
            )
        
        self.db.create_circuit_breaker_event(
            deployment_id=deployment_id,
            phase=phase,
            level=state.level,
            reason=reason,
            metrics_data=metrics_data,
            action_taken=state.action_taken
        )
        
        self.db.add_audit_log(
            "circuit_breaker_triggered",
            deployment_id=deployment_id,
            actor="system",
            details={
                'phase': phase,
                'level': state.level,
                'reason': reason,
                'consecutive_failures': self.consecutive_failures,
                'action': state.action_taken
            }
        )
        
        self.logger.warning(
            "Circuit breaker triggered",
            deployment_id=deployment_id,
            level=state.level,
            reason=reason,
            action=state.action_taken
        )
        
        deployment = self.db.get_deployment(deployment_id)
        if deployment:
            title = f"【熔断器触发】{state.level.upper()}级别"
            content = f"""
            🚨 **熔断器已触发**
            
            **级别**: {state.level.upper()}
            **原因**: {reason}
            **连续故障次数**: {self.consecutive_failures}
            
            **触发指标**:
            """
            
            for metric_name, metric_data in metrics_data.items():
                if metric_data.get('is_alert'):
                    content += f"\n- {metric_name}: {metric_data['value']} {metric_data.get('unit', '')}"
            
            content += f"\n\n**执行动作**: {self._get_action_description(state.action_taken)}"
            
            alert_level = {
                'warning': AlertLevel.WARNING,
                'critical': AlertLevel.CRITICAL,
                'disaster': AlertLevel.DISASTER
            }.get(state.level, AlertLevel.WARNING)
            
            self.notification.notify_alert(
                alert_level=alert_level,
                title=title,
                content=content,
                deployment=deployment
            )
    
    def _get_action_description(self, action: str) -> str:
        descriptions = {
            'notify': '发送通知，继续发布',
            'rollback_current': '回滚当前阶段',
            'full_rollback': '全量回滚',
            'pause_rollout': '暂停发布'
        }
        return descriptions.get(action, action)
    
    def reset(self):
        self.logger.info("Resetting circuit breaker")
        self.consecutive_failures = 0
        self.failure_window_start = None
        
        for state in self.states.values():
            state.triggered = False
            state.triggered_at = None
            state.reason = ""
            state.metrics_data = {}
            state.consecutive_failures = 0
    
    def should_auto_rollback(self, state: CircuitBreakerState) -> bool:
        if not self.cb_config.get('auto_rollback', True):
            return False
        
        level_config = self.cb_config.get('levels', {}).get(state.level, {})
        return level_config.get('auto_rollback', False)
    
    def should_pause_rollout(self, state: CircuitBreakerState) -> bool:
        level_config = self.cb_config.get('levels', {}).get(state.level, {})
        return level_config.get('pause_rollout', False)
    
    def get_rollback_scope(self, state: CircuitBreakerState) -> str:
        action = state.action_taken
        if action == 'full_rollback':
            return 'full'
        elif action == 'rollback_current':
            return 'current_phase'
        return 'none'
    
    def generate_breaker_report(self, deployment_id: str) -> str:
        events = self.db.get_circuit_breaker_events(deployment_id)
        
        report_lines = []
        
        report_lines.append("=" * 60)
        report_lines.append("医院高值耗材管理系统 - 熔断器事件报告")
        report_lines.append("=" * 60)
        report_lines.append(f"发布ID: {deployment_id}")
        report_lines.append(f"总事件数: {len(events)}")
        report_lines.append(f"当前连续故障: {self.consecutive_failures}")
        report_lines.append("")
        
        level_counts = {}
        for event in events:
            level = event.get('level', 'unknown')
            level_counts[level] = level_counts.get(level, 0) + 1
        
        report_lines.append("事件统计:")
        for level, count in level_counts.items():
            report_lines.append(f"  {level.upper()}: {count} 次")
        report_lines.append("")
        
        if events:
            report_lines.append("-" * 60)
            report_lines.append("最近事件:")
            report_lines.append("-" * 60)
            
            for event in events[:10]:
                level_emoji = {
                    'warning': '⚠️',
                    'critical': '🔴',
                    'disaster': '🚨'
                }.get(event.get('level', ''), '')
                
                report_lines.append(f"\n{level_emoji} [{event.get('level', '').upper()}] {event.get('created_at', '')}")
                report_lines.append(f"   阶段: {event.get('phase', '')}")
                report_lines.append(f"   原因: {event.get('reason', '')}")
                report_lines.append(f"   动作: {event.get('action_taken', '')}")
        
        return "\n".join(report_lines)
