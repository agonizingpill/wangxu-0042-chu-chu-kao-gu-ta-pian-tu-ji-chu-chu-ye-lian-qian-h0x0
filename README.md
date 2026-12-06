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
│   │   ├── joint_page.py          生成并会签拓片出处页
│   │   ├── tasks.py               为 worker 注册本项目的异步任务
│   │   └── seed.py                准备业务演示数据
│   ├── migrations/                按编号执行的 PostgreSQL 迁移，覆盖出土印记、拓片特征及联签来源
│   │   └── 001_core.sql           创建账号、审计事件和任务队列表
│   └── scripts/                   演示环境初始化命令
│       └── seed_demo.py           初始化演示账号并导入业务样例
├── gateway/                       Nginx 网关配置
│   └── default.conf               转发 HTTP 请求到 API，并限制登录频率
├── .env.example                   本地启动所需的环境变量示例
└── docker-compose.yml             编排网关、API、worker、PostgreSQL 与 Redis
```
