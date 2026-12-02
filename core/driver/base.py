# -*- coding: utf-8 -*-
"""传输层抽象。

关键设计：用例和关键字层只认 `Transport` 这三个方法，
所以 Mock / CANoe / PCAN / 实车 只是不同实现，切换环境不动业务代码。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from core.bus import BusLog


class TransportError(RuntimeError):
    """传输层异常：无响应、超时、通道不可用。

    注意：它和「产品返回了 NRC」是两件事——前者是环境和通信问题，
    后者是产品行为。框架必须把这两类失败分开统计，否则误报率会失控。
    """


class Transport(ABC):
    name = "abstract"

    def __init__(self, bus: BusLog) -> None:
        self.bus = bus
        self.opened = False

    # ---- 生命周期 ----
    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def health_check(self) -> bool:
        """台架预检：通道是否可用、DUT 是否上电。会话开始前调用一次。"""

    # ---- 收发 ----
    @abstractmethod
    def request(self, payload: bytes) -> bytes:
        """发一帧并等待响应；超时抛 TransportError。"""

    @abstractmethod
    def poll(self, timeout_ms: int) -> Optional[bytes]:
        """等待 0x78 之后的最终响应；超时返回 None。"""
