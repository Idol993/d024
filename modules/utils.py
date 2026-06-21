import os
import re
import sys
import json
import time
import yaml
import logging
import smtplib
import requests
import hashlib
import zipfile
import shutil
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path


class DeploymentStatus(Enum):
    PENDING = "pending"
    PRE_CHECK_IN_PROGRESS = "pre_check_in_progress"
    PRE_CHECK_PASSED = "pre_check_passed"
    PRE_CHECK_FAILED = "pre_check_failed"
    APPROVAL_PENDING = "approval_pending"
    APPROVAL_IN_PROGRESS = "approval_in_progress"
    APPROVED = "approved"
    REJECTED = "rejected"
    GRAYSCALE_IN_PROGRESS = "grayscale_in_progress"
    GRAYSCALE_PAUSED = "grayscale_paused"
    ROLLBACK_IN_PROGRESS = "rollback_in_progress"
    ROLLBACK_COMPLETED = "rollback_completed"
    DEPLOYMENT_COMPLETED = "deployment_completed"
    CANCELLED = "cancelled"


class ApprovalStatus(Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DELEGATED = "delegated"
    POST_SIGNED = "post_signed"


class AlertLevel(Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    DISASTER = "disaster"


@dataclass
class DeploymentRequest:
    deployment_id: str
    version: str
    title: str
    description: str
    requester: str
    requester_email: str
    channel: str = "normal"
    emergency_reason: Optional[str] = None
    change_type: str = "iteration"
    affected_modules: List[str] = field(default_factory=list)
    risk_level: str = "medium"
    test_report_url: Optional[str] = None
    rollback_plan: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    status: DeploymentStatus = DeploymentStatus.PENDING
    current_phase: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data['status'] = self.status.value
        data['created_at'] = self.created_at.isoformat()
        return data


@dataclass
class CheckResult:
    check_name: str
    passed: bool
    score: float
    threshold: float
    weight: float
    critical: bool
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    suggestions: List[str] = field(default_factory=list)
    duration: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ConfigLoader:
    _instance = None
    
    def __new__(cls, config_path: str = None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_config(config_path or "./config/system_config.yaml")
        return cls._instance
    
    def _load_config(self, config_path: str):
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
    
    def get(self, key: str, default: Any = None) -> Any:
        keys = key.split('.')
        value = self.config
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        return value
    
    def get_all(self) -> Dict[str, Any]:
        return self.config


class Logger:
    _instance = None
    _loggers: Dict[str, logging.Logger] = {}
    
    def __new__(cls, name: str = "deployment_system"):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self, name: str = "deployment_system"):
        self.name = name
        self.config = ConfigLoader()
        self._setup_logger()
    
    def _setup_logger(self):
        if self.name in self._loggers:
            self.logger = self._loggers[self.name]
            return
        
        logger = logging.getLogger(self.name)
        log_level = getattr(logging, self.config.get('logging.level', 'INFO'))
        logger.setLevel(log_level)
        
        log_format = self.config.get('logging.format', 
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        formatter = logging.Formatter(log_format)
        
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
        
        log_file_path = self.config.get('logging.file_path', './logs/deployment.log')
        log_file_path = log_file_path.format(date=datetime.now().strftime('%Y%m%d'))
        os.makedirs(os.path.dirname(log_file_path), exist_ok=True)
        
        file_handler = logging.FileHandler(log_file_path, encoding='utf-8')
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        
        logger.propagate = False
        self._loggers[self.name] = logger
        self.logger = logger
    
    def info(self, message: str, **kwargs):
        extra = ' | '.join([f'{k}={v}' for k, v in kwargs.items()])
        full_msg = f"{message} | {extra}" if extra else message
        self.logger.info(full_msg)
    
    def warning(self, message: str, **kwargs):
        extra = ' | '.join([f'{k}={v}' for k, v in kwargs.items()])
        full_msg = f"{message} | {extra}" if extra else message
        self.logger.warning(full_msg)
    
    def error(self, message: str, **kwargs):
        extra = ' | '.join([f'{k}={v}' for k, v in kwargs.items()])
        full_msg = f"{message} | {extra}" if extra else message
        self.logger.error(full_msg)
    
    def critical(self, message: str, **kwargs):
        extra = ' | '.join([f'{k}={v}' for k, v in kwargs.items()])
        full_msg = f"{message} | {extra}" if extra else message
        self.logger.critical(full_msg)
    
    def debug(self, message: str, **kwargs):
        extra = ' | '.join([f'{k}={v}' for k, v in kwargs.items()])
        full_msg = f"{message} | {extra}" if extra else message
        self.logger.debug(full_msg)


class NotificationManager:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("notification")
    
    def send_email(self, recipients: List[str], subject: str, content: str, 
                   is_html: bool = False) -> bool:
        try:
            if not self.config.get('notification.email.enabled', False):
                self.logger.info("Email notification is disabled")
                return True
            
            msg = MIMEMultipart()
            msg['From'] = self.config.get('notification.email.sender')
            msg['To'] = ', '.join(recipients)
            msg['Subject'] = subject
            
            content_type = 'html' if is_html else 'plain'
            msg.attach(MIMEText(content, content_type, 'utf-8'))
            
            smtp_server = self.config.get('notification.email.smtp_server')
            smtp_port = self.config.get('notification.email.smtp_port', 587)
            
            with smtplib.SMTP(smtp_server, smtp_port, timeout=30) as server:
                server.starttls()
                server.sendmail(msg['From'], recipients, msg.as_string())
            
            self.logger.info("Email sent successfully", recipients=recipients, subject=subject)
            return True
        except Exception as e:
            self.logger.error("Failed to send email", error=str(e))
            return False
    
    def send_wechat(self, content: str, mentioned_mobile_list: List[str] = None) -> bool:
        try:
            if not self.config.get('notification.wechat.enabled', False):
                self.logger.info("WeChat notification is disabled")
                return True
            
            webhook_url = self.config.get('notification.wechat.webhook_url')
            if not webhook_url:
                self.logger.warning("WeChat webhook URL not configured")
                return False
            
            payload = {
                "msgtype": "markdown",
                "markdown": {
                    "content": content
                }
            }
            
            if mentioned_mobile_list:
                payload["markdown"]["mentioned_mobile_list"] = mentioned_mobile_list
            
            response = requests.post(webhook_url, json=payload, timeout=10)
            result = response.json()
            
            if result.get('errcode') == 0:
                self.logger.info("WeChat message sent successfully")
                return True
            else:
                self.logger.error("Failed to send WeChat message", error=result.get('errmsg'))
                return False
        except Exception as e:
            self.logger.error("Failed to send WeChat notification", error=str(e))
            return False
    
    def send_sms(self, phone_numbers: List[str], content: str) -> bool:
        try:
            if not self.config.get('notification.sms.enabled', False):
                self.logger.info("SMS notification is disabled")
                return True
            
            api_url = self.config.get('notification.sms.api_url')
            if not api_url:
                self.logger.warning("SMS API URL not configured")
                return False
            
            payload = {
                "phones": phone_numbers,
                "content": content
            }
            
            response = requests.post(api_url, json=payload, timeout=10)
            result = response.json()
            
            if result.get('success'):
                self.logger.info("SMS sent successfully")
                return True
            else:
                self.logger.error("Failed to send SMS", error=result.get('message'))
                return False
        except Exception as e:
            self.logger.error("Failed to send SMS notification", error=str(e))
            return False
    
    def notify_approvers(self, deployment: DeploymentRequest, 
                        approvers: List[Dict[str, str]], action: str = "pending"):
        subject = f"【发布审批】{action.upper()} - {deployment.title} v{deployment.version}"
        
        content = f"""
        # 发布审批通知
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **描述**: {deployment.description}
        **申请人**: {deployment.requester}
        **发布通道**: {deployment.channel}
        
        请及时处理审批。
        """
        
        emails = [a['email'] for a in approvers if a.get('email')]
        phones = [a['phone'] for a in approvers if a.get('phone')]
        
        self.send_email(emails, subject, content, is_html=True)
        self.send_wechat(content)
        if phones:
            self.send_sms(phones, f"【发布审批】{deployment.title} 需要您的审批")
    
    def notify_deployment_status(self, deployment: DeploymentRequest, 
                                 status: str, extra_message: str = ""):
        subject = f"【发布状态】{status.upper()} - {deployment.title} v{deployment.version}"
        
        content = f"""
        # 发布状态更新
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **当前状态**: {status}
        
        {extra_message}
        """
        
        recipients = [deployment.requester_email]
        self.send_email(recipients, subject, content, is_html=True)
        self.send_wechat(content)
    
    def notify_alert(self, alert_level: AlertLevel, title: str, 
                     content: str, deployment: DeploymentRequest = None):
        alert_emoji = {
            AlertLevel.INFO: "ℹ️",
            AlertLevel.WARNING: "⚠️",
            AlertLevel.CRITICAL: "🔴",
            AlertLevel.DISASTER: "🚨"
        }
        
        full_content = f"""
        {alert_emoji.get(alert_level, '')} **{title}**
        
        **告警级别**: {alert_level.value}
        **时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        
        {content}
        
        {f'**关联发布**: {deployment.title} v{deployment.version}' if deployment else ''}
        {f'**发布ID**: {deployment.deployment_id}' if deployment else ''}
        """
        
        self.send_wechat(full_content)
        
        if alert_level in [AlertLevel.CRITICAL, AlertLevel.DISASTER]:
            approvers = self.config.get('approval.approvers.it_department', {})
            emails = [v.get('email') for v in approvers.values() if v.get('email')]
            phones = [v.get('phone') for v in approvers.values() if v.get('phone')]
            
            self.send_email(emails, title, full_content, is_html=True)
            if phones:
                self.send_sms(phones, f"[{alert_level.value.upper()}] {title}")


class HealthChecker:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("health_check")
    
    def check_http_endpoint(self, name: str, url: str, timeout: int = 10) -> Tuple[bool, Dict[str, Any]]:
        details = {
            'name': name,
            'url': url,
            'timeout': timeout,
            'start_time': time.time()
        }
        
        try:
            response = requests.get(url, timeout=timeout)
            details['status_code'] = response.status_code
            details['response_time'] = time.time() - details['start_time']
            details['response_body'] = response.text[:500]
            
            if response.status_code == 200:
                try:
                    health_data = response.json()
                    details['health_data'] = health_data
                    if health_data.get('status') in ['healthy', 'ok', 'UP']:
                        return True, details
                except:
                    pass
                
                return response.status_code == 200, details
            else:
                return False, details
                
        except requests.exceptions.Timeout as e:
            details['error'] = f"Timeout after {timeout}s: {str(e)}"
            details['response_time'] = timeout
            return False, details
        except requests.exceptions.ConnectionError as e:
            details['error'] = f"Connection error: {str(e)}"
            details['response_time'] = time.time() - details['start_time']
            return False, details
        except Exception as e:
            details['error'] = f"Unknown error: {str(e)}"
            details['response_time'] = time.time() - details['start_time']
            return False, details
    
    def check_database_connection(self, db_config: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
        details = {
            'db_type': db_config.get('type', 'sqlite'),
            'start_time': time.time()
        }
        
        try:
            import sqlite3
            conn = sqlite3.connect(db_config.get('path', ':memory:'))
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            conn.close()
            
            details['response_time'] = time.time() - details['start_time']
            details['success'] = result is not None
            return True, details
        except Exception as e:
            details['error'] = str(e)
            details['response_time'] = time.time() - details['start_time']
            return False, details
    
    def check_port(self, host: str, port: int, timeout: int = 5) -> Tuple[bool, Dict[str, Any]]:
        import socket
        
        details = {
            'host': host,
            'port': port,
            'start_time': time.time()
        }
        
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            result = sock.connect_ex((host, port))
            sock.close()
            
            details['response_time'] = time.time() - details['start_time']
            details['result'] = result
            
            if result == 0:
                return True, details
            else:
                details['error'] = f"Port {port} is not open"
                return False, details
        except Exception as e:
            details['error'] = str(e)
            details['response_time'] = time.time() - details['start_time']
            return False, details


def generate_deployment_id(version: str) -> str:
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    random_str = hashlib.md5(f"{version}{timestamp}".encode()).hexdigest()[:8]
    return f"DEP-{timestamp}-{random_str.upper()}"


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f}秒"
    elif seconds < 3600:
        minutes = seconds / 60
        return f"{minutes:.1f}分钟"
    else:
        hours = seconds / 3600
        return f"{hours:.1f}小时"


def create_backup(source_path: str, backup_path: str, 
                  include_patterns: List[str] = None) -> Tuple[bool, str]:
    try:
        os.makedirs(os.path.dirname(backup_path), exist_ok=True)
        
        with zipfile.ZipFile(backup_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            if os.path.isdir(source_path):
                for root, dirs, files in os.walk(source_path):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, source_path)
                        
                        if include_patterns:
                            if not any(re.search(p, arcname) for p in include_patterns):
                                continue
                        
                        zipf.write(file_path, arcname)
            else:
                zipf.write(source_path, os.path.basename(source_path))
        
        return True, backup_path
    except Exception as e:
        return False, str(e)


def restore_backup(backup_path: str, restore_path: str) -> Tuple[bool, str]:
    try:
        if os.path.exists(restore_path):
            timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
            backup_old = f"{restore_path}.bak_{timestamp}"
            shutil.move(restore_path, backup_old)
        
        os.makedirs(restore_path, exist_ok=True)
        
        with zipfile.ZipFile(backup_path, 'r') as zipf:
            zipf.extractall(restore_path)
        
        return True, restore_path
    except Exception as e:
        return False, str(e)
