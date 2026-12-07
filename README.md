# 出处 · 考古拓片图记出处页联签

北岸档案站和页岩博物馆共同整理带印记的合成拓片。现场保全员原先见到图样才反查出土方格，拓片柜号和原印记封条分在两个表里，收录方也难核对来源签章。本项目针对已登记的出土资料做图记判别和出处页联签。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18621/health
```

网关 18621、API 19621、数据库 18121。查看 `GET /openapi.json`，用 `POST /auth/login` 换取 Bearer token。管理员 `admin/admin-wangxu-demo` 登馆际来源、出土地格和标签库，接收端会签。值班员 `operator/operator-wangxu-demo` 登交接、拓片、挂保全凭据并作来源签。只读 `viewer/viewer-wangxu-demo` 查两地封页与判别。

1. 08:50 北岸发掘 `SITE-N12/GRID-C7` 登记原件 `STAMP-N7` 与封签 `SEAL-N7`。
2. 09:10 北岸档案提交同格同原件的柜交接 `GO-N7`。若把南岭印记或错误封签带入，登记会拒绝。
3. 记录拓片 `PHOTO-N7` 摘要及 13 笔画、0.84 圆度、6.3 mm 间距、1 分叉，派 worker 评级。
4. LDA 以本发掘的 24 份示例项目进行三类区分。当前图记以两维判别坐标归到环形类。结果与原件已登记类不相容则拒签。
5. 把拓片挂到实际方格交接凭据。若暂无交接可以留判别结果，但不能进入联签。
6. 来源馆先签，接收馆再按自己的角色与凭据签入出处页。签出后原件封条、交接编号、分类输入摘要和两馆身份可核读。

分类输入来自归档描述符，拓片图像仍在外部证据柜。模型提供匹配情况，签发要求地格、保全和两馆分别核查均成立。5 服务是 Python 3.11/FastAPI、PostgreSQL、Redis、worker、Nginx。业务在 `backend/domain`，数据定义在 `backend/migrations`，种子用 `backend/scripts/seed_demo.py`。角色见 `001_core.sql`，类别见 `excavation_registry.py`、`010_excavation_seals.sql` 与 `020_rubbing_descriptors.sql`，联签角色见 `030_joint_provenance.sql` 及 `joint_routes.py`。本地安装依赖并配置数据库、Redis、JWT，在 `backend` 运行 `uvicorn main:app` 及 `python -m core.queue_worker`。许可证见 [LICENSE](LICENSE)。

## 巡展借图记与留馆重判

巡展借单以本发掘的 `known_mark_descriptors` 参考图记为标的：借单只写件数，系统按每枚图记的展陈价值 `exhibition_value`（`POST /descriptors` 可带，缺省 0；种子按类别与序号赋确定值）在「每个印记类别借出后留馆不少于五枚」的硬约束下，按价值降序圈选备选并逐枚标价（同值按图记编号稳定排序）。约束内凑不齐件数时整单 409 不发、不落借项（借足才发）。两馆借单在站点级事务咨询锁内串行规划落账，`loan_items` 上的部分唯一索引 `loan_items_active_ref_uidx` 保证同一枚图记同一时刻只借给一家。

借单发出后，用**当时留馆**的图记重新拟合 LDA，重判全部待签（`review`/`classifying`）拓片；过不了原联签门槛（预测类别与原件登记类相容且置信度 ≥ 0.65）的写入 `signing_holds`，`POST /rubbings/{code}/source-signature` 与 `/provenance` 随即以 409 暂停联签。借前的 `provenance_predictions` 判分只是历史证据，晚到的借前判分记录（如延迟完成的 worker 任务）也不能解除停签。`POST /loan-orders/{code}/return` 归还整单后，按归还时在馆图记（其他未还借单占用的图记仍剔除）重判仍在停签的拓片，通过者写入 `lifted_at` 并恢复联签，仍不过者继续等待。

借单接口同时挂载 `/loan-orders`、`/loans` 与 `/tour-loans` 三套同义前缀；写操作要求 `operator`/`admin`，查询对任意已登录角色（含 `viewer`）开放：

- `POST /loan-orders`：提交借单，体如 `{"code":"LOAN-1","site":"SITE-N12","borrower":"巡展组委会","count":3}`。件数别名 `quantity/item_count/pieces/件数`，机构别名 `institution/museum`；可选 `group_counts` 分类配额，或 `selected_refs/items/candidates` 直接圈定名单（编号或 `{"ref":...}`）。201 返回完整借单报告。
- `POST /loan-orders/plan`：只圈选不发单，返回备选榜单、展陈价值标注与 `feasible`。
- `GET /loan-orders`（可按 `site/status` 过滤）与 `GET /loan-orders/{code}`：报告含 `borrowed_refs`（借走哪几枚）、`waiting_rubbings`（哪些拓片得等及原因/门槛/摘要）、`rationale` 与 `explanation`（为何这么选）、`retained_counts`（各类留馆数）、`selection` 与 `rejudgements`。
- `GET /loan-orders/{code}/items|waiting|report`：借项、等待拓片与完整报告子资源。
- `POST /loan-orders/{code}/return`：归还并按当时在馆图记再判，`return_summary` 给出 `lifted_rubbings` 与 `still_waiting_rubbings`；重复归还 409。
- `POST /loan-orders/{code}/rejudge` 与 `POST /rubbings/{code}/rejudge`：不改变借项，按当前在馆图记手动重判并 reconcile 停签台账。
- `GET /signing-holds?site=&active_only=` 与 `GET /rubbings?site=&waiting=`：停签台账与拓片停签状态。

表结构见 `migrations/040_tour_loans.sql`，选件/重判/归还逻辑在 `domain/loan_book.py`，路由在 `domain/loan_routes.py`，停签闸门接入 `joint_page.requirements`。

## 目录结构

```text
├── backend/                       FastAPI 应用、业务处理和后台任务
│   ├── main.py                    应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile                 构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt           Python 依赖清单
│   ├── core/                      运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py              读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py         登录和身份查询接口
│   │   ├── jobs.py                后台任务入队与状态查询
│   │   └── queue_worker.py        从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                    出土地格、实物拓片、图记判别与出处页联签
│   │   ├── routes.py              业务 API 的路由入口
│   │   ├── rubbing_catalog.py     登记拓片及对应实物编号
│   │   ├── lda_projection.py      以线性判别分析投影图记特征
│   │   ├── projection_service.py  使用图记库生成拓片候选
│   │   ├── loan_book.py           巡展借单选件、留馆重判、停签与归还闭环
│   │   ├── loan_routes.py         借单/归还/重判/停签查询接口（含 /loans、/tour-loans 别名）
│   │   ├── joint_page.py          生成并会签拓片出处页（含借单停签闸门）
│   │   ├── tasks.py               为 worker 注册本项目的异步任务
│   │   └── seed.py                准备业务演示数据
│   ├── migrations/                按编号执行的 PostgreSQL 迁移，覆盖出土印记、拓片特征、联签来源与巡展借单
│   │   └── 001_core.sql           创建账号、审计事件和任务队列表
│   └── scripts/                   演示环境初始化命令
│       └── seed_demo.py           初始化演示账号并导入业务样例
├── gateway/                       Nginx 网关配置
│   └── default.conf               转发 HTTP 请求到 API，并限制登录频率
├── .env.example                   本地启动所需的环境变量示例
└── docker-compose.yml             编排网关、API、worker、PostgreSQL 与 Redis
```
