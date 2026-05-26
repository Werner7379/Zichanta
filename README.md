# 资产塔 — 个人净资产控制塔

个人财富的单一数据源（Single Source of Truth），汇总所有资产来源，以 EUR 为基准货币，同时展示 CNY 等值。

## 功能概览

- **总净资产**：EUR 基准 + CNY 等值换算
- **资产分解**：按来源（德意志银行、PayPal、Trade Republic、工商银行、支付宝、微信等）展示占比
- **历史趋势**：净资产快照图表
- **多数据源同步**：PSD2、PayPal API、投资组合重建引擎、手动录入 / CSV 导入
- **汇率引擎**：ECB 官方汇率，自动换算

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | FastAPI (Python 3.12) |
| 前端 | Next.js 15 (TypeScript) |
| 数据库 | PostgreSQL 16 |
| 部署 | Docker Compose |

## 快速启动

### 1. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 API 密钥（PSD2、PayPal 等）
```

### 2. Docker Compose 启动（推荐）

```bash
docker compose up -d
```

- 前端：http://localhost:3000
- 后端 API：http://localhost:8000
- API 文档：http://localhost:8000/docs

### 3. 本地开发

**后端：**

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**前端：**

```bash
cd frontend
npm install
npm run dev
```

**数据库：**

```bash
docker compose up -d db
```

## 项目结构

```
资产塔/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口
│   │   ├── config.py            # 环境配置
│   │   ├── models/              # SQLAlchemy 模型
│   │   ├── schemas/             # Pydantic 模式
│   │   ├── services/            # 核心业务逻辑
│   │   │   ├── fx_service.py        # 汇率引擎 (ECB)
│   │   │   ├── asset_service.py     # 资产归一化
│   │   │   ├── portfolio_service.py # 投资组合重建
│   │   │   ├── net_worth_service.py # 净资产计算
│   │   │   └── sync_service.py      # 同步调度
│   │   ├── integrations/        # 数据源集成
│   │   │   ├── psd2_deutsche_bank.py
│   │   │   ├── paypal.py
│   │   │   ├── trade_republic.py
│   │   │   └── manual_sources.py
│   │   └── api/routes/          # REST API 路由
│   └── alembic/                 # 数据库迁移
├── frontend/
│   └── src/
│       ├── app/                 # Next.js 页面
│       ├── components/          # UI 组件（中文界面）
│       └── lib/                 # API 客户端 & 类型
└── docker-compose.yml
```

## 数据源配置

### 自动来源

| 来源 | 配置项 | 说明 |
|------|--------|------|
| Deutsche Bank | `FINAPI_CLIENT_ID/SECRET` | 通过 [FinAPI](https://www.finapi.io) 聚合，Web Form 授权（推荐） |
| PayPal | `PAYPAL_CLIENT_ID/SECRET` | REST API 客户端凭证 |

#### FinAPI 连接德意志银行（3 步）

1. 在 [finapi.io](https://www.finapi.io) 注册，获取 Sandbox 的 **Client ID** 和 **Client Secret**
2. 写入 `backend/.env`：
   ```env
   FINAPI_CLIENT_ID=你的Client_ID
   FINAPI_CLIENT_SECRET=你的Client_Secret
   ```
3. 重启后端 → 仪表盘点击德意志银行旁的 **链接图标** → 在 finAPI 页面登录德银 → 回来点同步

沙箱可先连 **finAPI Test Bank**（用户名/密码均为 `demo`）测试流程；正式环境再选 Deutsche Bank。

### 半自动来源

| 来源 | 方式 |
|------|------|
| Trade Republic 现金 | PSD2（如可用） |
| Trade Republic 持仓 | 交易历史重建 + 市场价格 API |
| 手动覆盖 | `POST /api/v1/portfolio/override` |

### 手动来源（自定义类目）

不再限制为工商银行/支付宝/微信等固定选项。你可以：

1. 点击「管理自定义类目」创建任意类目（如「工商银行」「支付宝」「房产」「现金」）
2. 在类目下添加资产并随时更新数值
3. 同名资产再次保存会自动更新（不会重复）

CSV 批量导入格式：

```csv
category,name,value,currency,asset_type,note
工商银行,储蓄卡,50000,CNY,cash,
支付宝,余额,3200,CNY,cash,
房产,上海公寓,2000000,CNY,real_estate,
```

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/v1/dashboard` | 完整仪表盘数据 |
| POST | `/api/v1/sync/all` | 同步所有来源 + 创建快照 |
| POST | `/api/v1/sync/{source}` | 同步单个来源 |
| POST | `/api/v1/categories` | 创建自定义类目 |
| POST | `/api/v1/categories/{id}/assets` | 录入/更新类目下资产 |
| PUT | `/api/v1/assets/manual/{id}` | 更新已有手动资产 |
| POST | `/api/v1/assets/import-csv` | CSV 批量导入 |
| POST | `/api/v1/portfolio/transactions` | 添加交易记录 |
| POST | `/api/v1/portfolio/override` | 设置投资组合手动覆盖 |

## 扩展性

架构预留了以下扩展点：

- **新资产类型**：在 `AssetType` 枚举中添加（crypto、real_estate 等已预留）
- **新数据源**：继承 `BaseIntegration` 并实现 `fetch_assets()` / `sync()`
- **新汇率源**：在 `FxService` 中添加备用 provider

## 许可证

私有项目，仅供个人使用。
