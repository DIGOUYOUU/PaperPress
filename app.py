"""PaperPress AI — 智能报纸生成器后端

支持两种 API 协议：
- openai: 兼容 OpenAI 格式（DeepSeek、智谱、OpenAI、本地 Ollama 等）
- anthropic: Anthropic Messages API（Claude 系列）

通过 API_PROVIDER 环境变量选择，或根据 API_BASE_URL 自动判断。
"""

import os
import re
import json
import requests
import trafilatura
from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
import database

load_dotenv()

app = Flask(__name__)

# 初始化数据库
database.init_db()

# ===== API 配置 =====
API_KEY = os.getenv("API_KEY")
API_BASE_URL = os.getenv("API_BASE_URL", "https://api.deepseek.com/v1")
API_MODEL = os.getenv("API_MODEL", "deepseek-chat")
API_PROVIDER = os.getenv("API_PROVIDER", "")


def detect_provider() -> str:
    if API_PROVIDER:
        return API_PROVIDER.lower()
    if "anthropic" in API_BASE_URL.lower():
        return "anthropic"
    return "openai"


PROVIDER = detect_provider()

SYSTEM_PROMPT = """你是一个文章结构分析器。你的任务是将用户提交的文章解析为结构化的JSON格式。

## 规则
1. 只做"结构标记"，不修改原文任何文字。
2. 识别文章中的层级元素，输出结构化JSON。
3. 识别的元素类型：heading_1（主标题）、heading_2（二级标题）、heading_3（三级标题）、paragraph（正文段落）、quote（引用/金句）、list（项目列表）、table（表格）。

## 输出JSON格式
必须严格按以下结构返回：
{
  "title": "文章的主标题",
  "meta": {
    "keywords": ["关键词1", "关键词2", "关键词3"],
    "headline": "适合做头条的短句，不超过20字",
    "word_count": 1234,
    "read_time": "5分钟"
  },
  "sections": [
    {"type": "heading_1", "content": "..."},
    {"type": "paragraph", "content": "..."},
    {"type": "heading_2", "content": "..."},
    {"type": "paragraph", "content": "..."},
    {"type": "quote", "content": "..."},
    {"type": "list", "items": ["项目A", "项目B"]},
    {"type": "table", "headers": ["列1", "列2"], "rows": [["值1", "值2"], ["值3", "值4"]]}
  ]
}

## 识别规则
- heading_1：文章主标题，通常是第一行或以"# "开头
- heading_2：二级标题，可能以"## "开头或数字序号如"1."
- heading_3：三级标题，可能以"### "开头或更深的缩进
- paragraph：正文段落，连续的非标题文字
- quote：引用或金句，带引号（中文或英文）或明显是引用的段落
- list：项目列表，以"-"、"*"或数字序号开头的多个项目，使用items数组
- table：Markdown表格（含 | 分隔符的内容），必须使用headers数组（表头）和rows二维数组（数据行），注意分隔行（|---|---|）不算数据

## 注意
- sections数组必须按照文章中的实际顺序排列
- 对于列表类型，使用items数组而非content
- 所有文本内容保持原文，不修改任何文字
- content中不要包含markdown语法符号（不要有#、##、**、*等标记），只保留纯文本内容
- 必须返回合法的JSON，不要包含任何其他文字
- JSON必须紧凑输出，不要有多余的空白或换行
- 每个section的content不要超过原文对应段落，不要合并多个段落"""


# ===== 内容后处理 =====

def clean_markdown(text: str) -> str:
    """清理 content 中不应出现的 markdown 语法"""
    if not isinstance(text, str):
        return text
    # 去掉标题前缀 # ## ### 等
    text = re.sub(r'^#{1,6}\s+', '', text)
    # 去掉加粗 **text** → text
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    # 去掉斜体 *text* → text
    text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'\1', text)
    return text.strip()


def clean_parsed_json(data: dict) -> dict:
    """清理解析结果中的 markdown 残留，并修正结构"""
    if "title" in data:
        data["title"] = clean_markdown(data["title"])
    if "meta" in data:
        if "headline" in data["meta"]:
            data["meta"]["headline"] = clean_markdown(data["meta"]["headline"])
    if "sections" in data:
        fixed_sections = []
        for sec in data["sections"]:
            if "content" in sec:
                sec["content"] = clean_markdown(sec["content"])
            if sec.get("type") != "list" and sec.get("type") != "table" and "items" in sec:
                sec["items"] = [clean_markdown(item) for item in sec["items"]]
            # 兜底：paragraph 包含表格文本时，转为 table
            if sec.get("type") == "paragraph" and "|" in sec.get("content", ""):
                table = _try_parse_table_text(sec["content"])
                if table:
                    sec = table
            fixed_sections.append(sec)
        data["sections"] = fixed_sections
    return data


def _try_parse_table_text(text: str) -> dict | None:
    """尝试从纯文本中解析 markdown 表格"""
    lines = [l for l in text.split("\n") if "|" in l]
    if len(lines) < 2:
        return None

    # 解析表头
    headers = [c.strip() for c in lines[0].split("|") if c.strip()]
    if len(headers) < 2:
        return None

    # 跳过分隔行
    data_start = 1
    if len(lines) > 1 and all(c in "|-: " for c in lines[1]):
        data_start = 2

    rows = []
    for line in lines[data_start:]:
        cells = [c.strip() for c in line.split("|") if c.strip()]
        if len(cells) >= 2:
            rows.append(cells)

    if not rows:
        return None

    return {"type": "table", "headers": headers, "rows": rows}


# ===== JSON 提取（容错处理） =====

def extract_json(raw: str) -> dict:
    """从模型输出中提取 JSON，处理各种常见异常格式"""
    text = raw.strip()

    # 去掉 markdown 代码块包裹
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0]
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0]

    text = text.strip()

    # 找到最外层 { 的起点
    match = re.search(r'\{', text)
    if not match:
        raise ValueError(f"模型输出中未找到JSON对象，原始输出前500字符：{raw[:500]}")
    json_str = text[match.start():]

    # 1) 直接解析
    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        pass

    # 2) 截断修复策略
    fixed = _repair_truncated_json(json_str)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError:
        pass

    raise ValueError(f"无法从模型输出中提取合法JSON，原始输出前500字符：{raw[:500]}")


def _repair_truncated_json(s: str) -> str:
    """尝试修复被截断的 JSON 字符串"""
    # 策略 A：找最后一个完整的 key-value 对（以 " 或 } 或 ] 结尾），截断到那里
    # 从后往前扫描，找最后一个合法的截断点
    for i in range(len(s) - 1, 0, -1):
        ch = s[i]
        if ch in ('"', '}', ']'):
            candidate = s[:i + 1]
            # 去掉末尾可能多余的逗号
            candidate = candidate.rstrip().rstrip(',')
            # 补全括号
            open_b = candidate.count('{') - candidate.count('}')
            open_s = candidate.count('[') - candidate.count(']')
            candidate += ']' * max(0, open_s)
            candidate += '}' * max(0, open_b)
            try:
                json.loads(candidate)
                return candidate
            except json.JSONDecodeError:
                continue

    # 策略 B：逐行回退
    lines = s.split('\n')
    for i in range(len(lines) - 1, 0, -1):
        candidate = '\n'.join(lines[:i]).rstrip().rstrip(',')
        open_b = candidate.count('{') - candidate.count('}')
        open_s = candidate.count('[') - candidate.count(']')
        candidate += ']' * max(0, open_s)
        candidate += '}' * max(0, open_b)
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            continue

    # 策略 C：直接补全括号
    open_b = s.count('{') - s.count('}')
    open_s = s.count('[') - s.count(']')
    return s + ']' * max(0, open_s) + '}' * max(0, open_b)


# ===== API 调用 =====

def _build_candidates(base: str, suffix: str) -> list:
    """根据 base URL 生成候选请求地址"""
    if base.endswith(suffix):
        return [base]
    if base.endswith("/v1"):
        return [f"{base}{suffix}"]
    return [base, f"{base}/v1{suffix}"]


def call_openai(content: str) -> dict:
    base = API_BASE_URL.rstrip("/")
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": API_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 8192,
    }

    last_error = None
    for url in _build_candidates(base, "/chat/completions"):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=120)
            if resp.status_code == 200:
                raw = resp.json()["choices"][0]["message"]["content"]
                return clean_parsed_json(extract_json(raw))
            last_error = f"API调用失败 ({resp.status_code}): {resp.text}"
        except Exception as e:
            last_error = str(e)

    raise RuntimeError(last_error or "所有 API 端点均不可达")


def call_anthropic(content: str) -> dict:
    base = API_BASE_URL.rstrip("/")
    headers = {
        "x-api-key": API_KEY,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    body = {
        "model": API_MODEL,
        "max_tokens": 8192,
        "system": SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.1,
    }

    last_error = None
    for url in _build_candidates(base, "/messages"):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=120)
            if resp.status_code == 200:
                raw = resp.json()["content"][0]["text"]
                return clean_parsed_json(extract_json(raw))
            last_error = f"API调用失败 ({resp.status_code}): {resp.text}"
        except Exception as e:
            last_error = str(e)

    raise RuntimeError(last_error or "所有 API 端点均不可达")


# ===== 路由 =====

@app.route("/")
def root():
    return render_template("paperpress/landing_en.html")


@app.route("/paperpress")
def paperpress():
    return render_template("paperpress/landing_en.html")


THEMES = {
    1: {"name": "经典 Broadsheet", "newspaper_name": "THE DAILY TIMES", "heading": "经典 Broadsheet — 智能报纸生成器"},
    2: {"name": "现代杂志", "newspaper_name": "The Morning Post", "heading": "现代杂志 — 智能报纸生成器"},
    3: {"name": "小报风格", "newspaper_name": "号 外", "heading": "小报风格 — 智能报纸生成器"},
}


@app.route("/paperpress/<int:theme_id>")
def paperpress_theme(theme_id):
    if theme_id not in THEMES:
        return "主题不存在", 404
    t = THEMES[theme_id]
    return render_template(f"paperpress/{theme_id}/index.html",
                           theme_id=theme_id,
                           theme_name=t["name"],
                           newspaper_name=t["newspaper_name"],
                           title=t["name"],
                           heading=t["heading"])


# ===== URL 抓取 =====

FETCH_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")


@app.route("/api/fetch-url", methods=["POST"])
def fetch_url():
    """抓取网页正文内容"""
    data = request.get_json()
    if not data or "url" not in data:
        return jsonify({"error": "缺少 url 字段"}), 400

    url = data["url"].strip()
    if not url.startswith(("http://", "https://")):
        return jsonify({"error": "请输入有效的 URL（以 http:// 或 https:// 开头）"}), 400

    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return jsonify({"error": "无法抓取该网页内容，请检查 URL 是否正确"}), 400

        title = trafilatura.extract(downloaded, output_format="xml",
                                    include_comments=False)
        # 提取纯文本内容
        content = trafilatura.extract(downloaded, include_comments=False,
                                      include_tables=True)
        # 尝试从 XML 中提取标题
        extracted_title = ""
        if title:
            title_match = re.search(r'<title>(.*?)</title>', title, re.DOTALL)
            if title_match:
                extracted_title = title_match.group(1).strip()

        if not content:
            return jsonify({"error": "未能提取到有效正文内容，该页面可能不是文章类型"}), 400

        return jsonify({"title": extracted_title, "content": content})

    except requests.exceptions.Timeout:
        return jsonify({"error": "请求超时，请稍后重试"}), 500
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"网络错误: {str(e)}"}), 500
    except Exception as e:
        return jsonify({"error": f"抓取失败: {str(e)}"}), 500


# ===== AI 写稿 =====

GENERATE_SYSTEM_PROMPT = """你是一位专业的中文撰稿人。根据用户提供的主题，撰写一篇高质量的文章。

## 要求
1. 文章结构清晰，有标题、小标题、正文段落
2. 语言流畅自然，像真正的报纸/杂志文章
3. 内容有深度，不是简单的信息罗列
4. 适当使用引用、列表等丰富排版元素
5. 输出纯文本（可以使用 Markdown 标记标题和列表）

## 风格指南
- 新闻报道：客观、简洁、倒金字塔结构
- 博客文章：轻松、有个人观点、适合网络传播
- 深度分析：严谨、多角度、有数据支撑
- 散文随笔：优美、感性、有文学性
- 技术文档：准确、条理清晰、有代码示例

直接输出文章内容，不要包含任何说明或前言。"""


@app.route("/api/generate", methods=["POST"])
def generate_article():
    """AI 根据主题生成文章"""
    data = request.get_json()
    if not data or "topic" not in data:
        return jsonify({"error": "缺少 topic 字段"}), 400

    topic = data["topic"].strip()
    if not topic:
        return jsonify({"error": "主题不能为空"}), 400

    style = data.get("style", "博客文章")
    length = data.get("length", "medium")

    length_map = {
        "short": "请写一篇约500字的短文。",
        "medium": "请写一篇约1000-1500字的中等长度文章。",
        "long": "请写一篇约2500-3000字的长文。",
    }
    length_hint = length_map.get(length, length_map["medium"])

    user_prompt = f"主题：{topic}\n风格：{style}\n{length_hint}"

    if not API_KEY:
        return jsonify({"error": "服务器未配置API Key"}), 500

    try:
        if PROVIDER == "anthropic":
            content = _call_llm_anthropic(GENERATE_SYSTEM_PROMPT, user_prompt)
        else:
            content = _call_llm_openai(GENERATE_SYSTEM_PROMPT, user_prompt)
        return jsonify({"content": content})
    except Exception as e:
        return jsonify({"error": f"生成失败: {str(e)}"}), 500


def _call_llm_openai(system_prompt: str, user_prompt: str) -> str:
    """OpenAI 兼容接口调用，返回纯文本"""
    base = API_BASE_URL.rstrip("/")
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    body = {
        "model": API_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.7,
        "max_tokens": 8192,
    }
    last_error = None
    for url in _build_candidates(base, "/chat/completions"):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=120)
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"]
            last_error = f"API调用失败 ({resp.status_code}): {resp.text}"
        except Exception as e:
            last_error = str(e)
    raise RuntimeError(last_error or "所有 API 端点均不可达")


def _call_llm_anthropic(system_prompt: str, user_prompt: str) -> str:
    """Anthropic API 调用，返回纯文本"""
    base = API_BASE_URL.rstrip("/")
    headers = {
        "x-api-key": API_KEY,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    body = {
        "model": API_MODEL,
        "max_tokens": 8192,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
        "temperature": 0.7,
    }
    last_error = None
    for url in _build_candidates(base, "/messages"):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=120)
            if resp.status_code == 200:
                return resp.json()["content"][0]["text"]
            last_error = f"API调用失败 ({resp.status_code}): {resp.text}"
        except Exception as e:
            last_error = str(e)
    raise RuntimeError(last_error or "所有 API 端点均不可达")


# ===== 历史记录 API =====

@app.route("/api/history")
def api_history():
    """获取历史记录列表"""
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 20, type=int)
    search = request.args.get("search", "", type=str)
    result = database.get_history(page=page, per_page=per_page, search=search)
    return jsonify(result)


@app.route("/api/history/<int:record_id>")
def api_history_detail(record_id):
    """获取单条历史记录详情"""
    record = database.get_newspaper(record_id)
    if not record:
        return jsonify({"error": "记录不存在"}), 404
    return jsonify(record)


@app.route("/api/history/<int:record_id>", methods=["DELETE"])
def api_history_delete(record_id):
    """删除历史记录"""
    if database.delete_newspaper(record_id):
        return jsonify({"ok": True})
    return jsonify({"error": "记录不存在"}), 404


@app.route("/api/history/<int:record_id>/favorite", methods=["POST"])
def api_history_favorite(record_id):
    """切换收藏状态"""
    result = database.toggle_favorite(record_id)
    if result is None:
        return jsonify({"error": "记录不存在"}), 404
    return jsonify({"is_favorite": result})


# ===== 文章解析（核心） =====

@app.route("/api/parse", methods=["POST"])
def parse_article():
    data = request.get_json()
    if not data or "content" not in data:
        return jsonify({"error": "缺少content字段"}), 400

    content = data["content"].strip()
    if not content:
        return jsonify({"error": "文章内容不能为空"}), 400

    source_type = data.get("source_type", "text")
    source_url = data.get("source_url", "")
    theme_id = data.get("theme_id", 1)

    MAX_CHARS = 15000
    if len(content) > MAX_CHARS:
        content = content[:MAX_CHARS]
        print(f"[PaperPress] 文章过长，已截断至 {MAX_CHARS} 字符")

    if not API_KEY:
        return jsonify({"error": "服务器未配置API Key，请在 .env 中设置 API_KEY"}), 500

    try:
        if PROVIDER == "anthropic":
            parsed = call_anthropic(content)
        else:
            parsed = call_openai(content)

        # 自动存入数据库
        record_id = database.save_newspaper(
            title=parsed.get("title", ""),
            source_type=source_type,
            source_url=source_url,
            content=content,
            parsed_json=parsed,
            theme_id=theme_id,
        )
        parsed["record_id"] = record_id

        return jsonify(parsed)
    except requests.exceptions.Timeout:
        return jsonify({"error": "API调用超时，请稍后重试"}), 500
    except requests.exceptions.RequestException as e:
        return jsonify({"error": f"网络错误: {str(e)}"}), 500
    except (ValueError, KeyError, IndexError) as e:
        return jsonify({"error": f"解析API响应失败: {str(e)}"}), 500
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 500


# Configure for /newspaper prefix
class PrefixMiddleware:
    def __init__(self, app, prefix=''):
        self.app = app
        self.prefix = prefix

    def __call__(self, environ, start_response):
        if environ['PATH_INFO'].startswith(self.prefix):
            environ['PATH_INFO'] = environ['PATH_INFO'][len(self.prefix):]
            environ['SCRIPT_NAME'] = self.prefix
        return self.app(environ, start_response)

app.wsgi_app = PrefixMiddleware(app.wsgi_app, prefix='/newspaper')


if __name__ == "__main__":
    print(f"[PaperPress] API Provider: {PROVIDER}")
    print(f"[PaperPress] API Base URL: {API_BASE_URL}")
    print(f"[PaperPress] API Model: {API_MODEL}")
    app.run(host="0.0.0.0", port=5001, debug=True)
