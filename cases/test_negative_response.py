# -*- coding: utf-8 -*-
"""负向用例：验证 DUT 在异常输入下返回正确的 NRC。

负向用例的通过标准是「收到了预期的错误」，不是「没有报错」。
"""

import pytest

from core.data import as_int, load_cases
from core.keywords.uds import NRC_NAMES, NegativeResponse

CASES = load_cases("negative")
IDS = [c["id"] for c in CASES]


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_negative_response(uds, case):
    payload = bytes.fromhex(case["request"].replace(" ", ""))
    expect_nrc = as_int(case["expect_nrc"])

    with pytest.raises(NegativeResponse) as exc:
        uds.raw(payload)

    actual = exc.value.nrc
    assert actual == expect_nrc, (
        "NRC 不符\n  请求: {}\n  期望: 0x{:02X} ({})\n  实际: 0x{:02X} ({})".format(
            payload.hex(" ").upper(),
            expect_nrc,
            NRC_NAMES.get(expect_nrc, "?"),
            actual,
            NRC_NAMES.get(actual, "?"),
        )
    )
