"""PaperPress AI — SQLite 数据层

存储生成记录，支持历史查询、收藏、搜索、删除。
"""

import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "paperpress.db")


def get_db() -> sqlite3.Connection:
    """获取数据库连接（每次调用返回新连接，适合 Flask 请求上下文）"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """初始化数据库表"""
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS newspapers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT '',
            source_type TEXT NOT NULL DEFAULT 'text',
            source_url TEXT DEFAULT '',
            content TEXT DEFAULT '',
            parsed_json TEXT DEFAULT '{}',
            theme_id INTEGER DEFAULT 1,
            is_favorite INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_newspapers_created_at ON newspapers(created_at);
        CREATE INDEX IF NOT EXISTS idx_newspapers_is_favorite ON newspapers(is_favorite);
    """)
    conn.close()


def save_newspaper(title: str, source_type: str, content: str,
                    parsed_json: dict, theme_id: int = 1,
                    source_url: str = "") -> int:
    """保存一条生成记录，返回记录 ID"""
    conn = get_db()
    cursor = conn.execute(
        """INSERT INTO newspapers (title, source_type, source_url, content,
           parsed_json, theme_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (title, source_type, source_url, content,
         json.dumps(parsed_json, ensure_ascii=False), theme_id,
         datetime.now().isoformat())
    )
    record_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return record_id


def get_history(page: int = 1, per_page: int = 20, search: str = "") -> dict:
    """获取历史记录列表（分页 + 搜索）"""
    conn = get_db()
    offset = (page - 1) * per_page

    if search:
        like_pattern = f"%{search}%"
        total = conn.execute(
            "SELECT COUNT(*) FROM newspapers WHERE title LIKE ?",
            (like_pattern,)
        ).fetchone()[0]
        rows = conn.execute(
            """SELECT id, title, source_type, source_url, theme_id,
               is_favorite, created_at
               FROM newspapers WHERE title LIKE ?
               ORDER BY created_at DESC LIMIT ? OFFSET ?""",
            (like_pattern, per_page, offset)
        ).fetchall()
    else:
        total = conn.execute("SELECT COUNT(*) FROM newspapers").fetchone()[0]
        rows = conn.execute(
            """SELECT id, title, source_type, source_url, theme_id,
               is_favorite, created_at
               FROM newspapers
               ORDER BY created_at DESC LIMIT ? OFFSET ?""",
            (per_page, offset)
        ).fetchall()

    conn.close()
    return {
        "records": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page
    }


def get_newspaper(record_id: int) -> dict | None:
    """获取单条记录详情"""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM newspapers WHERE id = ?", (record_id,)
    ).fetchone()
    conn.close()
    if row:
        result = dict(row)
        result["parsed_json"] = json.loads(result["parsed_json"] or "{}")
        return result
    return None


def delete_newspaper(record_id: int) -> bool:
    """删除一条记录"""
    conn = get_db()
    cursor = conn.execute("DELETE FROM newspapers WHERE id = ?", (record_id,))
    conn.commit()
    deleted = cursor.rowcount > 0
    conn.close()
    return deleted


def toggle_favorite(record_id: int) -> bool | None:
    """切换收藏状态，返回新的收藏状态；记录不存在返回 None"""
    conn = get_db()
    row = conn.execute(
        "SELECT is_favorite FROM newspapers WHERE id = ?", (record_id,)
    ).fetchone()
    if not row:
        conn.close()
        return None
    new_state = 0 if row["is_favorite"] else 1
    conn.execute(
        "UPDATE newspapers SET is_favorite = ? WHERE id = ?",
        (new_state, record_id)
    )
    conn.commit()
    conn.close()
    return bool(new_state)
