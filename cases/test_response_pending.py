# -*- coding: utf-8 -*-
"""0x78 ResponsePending 的处理。

这是最容易写错、也最能体现协议理解的一个点：
收到 0x78 不等于失败，ECU 只是说「收到了，还在算」，必须继续等最终响应。
"""


def test_response_pending_is_waited(uds):
    """0x0100 是会先回 0x78 的长耗时 DID，框架应等到最终响应而不是直接判失败。"""
    value = uds.read_did(0x0100)
    assert value == b"PENDING_OK"
