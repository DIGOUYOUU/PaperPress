# Newspaper Project (PaperPress AI)

## 项目配置
- 工作目录：`D:\Code\Project\newspaper`
- 继承全局规则：`C:\Users\20749\.claude\CLAUDE.md`

## 项目描述
AI 报纸生成器 Web 应用。用户输入文章，后端调用 DeepSeek API 解析文章结构，前端按复古报纸样式渲染。技术栈：Python Flask + 原生 HTML/CSS/JS。

## 运行要求
- Python 3.8+
- `pip install -r requirements.txt`
- 设置环境变量 `API_KEY`、`API_BASE_URL`、`API_MODEL`、`API_PROVIDER`（见 `.env.example`）
- `python app.py` 启动，监听 `0.0.0.0:5000`
