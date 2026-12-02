# Senbo 每日复盘看板

零依赖、零成本自动抓取 A 股复盘指标与 Telegram 研报频道，结合 Gemini 免费层识图与去广，部署在 AWS Amplify 的个人每日复盘主页。

## 核心功能
- **市场情绪指标**：同花顺全A (`883957`)、最近多板 (`883410`)、同花顺热股 (`883910`)、昨日涨停表现 (`883900`)，附 20 日迷你走势图。
- **核心榜单**：同花顺热股 TOP 20（含异动原因展开）+ 全市场成交额 TOP 20（含涨跌家数与均值）。
- **Telegram 研报抓取与两层去广**：自动抓取 `@clsvip`、`@hgclhyyb`、`@ttzt888` 最近 36 小时图文消息；先通过本地规则过滤明显引流/广告，再由 Gemini 识图并二次筛除软广，提炼当日主线与图片核心数据。

## 本地运行
1. 复制环境变量并填入从 [Google AI Studio](https://aistudio.google.com/apikey) 获取的免费 Key：
   ```bash
   cp .env.example .env
   ```
2. 运行抓取与分析脚本（纯 Python 标准库，无需安装依赖）：
   ```bash
   python3 scripts/fetch_daily.py
   ```
3. 本地预览网页：
   ```bash
   python3 -m http.server 8000 --directory public
   ```
   浏览器打开 `http://localhost:8000`。

## 自动化部署（GitHub Actions + AWS Amplify）
1. 推送代码到 GitHub 仓库。
2. 在 GitHub 仓库 **Settings → Secrets and variables → Actions** 中新增 Secret：`GEMINI_API_KEY`。
3. 工作日收盘后 15:40（北京时间）GitHub Actions 自动抓取并提交更新到 `public/data/`，AWS Amplify 自动触发静态部署。
