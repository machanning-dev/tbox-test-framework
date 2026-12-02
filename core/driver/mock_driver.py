# -*- coding: utf-8 -*-
"""Mock 传输层：用一个虚拟 T-Box 替代真实台架。

为什么要有它：
1. 任何人 clone 下来就能跑，不需要 CANoe 加密狗、不需要台架、不需要车；
2. 它把「协议行为」写成了可读的代码，是理解 UDS 的最好教具；
3. 它支持故障注入（丢帧 / 延时 / 指定 NRC），可以直接演示框架的异常处理。

注意：Mock 只替代**设备层**，上面的关键字层、用例层与真实环境完全一致。
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Tuple

from core.bus import BusLog
from core.config import Config
from core.driver.base import Transport, TransportError

# ---------------------------------------------------------------- 虚拟 ECU 数据

DIDS: Dict[int, Tuple[bytes, int]] = {
    # did: (值, 可读所需会话)  会话 0x01=默认 0x03=扩展
    0xF190: (b"LSVTB0X1SN1234567", 0x01),   # VIN
    0xF187: (b"TBOX-2024-001", 0x01),       # 零件号
    0xF18C: (b"SN20240001", 0x03),          # ECU 序列号，仅扩展会话可读
    0x0100: (b"PENDING_OK", 0x01),          # 需要先回 0x78 的长耗时读取
}

DTCS: List[Tuple[int, int]] = [
    (0xC10087, 0x2F),   # 历史故障
    (0xC10108, 0x2C),   # 当前故障
]

SEED = bytes.fromhex("A1B2C3D4")
KEY_XOR = 0x5A
MAX_ATTEMPTS = 3


def _nrc(sid: int, nrc: int) -> bytes:
    return bytes([0x7F, sid, nrc])


def _to_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    return int(str(value), 0)      # 支持 "0x22" / "34" 两种写法


class VirtualTbox:
    """一个够真实的 T-Box 行为模型：会话、安全访问、DID、DTC、0x78 挂起。"""

    def __init__(self, pending_delay_ms: int = 120) -> None:
        self.pending_delay_ms = pending_delay_ms
        self.session = 0x01
        self.unlocked = False
        self._seed: Optional[bytes] = None
        self._attempts = 0
        self._served_long_did = False
        self.pending: Optional[bytes] = None
        self.pending_release = 0.0

    # ---- 会话状态机 ----
    def switch_session(self, mode: int) -> None:
        self.session = mode
        # 切换会话会重置安全访问状态，这是 ISO 14229 的硬性要求
        self.unlocked = False
        self._seed = None
        self._attempts = 0

    def handle(self, req: bytes) -> Optional[bytes]:
        if not req:
            return None
        sid = req[0]

        if sid == 0x10:
            return self._session_control(req)
        if sid == 0x11:
            return self._ecu_reset(req)
        if sid == 0x19:
            return self._read_dtc(req)
        if sid == 0x22:
            return self._read_did(req)
        if sid == 0x27:
            return self._security_access(req)
        if sid == 0x2E:
            return self._write_did(req)
        if sid == 0x3E:
            return b"\x7E\x00"
        return _nrc(sid, 0x11)                    # serviceNotSupported

    def _session_control(self, req: bytes) -> bytes:
        if len(req) < 2:
            return _nrc(0x10, 0x13)
        mode = req[1] & 0x7F
        if mode not in (0x01, 0x02, 0x03):
            return _nrc(0x10, 0x12)
        self.switch_session(mode)
        # P2 = 50ms, P2* = 5000ms
        return bytes([0x50, mode, 0x00, 0x32, 0x01, 0xF4])

    def _ecu_reset(self, req: bytes) -> bytes:
        if len(req) < 2:
            return _nrc(0x11, 0x13)
        if req[1] not in (0x01, 0x02, 0x03):
            return _nrc(0x11, 0x12)
        self.switch_session(0x01)
        return bytes([0x51, req[1]])

    def _read_did(self, req: bytes) -> bytes:
        if len(req) < 3:
            return _nrc(0x22, 0x13)               # 长度不对，不是"读不到"
        did = int.from_bytes(req[1:3], "big")
        entry = DIDS.get(did)
        if entry is None:
            return _nrc(0x22, 0x31)               # requestOutOfRange
        value, need_session = entry
        if self.session < need_session:
            return _nrc(0x22, 0x7F)               # 当前会话不支持该服务

        # 模拟"长耗时"读取：先回 0x78，把最终响应挂起，延迟后放入队列
        if did == 0x0100 and not self._served_long_did:
            self._served_long_did = True
            self.pending = bytes([0x62, req[1], req[2]]) + value
            self.pending_release = time.time() + self.pending_delay_ms / 1000.0
            return _nrc(0x22, 0x78)               # requestCorrectlyReceived-ResponsePending

        return bytes([0x62, req[1], req[2]]) + value

    def _read_dtc(self, req: bytes) -> bytes:
        if len(req) < 3:
            return _nrc(0x19, 0x13)
        if req[1] != 0x02:
            return _nrc(0x19, 0x12)
        mask = req[2]
        body = bytearray([0x59, 0x02, mask])
        for dtc, status in DTCS:
            if status & mask:
                body += dtc.to_bytes(3, "big") + bytes([status])
        return bytes(body)

    def _security_access(self, req: bytes) -> bytes:
        if len(req) < 2:
            return _nrc(0x27, 0x13)
        sub = req[1]
        if sub == 0x01:                           # 请求种子
            # 注意：请求种子不清零失败次数，否则"失败锁定"形同虚设
            self._seed = SEED
            return bytes([0x67, 0x01]) + SEED
        if sub == 0x02:                           # 发送密钥
            if len(req) < 6:
                return _nrc(0x27, 0x13)
            if self._attempts >= MAX_ATTEMPTS:
                return _nrc(0x27, 0x36)           # exceedNumberOfAttempts
            key = req[2:6]
            expect = bytes(b ^ KEY_XOR for b in (self._seed or b"\x00\x00\x00\x00"))
            if key != expect:
                self._attempts += 1
                if self._attempts >= MAX_ATTEMPTS:
                    return _nrc(0x27, 0x36)
                return _nrc(0x27, 0x35)           # invalidKey
            self.unlocked = True
            return bytes([0x67, 0x02])
        return _nrc(0x27, 0x12)

    def _write_did(self, req: bytes) -> bytes:
        if self.session != 0x03:
            return _nrc(0x2E, 0x7F)               # 只有扩展会话允许写
        if len(req) < 3:
            return _nrc(0x2E, 0x13)
        did = int.from_bytes(req[1:3], "big")
        if did not in DIDS:
            return _nrc(0x2E, 0x31)
        return bytes([0x6E, req[1], req[2]])


# ---------------------------------------------------------------- 传输实现

class MockTransport(Transport):
    name = "mock"

    def __init__(self, cfg: Config, bus: BusLog) -> None:
        super().__init__(bus)
        self.cfg = cfg
        self.ecu = VirtualTbox(pending_delay_ms=cfg.pending_delay_ms)
        self.faults = cfg.faults

    # ---- 生命周期 ----
    def open(self) -> None:
        self.opened = True
        self.bus.note("Mock 通道已打开 (虚拟 T-Box)")

    def close(self) -> None:
        self.opened = False
        self.bus.note("Mock 通道已关闭")

    def health_check(self) -> bool:
        """真实环境这里会查 CANoe 通道占用、电源状态、DUT 电压。"""
        return self.opened

    # ---- 故障注入 ----
    def _match_fault(self, payload: bytes) -> Optional[Dict[str, Any]]:
        sid = payload[0] if payload else None
        did = int.from_bytes(payload[1:3], "big") if sid == 0x22 and len(payload) >= 3 else None
        for fault in self.faults:
            if _to_int(fault.get("service")) not in (None, sid):
                continue
            if _to_int(fault.get("did")) not in (None, did):
                continue
            return fault
        return None

    # ---- 收发 ----
    def request(self, payload: bytes) -> bytes:
        if not self.opened:
            raise TransportError("通道未打开，请检查 fixture 初始化")

        self.bus.add("TX", payload)
        fault = self._match_fault(payload)
        action = (fault or {}).get("action")

        if action == "drop":
            time.sleep(self.cfg.request_timeout_ms / 1000.0)
            raise TransportError(
                "DUT 在 {}ms 内无响应 (mock 注入 drop)".format(self.cfg.request_timeout_ms)
            )

        time.sleep(self.cfg.response_delay_ms / 1000.0)
        if action == "delay":
            time.sleep(int(fault.get("delay_ms", 0)) / 1000.0)

        if action == "nrc":
            nrc = _to_int(fault.get("nrc", 0x10))
            resp = _nrc(payload[0], nrc)
            self.bus.add("RX", resp, note="mock 注入 NRC")
            return resp

        resp = self.ecu.handle(payload)
        if resp is None:
            time.sleep(self.cfg.request_timeout_ms / 1000.0)
            raise TransportError("DUT 无响应 (mock)")
        self.bus.add("RX", resp, note="0x78 挂起" if resp[2:3] == b"\x78" else "")
        return resp

    def poll(self, timeout_ms: int) -> Optional[bytes]:
        deadline = time.time() + timeout_ms / 1000.0
        while time.time() < deadline:
            if self.ecu.pending and time.time() >= self.ecu.pending_release:
                resp, self.ecu.pending = self.ecu.pending, None
                self.bus.add("RX", resp, note="0x78 之后的最终响应")
                return resp
            time.sleep(0.005)
        return None
