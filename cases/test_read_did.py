# -*- coding: utf-8 -*-
"""UDS 数据驱动用例：读取 DID 并校验内容。"""

import pytest

from core.data import as_int, load_cases

CASES = load_cases("read_did")
IDS = [c["id"] for c in CASES]


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_read_did(uds, case):
    """一个用例覆盖任意 DID：数据在 yaml，逻辑只有这一份。"""
    if case.get("session") == "extended":
        uds.set_session(0x03)

    raw = uds.read_did(as_int(case["did"]))
    actual = raw.decode("ascii", errors="replace")

    assert actual == case["expect_ascii"], (
        "DID {} 内容不符\n  期望: {!r}\n  实际: {!r}\n  原始: {}".format(
            case["did"], case["expect_ascii"], actual, raw.hex(" ").upper()
        )
    )
