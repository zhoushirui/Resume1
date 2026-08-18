# 干部履历智能生成系统

一个可直接部署到 Vercel 的静态前端 + FastAPI 网站。页面负责抓取任务输入、履历编辑与 Word 导出；Vercel Python Function 负责百度百科抓取和豆包 API 转发。

## 安全说明

- 豆包 API Key 和接入点 ID 可以在页面中输入。
- 页面不会把 Key 写入 `localStorage`，项目源码也不包含任何真实 Key。
- Key 仅在点击排版时随当前 HTTPS 请求发送到本站后端，再转发给豆包。
- 请只在自己信任的部署地址中输入 Key，不要把真实 Key 提交到 GitHub。

## 本地运行

需要 Python 3.12。执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn server4:app --reload
```

打开 `http://127.0.0.1:8000`。

## 推送到 GitHub

在本目录执行：

```bash
git init
git add .
git commit -m "feat: prepare resume website for Vercel"
git branch -M main
git remote add origin https://github.com/你的用户名/你的仓库名.git
git push -u origin main
```

## 部署到 Vercel

1. 在 Vercel 中选择 **Add New → Project**。
2. 导入刚刚推送的 GitHub 仓库。
3. 保持默认设置，点击 **Deploy**。
4. 部署完成后访问首页，并在页面中填写自己的豆包 API Key 与接入点 ID。

页面未填写时，后端也可以使用 Vercel 项目设置中的 `DOUBAO_API_KEY` 和 `DOUBAO_ENDPOINT_ID` 环境变量；变量名示例见 `.env.example`。

## 目录结构

```text
.
├── api/index.py       # Vercel FastAPI 入口
├── index4.html        # 前端页面
├── server4.py         # 爬取与豆包 API
├── requirements.txt  # Python 依赖
└── vercel.json        # Vercel 路由与函数配置
```
