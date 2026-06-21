# 发布总结报告 - 高值耗材UDI扫码功能优化

**生成时间**: 2026-06-21 07:53:10
**版本**: 2.1.0

## 摘要

发布前置校验失败: 高值耗材UDI扫码功能优化 v2.1.0 | 前置校验得分: 90.8 | 回滚次数: 0 | 总耗时: N/A

## 发布概览

- **Deployment Id**: DEP-20260621075205-86569699
- **Version**: 2.1.0
- **Title**: 高值耗材UDI扫码功能优化
- **Description**: 
- **Requester**: 开发组
- **Requester Email**: dev@hospital.com
- **Channel**: normal
- **Emergency Reason**: N/A
- **Change Type**: iteration
#### Affected Modules


- **Risk Level**: medium
- **Status**: pre_check_failed
- **Created At**: 2026-06-20T23:52:05
- **Total Duration Seconds**: N/A
- **Total Duration Formatted**: N/A
#### Pre Check

- **Total Checks**: 8
- **Passed**: 否
- **Weighted Score**: 90.8

#### Approval

- **Total Steps**: 0
- **Passed**: N/A

#### Grayscale

- **Total Phases**: 0
- **Completed**: N/A

#### Rollback

- **Count**: 0
- **Last Rollback**: N/A

#### Monitoring

- **Total Metrics**: 0
- **Alerts Count**: 0


## 前置校验结果

- **Overall Passed**: 否
- **Weighted Score**: 90.8
- **Total Weight**: 200.0
#### Checks

--- **项 1:**
  --- **Check Name**: 三码联动校验
  --- **Passed**: 是
  --- **Score**: 99.97
  --- **Threshold**: 99.5
  --- **Weight**: 25.0
  --- **Critical**: 是
  --- **Message**: ✅ 三码联动映射准确率: 99.97%，阈值: 99.5%，通过校验
  --- **Details:**
    {'sample_size': 1000, 'check_type': 'udi_mapping', 'udi_count': 1000, 'insurance_count': 1000, 'hospital_count': 1000, 'correct_mappings': 999, 'incorrect_mappings': 1, 'mapping_accuracy': 99.97037323634787, 'error_samples': [{'udi_code': '0187035102794994', 'insurance_code': 'YB45460', 'hospital_code': 'YN51938', 'error_type': '编码格式错误', 'department': '心内科'}]}
  --- **Suggestions:**
    ['三码联动映射准确率 99.97%，符合要求', '建议定期进行编码映射全量校验']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 2:**
  --- **Check Name**: 库存准确率校验
  --- **Passed**: 否
  --- **Score**: 97.97
  --- **Threshold**: 99.0
  --- **Weight**: 20.0
  --- **Critical**: 是
  --- **Message**: ❌ 库存准确率: 97.97%，阈值: 99.0%，未通过校验
  --- **Details:**
    {'check_type': 'inventory_accuracy', 'tolerance': 0.01, 'center_db': 'central_inventory', 'dept_db': 'department_inventory', 'total_items': 1770, 'matched_items': 1734, 'mismatched_items': 36, 'inventory_accuracy': 97.96610169491525, 'dept_summary': {'内科病房': {'total': 154, 'matched': 149, 'mismatched': 5, 'accuracy': 97.2, 'high_value_count': 7}, '外科病房': {'total': 177, 'matched': 175, 'mismatched': 2, 'accuracy': 98.94, 'high_value_count': 8}, '儿科病房': {'total': 137, 'matched': 133, 'mismatched': 4, 'accuracy': 97.12, 'high_value_count': 9}, '妇产科病房': {'total': 79, 'matched': 76, 'mismatched': 3, 'accuracy': 97.23, 'high_value_count': 15}, '普外科': {'total': 193, 'matched': 189, 'mismatched': 4, 'accuracy': 98.23, 'high_value_count': 5}, '骨科': {'total': 116, 'matched': 115, 'mismatched': 1, 'accuracy': 99.14, 'high_value_count': 8}, '泌尿外科': {'total': 186, 'matched': 183, 'mismatched': 3, 'accuracy': 98.88, 'high_value_count': 9}, '心胸外科': {'total': 71, 'matched': 69, 'mismatched': 2, 'accuracy': 97.45, 'high_value_count': 13}, '手术室': {'total': 195, 'matched': 192, 'mismatched': 3, 'accuracy': 98.56, 'high_value_count': 6}, '介入导管室': {'total': 182, 'matched': 181, 'mismatched': 1, 'accuracy': 99.63, 'high_value_count': 16}, 'ICU': {'total': 84, 'matched': 82, 'mismatched': 2, 'accuracy': 98.22, 'high_value_count': 9}, 'CCU': {'total': 64, 'matched': 62, 'mismatched': 2, 'accuracy': 97.13, 'high_value_count': 2}, '心内科导管室': {'total': 132, 'matched': 128, 'mismatched': 4, 'accuracy': 97.3, 'high_value_count': 15}}, 'high_value_discrepancies': [{'department': '手术室', 'material_name': '人工髋关节', 'udi_code': '0114335960043918', 'center_qty': 21, 'dept_qty': 31, 'difference': -6, 'value': 31462}, {'department': '手术室', 'material_name': '人工晶体', 'udi_code': '0177614236256320', 'center_qty': 46, 'dept_qty': 6, 'difference': -3, 'value': 9102}, {'department': '手术室', 'material_name': '介入导管', 'udi_code': '0171154201980420', 'center_qty': 42, 'dept_qty': 24, 'difference': -13, 'value': 38761}, {'department': '介入导管室', 'material_name': '人工晶体', 'udi_code': '0119712969147612', 'center_qty': 34, 'dept_qty': 24, 'difference': 5, 'value': 11251}, {'department': 'ICU', 'material_name': '心脏起搏器', 'udi_code': '0175388535838385', 'center_qty': 17, 'dept_qty': 22, 'difference': -5, 'value': 24571}, {'department': 'ICU', 'material_name': '心脏起搏器', 'udi_code': '0151180775868422', 'center_qty': 40, 'dept_qty': 17, 'difference': 1, 'value': 27395}, {'department': 'CCU', 'material_name': '人工髋关节', 'udi_code': '0172911265448244', 'center_qty': 11, 'dept_qty': 9, 'difference': 0, 'value': 11677}, {'department': 'CCU', 'material_name': '骨科内固定物', 'udi_code': '0163442033054523', 'center_qty': 45, 'dept_qty': 5, 'difference': -16, 'value': 36756}, {'department': '心内科导管室', 'material_name': '人工晶体', 'udi_code': '0185115114455122', 'center_qty': 39, 'dept_qty': 44, 'difference': -6, 'value': 13405}, {'department': '心内科导管室', 'material_name': '骨科内固定物', 'udi_code': '0166649231745033', 'center_qty': 49, 'dept_qty': 28, 'difference': 16, 'value': 19359}, {'department': '心内科导管室', 'material_name': '心脏起搏器', 'udi_code': '0143726215900884', 'center_qty': 49, 'dept_qty': 13, 'difference': -18, 'value': 46030}]}
  --- **Suggestions:**
    ['库存准确率为 97.97%，低于阈值 99.0%', '共发现 36 条账物不符记录', '建议立即进行高值耗材重点科室盘点', '检查智能柜库存同步机制是否正常', '重点关注以下科室: 内科病房, 外科病房, 儿科病房, 妇产科病房, 普外科, 泌尿外科, 心胸外科, 手术室, ICU, CCU, 心内科导管室', '发现 11 条高值耗材差异，涉及金额较大，需优先处理']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 3:**
  --- **Check Name**: 收费对接状态校验
  --- **Passed**: 否
  --- **Score**: 66.28
  --- **Threshold**: 100.0
  --- **Weight**: 25.0
  --- **Critical**: 是
  --- **Message**: ❌ 接口连通: 1/3，四价统一: 99.23%，未通过校验
  --- **Details:**
    {'check_type': 'charging_interface', 'interface_count': 3, 'interfaces_ok': 1, 'interfaces_failed': 2, 'interface_results': [{'name': 'HIS接口', 'url': 'http://his.hospital.com/api/health', 'timeout': 10, 'connected': True, 'response_time': 74.25, 'status_code': 503, 'health_status': 'healthy'}, {'name': 'EMR接口', 'url': 'http://emr.hospital.com/api/health', 'timeout': 10, 'connected': False, 'response_time': 58.85, 'status_code': 200, 'health_status': None}, {'name': '医保结算接口', 'url': 'http://medical-insurance.hospital.com/api/health', 'timeout': 10, 'connected': True, 'response_time': 282.46, 'status_code': 200, 'health_status': 'degraded'}], 'price_check_enabled': True, 'price_check_result': {'total_items': 500, 'consistent_items': 496, 'inconsistent_items': 3, 'accuracy': 99.2324210279154, 'price_types_checked': ['政府指导价', '医保限价', '医院采购价', '患者收费价'], 'inconsistent_samples': [{'material_name': '冠脉支架', 'udi_code': '0155986497410616', 'government_price': 47700, 'insurance_price': 19767, 'purchase_price': 15265, 'charging_price': 32437, 'inconsistency': '超限价收费'}, {'material_name': '人工髋关节', 'udi_code': '0118433702857446', 'government_price': 30877, 'insurance_price': 39430, 'purchase_price': 18912, 'charging_price': 31886, 'inconsistency': '超限价收费'}, {'material_name': '心脏起搏器', 'udi_code': '0149117082926339', 'government_price': 31859, 'insurance_price': 23084, 'purchase_price': 17726, 'charging_price': 37814, 'inconsistency': '价格未同步更新'}]}, 'four_price_uniformity': 99.2324210279154}
  --- **Suggestions:**
    ['接口连通性: 1/3 正常', '四价统一准确率: 99.23%', '以下接口连接失败: EMR接口', '请检查网络连接、接口服务状态及权限配置', '四价统一校验未通过，请检查价格同步机制', '重点检查高值耗材的医保限价执行情况']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 4:**
  --- **Check Name**: UDI扫码校验
  --- **Passed**: 否
  --- **Score**: 98.8
  --- **Threshold**: 99.8
  --- **Weight**: 30.0
  --- **Critical**: 是
  --- **Message**: ❌ UDI扫码合格率: 98.80%，阈值: 99.8%，未通过校验
  --- **Details:**
    {'check_type': 'udi_scan', 'sample_size': 500, 'rfid_enabled': True, 'barcode_types': ['GS1-128', 'QR', 'DataMatrix'], 'total_scans': 500, 'successful_scans': 498, 'failed_scans': 2, 'parse_errors': 4, 'scan_success_rate': 99.77045987964289, 'parse_compliance_rate': 99.23605144523121, 'overall_rate': 98.8, 'barcode_type_results': {'GS1-128': {'total': 166, 'successful': 165, 'success_rate': 99.65769071006189}, 'QR': {'total': 166, 'successful': 165, 'success_rate': 99.8209670749046}, 'DataMatrix': {'total': 166, 'successful': 164, 'success_rate': 99.00540326326733}}, 'rfid_results': {'total': 150, 'successful': 148, 'success_rate': 99.1400418299207, 'avg_read_distance': 0.7, 'read_speed_ms': 166.88}, 'failed_samples': [{'barcode_type': 'GS1-128', 'raw_data': '(01)30932960359885(17)251231', 'failure_reason': '校验位错误', 'location': '手术室智能柜', 'device_model': 'Honeywell 1900'}, {'barcode_type': 'DataMatrix', 'raw_data': '(01)45342545265169(17)251231', 'failure_reason': '缺少必填字段', 'location': '病区移动终端', 'device_model': 'Honeywell 1900'}, {'barcode_type': 'GS1-128', 'raw_data': '(01)60879889439180(17)251231', 'failure_reason': '反光干扰', 'location': '药房扫码枪', 'device_model': 'CipherLab 1500'}, {'barcode_type': 'DataMatrix', 'raw_data': '(01)57409929475240(17)251231', 'failure_reason': 'RFID信号弱', 'location': '药房扫码枪', 'device_model': 'Zebra DS2200'}, {'barcode_type': 'GS1-128', 'raw_data': '(01)31991430414707(17)251231', 'failure_reason': '缺少必填字段', 'location': '手术室智能柜', 'device_model': 'CipherLab 1500'}], 'parse_rule_violations': []}
  --- **Suggestions:**
    ['UDI扫码综合合格率为 98.80%，低于阈值 99.8%', '扫码识别失败: 2 条，解析合规性失败: 4 条', '建议检查扫描设备性能和环境光线条件', '验证UDI编码打印质量，特别是最小包装条码', '更新条码解析规则以兼容更多编码格式']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 5:**
  --- **Check Name**: 三码联动校验
  --- **Passed**: 是
  --- **Score**: 99.97
  --- **Threshold**: 99.5
  --- **Weight**: 25.0
  --- **Critical**: 是
  --- **Message**: ✅ 三码联动映射准确率: 99.97%，阈值: 99.5%，通过校验
  --- **Details:**
    {'sample_size': 1000, 'check_type': 'udi_mapping', 'udi_count': 1000, 'insurance_count': 1000, 'hospital_count': 1000, 'correct_mappings': 999, 'incorrect_mappings': 1, 'mapping_accuracy': 99.97037323634787, 'error_samples': [{'udi_code': '0187035102794994', 'insurance_code': 'YB45460', 'hospital_code': 'YN51938', 'error_type': '编码格式错误', 'department': '心内科'}]}
  --- **Suggestions:**
    ['三码联动映射准确率 99.97%，符合要求', '建议定期进行编码映射全量校验']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 6:**
  --- **Check Name**: 库存准确率校验
  --- **Passed**: 否
  --- **Score**: 97.97
  --- **Threshold**: 99.0
  --- **Weight**: 20.0
  --- **Critical**: 是
  --- **Message**: ❌ 库存准确率: 97.97%，阈值: 99.0%，未通过校验
  --- **Details:**
    {'check_type': 'inventory_accuracy', 'tolerance': 0.01, 'center_db': 'central_inventory', 'dept_db': 'department_inventory', 'total_items': 1770, 'matched_items': 1734, 'mismatched_items': 36, 'inventory_accuracy': 97.96610169491525, 'dept_summary': {'内科病房': {'total': 154, 'matched': 149, 'mismatched': 5, 'accuracy': 97.2, 'high_value_count': 7}, '外科病房': {'total': 177, 'matched': 175, 'mismatched': 2, 'accuracy': 98.94, 'high_value_count': 8}, '儿科病房': {'total': 137, 'matched': 133, 'mismatched': 4, 'accuracy': 97.12, 'high_value_count': 9}, '妇产科病房': {'total': 79, 'matched': 76, 'mismatched': 3, 'accuracy': 97.23, 'high_value_count': 15}, '普外科': {'total': 193, 'matched': 189, 'mismatched': 4, 'accuracy': 98.23, 'high_value_count': 5}, '骨科': {'total': 116, 'matched': 115, 'mismatched': 1, 'accuracy': 99.14, 'high_value_count': 8}, '泌尿外科': {'total': 186, 'matched': 183, 'mismatched': 3, 'accuracy': 98.88, 'high_value_count': 9}, '心胸外科': {'total': 71, 'matched': 69, 'mismatched': 2, 'accuracy': 97.45, 'high_value_count': 13}, '手术室': {'total': 195, 'matched': 192, 'mismatched': 3, 'accuracy': 98.56, 'high_value_count': 6}, '介入导管室': {'total': 182, 'matched': 181, 'mismatched': 1, 'accuracy': 99.63, 'high_value_count': 16}, 'ICU': {'total': 84, 'matched': 82, 'mismatched': 2, 'accuracy': 98.22, 'high_value_count': 9}, 'CCU': {'total': 64, 'matched': 62, 'mismatched': 2, 'accuracy': 97.13, 'high_value_count': 2}, '心内科导管室': {'total': 132, 'matched': 128, 'mismatched': 4, 'accuracy': 97.3, 'high_value_count': 15}}, 'high_value_discrepancies': [{'department': '手术室', 'material_name': '人工髋关节', 'udi_code': '0114335960043918', 'center_qty': 21, 'dept_qty': 31, 'difference': -6, 'value': 31462}, {'department': '手术室', 'material_name': '人工晶体', 'udi_code': '0177614236256320', 'center_qty': 46, 'dept_qty': 6, 'difference': -3, 'value': 9102}, {'department': '手术室', 'material_name': '介入导管', 'udi_code': '0171154201980420', 'center_qty': 42, 'dept_qty': 24, 'difference': -13, 'value': 38761}, {'department': '介入导管室', 'material_name': '人工晶体', 'udi_code': '0119712969147612', 'center_qty': 34, 'dept_qty': 24, 'difference': 5, 'value': 11251}, {'department': 'ICU', 'material_name': '心脏起搏器', 'udi_code': '0175388535838385', 'center_qty': 17, 'dept_qty': 22, 'difference': -5, 'value': 24571}, {'department': 'ICU', 'material_name': '心脏起搏器', 'udi_code': '0151180775868422', 'center_qty': 40, 'dept_qty': 17, 'difference': 1, 'value': 27395}, {'department': 'CCU', 'material_name': '人工髋关节', 'udi_code': '0172911265448244', 'center_qty': 11, 'dept_qty': 9, 'difference': 0, 'value': 11677}, {'department': 'CCU', 'material_name': '骨科内固定物', 'udi_code': '0163442033054523', 'center_qty': 45, 'dept_qty': 5, 'difference': -16, 'value': 36756}, {'department': '心内科导管室', 'material_name': '人工晶体', 'udi_code': '0185115114455122', 'center_qty': 39, 'dept_qty': 44, 'difference': -6, 'value': 13405}, {'department': '心内科导管室', 'material_name': '骨科内固定物', 'udi_code': '0166649231745033', 'center_qty': 49, 'dept_qty': 28, 'difference': 16, 'value': 19359}, {'department': '心内科导管室', 'material_name': '心脏起搏器', 'udi_code': '0143726215900884', 'center_qty': 49, 'dept_qty': 13, 'difference': -18, 'value': 46030}]}
  --- **Suggestions:**
    ['库存准确率为 97.97%，低于阈值 99.0%', '共发现 36 条账物不符记录', '建议立即进行高值耗材重点科室盘点', '检查智能柜库存同步机制是否正常', '重点关注以下科室: 内科病房, 外科病房, 儿科病房, 妇产科病房, 普外科, 泌尿外科, 心胸外科, 手术室, ICU, CCU, 心内科导管室', '发现 11 条高值耗材差异，涉及金额较大，需优先处理']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 7:**
  --- **Check Name**: 收费对接状态校验
  --- **Passed**: 否
  --- **Score**: 66.28
  --- **Threshold**: 100.0
  --- **Weight**: 25.0
  --- **Critical**: 是
  --- **Message**: ❌ 接口连通: 1/3，四价统一: 99.23%，未通过校验
  --- **Details:**
    {'check_type': 'charging_interface', 'interface_count': 3, 'interfaces_ok': 1, 'interfaces_failed': 2, 'interface_results': [{'name': 'HIS接口', 'url': 'http://his.hospital.com/api/health', 'timeout': 10, 'connected': True, 'response_time': 74.25, 'status_code': 503, 'health_status': 'healthy'}, {'name': 'EMR接口', 'url': 'http://emr.hospital.com/api/health', 'timeout': 10, 'connected': False, 'response_time': 58.85, 'status_code': 200, 'health_status': None}, {'name': '医保结算接口', 'url': 'http://medical-insurance.hospital.com/api/health', 'timeout': 10, 'connected': True, 'response_time': 282.46, 'status_code': 200, 'health_status': 'degraded'}], 'price_check_enabled': True, 'price_check_result': {'total_items': 500, 'consistent_items': 496, 'inconsistent_items': 3, 'accuracy': 99.2324210279154, 'price_types_checked': ['政府指导价', '医保限价', '医院采购价', '患者收费价'], 'inconsistent_samples': [{'material_name': '冠脉支架', 'udi_code': '0155986497410616', 'government_price': 47700, 'insurance_price': 19767, 'purchase_price': 15265, 'charging_price': 32437, 'inconsistency': '超限价收费'}, {'material_name': '人工髋关节', 'udi_code': '0118433702857446', 'government_price': 30877, 'insurance_price': 39430, 'purchase_price': 18912, 'charging_price': 31886, 'inconsistency': '超限价收费'}, {'material_name': '心脏起搏器', 'udi_code': '0149117082926339', 'government_price': 31859, 'insurance_price': 23084, 'purchase_price': 17726, 'charging_price': 37814, 'inconsistency': '价格未同步更新'}]}, 'four_price_uniformity': 99.2324210279154}
  --- **Suggestions:**
    ['接口连通性: 1/3 正常', '四价统一准确率: 99.23%', '以下接口连接失败: EMR接口', '请检查网络连接、接口服务状态及权限配置', '四价统一校验未通过，请检查价格同步机制', '重点检查高值耗材的医保限价执行情况']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒
--- **项 8:**
  --- **Check Name**: UDI扫码校验
  --- **Passed**: 否
  --- **Score**: 98.8
  --- **Threshold**: 99.8
  --- **Weight**: 30.0
  --- **Critical**: 是
  --- **Message**: ❌ UDI扫码合格率: 98.80%，阈值: 99.8%，未通过校验
  --- **Details:**
    {'check_type': 'udi_scan', 'sample_size': 500, 'rfid_enabled': True, 'barcode_types': ['GS1-128', 'QR', 'DataMatrix'], 'total_scans': 500, 'successful_scans': 498, 'failed_scans': 2, 'parse_errors': 4, 'scan_success_rate': 99.77045987964289, 'parse_compliance_rate': 99.23605144523121, 'overall_rate': 98.8, 'barcode_type_results': {'GS1-128': {'total': 166, 'successful': 165, 'success_rate': 99.65769071006189}, 'QR': {'total': 166, 'successful': 165, 'success_rate': 99.8209670749046}, 'DataMatrix': {'total': 166, 'successful': 164, 'success_rate': 99.00540326326733}}, 'rfid_results': {'total': 150, 'successful': 148, 'success_rate': 99.1400418299207, 'avg_read_distance': 0.7, 'read_speed_ms': 166.88}, 'failed_samples': [{'barcode_type': 'GS1-128', 'raw_data': '(01)30932960359885(17)251231', 'failure_reason': '校验位错误', 'location': '手术室智能柜', 'device_model': 'Honeywell 1900'}, {'barcode_type': 'DataMatrix', 'raw_data': '(01)45342545265169(17)251231', 'failure_reason': '缺少必填字段', 'location': '病区移动终端', 'device_model': 'Honeywell 1900'}, {'barcode_type': 'GS1-128', 'raw_data': '(01)60879889439180(17)251231', 'failure_reason': '反光干扰', 'location': '药房扫码枪', 'device_model': 'CipherLab 1500'}, {'barcode_type': 'DataMatrix', 'raw_data': '(01)57409929475240(17)251231', 'failure_reason': 'RFID信号弱', 'location': '药房扫码枪', 'device_model': 'Zebra DS2200'}, {'barcode_type': 'GS1-128', 'raw_data': '(01)31991430414707(17)251231', 'failure_reason': '缺少必填字段', 'location': '手术室智能柜', 'device_model': 'CipherLab 1500'}], 'parse_rule_violations': []}
  --- **Suggestions:**
    ['UDI扫码综合合格率为 98.80%，低于阈值 99.8%', '扫码识别失败: 2 条，解析合规性失败: 4 条', '建议检查扫描设备性能和环境光线条件', '验证UDI编码打印质量，特别是最小包装条码', '更新条码解析规则以兼容更多编码格式']
  --- **Duration Seconds**: 0.0
  --- **Duration Formatted**: 0.0秒

## 审批流程

- **Channel**: normal
- **Total Steps**: 0
#### Steps


- **Overall Approved**: 否

## 灰度发布

- **Total Phases**: 0
- **Completed Phases**: 0
#### Phases



## 监控指标

- **Total Metrics**: 0
- **Total Alerts**: 0
#### Metric Summary



#### Raw Metrics



## 问题与事件

#### Circuit Breakers


#### Rollbacks


#### Monitoring Alerts


- **Total Circuit Breakers**: 0
- **Total Rollbacks**: 0
- **Total Alerts**: 0
- **Has Issues**: 否

