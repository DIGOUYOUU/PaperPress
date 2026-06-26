# PaperPress AI — 智能报纸生成器

AI 报纸生成器 Web 应用。用户输入文章，后端调用 DeepSeek API 解析结构，前端按复古报纸样式渲染。

## 技术栈

- **后端**: Python Flask
- **前端**: 原生 HTML + CSS + JS（单页面 `templates/index.html`）
- **AI**: 兼容 OpenAI 格式的 API + Anthropic API（DeepSeek、智谱、OpenAI、Claude 等，通过 `.env` 配置）

## 运行

```bash
pip install -r requirements.txt
cp .env.example .env  # 填入 DEEPSEEK_API_KEY
python app.py         # http://localhost:5000
```

## 设计规格

见 `docs/sdlc/spec.md` 和 `需求文档.md`。
