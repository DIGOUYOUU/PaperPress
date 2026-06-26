# PaperPress AI — 设计规格文档

## 一、问题定义

用户需要将任意文章快速转换为复古报纸风格的可打印页面。手动排版成本高，且缺乏统一的视觉规范。需要一个工具自动识别文章结构并渲染为报纸样式。

## 二、设计决策与理由

| 决策 | 选择 | 理由 |
|------|------|------|
| 后端框架 | Python Flask | 轻量级，适合 2核2G 服务器，内存 < 200MB |
| 前端方案 | 原生 HTML + CSS + JS（单页面） | 无需构建工具，Flask 直接托管，部署简单 |
| AI 接口 | 兼容 OpenAI 格式的 API | DeepSeek、智谱、OpenAI 等均可，通过 `.env` 配置 base URL、模型名 |
| 字体方案 | Playfair Display + Noto Serif SC | 复古风格 + 中文衬线体 |
| 排版方式 | CSS multi-column | 浏览器原生，无需 JS 计算 |

## 三、技术方案概述

### 架构

```
浏览器 (templates/index.html)
  │
  ├── GET / → Flask 返回 index.html
  │
  └── POST /api/parse → Flask → DeepSeek API → JSON → 前端渲染
```

### API 设计

- `GET /` — 渲染主页面
- `POST /api/parse` — 接收 `{ "content": "文章全文" }`，返回结构化 JSON

### AI 解析输出格式

```json
{
  "title": "文章主标题",
  "meta": {
    "keywords": ["关键词1", "关键词2"],
    "headline": "头条短句",
    "word_count": 1234,
    "read_time": "5分钟"
  },
  "sections": [
    {"type": "heading_1", "content": "..."},
    {"type": "paragraph", "content": "..."},
    {"type": "quote", "content": "..."},
    {"type": "list", "items": ["A", "B"]}
  ]
}
```

### 前端渲染规则

| 类型 | 样式 |
|------|------|
| heading_1 | 居中，48px+，装饰下划线 |
| heading_2 | 左对齐，28px，下划线装饰 |
| heading_3 | 左对齐，22px，斜体 |
| paragraph | 16px，行高 1.8，首行缩进 2em，两栏 |
| quote | 左右竖线边框，微灰背景，引号装饰 |
| list | 标准项目符号，缩进 |

### 报纸版面

- 背景：`#f4f1ea`
- 报头：报纸名 + 日期 + 头条短句
- 正文：两栏排版，首字母下沉
- 装饰：顶部双线、分隔线、复古边框
- 底部：版权信息

## 四、影响范围分析

- **新增文件**：`app.py`、`templates/index.html`、`requirements.txt`、`.env.example`
- **保留文件**：`需求文档.md`、`docs/`、`.claude/`
- **旧文件**：`test.html`、`实现方法文档.md`、`CONTEXT.md`、`obsidian插件结构参考/` 属于 Obsidian 插件方向，与当前方案无关

## 五、开放问题

- 是否需要支持多种报纸风格切换（P3）
- 是否需要预览 PDF 导出而非仅 `window.print()`（P2）
