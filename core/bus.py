# -*- coding: utf-8 -*-
"""总线日志。

框架里所有收发都会经过这里，失败时它是最重要的取证材料：
开发拿到一份带时间戳的报文序列，可以直接判断是 T-Box 没发、发了但没响应、
还是响应了但内容不对——不用再找测试复现一遍。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import List


@dataclass
class Frame:
    ts: float          # 相对日志起点的秒数
    direction: str     # TX / RX / NOTE
    payload: str       # 十六进制字符串
    note: str = ""

    def line(self) -> str:
        return "{:>8.3f}  {:<4} {:<34} {}".format(
            self.ts, self.direction, self.payload, self.note
        )


class BusLog:
    """会话级报文记录器。用例失败时按 test 切片导出。"""

    def __init__(self) -> None:
        self._frames: List[Frame] = []
        self._t0 = time.time()

    # ---- 记录 ----
    def add(self, direction: str, payload, note: str = "") -> None:
        if isinstance(payload, (bytes, bytearray)):
            payload = payload.hex(" ").upper()
        self._frames.append(
            Frame(ts=time.time() - self._t0, direction=direction,
                  payload=str(payload), note=note)
        )

    def note(self, text: str) -> None:
        self.add("NOTE", text)

    # ---- 切片 ----
    def mark(self) -> int:
        """记录当前位置，返回游标。"""
        return len(self._frames)

    def since(self, cursor: int) -> List[Frame]:
        return self._frames[cursor:]

    # ---- 导出 ----
    @staticmethod
    def render(frames: List[Frame]) -> str:
        head = "{:>8}  {:<4} {:<34} {}".format("TIME(s)", "DIR", "PAYLOAD", "NOTE")
        body = "\n".join(f.line() for f in frames)
        return head + "\n" + "-" * 96 + "\n" + body

    def dump(self, path: Path, cursor: int = 0) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.render(self.since(cursor)), encoding="utf-8")
        return path
