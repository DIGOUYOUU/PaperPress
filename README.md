# PaperPress AI — 智能报纸生成器

用户输入文章 → AI 解析结构 → 生成复古报纸样式 → 打印/导出 PDF

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置 API

复制 `.env.example` 为 `.env`，填入你的 API 配置：

```bash
cp .env.example .env
```

**OpenAI 兼容接口**（DeepSeek、智谱、OpenAI、Ollama 等）：
```env
API_KEY=sk-xxxx
API_BASE_URL=https://api.deepseek.com/v1
API_MODEL=deepseek-chat
```

**Anthropic (Claude)**：
```env
API_KEY=sk-ant-xxxx
API_BASE_URL=https://api.anthropic.com/v1
API_MODEL=claude-sonnet-4-20250514
API_PROVIDER=anthropic
```

`API_PROVIDER` 留空会根据 URL 自动判断，也可手动指定 `openai` 或 `anthropic`。

### 3. 启动服务

```bash
python app.py
```

浏览器访问 `http://localhost:5000`

## 使用方式

1. 在文本框中粘贴文章，或点击"上传"加载 `.txt` / `.md` 文件
2. 点击「生成报纸」，等待 AI 解析
3. 报纸渲染完成后，点击「打印」导出 PDF 或直接打印
4. 点击「重置」回到示例状态

## 技术栈

| 层级 | 选型 | 说明 |
|------|------|------|
| 后端 | Python Flask | 轻量级 Web 框架 |
| 前端 | 原生 HTML + CSS + JS | 单页面，无需构建 |
| AI | 兼容 OpenAI 格式的 API | DeepSeek、智谱、OpenAI 等均可 |
| 字体 | Playfair Display + Noto Serif SC | 复古报纸风格 |

## 项目结构

```
newspaper/
├── app.py              # Flask 后端
├── templates/
│   └── index.html      # 前端页面
├── requirements.txt    # Python 依赖
├── .env.example        # 环境变量模板
├── docs/
│   └── sdlc/
│       └── spec.md     # 设计规格文档
└── 需求文档.md         # 原始需求
```
