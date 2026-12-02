# -*- coding: utf-8 -*-
"""失败取证。

自动化跑一千次没人看，出问题那一次必须"抓到现场"：
报文序列、被测对象状态、断言上下文、配置快照，一次性打包给开发。
这是把"测试报了个 bug"变成"开发拿到就能改"的关键一步。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.bus import BusLog
from core.config import ROOT, Config

_SAFE = re.compile(r"[^0-9A-Za-z_.\-\u4e00-\u9fa5]+")


def _safe_name(text: str, limit: int = 80) -> str:
    return _SAFE.sub("_", text)[:limit].strip("_") or "case"


def _relative(path: Path) -> str:
    """取证包里只放相对路径，避免把本机绝对路径（用户名/盘符）带出去。"""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return Path(path).name


class CaseContext:
    def __init__(self, case_id: str, run_id: str, cfg: Config, bus: BusLog) -> None:
        self.case_id = case_id
        self.run_id = run_id
        self.cfg = cfg
        self.bus = bus
        self.cursor = bus.mark()
        self.started = time.time()
        self.status = "unknown"
        self.error: Optional[str] = None
        self.attachments: List[Tuple[str, str]] = []

    def attach(self, title: str, text: str) -> None:
        """用例可以主动补充证据，比如 DTC 快照、电源状态、日志片段。"""
        self.attachments.append((title, text))

    def finalize(self) -> Optional[Path]:
        duration = time.time() - self.started
        if self.status == "passed":
            # 通过的用例不留包，只留一行统计，避免 artifacts 膨胀
            return None

        case_dir = self.cfg.artifacts_dir / self.run_id / _safe_name(self.case_id)
        case_dir.mkdir(parents=True, exist_ok=True)

        frames = self.bus.since(self.cursor)
        (case_dir / "bus.log").write_text(
            BusLog.render(frames) + "\n", encoding="utf-8"
        )

        meta: Dict[str, Any] = {
            "case": self.case_id,
            "status": self.status,
            "duration_s": round(duration, 3),
            "env": self.cfg.env,
            "config": _relative(self.cfg.source),
            "transport": self.cfg.transport,
            "retries": self.cfg.retries,
            "p2_star_timeout_ms": self.cfg.p2_star_timeout_ms,
            "frames": len(frames),
            "error": self.error,
            "attachments": [t for t, _ in self.attachments],
        }
        (case_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        if self.attachments:
            adir = case_dir / "attachments"
            adir.mkdir(exist_ok=True)
            for idx, (title, text) in enumerate(self.attachments, start=1):
                (adir / "{:02d}_{}.txt".format(idx, _safe_name(title, 40))).write_text(
                    text, encoding="utf-8"
                )
        return case_dir
