import os
import json
import sqlite3
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from contextlib import contextmanager

from .utils import (
    ConfigLoader, 
    Logger, 
    DeploymentRequest, 
    DeploymentStatus, 
    ApprovalStatus,
    CheckResult,
    generate_deployment_id
)


class DatabaseManager:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance
    
    def _initialize(self):
        self.config = ConfigLoader()
        self.logger = Logger("database")
        self.db_path = self.config.get('database.path', './data/deployment.db')
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._create_tables()
    
    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            self.logger.error("Database transaction failed", error=str(e))
            raise
        finally:
            conn.close()
    
    def _create_tables(self):
        tables = [
            """
            CREATE TABLE IF NOT EXISTS deployments (
                deployment_id TEXT PRIMARY KEY,
                version TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT,
                requester TEXT NOT NULL,
                requester_email TEXT NOT NULL,
                channel TEXT DEFAULT 'normal',
                emergency_reason TEXT,
                change_type TEXT DEFAULT 'iteration',
                affected_modules TEXT,
                risk_level TEXT DEFAULT 'medium',
                test_report_url TEXT,
                rollback_plan TEXT,
                status TEXT DEFAULT 'pending',
                metadata TEXT,
                current_phase INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS pre_check_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                check_name TEXT NOT NULL,
                passed INTEGER NOT NULL,
                score REAL NOT NULL,
                threshold REAL NOT NULL,
                weight REAL NOT NULL,
                critical INTEGER NOT NULL,
                message TEXT,
                details TEXT,
                suggestions TEXT,
                duration REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (deployment_id) REFERENCES deployments(deployment_id)
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                step INTEGER NOT NULL,
                role TEXT NOT NULL,
                approver_id TEXT NOT NULL,
                approver_name TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                comment TEXT,
                is_post_signed INTEGER DEFAULT 0,
                is_delegated INTEGER DEFAULT 0,
                delegated_from TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (deployment_id) REFERENCES deployments(deployment_id)
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS grayscale_phases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                phase INTEGER NOT NULL,
                phase_name TEXT NOT NULL,
                departments TEXT,
                traffic_percentage INTEGER,
                status TEXT DEFAULT 'pending',
                started_at TIMESTAMP,
                completed_at TIMESTAMP,
                metrics_data TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (deployment_id) REFERENCES deployments(deployment_id)
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS monitoring_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT,
                phase INTEGER,
                metric_name TEXT NOT NULL,
                metric_value REAL NOT NULL,
                unit TEXT,
                threshold REAL,
                is_alert INTEGER DEFAULT 0,
                alert_level TEXT,
                recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (deployment_id) REFERENCES deployments(deployment_id)
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS circuit_breaker_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                phase INTEGER,
                level TEXT NOT NULL,
                reason TEXT NOT NULL,
                metrics_data TEXT,
                action_taken TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (deployment_id) REFERENCES deployments(deployment_id)
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS rollback_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT NOT NULL,
                phase INTEGER,
                reason TEXT NOT NULL,
                backup_path TEXT,
                rollback_started_at TIMESTAMP,
                rollback_completed_at TIMESTAMP,
                status TEXT NOT NULL,
                verification_result TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (deployment_id) REFERENCES deployments(deployment_id)
            )
            """,
            
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deployment_id TEXT,
                event_type TEXT NOT NULL,
                actor TEXT,
                details TEXT,
                ip_address TEXT,
                user_agent TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        ]
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            for table_sql in tables:
                cursor.execute(table_sql)
            self.logger.info("Database tables initialized successfully")
    
    def create_deployment(self, deployment: DeploymentRequest) -> str:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO deployments (
                    deployment_id, version, title, description, requester,
                    requester_email, channel, emergency_reason, change_type,
                    affected_modules, risk_level, test_report_url, rollback_plan,
                    status, metadata
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment.deployment_id,
                    deployment.version,
                    deployment.title,
                    deployment.description,
                    deployment.requester,
                    deployment.requester_email,
                    deployment.channel,
                    deployment.emergency_reason,
                    deployment.change_type,
                    json.dumps(deployment.affected_modules, ensure_ascii=False),
                    deployment.risk_level,
                    deployment.test_report_url,
                    deployment.rollback_plan,
                    deployment.status.value,
                    json.dumps(deployment.metadata, ensure_ascii=False)
                )
            )
            self.logger.info("Deployment created", deployment_id=deployment.deployment_id)
            return deployment.deployment_id
    
    def get_deployment(self, deployment_id: str) -> Optional[DeploymentRequest]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM deployments WHERE deployment_id = ?",
                (deployment_id,)
            )
            row = cursor.fetchone()
            if row:
                return self._row_to_deployment(row)
            return None
    
    def update_deployment_status(self, deployment_id: str, status: DeploymentStatus, 
                                 current_phase: int = None) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            updates = ["status = ?", "updated_at = ?"]
            params = [status.value, datetime.now()]
            
            if current_phase is not None:
                updates.append("current_phase = ?")
                params.append(current_phase)
            
            if status in [DeploymentStatus.DEPLOYMENT_COMPLETED, 
                         DeploymentStatus.ROLLBACK_COMPLETED,
                         DeploymentStatus.CANCELLED]:
                updates.append("completed_at = ?")
                params.append(datetime.now())
            
            params.append(deployment_id)
            
            cursor.execute(
                f"UPDATE deployments SET {', '.join(updates)} WHERE deployment_id = ?",
                params
            )
            self.logger.info("Deployment status updated", 
                           deployment_id=deployment_id, 
                           status=status.value)
            return True
    
    def list_deployments(self, status: str = None, limit: int = 100) -> List[DeploymentRequest]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM deployments"
            params = []
            
            if status:
                sql += " WHERE status = ?"
                params.append(status)
            
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            return [self._row_to_deployment(row) for row in rows]
    
    def _row_to_deployment(self, row: sqlite3.Row) -> DeploymentRequest:
        current_phase = 0
        try:
            current_phase = row['current_phase'] or 0
        except (KeyError, IndexError):
            pass

        return DeploymentRequest(
            deployment_id=row['deployment_id'],
            version=row['version'],
            title=row['title'],
            description=row['description'] or "",
            requester=row['requester'],
            requester_email=row['requester_email'],
            channel=row['channel'],
            emergency_reason=row['emergency_reason'],
            change_type=row['change_type'],
            affected_modules=json.loads(row['affected_modules'] or '[]'),
            risk_level=row['risk_level'],
            test_report_url=row['test_report_url'],
            rollback_plan=row['rollback_plan'] or "",
            created_at=datetime.fromisoformat(row['created_at']) if isinstance(row['created_at'], str) else row['created_at'],
            status=DeploymentStatus(row['status']),
            current_phase=current_phase,
            metadata=json.loads(row['metadata'] or '{}')
        )
    
    def save_pre_check_result(self, deployment_id: str, result: CheckResult) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO pre_check_results (
                    deployment_id, check_name, passed, score, threshold,
                    weight, critical, message, details, suggestions, duration
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment_id,
                    result.check_name,
                    1 if result.passed else 0,
                    result.score,
                    result.threshold,
                    result.weight,
                    1 if result.critical else 0,
                    result.message,
                    json.dumps(result.details, ensure_ascii=False),
                    json.dumps(result.suggestions, ensure_ascii=False),
                    result.duration
                )
            )
            return cursor.lastrowid
    
    def get_pre_check_results(self, deployment_id: str) -> List[CheckResult]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM pre_check_results WHERE deployment_id = ? ORDER BY id",
                (deployment_id,)
            )
            rows = cursor.fetchall()
            results = []
            for row in rows:
                results.append(CheckResult(
                    check_name=row['check_name'],
                    passed=bool(row['passed']),
                    score=row['score'],
                    threshold=row['threshold'],
                    weight=row['weight'],
                    critical=bool(row['critical']),
                    message=row['message'] or "",
                    details=json.loads(row['details'] or '{}'),
                    suggestions=json.loads(row['suggestions'] or '[]'),
                    duration=row['duration'] or 0.0
                ))
            return results
    
    def create_approval(self, deployment_id: str, step: int, role: str,
                        approver_id: str, approver_name: str) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO approvals (
                    deployment_id, step, role, approver_id, approver_name, status
                ) VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (deployment_id, step, role, approver_id, approver_name)
            )
            return cursor.lastrowid
    
    def update_approval(self, approval_id: int, status: ApprovalStatus, 
                        comment: str = None, is_post_signed: bool = False,
                        is_delegated: bool = False, delegated_from: str = None) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE approvals SET 
                    status = ?, comment = ?, is_post_signed = ?, 
                    is_delegated = ?, delegated_from = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status.value,
                    comment,
                    1 if is_post_signed else 0,
                    1 if is_delegated else 0,
                    delegated_from,
                    datetime.now(),
                    approval_id
                )
            )
            return True
    
    def get_approvals(self, deployment_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM approvals WHERE deployment_id = ? ORDER BY step, id",
                (deployment_id,)
            )
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    
    def get_pending_approvals(self, approver_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT a.*, d.title, d.version, d.requester
                FROM approvals a
                JOIN deployments d ON a.deployment_id = d.deployment_id
                WHERE a.approver_id = ? AND a.status = 'pending'
                ORDER BY a.created_at DESC
                """,
                (approver_id,)
            )
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    
    def create_grayscale_phase(self, deployment_id: str, phase: int, 
                               phase_name: str, departments: List[str],
                               traffic_percentage: int) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO grayscale_phases (
                    deployment_id, phase, phase_name, departments, 
                    traffic_percentage, status
                ) VALUES (?, ?, ?, ?, ?, 'pending')
                """,
                (
                    deployment_id,
                    phase,
                    phase_name,
                    json.dumps(departments, ensure_ascii=False),
                    traffic_percentage
                )
            )
            return cursor.lastrowid
    
    def update_grayscale_phase_status(self, phase_id: int, status: str,
                                      metrics_data: Dict[str, Any] = None) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            updates = ["status = ?"]
            params = [status]
            
            if status == 'in_progress':
                updates.append("started_at = ?")
                params.append(datetime.now())
            elif status == 'completed':
                updates.append("completed_at = ?")
                params.append(datetime.now())
            
            if metrics_data:
                updates.append("metrics_data = ?")
                params.append(json.dumps(metrics_data, ensure_ascii=False))
            
            params.append(phase_id)
            
            cursor.execute(
                f"UPDATE grayscale_phases SET {', '.join(updates)} WHERE id = ?",
                params
            )
            return True
    
    def get_grayscale_phases(self, deployment_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM grayscale_phases WHERE deployment_id = ? ORDER BY phase",
                (deployment_id,)
            )
            rows = cursor.fetchall()
            phases = []
            for row in rows:
                phase = dict(row)
                phase['departments'] = json.loads(phase['departments'] or '[]')
                phase['metrics_data'] = json.loads(phase.get('metrics_data') or '{}')
                phases.append(phase)
            return phases
    
    def save_monitoring_metric(self, deployment_id: str, phase: int,
                               metric_name: str, metric_value: float,
                               unit: str, threshold: float,
                               is_alert: bool = False, alert_level: str = None) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO monitoring_metrics (
                    deployment_id, phase, metric_name, metric_value,
                    unit, threshold, is_alert, alert_level
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment_id,
                    phase,
                    metric_name,
                    metric_value,
                    unit,
                    threshold,
                    1 if is_alert else 0,
                    alert_level
                )
            )
            return cursor.lastrowid
    
    def get_monitoring_metrics(self, deployment_id: str, phase: int = None,
                               limit: int = 100) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM monitoring_metrics WHERE deployment_id = ?"
            params = [deployment_id]
            
            if phase is not None:
                sql += " AND phase = ?"
                params.append(phase)
            
            sql += " ORDER BY recorded_at DESC LIMIT ?"
            params.append(limit)
            
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
    
    def create_circuit_breaker_event(self, deployment_id: str, phase: int,
                                     level: str, reason: str,
                                     metrics_data: Dict[str, Any],
                                     action_taken: str) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO circuit_breaker_events (
                    deployment_id, phase, level, reason, metrics_data, action_taken
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment_id,
                    phase,
                    level,
                    reason,
                    json.dumps(metrics_data, ensure_ascii=False),
                    action_taken
                )
            )
            return cursor.lastrowid
    
    def get_circuit_breaker_events(self, deployment_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM circuit_breaker_events WHERE deployment_id = ? ORDER BY created_at DESC",
                (deployment_id,)
            )
            rows = cursor.fetchall()
            events = []
            for row in rows:
                event = dict(row)
                event['metrics_data'] = json.loads(event.get('metrics_data') or '{}')
                events.append(event)
            return events
    
    def create_rollback_record(self, deployment_id: str, phase: int,
                               reason: str, backup_path: str) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO rollback_records (
                    deployment_id, phase, reason, backup_path, status, rollback_started_at
                ) VALUES (?, ?, ?, ?, 'in_progress', ?)
                """,
                (deployment_id, phase, reason, backup_path, datetime.now())
            )
            return cursor.lastrowid
    
    def update_rollback_record(self, record_id: int, status: str,
                               verification_result: Dict[str, Any] = None) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE rollback_records SET 
                    status = ?, rollback_completed_at = ?, verification_result = ?
                WHERE id = ?
                """,
                (
                    status,
                    datetime.now(),
                    json.dumps(verification_result or {}, ensure_ascii=False),
                    record_id
                )
            )
            return True
    
    def get_rollback_records(self, deployment_id: str) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM rollback_records WHERE deployment_id = ? ORDER BY created_at DESC",
                (deployment_id,)
            )
            rows = cursor.fetchall()
            records = []
            for row in rows:
                record = dict(row)
                record['verification_result'] = json.loads(record.get('verification_result') or '{}')
                records.append(record)
            return records
    
    def add_audit_log(self, event_type: str, deployment_id: str = None,
                      actor: str = None, details: Dict[str, Any] = None,
                      ip_address: str = None, user_agent: str = None) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO audit_logs (
                    deployment_id, event_type, actor, details, ip_address, user_agent
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    deployment_id,
                    event_type,
                    actor,
                    json.dumps(details or {}, ensure_ascii=False),
                    ip_address,
                    user_agent
                )
            )
            return cursor.lastrowid
    
    def get_audit_logs(self, deployment_id: str = None, event_type: str = None,
                       limit: int = 500) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM audit_logs WHERE 1=1"
            params = []
            
            if deployment_id:
                sql += " AND deployment_id = ?"
                params.append(deployment_id)
            
            if event_type:
                sql += " AND event_type = ?"
                params.append(event_type)
            
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            logs = []
            for row in rows:
                log = dict(row)
                log['details'] = json.loads(log.get('details') or '{}')
                logs.append(log)
            return logs
    
    def get_statistics(self, start_date: datetime = None, 
                       end_date: datetime = None) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            where_clause = ""
            params = []
            
            if start_date:
                where_clause += " AND created_at >= ?"
                params.append(start_date.isoformat())
            if end_date:
                where_clause += " AND created_at <= ?"
                params.append(end_date.isoformat())
            
            cursor.execute(
                f"SELECT COUNT(*) as total FROM deployments WHERE 1=1 {where_clause}",
                params
            )
            total = cursor.fetchone()['total']
            
            cursor.execute(
                f"""
                SELECT status, COUNT(*) as count 
                FROM deployments 
                WHERE 1=1 {where_clause}
                GROUP BY status
                """,
                params
            )
            status_counts = {row['status']: row['count'] for row in cursor.fetchall()}
            
            cursor.execute(
                f"""
                SELECT COUNT(*) as count 
                FROM rollback_records 
                WHERE status = 'completed'
                {(' AND ' + where_clause.lstrip(' AND ')) if where_clause else ''}
                """,
                params
            )
            rollback_count = cursor.fetchone()['count']
            
            return {
                'total_deployments': total,
                'status_counts': status_counts,
                'rollback_count': rollback_count,
                'success_rate': (
                    (status_counts.get('deployment_completed', 0) / total * 100) 
                    if total > 0 else 0
                )
            }
