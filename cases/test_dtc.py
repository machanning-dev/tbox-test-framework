# -*- coding: utf-8 -*-
"""DTC 读取与状态掩码。"""


def test_read_dtc_by_status_mask(uds):
    dtcs = uds.read_dtc_by_status_mask(0xFF)
    assert len(dtcs) == 2
    assert dtcs[0] == ("0xC10087", 0x2F)


def test_no_record_when_mask_is_zero(uds):
    """掩码为 0 时应返回空列表，而不是把全部 DTC 返回。"""
    assert uds.read_dtc_by_status_mask(0x00) == []
