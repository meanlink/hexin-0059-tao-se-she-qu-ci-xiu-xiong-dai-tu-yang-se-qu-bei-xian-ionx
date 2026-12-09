# 蔷薇领线连发 · 三色整克逐袋对账

库房照蔷薇领线单连发 30 袋，每袋定重 36 克，三色按整克称、合重 36 克；每发一袋
即对账，班内各色累计实扣与按单上占比应领的量相差不超过 1 克，并满足幂等重试、
并发安全与 p95 延迟要求。本子包独立于 Postgres/Redis，仅用标准库 + FastAPI，
存储为本地 SQLite（WAL），可单独启动与测试。

## 题面要求与实现对应

| 要求 | 实现 | 验证 |
| --- | --- | --- |
| 连发 30 袋、每袋 36 克、三色整克 | `alloc.choose_bag` 整数缩放枚举，候选恒为和 36 的非负整数三元组 | `tests/rose/test_alloc.py` |
| 不再“多扣 30 克” | 每袋总和恒为 36；旧法各色独立向上取整每袋多扣 1 克、30 袋多 30 克，见 `ceiling_overdraft_per_bag` | `test_no_overdraft_total_weight_is_exact_every_bag` |
| 每袋对账，班内各色累计漂移 ≤1 克 | 选袋以“累计漂移绝对值 ≤1”为硬约束，服务层落库前再断言一次 | `test_cumulative_drift_never_exceeds_one_gram`、服务层对账 |
| 每袋尽量贴近配色 | 在可行解中按「最大绝对漂移 → 漂移平方和 → 单袋贴合度」字典序取最优；与 Fraction 全枚举参考实现逐袋等价 | `test_integer_implementation_matches_fraction_reference` |
| 连续 30 单 p95 ≤ 80ms | 纯整数热路径 + 线程局部连接复用 + 启动预热；实测持久连接 p95 约 10–40ms | `tests/rose/test_performance.py`、`tests/rose/http_check.py` |
| 两人同时提交末两袋 | WAL + `BEGIN IMMEDIATE` 串行化，忙等待重试，唯一 `(shift_id,bag_seq)` 兜底 | `test_concurrent_last_two_bags_are_serialized_without_duplicate` |
| 回信中断后重试不重复扣线 | `idempotency_key` 全局唯一，同键重试回放首单，库存与袋数不变 | `test_idempotent_retry_does_not_debit_twice` |
| 原单查回各色实扣明细 | `rose_order_colors` 逐色留痕，按单号或幂等键查回 | `GET /rose/orders/by-key/{key}` |

## 配比算法

占比以整数权重 `w_i / S`（`S` 为各色分母的最小公倍数）表示。硬约束
`|累计实扣 - 应领| ≤ 1` 两边乘 `S` 后变为纯整数不等式，直接圈定每色克重的整数
上下界（每色至多 3 个取值），再只枚举和为 36 的组合，候选约 27 个而非全量 703 个。
决胜次序全部在整数缩放量上比较，无浮点、无累计误差；`plan_shift` 输出的漂移浮点
仅用于展示。

以占比 1:3:4 为例，单袋在 `[4,14,18]` 与 `[5,13,18]` 间交替，班末累计恰为
135 / 405 / 540 克，总 1080 克、零多扣。

## HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/rose/health` | 健康检查 |
| POST | `/rose/shifts` | 开班：占比、三色名称、袋数、初始库存 |
| GET | `/rose/shifts/{id}` | 班次详情与库存 |
| GET | `/rose/shifts/{id}/reconciliation` | 班内对账汇总 |
| POST | `/rose/shifts/{id}/issues` | 签发一袋，body 含 `idempotency_key` |
| GET | `/rose/orders/{id}` | 按单号查回三色实扣明细 |
| GET | `/rose/orders/by-key/{key}` | 按幂等键查回原单 |

启动：

```sh
cd backend
ROSE_DB_PATH=/tmp/rose.db python -m uvicorn rose.app:app --host 127.0.0.1 --port 19489
```

## 测试与演示

```sh
cd backend
python -I -m pytest -q
python -I tests/rose/http_check.py     # 真实 uvicorn + urllib 端到端
python -I rose/demo.py                 # 场景演示（对账/并发/幂等/查回）
```

> 说明：`python -I` 隔离模式会忽略当前目录与 `PYTHONPATH`，故 `http_check.py`、
> `demo.py` 内部都做了路径引导；pytest 通过 `tests/conftest.py` 注入 `backend` 路径。
