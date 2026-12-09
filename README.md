# 套色 · 社区刺绣胸袋图样色区备线

柿巷刺绣组着手做两组胸袋，之前按图样目测各色应取多少，三格近色占比经常抄反，染线补做期间也容易用光应急线。后端按图样色块和历史取色分型估计线量，保留各颜色的备用下限并记录真实领用变化。示例图样、克数和历史计数为合成演示。

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18488/health
docker compose exec -T backend python -m scripts.seed_demo
```

网关、API、数据库端口为 18488、19488、17988，接口契约在 `/openapi.json`。Nginx、FastAPI、worker、PostgreSQL 和 Redis 各有健康检查。JWT、端口、数据库密码及 seed 开关在 `.env`。

| 角色 | 演示密码 | 操作 |
|---|---|---|
| operator | `operator-hexin-demo` | 登记胸袋批和图样 |
| admin | `admin-hexin-demo` | 登记补线、审核并实扣发袋 |
| viewer | `viewer-hexin-demo` | 查图样、配额、库存和领袋凭证 |

## 模拟取线班

1. 09:00，读取 `POCKET-BLOOM` ，主色蔷薇 18 块、靛色 2 块、本白 4 块。
2. 09:10，登记 `BLOOM-BATCH-059` 的两只胸袋。worker 给出两类后验与各色克数。
3. 09:20，红线尚有 38 g，扣发会低于 25 g 备用，事务拒绝整袋。
4. 09:25，管理员登记补入 140 g，原计划仍可使用。
5. 09:30，独立管理员把三色一次发为 `BAG-BLOOM-59`。查收三色的扣减量与剩余备用。
6. 09:35，发放记录与新库存一并可查，未补足的颜色不会消耗。

模型用 96 条取色计数，通过 Dirichlet–多项式混合及 EM 拟合两支权重、各支浓度参数。每轮优化加权多项式边际似然，保留历史指纹。将图样色块作为新计数更新后验，求混合权重下的预测比例，再以图样块数、单位克数和胸袋数估计备线。发袋采用实时库存、固定加锁顺序和事务扣减。`/motifs/{code}`、`/threads`、`/lining-cards` 分别提供图样、补线、备线及签出。四组迁移记录全部实体。可用 `backend/requirements.txt`、`uvicorn main:app` 和 `python -m core.queue_worker` 本地开发。许可证见 `LICENSE`。
