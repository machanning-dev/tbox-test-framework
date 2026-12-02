# -*- coding: utf-8 -*-
"""真实台架适配器（示意实现）。

这个文件不是可运行代码，它的作用是说明一件事：
**换成真实 CANoe 台架，只需要实现同一个 Transport 接口，上层一行都不用改。**

实际项目里用 python-can 或 CANoe 的 COM 接口即可，这里保留结构以便对照。
"""
from __future__ import annotations

from typing import Optional

from core.bus import BusLog
from core.config import Config
from core.driver.base import Transport, TransportError


class CanoeTransport(Transport):
    name = "canoe"

    def __init__(self, cfg: Config, bus: BusLog) -> None:
        super().__init__(bus)
        self.cfg = cfg
        self.app = None          # CANoe.Application (COM)
        self.channel = None      # app.Networks("CAN1")

    def open(self) -> None:
        # import win32com.client
        # self.app = win32com.client.Dispatch("CANoe.Application")
        # self.channel = self.app.Networks(self.cfg.raw["canoe"]["channel"])
        # self.app.Measurement.Start()
        raise NotImplementedError(
            "真实台架需要 CANoe 环境；请用 --env mock 运行演示"
        )

    def close(self) -> None:
        # self.app.Measurement.Stop()
        pass

    def health_check(self) -> bool:
        # 真实环境这里检查：Measurement.Running、通道 bitrate、
        # 程控电源电压、DUT 是否上电（读 0x3E 有无应答）
        return self.app is not None

    def request(self, payload: bytes) -> bytes:
        """把 UDS 请求封装成 CAN 帧发出，等待对应响应。

        真实实现通常走 CANoe 的 Diagnostic 对象：
            diag = self.app.Configuration.Diagnostics.CreateDiagnostic(...)
            diag.SendRequest(...)
        或用 CAPL 的 diagRequest/diagResponse 回调。
        """
        self.bus.add("TX", payload)
        raise NotImplementedError("接入真实台架时在此实现")

    def poll(self, timeout_ms: int) -> Optional[bytes]:
        raise NotImplementedError("接入真实台架时在此实现")
