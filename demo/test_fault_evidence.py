# -*- coding: utf-8 -*-
"""故障注入演示（单独目录，默认不参与 CI 主流程）。

跑法：pytest demo --env mock_fault

第一条用例会失败——这是故意的。它用来演示：
框架在 DUT 不响应时如何重试、如何判定为通信异常、如何自动取证，
而不是让你去手动抓 log。
"""


def test_vin_read_under_fault(uds):
    """DUT 对 VIN 读取不响应（mock_fault 注入 drop），用例会红。"""
    vin = uds.read_did(0xF190)
    assert vin == b"LSVTB0X1SN1234567"


def test_part_number_still_ok(uds):
    """同一次运行里，未受影响的用例照常通过：故障被隔离在单条用例内。"""
    assert uds.read_did(0xF187) == b"TBOX-2024-001"
