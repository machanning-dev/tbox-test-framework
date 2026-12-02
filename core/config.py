# -*- coding: utf-8 -*-
"""配置加载。

设计原则：**配置与代码分离**。切换台架 / 实车 / 纯软件 Mock，只换一个 yaml，
不改一行用例代码——这是框架能在多个项目间复用的前提。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"


@dataclass
class Config:
    env: str
    source: Path
    transport: str = "mock"
    request_timeout_ms: int = 1000
    p2_timeout_ms: int = 50
    p2_star_timeout_ms: int = 5000
    p2_star_poll_ms: int = 20
    retries: int = 2
    retry_backoff_ms: int = 50
    response_delay_ms: int = 2
    pending_delay_ms: int = 120
    artifacts_dir: Path = ROOT / "artifacts"
    faults: List[Dict[str, Any]] = field(default_factory=list)
    raw: Dict[str, Any] = field(default_factory=dict)


def _merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(env: str = "mock", config_dir: Optional[Path] = None) -> Config:
    config_dir = Path(config_dir) if config_dir else CONFIG_DIR
    base_path = config_dir / "default.yaml"
    env_path = config_dir / "{}.yaml".format(env)
    if not env_path.exists():
        raise FileNotFoundError(
            "找不到环境配置 {}，可用的有：{}".format(
                env_path, ", ".join(p.stem for p in config_dir.glob("*.yaml"))
            )
        )

    data: Dict[str, Any] = {}
    if base_path.exists():
        data = yaml.safe_load(base_path.read_text(encoding="utf-8")) or {}
    data = _merge(data, yaml.safe_load(env_path.read_text(encoding="utf-8")) or {})

    transport = data.get("transport", {})
    mock = data.get("mock", {})
    evidence = data.get("evidence", {})

    artifacts = Path(evidence.get("dir", "artifacts"))
    if not artifacts.is_absolute():
        artifacts = ROOT / artifacts

    return Config(
        env=env,
        source=env_path,
        transport=transport.get("type", "mock"),
        request_timeout_ms=int(transport.get("request_timeout_ms", 1000)),
        p2_timeout_ms=int(transport.get("p2_timeout_ms", 50)),
        p2_star_timeout_ms=int(transport.get("p2_star_timeout_ms", 5000)),
        p2_star_poll_ms=int(transport.get("p2_star_poll_ms", 20)),
        retries=int(transport.get("retries", 2)),
        retry_backoff_ms=int(transport.get("retry_backoff_ms", 50)),
        response_delay_ms=int(mock.get("response_delay_ms", 2)),
        pending_delay_ms=int(mock.get("pending_delay_ms", 120)),
        artifacts_dir=artifacts,
        faults=list(mock.get("faults") or []),
        raw=data,
    )
