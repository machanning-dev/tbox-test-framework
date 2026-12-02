# T-Box UDS 自动化测试框架

> 面向 T-Box / 车联网终端的 UDS 诊断自动化测试框架：**分层可替换 · 数据驱动 · 失败可取证**。
> 不需要 CANoe、不需要台架、不需要实车 —— clone 下来一条命令即可运行。

```bash
pip install -r requirements.txt
pytest                 # 16 条用例，全部通过
```

<p align="left">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-blue">
  <img alt="pytest" src="https://img.shields.io/badge/test-pytest-0A9EDC">
  <img alt="deps" src="https://img.shields.io/badge/deps-pytest%20%2B%20pyyaml-brightgreen">
</p>

---

## 1. 为什么要有这个仓库

真实项目里的自动化框架往往绑定特定台架、特定 DBC、特定 CI，人一走知识就散了，换个人接手要读一周代码。

这个仓库把「一个可维护的测试框架」压缩成 26 个文件、1100 行左右，把三件事讲清楚：

1. **怎么分层**，才能换环境不改用例；
2. **怎么处理异常**，才能让失败率可信；
3. **怎么取证**，才能让一个失败直接变成可修复的缺陷。

它的定位是**可运行的说明书**，不是生产框架。生产环境的刷写、DoIP、CAN-TP 分帧这些没有搬进来，见文末「局限」。

## 2. 快速开始

```bash
git clone <this-repo> && cd tbox-uds-framework

python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest                              # 主流程：全绿
pytest demo --env mock_fault        # 故障注入：红一条，并生成取证包
pytest -k read_did -v               # 只看数据驱动的 DID 用例
```

第二个命令是重点 —— 它演示了框架在 **DUT 不响应**时的完整行为：
重试 → 判定为通信异常 → 抓取报文现场 → 落到 `artifacts/`。

实际运行结果（Windows + Python 3.9.9 + pytest 8.4.2）：

```
============================= test session starts =============================
platform win32 -- Python 3.9.9, pytest-8.4.2, pluggy-1.6.0
configfile: pytest.ini
testpaths: cases
collected 16 items

cases\test_dtc.py ..                                                     [ 12%]
cases\test_negative_response.py ....                                     [ 37%]
cases\test_read_did.py ...                                               [ 56%]
cases\test_response_pending.py .                                         [ 62%]
cases\test_security_access.py ...                                        [ 81%]
cases\test_session_control.py ...                                        [100%]

============================= 16 passed in 0.82s ===============================
```

## 3. 架构

```
用例层    cases/test_*.py          只写业务断言，不碰报文细节
   │
数据层    data/*.yaml              用例数据，改数据不改代码
   │
关键字层  core/keywords/uds.py     read_did / set_session / security_access
   │
驱动层    core/driver/*.py         mock / canoe / pcan —— 同一接口，可替换
   │
设备层    虚拟 T-Box / CANoe 台架 / 实车
```

旁路能力（框架真正的价值所在）：配置中心、报文日志、失败取证、CI 集成。

一次请求的完整生命周期：

```
uds.read_did(0xF190)
  └─ _exchange()
       ├─ 传输重试    仅对 TransportError，最多 2 次，指数退避
       ├─ 0x78 等待   收到 ResponsePending 继续等，总时长不超过 P2*
       └─ 协议校验    SID 回显 / 负响应分类 / 长度检查
```

## 4. 四个设计决策

### 4.1 驱动层可替换：`Transport` 只定义三个方法

```python
class Transport(ABC):
    def health_check(self) -> bool: ...          # 台架预检
    def request(self, payload: bytes) -> bytes: ...   # 发一帧等响应
    def poll(self, timeout_ms: int) -> Optional[bytes]: ...  # 等 0x78 之后的最终响应
```

`MockTransport` 和 `CanoeTransport` 是同一接口的两个实现。**换台架只改 `config/*.yaml` 的 `transport.type`，用例一行不动。**

这也是 Mock 有意义的根本原因：它替换的只是最底层的设备，上面三层与真实环境完全一致。

### 4.2 数据与用例分离

```yaml
- id: read_serial_in_extended
  description: 扩展会话读取 ECU 序列号
  did: 0xF18C
  session: extended
  expect_ascii: SN20240001
```

```python
@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_read_did(uds, case):
    if case.get("session") == "extended":
        uds.set_session(0x03)
    assert uds.read_did(as_int(case["did"])).decode() == case["expect_ascii"]
```

新增一个 DID 校验 = 加 5 行 yaml。**用例的可维护权交给业务同事，回归集才能规模化。**

### 4.3 异常必须分成四类，不能都叫「失败」

| 异常类型 | 触发场景 | 框架里的类 | 该找谁 |
|---|---|---|---|
| 环境异常 | 通道被占用、DUT 未上电 | `TransportError`（`health_check` 拦截） | 台架 / 实验室 |
| 通信异常 | 无响应、超时、丢帧 | `TransportError` | 台架 / 线束 / T-Box 底层 |
| 产品行为 | 返回了非预期的 NRC | `NegativeResponse` | 产品开发 |
| 数据不符 | 响应内容错、长度错 | `AssertionError` / `ProtocolError` | 产品开发 |
| 脚本错误 | 解析失败、断言写错 | 运行期异常（不入业务统计） | 测试自己 |

**这个分类直接决定"缺陷有效率"。** 把环境问题当产品缺陷提，开发会失去对测试的信任；把产品缺陷当偶发重试掉，缺陷就漏到用户手上。

### 4.4 失败才取证，通过不落盘

```
artifacts/20261128_103000/test_read_did.py__read_vin/
├── bus.log        # 带时间戳的完整收发序列
├── meta.json      # 环境、配置快照、耗时、异常摘要
└── attachments/   # 用例主动补充的 DUT 状态、DTC 快照
```

通过的用例只留一行统计，失败才沉淀现场 —— 否则 artifacts 一天就涨到几个 G。

## 5. 异常处理：三个必须做对的点

### 5.1 只重试传输异常，绝不重试断言

```python
for attempt in range(1, self.cfg.retries + 2):
    try:
        return self.transport.request(payload)
    except TransportError:          # 只捕获通信异常
        ...
```

重试断言失败，会把**稳定复现的真实缺陷**掩盖成「偶发」，这是自动化里最危险的一种好心。

### 5.2 0x78 不是失败

```python
while resp[0] == 0x7F and resp[2] == 0x78:
    if remaining_ms <= 0:
        raise ProtocolError("P2* 超时")     # 这才是真超时
    final = self.transport.poll(...)         # 继续等最终响应
```

ECU 回 `7F 22 78` 的意思是「收到了，还在算」。直接判失败，会把正常的耗时服务误报成缺陷 —— 这是新手最常踩的坑。

### 5.3 用例之间不共享状态

`uds` fixture 的 teardown **无条件**执行 `recover()`，把 ECU 拉回默认会话：

```python
@pytest.fixture
def uds(transport, cfg, bus):
    client = UdsClient(transport, cfg, bus)
    yield client
    client.recover()      # 失败也执行，一条挂了不能带红后面 300 条
```

## 6. 失败取证长什么样

`pytest demo --env mock_fault` 的真实输出（见 [docs/sample-evidence](docs/sample-evidence)）：

```
 TIME(s)  DIR  PAYLOAD                            NOTE
------------------------------------------------------------------------------------------------
   0.000  TX   22 F1 90
   0.201  NOTE 第 1/3 次请求失败：DUT 在 200ms 内无响应 (mock 注入 drop)
   0.265  TX   22 F1 90
   0.472  NOTE 第 2/3 次请求失败：DUT 在 200ms 内无响应 (mock 注入 drop)
   0.536  TX   22 F1 90
   0.744  NOTE 第 3/3 次请求失败：DUT 在 200ms 内无响应 (mock 注入 drop)
   0.776  TX   10 01
   0.792  RX   50 01 00 32 01 F4
```

最后两帧是 teardown：用例已经红了，框架仍然执行了「恢复到默认会话」，
所以下一条用例不会继承这条的脏状态。

```json
{
  "case": "demo/test_fault_evidence.py::test_vin_read_under_fault",
  "status": "failed",
  "duration_s": 0.792,
  "env": "mock_fault",
  "config": "config/mock_fault.yaml",
  "retries": 2,
  "p2_star_timeout_ms": 5000,
  "frames": 8,
  "error": "core.driver.base.TransportError: 0x22 重试 2 次仍无响应：DUT 在 200ms 内无响应 (mock 注入 drop)"
}
```

开发拿到这一份，不用问测试就能判断：**请求发出去了，DUT 三次都没回，是通信链路或 T-Box 侧的问题，不是测试脚本的问题。**

## 7. 接入真实台架

三步，用例零改动：

1. 实现 `Transport` 子类 —— 用 CANoe COM（`win32com`）或 `python-can` + `udsoncan`，参考 [core/driver/canoe_driver.py](core/driver/canoe_driver.py) 的骨架；
2. 新增 `config/canoe.yaml`，把 `transport.type` 改成 `canoe`，填通道号、波特率、DBC 路径；
3. `pytest --env canoe`。

## 8. 扩展一条新用例

```bash
# 1) 加数据（可选）
vim data/read_did.yaml
# 2) 加断言（如果需要新关键字，先加到 core/keywords/uds.py）
vim cases/test_read_did.py
# 3) 跑
pytest -k 新用例id -v
```

## 9. 局限（写清楚比藏着好）

- Mock 不模拟真实总线时序、网络管理报文与 CAN-TP 分帧，**不能替代台架做时序类验证**；
- 刷写（0x34/0x36/0x37）、DoIP、CAN FD 未纳入，只保留接口位置；
- 0x78 用 `poll` 简化实现，真实环境应从响应队列等待，逻辑等价；
- 未接 Allure / Jenkins，CI 只输出 junitxml 与取证包。

这些正是下一步要补的 —— 也是真实项目里工作量最大的部分。

## 10. 说明

本仓库是**个人复现项目**：基于公开的 ISO 14229（UDS）、ISO 15765（CAN-TP）协议文档与通用工程实践编写，
硬件部分以软件 Mock 替代，**不包含任何公司的真实代码、DBC 文件或测试数据**。

写它的目的只有一个：把「分层、异常、取证」这三件很难用嘴讲清楚的事，变成可以直接跑、可以读代码的东西。
