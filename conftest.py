# -*- coding: utf-8 -*-
"""pytest 装配层：把配置、传输、关键字、取证串起来。

分层顺序很重要：
    配置(--env) → 台架预检(session) → 传输 → UDS 关键字 → 用例
任何一层出问题，都会在最靠近问题的那层报错，而不是最后在断言里表现成"功能不对"。
"""
from __future__ import annotations

import time

import pytest

from core.bus import BusLog
from core.config import load_config
from core.driver.base import Transport
from core.driver.canoe_driver import CanoeTransport
from core.driver.mock_driver import MockTransport
from core.evidence import CaseContext
from core.keywords.uds import UdsClient


# ---------------------------------------------------------------- 命令行参数
def pytest_addoption(parser):
    parser.addoption(
        "--env",
        action="store",
        default="mock",
        help="运行环境，对应 config/<env>.yaml（默认 mock）",
    )


def pytest_configure(config):
    cfg = load_config(config.getoption("--env"))
    run_id = time.strftime("%Y%m%d_%H%M%S")
    (cfg.artifacts_dir / run_id).mkdir(parents=True, exist_ok=True)
    config._tbox_cfg = cfg
    config._tbox_run_id = run_id


# ---------------------------------------------------------------- 失败取证钩子
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    setattr(item, "rep_" + report.when, report)


# ---------------------------------------------------------------- fixtures
@pytest.fixture(scope="session")
def cfg(pytestconfig):
    return pytestconfig._tbox_cfg


@pytest.fixture(scope="session")
def run_id(pytestconfig):
    return pytestconfig._tbox_run_id


@pytest.fixture(scope="session")
def bus():
    return BusLog()


def _build_transport(cfg, bus) -> Transport:
    if cfg.transport == "mock":
        return MockTransport(cfg, bus)
    if cfg.transport == "canoe":
        return CanoeTransport(cfg, bus)
    raise ValueError("未知传输类型：{}".format(cfg.transport))


@pytest.fixture(scope="session")
def transport(cfg, bus):
    """会话级：整个 run 只建一次通道，避免每条用例重连（真实台架重连要几十秒）。"""
    trans = _build_transport(cfg, bus)
    trans.open()
    if not trans.health_check():
        pytest.exit("台架预检失败：通道不可用或 DUT 未上电", returncode=3)
    yield trans
    trans.close()


@pytest.fixture
def uds(transport, cfg, bus):
    """用例级：用例结束后无条件恢复到默认会话，保证用例之间互不污染。"""
    client = UdsClient(transport, cfg, bus)
    yield client
    client.recover()


def _short_error(report) -> str:
    """只取异常摘要（一行），不要把整段源码 traceback 塞进 meta.json。"""
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is not None:
        return crash.message
    return str(report.longrepr)[-2000:]


@pytest.fixture(autouse=True)
def case_ctx(request, cfg, bus, run_id):
    """自动取证：失败时把报文序列 + 上下文写到 artifacts/<run>/<case>/。"""
    ctx = CaseContext(request.node.nodeid, run_id, cfg, bus)
    yield ctx
    report = getattr(request.node, "rep_call", None)
    if report is not None and report.failed:
        ctx.status = "failed"
        ctx.error = _short_error(report)
    else:
        ctx.status = "passed"
    ctx.finalize()


# ---------------------------------------------------------------- 终端提示
def pytest_terminal_summary(terminalreporter, exitstatus, config):
    cfg = config._tbox_cfg
    run_dir = cfg.artifacts_dir / config._tbox_run_id
    failed = len(terminalreporter.stats.get("failed", []))
    if failed:
        terminalreporter.write_sep("-", "失败取证")
        terminalreporter.write_line("已保存到：{}".format(run_dir))
        terminalreporter.write_line("每条用例包含 bus.log / meta.json / attachments")
