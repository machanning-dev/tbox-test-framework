# -*- coding: utf-8 -*-
"""UDS 关键字层。

这一层是框架的价值中心：用例写 `uds.read_did(0xF190)`，
而不是自己拼 `22 F1 90` 再判断响应，更不用关心是 CANoe 还是 Mock 在跑。
"""
from __future__ import annotations

import time
from typing import Callable, Dict, List, Optional, Tuple

from core.bus import BusLog
from core.config import Config
from core.driver.base import Transport, TransportError

# NRC 名称表：报告里显示 "NRC 0x31 (requestOutOfRange)" 比裸数字可读得多
NRC_NAMES: Dict[int, str] = {
    0x10: "generalReject",
    0x11: "serviceNotSupported",
    0x12: "subFunctionNotSupported",
    0x13: "incorrectMessageLengthOrInvalidFormat",
    0x14: "responseTooLong",
    0x21: "busyRepeatRequest",
    0x22: "conditionsNotCorrect",
    0x24: "requestSequenceError",
    0x31: "requestOutOfRange",
    0x33: "securityAccessDenied",
    0x35: "invalidKey",
    0x36: "exceedNumberOfAttempts",
    0x37: "requiredTimeDelayNotExpired",
    0x70: "uploadDownloadNotAccepted",
    0x71: "transferDataSuspended",
    0x72: "generalProgrammingFailure",
    0x73: "wrongBlockSequenceCounter",
    0x78: "requestCorrectlyReceived-ResponsePending",
    0x7E: "subFunctionNotSupportedInActiveSession",
    0x7F: "serviceNotSupportedInActiveSession",
}

SID_NAMES: Dict[int, str] = {
    0x10: "DiagnosticSessionControl",
    0x11: "ECUReset",
    0x14: "ClearDiagnosticInformation",
    0x19: "ReadDTCInformation",
    0x22: "ReadDataByIdentifier",
    0x27: "SecurityAccess",
    0x28: "CommunicationControl",
    0x2E: "WriteDataByIdentifier",
    0x31: "RoutineControl",
    0x34: "RequestDownload",
    0x36: "TransferData",
    0x37: "RequestTransferExit",
    0x3E: "TesterPresent",
}


class NegativeResponse(RuntimeError):
    """DUT 明确返回了否定响应——这是**产品行为**，不是脚本错误。"""

    def __init__(self, sid: int, nrc: int) -> None:
        self.sid = sid
        self.nrc = nrc
        self.name = NRC_NAMES.get(nrc, "unknown")
        super().__init__(
            "0x{:02X} ({}) 被拒绝：NRC 0x{:02X} ({})".format(
                sid, SID_NAMES.get(sid, "?"), nrc, self.name
            )
        )


class ProtocolError(RuntimeError):
    """响应格式不符合协议（SID 不回显、长度异常、0x78 超时）。"""


class UdsClient:
    def __init__(self, transport: Transport, cfg: Config, bus: Optional[BusLog] = None) -> None:
        self.transport = transport
        self.cfg = cfg
        self.bus = bus or transport.bus

    # ------------------------------------------------------------ 核心收发
    def _exchange(self, payload: bytes) -> bytes:
        """一次完整的请求-响应，含三层保护：传输重试 → 0x78 等待 → 协议校验。"""
        resp = self._send_with_retry(payload)
        resp = self._wait_final(payload, resp)

        if len(resp) >= 3 and resp[0] == 0x7F:
            raise NegativeResponse(payload[0], resp[2])
        if not resp or resp[0] != ((payload[0] + 0x40) & 0xFF):
            raise ProtocolError(
                "响应 SID 异常：请求 0x{:02X}，响应 {}".format(payload[0], resp.hex(" ").upper())
            )
        return resp

    def _send_with_retry(self, payload: bytes) -> bytes:
        """只对传输异常重试。

        为什么不对断言失败重试？重试断言会把真实缺陷掩盖成"偶发"，
        这是自动化测试里最危险的一种"好心"。
        """
        last_err: Optional[Exception] = None
        for attempt in range(1, self.cfg.retries + 2):
            try:
                return self.transport.request(payload)
            except TransportError as exc:
                last_err = exc
                self.bus.note("第 {}/{} 次请求失败：{}".format(attempt, self.cfg.retries + 1, exc))
                if attempt <= self.cfg.retries:
                    time.sleep(self.cfg.retry_backoff_ms / 1000.0)
        raise TransportError(
            "0x{:02X} 重试 {} 次仍无响应：{}".format(payload[0], self.cfg.retries, last_err)
        )

    def _wait_final(self, payload: bytes, resp: bytes) -> bytes:
        """处理 0x78 ResponsePending。

        关键点：0x78 不是失败，ECU 只是在说"收到了，还在算"。
        必须继续等最终响应，且总等待不能超过 P2*。
        """
        deadline = time.time() + self.cfg.p2_star_timeout_ms / 1000.0
        while len(resp) >= 3 and resp[0] == 0x7F and resp[2] == 0x78:
            remaining_ms = int((deadline - time.time()) * 1000)
            if remaining_ms <= 0:
                raise ProtocolError(
                    "P2* 超时（{}ms）：DUT 持续返回 0x78 但未给出最终响应".format(
                        self.cfg.p2_star_timeout_ms
                    )
                )
            self.bus.note("收到 0x78，继续等待最终响应（剩余 {}ms）".format(remaining_ms))
            final = self.transport.poll(min(remaining_ms, self.cfg.p2_star_poll_ms * 10))
            if final is None:
                time.sleep(self.cfg.p2_star_poll_ms / 1000.0)
                continue
            resp = final
        return resp

    # ------------------------------------------------------------ 业务关键字
    def raw(self, payload: bytes) -> bytes:
        """发送原始请求，负向用例用。"""
        return self._exchange(payload)

    def tester_present(self) -> bytes:
        return self._exchange(bytes([0x3E, 0x00]))

    def set_session(self, mode: int) -> Tuple[int, int]:
        resp = self._exchange(bytes([0x10, mode]))
        p2 = int.from_bytes(resp[2:4], "big") if len(resp) >= 6 else 0
        p2_star = int.from_bytes(resp[4:6], "big") if len(resp) >= 6 else 0
        return p2, p2_star

    def ecu_reset(self, mode: int = 0x01) -> bytes:
        return self._exchange(bytes([0x11, mode]))

    def read_did(self, did: int) -> bytes:
        resp = self._exchange(bytes([0x22]) + did.to_bytes(2, "big"))
        return resp[3:]

    def read_dtc_by_status_mask(self, mask: int = 0xFF) -> List[Tuple[str, int]]:
        resp = self._exchange(bytes([0x19, 0x02, mask]))
        body = resp[3:]
        out: List[Tuple[str, int]] = []
        for i in range(0, len(body) - 3, 4):
            dtc = int.from_bytes(body[i:i + 3], "big")
            out.append(("0x{:06X}".format(dtc), body[i + 3]))
        return out

    def security_access(self, level: int, key_fn: Optional[Callable[[bytes], bytes]] = None) -> bytes:
        seed_resp = self._exchange(bytes([0x27, level]))
        seed = seed_resp[2:]
        key = key_fn(seed) if key_fn else bytes(b ^ 0x5A for b in seed)
        return self._exchange(bytes([0x27, level + 1]) + key)

    # ------------------------------------------------------------ 清理
    def recover(self) -> None:
        """用例之间不共享状态：无论上一条用例成功还是失败，都回到默认会话。

        这就是 teardown 必须永远执行（always）的原因——一条用例挂掉
        不能把后面 300 条全部带红。
        """
        try:
            self._exchange(bytes([0x10, 0x01]))
        except Exception as exc:                       # noqa: BLE001 - 清理失败不能影响主流程
            self.bus.note("恢复到默认会话失败（忽略）：{}".format(exc))
