# -*- coding: utf-8 -*-
"""会话控制与会话相关权限。"""

import pytest

from core.keywords.uds import NegativeResponse


def test_tester_present(uds):
    """3E 00 保活，T-Box 必须应答。"""
    assert uds.tester_present() == b"\x7E\x00"


def test_extended_session_returns_timing_params(uds):
    """0x10 03 的响应里带回 P2 / P2*，后面的等待策略要用它。"""
    p2, p2_star = uds.set_session(0x03)
    assert (p2, p2_star) == (50, 500)


def test_serial_did_blocked_in_default_session(uds):
    """默认会话读 0xF18C 应被拒绝：这里验证的是「权限」，不是「数据」。"""
    with pytest.raises(NegativeResponse) as exc:
        uds.read_did(0xF18C)
    assert exc.value.nrc == 0x7F
    assert exc.value.name == "serviceNotSupportedInActiveSession"
