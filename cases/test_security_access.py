# -*- coding: utf-8 -*-
"""安全访问 0x27：种子-密钥、错误密钥、失败次数锁定。"""

import pytest

from core.keywords.uds import NegativeResponse


def test_unlock_with_correct_key(uds):
    uds.set_session(0x03)
    resp = uds.security_access(1)          # 默认 key_fn 与 ECU 约定一致
    assert resp == b"\x67\x02"


def test_wrong_key_returns_invalid_key(uds):
    uds.set_session(0x03)
    with pytest.raises(NegativeResponse) as exc:
        uds.security_access(1, key_fn=lambda seed: b"\x00\x00\x00\x00")
    assert exc.value.nrc == 0x35
    assert exc.value.name == "invalidKey"


def test_lock_after_three_wrong_keys(uds):
    """连续错误 3 次后应进入锁定，返回 0x36 而不是继续给机会。"""
    uds.set_session(0x03)
    codes = []
    for _ in range(3):
        with pytest.raises(NegativeResponse) as exc:
            uds.security_access(1, key_fn=lambda seed: b"\x00\x00\x00\x00")
        codes.append(exc.value.nrc)
    assert codes == [0x35, 0x35, 0x36]
