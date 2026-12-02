# -*- coding: utf-8 -*-
"""用例数据加载（YAML 数据驱动）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def as_int(value: Any) -> int:
    """把 0x31 / 49 / "0x31" / "49" 统一成 int。

    YAML 里 0x31 会被解析成十进制 49，人写用例时又习惯写十六进制，
    这里做一次归一，免得每个用例自己处理。
    """
    if isinstance(value, int):
        return value
    return int(str(value), 0)


def load_cases(name: str) -> List[Dict[str, Any]]:
    path = DATA_DIR / "{}.yaml".format(name)
    if not path.exists():
        raise FileNotFoundError("找不到用例数据：{}".format(path))
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("cases", [])
