# wangxu-0005 绳时 · 流动攀岩墙绳套洗检到量

东湾青训巡演组带两张洗检工位随攀岩墙转场。团队用纸质日账统计当天回收到洗间的外护套件数，再由排班员按筐分到两张工位。休息日和零到量常被写成同一个数字，缺页会被当作无人来，工位最后十几分钟却可能放不下一整筐。洗间装满即停收，当日实收只是需求的下限。系统把这些约束放进同一份洗检水班排程。记录只计算清洗工作量和预约容量。

## 运行

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://127.0.0.1:18424/health
curl -fsS http://127.0.0.1:18424/openapi.json
```

网关在本地 `18424`，直连 FastAPI 端口为 `19424`，PostgreSQL 端口为 `17924`。Nginx 转发 JSON 请求，FastAPI 维护日历、日账和预约，Python worker 计算需求，PostgreSQL 持久化原始数据及任务，Redis 用于服务心跳。数据库和 Redis 分别挂持久卷。

`.env.example` 包含 `GATEWAY_PORT`、`BACKEND_PORT`、`DB_PORT`、`DB_PASSWORD`、`JWT_SECRET` 和 `SEED_DEMO`。首次建号可通过 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD` 设置密码。修改代码后可运行 `docker compose up -d --build --wait backend worker gateway`，停止服务用 `docker compose down`。依赖和迁移位于 `backend/requirements.txt` 与 `backend/migrations/`，领域代码在 `backend/domain/`。源代码按 MIT 许可提供。

| 账号 | 演示密码 | 职责 |
|---|---|---|
| `operator` | `operator-wangxu-demo` | 登当天日历、到量与停收签署，提交预测，填写工位份额 |
| `admin` | `admin-wangxu-demo` | 配工位，确认配额，查审计 |
| `viewer` | `viewer-wangxu-demo` | 查场次、日账、预测、工位和配额 |

向 `POST /auth/login` 提交 JSON 字段 `username` 与 `password`，后续请求使用 `Authorization: Bearer <access_token>`。角色枚举见 `001_core.sql`、`core/access.py` 与领域路由。计划状态见 `030_station_quotas.sql` 与 `bookings.py`，开放与关闭规则见 `010_tour_calendar.sql`、`contracts.py`、`demand_series.py`，实收与停收签署见 `040_intake_signoff.sql`、`calendars.py`、`holt.py`。

## 11 月 17 日排班

1. 15:10 在 `GET /stops` 选择慈溪东港青少年体育节场次 `CX-HARBOR-NOV`。
2. 15:15 查 `GET /stops/{id}/wash-days`，看到 11 月 1 日实收 0 件、4 日因转场关闭、8 日未登记、11 日开放但未填件数、10 日与 17 日已签停收。
3. 15:30 按纸质账补 8 日开放与实收 37 件并签停收、11 日 35 件并签未停收。日期从场次首日连续到目标日之前。计划关闭与实测 0 件分别登记，实收与停收状态签齐才入样。
4. 15:40 向 `POST /stops/{id}/estimates` 提交 11 月 18 日，异步任务产生 43.55 件预测和 4 件预留，整数预约量为 48 件。
5. 15:50 根据 `GET /stops/{id}/stations` 查看蓝工位可洗 32 件、绿工位可洗 36 件。通过 `POST /quota-plans` 开计划，给蓝工位预约 24 件、绿工位预约 24 件。
6. 16:00 查 `GET /estimates/{id}/sources`，确认估量用了 15 天已签日账；预留的三次补算分别只用 13 日、14 日、16 日零点前已签的账，8 日与 11 日的补签 17 日下午才入账，不在其内。
7. 16:20 班长确认。次日收洗 47 件时登记真实件数，已确认的配额保留原值供班后对账。

## 预测和容量

模型按签齐的营业日推进 Holt 水平和阻尼趋势。日账实收和停收状态签齐才入样；停收日的实收只作下限拟合，正常日取确数。每天先预测下一开放日，再用当日有效到量更新水平与趋势。算预留时，给最近三个正常开洗日各补算一次预测，每次只用该日零点（UTC）前已签的往日账，三天误差的最大正向误差向上取整作为件数预留。任一补算因零点前已签账不足 7 天而算不出时，估量照报但不产生预留，该估量开不了配额，该目标日可另接单重算。计划需要的件数等于预测向上取整加预留。每个工位只允许完整的运行批次，容量为 `floor(班次可用分钟 / 每筐分钟) × 每筐件数`，预约的预占分钟按整筐向上取整。

历史卡采用确定性演示数据，两个明确关闭日不进入序列，实测零计入序列。缺日、缺到量和已统计的目标日拒绝新建预测；开放日缺停收签署不入样。接单时的拟合快照随任务持久化，晚到的补签不改写已接单的估量。配额总数要覆盖 48 件且不得超过工位能力，确认后保留只读结论。`GET /estimates/{id}/sources` 可查估量与每次预留补算各用了哪天的账。
