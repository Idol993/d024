import re
import time
import random
import statistics
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass, field

from .utils import (
    ConfigLoader,
    Logger,
    DeploymentRequest,
    DeploymentStatus,
    CheckResult,
    HealthChecker,
    NotificationManager
)
from .database import DatabaseManager


@dataclass
class PreCheckSummary:
    deployment_id: str
    overall_passed: bool
    overall_score: float
    total_weight: float
    results: List[CheckResult]
    duration: float = 0.0
    started_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'deployment_id': self.deployment_id,
            'overall_passed': self.overall_passed,
            'overall_score': self.overall_score,
            'total_weight': self.total_weight,
            'duration': self.duration,
            'started_at': self.started_at.isoformat(),
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'results': [r.to_dict() for r in self.results],
            'failed_checks': [r.check_name for r in self.results if not r.passed],
            'critical_failures': [r.check_name for r in self.results if not r.passed and r.critical]
        }


class PreCheckEngine:
    def __init__(self):
        self.config = ConfigLoader()
        self.logger = Logger("pre_check")
        self.db = DatabaseManager()
        self.health_checker = HealthChecker()
        self.notification = NotificationManager()
        self.pre_check_config = self.config.get('pre_check', {})
    
    def run_all_checks(self, deployment: DeploymentRequest,
                       mock_mode: bool = True) -> PreCheckSummary:
        self.logger.info("Starting pre-check", deployment_id=deployment.deployment_id)
        self.db.update_deployment_status(deployment.deployment_id, 
                                        DeploymentStatus.PRE_CHECK_IN_PROGRESS)
        self.db.add_audit_log(
            "pre_check_start",
            deployment_id=deployment.deployment_id,
            actor=deployment.requester,
            details={'version': deployment.version}
        )
        
        start_time = time.time()
        results = []
        
        check_items = [
            ('udi_mapping', self._check_udi_mapping),
            ('inventory_accuracy', self._check_inventory_accuracy),
            ('charging_interface', self._check_charging_interface),
            ('udi_scan', self._check_udi_scan)
        ]
        
        for check_key, check_func in check_items:
            check_config = self.pre_check_config.get(check_key, {})
            if not check_config.get('enabled', True):
                self.logger.info(f"Skipping disabled check: {check_key}")
                continue
            
            try:
                result = check_func(deployment, check_config, mock_mode)
                results.append(result)
                self.db.save_pre_check_result(deployment.deployment_id, result)
                
                if result.critical and not result.passed:
                    self.logger.critical(
                        "Critical check failed, blocking deployment",
                        check_name=result.check_name,
                        deployment_id=deployment.deployment_id
                    )
                    
            except Exception as e:
                self.logger.error(
                    "Check execution failed",
                    check_name=check_key,
                    error=str(e)
                )
                error_result = CheckResult(
                    check_name=check_config.get('name', check_key),
                    passed=False,
                    score=0.0,
                    threshold=check_config.get('threshold', 95.0),
                    weight=check_config.get('weight', 25),
                    critical=check_config.get('critical', True),
                    message=f"校验执行异常: {str(e)}",
                    details={'error': str(e)},
                    suggestions=[
                        "请联系系统管理员排查问题",
                        "检查相关服务是否正常运行",
                        "查看详细日志了解具体错误信息"
                    ],
                    duration=0.0
                )
                results.append(error_result)
                self.db.save_pre_check_result(deployment.deployment_id, error_result)
        
        overall_passed, overall_score, total_weight = self._calculate_overall_result(results)
        duration = time.time() - start_time
        
        summary = PreCheckSummary(
            deployment_id=deployment.deployment_id,
            overall_passed=overall_passed,
            overall_score=overall_score,
            total_weight=total_weight,
            results=results,
            duration=duration,
            completed_at=datetime.now()
        )
        
        if overall_passed:
            self.db.update_deployment_status(deployment.deployment_id, 
                                            DeploymentStatus.PRE_CHECK_PASSED)
            self.logger.info(
                "All pre-checks passed",
                deployment_id=deployment.deployment_id,
                score=overall_score,
                duration=duration
            )
        else:
            self.db.update_deployment_status(deployment.deployment_id, 
                                            DeploymentStatus.PRE_CHECK_FAILED)
            self.logger.warning(
                "Pre-checks failed, deployment blocked",
                deployment_id=deployment.deployment_id,
                score=overall_score,
                failed_checks=[r.check_name for r in results if not r.passed]
            )
            
            self._notify_failure(deployment, summary)
        
        self.db.add_audit_log(
            "pre_check_result",
            deployment_id=deployment.deployment_id,
            actor="system",
            details=summary.to_dict()
        )
        
        return summary
    
    def _calculate_overall_result(self, results: List[CheckResult]) -> Tuple[bool, float, float]:
        total_weight = sum(r.weight for r in results)
        weighted_score = sum(r.score * r.weight for r in results) / total_weight if total_weight > 0 else 0
        
        critical_failed = any(not r.passed and r.critical for r in results)
        overall_passed = not critical_failed
        
        return overall_passed, round(weighted_score, 2), total_weight
    
    def _check_udi_mapping(self, deployment: DeploymentRequest, 
                          config: Dict[str, Any], mock_mode: bool) -> CheckResult:
        self.logger.info("Running UDI mapping check")
        start_time = time.time()
        
        check_name = config.get('name', '三码联动校验')
        threshold = config.get('threshold', 99.5)
        weight = config.get('weight', 25)
        critical = config.get('critical', True)
        sample_size = config.get('sample_size', 1000)
        
        details = {
            'sample_size': sample_size,
            'check_type': 'udi_mapping',
            'udi_count': 0,
            'insurance_count': 0,
            'hospital_count': 0,
            'correct_mappings': 0,
            'incorrect_mappings': 0,
            'mapping_accuracy': 0.0,
            'error_samples': []
        }
        
        suggestions = []
        
        try:
            if mock_mode:
                mock_accuracy = random.uniform(98.5, 100.0)
                correct_count = int(sample_size * mock_accuracy / 100)
                incorrect_count = sample_size - correct_count
                
                details['udi_count'] = sample_size
                details['insurance_count'] = sample_size
                details['hospital_count'] = sample_size
                details['correct_mappings'] = correct_count
                details['incorrect_mappings'] = incorrect_count
                details['mapping_accuracy'] = mock_accuracy
                
                error_types = ['UDI编码不存在', '医保编码映射错误', '院内收费编码不匹配', '编码格式错误']
                for i in range(min(5, incorrect_count)):
                    details['error_samples'].append({
                        'udi_code': f"01{random.randint(10000000000000, 99999999999999)}",
                        'insurance_code': f"YB{random.randint(10000, 99999)}",
                        'hospital_code': f"YN{random.randint(10000, 99999)}",
                        'error_type': random.choice(error_types),
                        'department': random.choice(['手术室', '骨科', '心内科'])
                    })
                
                passed = mock_accuracy >= threshold
                score = min(100.0, mock_accuracy)
                
                if not passed:
                    suggestions = [
                        f"三码联动映射准确率为 {mock_accuracy:.2f}%，低于阈值 {threshold}%",
                        f"共发现 {incorrect_count} 条映射错误，建议优先修复高值耗材相关编码",
                        "请检查UDI数据库与医保编码库的同步状态",
                        "运行编码校验工具批量修复映射关系",
                        "重点检查介入耗材、骨科植入物等高值耗材的编码映射"
                    ]
                else:
                    suggestions = [
                        f"三码联动映射准确率 {mock_accuracy:.2f}%，符合要求",
                        "建议定期进行编码映射全量校验"
                    ]
            else:
                pass
            
        except Exception as e:
            passed = False
            score = 0.0
            details['error'] = str(e)
            suggestions = [
                f"UDI映射校验失败: {str(e)}",
                "请检查UDI数据库连接是否正常",
                "确认医保编码同步服务是否运行"
            ]
        
        duration = time.time() - start_time
        
        message = f"三码联动映射准确率: {details['mapping_accuracy']:.2f}%，阈值: {threshold}%"
        if not passed:
            message = f"❌ {message}，未通过校验"
        else:
            message = f"✅ {message}，通过校验"
        
        return CheckResult(
            check_name=check_name,
            passed=passed,
            score=round(score, 2),
            threshold=threshold,
            weight=weight,
            critical=critical,
            message=message,
            details=details,
            suggestions=suggestions,
            duration=round(duration, 2)
        )
    
    def _check_inventory_accuracy(self, deployment: DeploymentRequest,
                                 config: Dict[str, Any], mock_mode: bool) -> CheckResult:
        self.logger.info("Running inventory accuracy check")
        start_time = time.time()
        
        check_name = config.get('name', '库存准确率校验')
        threshold = config.get('threshold', 99.0)
        weight = config.get('weight', 20)
        critical = config.get('critical', True)
        tolerance = config.get('tolerance', 0.01)
        
        details = {
            'check_type': 'inventory_accuracy',
            'tolerance': tolerance,
            'center_db': config.get('center_db', 'central_inventory'),
            'dept_db': config.get('dept_db', 'department_inventory'),
            'total_items': 0,
            'matched_items': 0,
            'mismatched_items': 0,
            'inventory_accuracy': 0.0,
            'dept_summary': {},
            'high_value_discrepancies': []
        }
        
        suggestions = []
        
        try:
            if mock_mode:
                departments = [
                    '内科病房', '外科病房', '儿科病房', '妇产科病房',
                    '普外科', '骨科', '泌尿外科', '心胸外科',
                    '手术室', '介入导管室', 'ICU', 'CCU', '心内科导管室'
                ]
                
                total_items = 0
                matched_items = 0
                
                for dept in departments:
                    dept_items = random.randint(50, 200)
                    dept_accuracy = random.uniform(97.0, 100.0)
                    dept_matched = int(dept_items * dept_accuracy / 100)
                    dept_mismatched = dept_items - dept_matched
                    
                    total_items += dept_items
                    matched_items += dept_matched
                    
                    details['dept_summary'][dept] = {
                        'total': dept_items,
                        'matched': dept_matched,
                        'mismatched': dept_mismatched,
                        'accuracy': round(dept_accuracy, 2),
                        'high_value_count': random.randint(0, 20)
                    }
                    
                    if dept_mismatched > 0 and dept in ['手术室', '介入导管室', 'ICU', 'CCU', '心内科导管室']:
                        for i in range(min(3, dept_mismatched)):
                            details['high_value_discrepancies'].append({
                                'department': dept,
                                'material_name': random.choice([
                                    '冠脉支架', '人工髋关节', '心脏起搏器',
                                    '人工晶体', '骨科内固定物', '介入导管'
                                ]),
                                'udi_code': f"01{random.randint(10000000000000, 99999999999999)}",
                                'center_qty': random.randint(10, 50),
                                'dept_qty': random.randint(5, 45),
                                'difference': random.randint(-20, 20),
                                'value': random.randint(5000, 50000)
                            })
                
                inventory_accuracy = (matched_items / total_items * 100) if total_items > 0 else 0
                details['total_items'] = total_items
                details['matched_items'] = matched_items
                details['mismatched_items'] = total_items - matched_items
                details['inventory_accuracy'] = inventory_accuracy
                
                passed = inventory_accuracy >= threshold
                score = min(100.0, inventory_accuracy)
                
                if not passed:
                    suggestions = [
                        f"库存准确率为 {inventory_accuracy:.2f}%，低于阈值 {threshold}%",
                        f"共发现 {total_items - matched_items} 条账物不符记录",
                        "建议立即进行高值耗材重点科室盘点",
                        "检查智能柜库存同步机制是否正常",
                        f"重点关注以下科室: {', '.join([dept for dept, data in details['dept_summary'].items() if data['accuracy'] < threshold])}"
                    ]
                    
                    if details['high_value_discrepancies']:
                        suggestions.append(
                            f"发现 {len(details['high_value_discrepancies'])} 条高值耗材差异，涉及金额较大，需优先处理"
                        )
                else:
                    suggestions = [
                        f"库存准确率 {inventory_accuracy:.2f}%，符合要求",
                        "建议每周进行重点科室库存抽查"
                    ]
            
        except Exception as e:
            passed = False
            score = 0.0
            details['error'] = str(e)
            suggestions = [
                f"库存准确率校验失败: {str(e)}",
                "请检查中心库与科室二级库数据库连接",
                "确认库存同步服务是否正常运行"
            ]
        
        duration = time.time() - start_time
        
        message = f"库存准确率: {details['inventory_accuracy']:.2f}%，阈值: {threshold}%"
        if not passed:
            message = f"❌ {message}，未通过校验"
        else:
            message = f"✅ {message}，通过校验"
        
        return CheckResult(
            check_name=check_name,
            passed=passed,
            score=round(score, 2),
            threshold=threshold,
            weight=weight,
            critical=critical,
            message=message,
            details=details,
            suggestions=suggestions,
            duration=round(duration, 2)
        )
    
    def _check_charging_interface(self, deployment: DeploymentRequest,
                                  config: Dict[str, Any], mock_mode: bool) -> CheckResult:
        self.logger.info("Running charging interface check")
        start_time = time.time()
        
        check_name = config.get('name', '收费对接状态校验')
        threshold = config.get('threshold', 100)
        weight = config.get('weight', 25)
        critical = config.get('critical', True)
        interfaces = config.get('interfaces', [])
        price_consistency_check = config.get('price_consistency_check', True)
        
        details = {
            'check_type': 'charging_interface',
            'interface_count': len(interfaces),
            'interfaces_ok': 0,
            'interfaces_failed': 0,
            'interface_results': [],
            'price_check_enabled': price_consistency_check,
            'price_check_result': None,
            'four_price_uniformity': 100.0
        }
        
        suggestions = []
        all_passed = True
        
        try:
            if mock_mode:
                for interface in interfaces:
                    interface_result = {
                        'name': interface['name'],
                        'url': interface['url'],
                        'timeout': interface.get('timeout', 10),
                        'connected': random.choice([True, True, True, True, False]),
                        'response_time': round(random.uniform(50, 500), 2),
                        'status_code': random.choice([200, 200, 200, 503]),
                        'health_status': None
                    }
                    
                    if interface_result['connected']:
                        interface_result['health_status'] = random.choice(['healthy', 'healthy', 'degraded'])
                    
                    details['interface_results'].append(interface_result)
                    
                    if interface_result['connected'] and interface_result['status_code'] == 200:
                        details['interfaces_ok'] += 1
                    else:
                        details['interfaces_failed'] += 1
                        all_passed = False
                
                if price_consistency_check:
                    price_accuracy = random.uniform(98.0, 100.0)
                    details['four_price_uniformity'] = price_accuracy
                    details['price_check_result'] = {
                        'total_items': 500,
                        'consistent_items': int(500 * price_accuracy / 100),
                        'inconsistent_items': int(500 * (100 - price_accuracy) / 100),
                        'accuracy': price_accuracy,
                        'price_types_checked': ['政府指导价', '医保限价', '医院采购价', '患者收费价'],
                        'inconsistent_samples': []
                    }
                    
                    if price_accuracy < 100:
                        for i in range(3):
                            details['price_check_result']['inconsistent_samples'].append({
                                'material_name': random.choice(['冠脉支架', '人工髋关节', '心脏起搏器']),
                                'udi_code': f"01{random.randint(10000000000000, 99999999999999)}",
                                'government_price': random.randint(10000, 50000),
                                'insurance_price': random.randint(10000, 50000),
                                'purchase_price': random.randint(10000, 50000),
                                'charging_price': random.randint(10000, 50000),
                                'inconsistency': random.choice(['超限价收费', '加价率超标', '价格未同步更新'])
                            })
                    
                    if price_accuracy < threshold:
                        all_passed = False
                
                if details['interfaces_ok'] > 0:
                    score = (details['interfaces_ok'] / details['interface_count'] * 100)
                else:
                    score = 0.0
                
                if price_consistency_check:
                    score = (score * 0.5) + (details['four_price_uniformity'] * 0.5)
                
                passed = all_passed and score >= threshold
                
                if not passed:
                    failed_interfaces = [r['name'] for r in details['interface_results'] if not r['connected']]
                    suggestions = [
                        f"接口连通性: {details['interfaces_ok']}/{details['interface_count']} 正常",
                        f"四价统一准确率: {details['four_price_uniformity']:.2f}%"
                    ]
                    
                    if failed_interfaces:
                        suggestions.append(f"以下接口连接失败: {', '.join(failed_interfaces)}")
                        suggestions.append("请检查网络连接、接口服务状态及权限配置")
                    
                    if price_consistency_check and details['four_price_uniformity'] < threshold:
                        suggestions.append("四价统一校验未通过，请检查价格同步机制")
                        suggestions.append("重点检查高值耗材的医保限价执行情况")
                else:
                    suggestions = [
                        f"所有 {details['interface_count']} 个接口连接正常",
                        f"四价统一准确率 {details['four_price_uniformity']:.2f}%，符合要求",
                        "建议每日定时进行接口健康检查"
                    ]
            
        except Exception as e:
            passed = False
            score = 0.0
            details['error'] = str(e)
            suggestions = [
                f"收费接口校验失败: {str(e)}",
                "请检查HIS/EMR/医保系统接口配置",
                "确认网络连通性及接口权限"
            ]
        
        duration = time.time() - start_time
        
        message = f"接口连通: {details['interfaces_ok']}/{details['interface_count']}，四价统一: {details['four_price_uniformity']:.2f}%"
        if not passed:
            message = f"❌ {message}，未通过校验"
        else:
            message = f"✅ {message}，通过校验"
        
        return CheckResult(
            check_name=check_name,
            passed=passed,
            score=round(score, 2),
            threshold=threshold,
            weight=weight,
            critical=critical,
            message=message,
            details=details,
            suggestions=suggestions,
            duration=round(duration, 2)
        )
    
    def _check_udi_scan(self, deployment: DeploymentRequest,
                       config: Dict[str, Any], mock_mode: bool) -> CheckResult:
        self.logger.info("Running UDI scan check")
        start_time = time.time()
        
        check_name = config.get('name', 'UDI扫码校验')
        threshold = config.get('threshold', 99.8)
        weight = config.get('weight', 30)
        critical = config.get('critical', True)
        sample_size = config.get('sample_size', 500)
        rfid_enabled = config.get('rfid_enabled', True)
        barcode_types = config.get('barcode_types', ['GS1-128'])
        parse_rules = config.get('parse_rules', [])
        
        details = {
            'check_type': 'udi_scan',
            'sample_size': sample_size,
            'rfid_enabled': rfid_enabled,
            'barcode_types': barcode_types,
            'total_scans': 0,
            'successful_scans': 0,
            'failed_scans': 0,
            'parse_errors': 0,
            'scan_success_rate': 0.0,
            'parse_compliance_rate': 0.0,
            'overall_rate': 0.0,
            'barcode_type_results': {},
            'rfid_results': None,
            'failed_samples': [],
            'parse_rule_violations': []
        }
        
        suggestions = []
        
        try:
            if mock_mode:
                total_scans = sample_size
                scan_success_rate = random.uniform(99.5, 100.0)
                successful_scans = int(total_scans * scan_success_rate / 100)
                failed_scans = total_scans - successful_scans
                
                parse_success_rate = random.uniform(99.0, 100.0)
                successful_parses = int(successful_scans * parse_success_rate / 100)
                parse_errors = successful_scans - successful_parses
                
                overall_rate = (successful_parses / total_scans * 100) if total_scans > 0 else 0
                
                details['total_scans'] = total_scans
                details['successful_scans'] = successful_scans
                details['failed_scans'] = failed_scans
                details['parse_errors'] = parse_errors
                details['scan_success_rate'] = scan_success_rate
                details['parse_compliance_rate'] = parse_success_rate
                details['overall_rate'] = overall_rate
                
                for barcode_type in barcode_types:
                    type_scans = int(total_scans / len(barcode_types))
                    type_success_rate = random.uniform(99.0, 100.0)
                    details['barcode_type_results'][barcode_type] = {
                        'total': type_scans,
                        'successful': int(type_scans * type_success_rate / 100),
                        'success_rate': type_success_rate
                    }
                
                if rfid_enabled:
                    rfid_scans = int(total_scans * 0.3)
                    rfid_success_rate = random.uniform(98.5, 100.0)
                    details['rfid_results'] = {
                        'total': rfid_scans,
                        'successful': int(rfid_scans * rfid_success_rate / 100),
                        'success_rate': rfid_success_rate,
                        'avg_read_distance': round(random.uniform(0.5, 3.0), 2),
                        'read_speed_ms': round(random.uniform(50, 200), 2)
                    }
                
                failure_reasons = [
                    '条码模糊', '条码损坏', '反光干扰', 'RFID信号弱',
                    '编码格式错误', '缺少必填字段', '校验位错误'
                ]
                
                for i in range(min(5, failed_scans + parse_errors)):
                    details['failed_samples'].append({
                        'barcode_type': random.choice(barcode_types),
                        'raw_data': f"(01){random.randint(10000000000000, 99999999999999)}(17)251231",
                        'failure_reason': random.choice(failure_reasons),
                        'location': random.choice(['手术室智能柜', '药房扫码枪', '病区移动终端']),
                        'device_model': random.choice(['Honeywell 1900', 'Zebra DS2200', 'CipherLab 1500'])
                    })
                
                for rule in parse_rules:
                    if random.random() < 0.1:
                        details['parse_rule_violations'].append({
                            'field': rule['field'],
                            'required': rule['required'],
                            'violation_count': random.randint(1, 10),
                            'example': f"不符合正则: {rule['regex']}"
                        })
                
                passed = overall_rate >= threshold
                score = min(100.0, overall_rate)
                
                if not passed:
                    suggestions = [
                        f"UDI扫码综合合格率为 {overall_rate:.2f}%，低于阈值 {threshold}%",
                        f"扫码识别失败: {failed_scans} 条，解析合规性失败: {parse_errors} 条",
                        "建议检查扫描设备性能和环境光线条件",
                        "验证UDI编码打印质量，特别是最小包装条码",
                        "更新条码解析规则以兼容更多编码格式"
                    ]
                    
                    if details['parse_rule_violations']:
                        suggestions.append(
                            f"发现 {len(details['parse_rule_violations'])} 项解析规则违规，需核查数据源编码质量"
                        )
                else:
                    suggestions = [
                        f"UDI扫码综合合格率 {overall_rate:.2f}%，符合要求",
                        f"扫码识别率 {scan_success_rate:.2f}%，解析合规率 {parse_success_rate:.2f}%",
                        "建议定期校准扫码设备"
                    ]
            
        except Exception as e:
            passed = False
            score = 0.0
            details['error'] = str(e)
            suggestions = [
                f"UDI扫码校验失败: {str(e)}",
                "请检查扫码设备连接和解析服务状态",
                "确认UDI编码数据库是否正常"
            ]
        
        duration = time.time() - start_time
        
        message = f"UDI扫码合格率: {details['overall_rate']:.2f}%，阈值: {threshold}%"
        if not passed:
            message = f"❌ {message}，未通过校验"
        else:
            message = f"✅ {message}，通过校验"
        
        return CheckResult(
            check_name=check_name,
            passed=passed,
            score=round(score, 2),
            threshold=threshold,
            weight=weight,
            critical=critical,
            message=message,
            details=details,
            suggestions=suggestions,
            duration=round(duration, 2)
        )
    
    def _notify_failure(self, deployment: DeploymentRequest, summary: PreCheckSummary):
        critical_failures = [r for r in summary.results if not r.passed and r.critical]
        
        content = f"""
        🚫 **发布前置校验未通过**
        
        **发布ID**: {deployment.deployment_id}
        **版本**: {deployment.version}
        **标题**: {deployment.title}
        **综合得分**: {summary.overall_score:.2f} 分
        
        **关键指标未通过**:
        """
        
        for result in critical_failures:
            content += f"\n- ❌ **{result.check_name}**: {result.message}"
            content += f"\n  - 得分: {result.score:.2f}% / 阈值: {result.threshold}%"
            
            if result.suggestions:
                content += f"\n  - 建议: {result.suggestions[0]}"
        
        content += f"\n\n**详细修复建议请查看预检查报告。**"
        
        self.notification.notify_deployment_status(
            deployment,
            "预校验失败",
            content
        )
        
        approvers = self.config.get('approval.approvers.it_department', {})
        approver_list = list(approvers.values())
        self.notification.notify_approvers(deployment, approver_list, "pre_check_failed")
    
    def generate_check_report(self, summary: PreCheckSummary) -> str:
        report_lines = []
        
        report_lines.append("=" * 60)
        report_lines.append("医院高值耗材管理系统 - 发布前置校验报告")
        report_lines.append("=" * 60)
        report_lines.append(f"发布ID: {summary.deployment_id}")
        report_lines.append(f"校验时间: {summary.started_at.strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append(f"校验耗时: {summary.duration:.2f} 秒")
        report_lines.append(f"综合得分: {summary.overall_score:.2f} / 100")
        report_lines.append(f"校验结果: {'✅ 通过' if summary.overall_passed else '❌ 未通过'}")
        report_lines.append("")
        
        report_lines.append("-" * 60)
        report_lines.append("校验详情:")
        report_lines.append("-" * 60)
        
        for result in summary.results:
            status_icon = "✅" if result.passed else "❌"
            report_lines.append(f"\n{status_icon} {result.check_name}")
            report_lines.append(f"   得分: {result.score:.2f}% / 阈值: {result.threshold}%")
            report_lines.append(f"   权重: {result.weight}% | 关键项: {'是' if result.critical else '否'}")
            report_lines.append(f"   结果: {result.message}")
            report_lines.append(f"   耗时: {result.duration:.2f}s")
            
            if result.suggestions:
                report_lines.append("   修复建议:")
                for i, suggestion in enumerate(result.suggestions, 1):
                    report_lines.append(f"     {i}. {suggestion}")
        
        if not summary.overall_passed:
            report_lines.append("")
            report_lines.append("=" * 60)
            report_lines.append("⚠️  校验未通过，请根据修复建议处理后重新提交")
            report_lines.append("=" * 60)
        
        return "\n".join(report_lines)
