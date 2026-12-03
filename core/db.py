"""SQLite 存储层：词库、复习记录、对话、发音评分、每日统计。

每次操作开一个短连接（WAL 模式），避免 Streamlit 多线程 rerun 时的连接复用问题。
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Iterator

from . import srs
from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS words (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    word          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phonetic      TEXT NOT NULL DEFAULT '',
    meaning       TEXT NOT NULL DEFAULT '',
    pos           TEXT NOT NULL DEFAULT '',
    example       TEXT NOT NULL DEFAULT '',
    example_cn    TEXT NOT NULL DEFAULT '',
    tags          TEXT NOT NULL DEFAULT '',
    source        TEXT NOT NULL DEFAULT 'manual',
    created_at    TEXT NOT NULL,
    ease          REAL NOT NULL DEFAULT 2.5,
    interval_days REAL NOT NULL DEFAULT 0,
    reps          INTEGER NOT NULL DEFAULT 0,
    lapses        INTEGER NOT NULL DEFAULT 0,
    due_at        TEXT,
    last_review   TEXT,
    mastery       REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_words_due ON words(due_at);
CREATE INDEX IF NOT EXISTS idx_words_mastery ON words(mastery);

CREATE TABLE IF NOT EXISTS reviews (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id       INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    ts            TEXT NOT NULL,
    quality       INTEGER NOT NULL,
    prev_interval REAL,
    new_interval  REAL,
    correct       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    scene      TEXT NOT NULL,
    level      TEXT NOT NULL DEFAULT 'A1',
    kind       TEXT NOT NULL DEFAULT 'conversation',
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    turns      INTEGER NOT NULL DEFAULT 0,
    summary    TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content_en      TEXT NOT NULL DEFAULT '',
    content_cn      TEXT NOT NULL DEFAULT '',
    extra           TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pron_records (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    target     TEXT NOT NULL,
    transcript TEXT NOT NULL DEFAULT '',
    score      INTEGER NOT NULL DEFAULT 0,
    accuracy   INTEGER NOT NULL DEFAULT 0,
    fluency    INTEGER NOT NULL DEFAULT 0,
    wpm        REAL NOT NULL DEFAULT 0,
    detail     TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily (
    day           TEXT PRIMARY KEY,
    minutes       REAL NOT NULL DEFAULT 0,
    new_words     INTEGER NOT NULL DEFAULT 0,
    reviews       INTEGER NOT NULL DEFAULT 0,
    pron          INTEGER NOT NULL DEFAULT 0,
    conversations INTEGER NOT NULL DEFAULT 0,
    messages      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS wordbank (
    word       TEXT PRIMARY KEY COLLATE NOCASE,
    phonetic   TEXT NOT NULL DEFAULT '',
    pos        TEXT NOT NULL DEFAULT '',
    meaning    TEXT NOT NULL DEFAULT '',
    tier       TEXT NOT NULL DEFAULT 'A1',
    tags       TEXT NOT NULL DEFAULT '',
    freq       INTEGER NOT NULL DEFAULT 0,
    oxford     INTEGER NOT NULL DEFAULT 0,
    collins    INTEGER NOT NULL DEFAULT 0,
    example_en TEXT NOT NULL DEFAULT '',
    example_cn TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_wordbank_tier ON wordbank(tier, freq);

CREATE TABLE IF NOT EXISTS errors (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    category   TEXT NOT NULL DEFAULT 'other',
    original   TEXT NOT NULL,
    better     TEXT NOT NULL,
    why        TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT 'conversation',
    scene      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    fixed      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_errors_category ON errors(category);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
"""


def _meta_get(key: str, default: str = "") -> str:
    with db() as connection:
        row = connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def _meta_set(key: str, value: str) -> None:
    with db() as connection:
        connection.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextlib.contextmanager
def db() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(DB_PATH, timeout=20)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> None:
    with db() as connection:
        connection.executescript(SCHEMA)


# --------------------------------------------------------------------------- #
# 词库
# --------------------------------------------------------------------------- #
def add_word(
    word: str,
    *,
    meaning: str = "",
    phonetic: str = "",
    pos: str = "",
    example: str = "",
    example_cn: str = "",
    tags: str = "",
    source: str = "manual",
) -> int:
    word = word.strip()
    if not word:
        raise ValueError("word 不能为空")
    with db() as connection:
        row = connection.execute(
            "SELECT id FROM words WHERE word = ? COLLATE NOCASE", (word,)
        ).fetchone()
        if row:
            # 已存在：只补充原来空着的字段，不覆盖用户改过的内容
            connection.execute(
                """
                UPDATE words SET
                    meaning    = CASE WHEN meaning = '' THEN ? ELSE meaning END,
                    phonetic   = CASE WHEN phonetic = '' THEN ? ELSE phonetic END,
                    pos        = CASE WHEN pos = '' THEN ? ELSE pos END,
                    example    = CASE WHEN example = '' THEN ? ELSE example END,
                    example_cn = CASE WHEN example_cn = '' THEN ? ELSE example_cn END,
                    tags       = CASE WHEN tags = '' THEN ? ELSE tags END
                WHERE id = ?
                """,
                (meaning, phonetic, pos, example, example_cn, tags, row["id"]),
            )
            return int(row["id"])
        cursor = connection.execute(
            """
            INSERT INTO words (word, phonetic, meaning, pos, example, example_cn, tags,
                               source, created_at, due_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (word, phonetic, meaning, pos, example, example_cn, tags, source, _now()),
        )
        return int(cursor.lastrowid)


def add_words(items: Iterable[dict], source: str = "import") -> int:
    """批量导入，返回新增条数。"""
    added = 0
    for item in items:
        word = str(item.get("word", "")).strip()
        if not word:
            continue
        with db() as connection:
            exists = connection.execute(
                "SELECT 1 FROM words WHERE word = ? COLLATE NOCASE", (word,)
            ).fetchone()
            if exists:
                continue
            connection.execute(
                """
                INSERT INTO words (word, phonetic, meaning, pos, example, example_cn,
                                   tags, source, created_at, due_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    word,
                    item.get("phonetic", ""),
                    item.get("meaning", ""),
                    item.get("pos", ""),
                    item.get("example", ""),
                    item.get("example_cn", ""),
                    item.get("tags", ""),
                    source,
                    _now(),
                ),
            )
            added += 1
    return added


def get_word(word_id: int) -> sqlite3.Row | None:
    with db() as connection:
        return connection.execute("SELECT * FROM words WHERE id = ?", (word_id,)).fetchone()


def find_word(word: str) -> sqlite3.Row | None:
    with db() as connection:
        return connection.execute(
            "SELECT * FROM words WHERE word = ? COLLATE NOCASE", (word.strip(),)
        ).fetchone()


def update_word(word_id: int, **fields: Any) -> None:
    allowed = {"phonetic", "meaning", "pos", "example", "example_cn", "tags", "due_at", "mastery"}
    updates = {key: value for key, value in fields.items() if key in allowed}
    if not updates:
        return
    assignments = ", ".join(f"{key} = ?" for key in updates)
    with db() as connection:
        connection.execute(
            f"UPDATE words SET {assignments} WHERE id = ?",
            (*updates.values(), word_id),
        )


def delete_word(word_id: int) -> None:
    with db() as connection:
        connection.execute("DELETE FROM words WHERE id = ?", (word_id,))


def due_words(limit: int = 30, now: datetime | None = None) -> list[sqlite3.Row]:
    stamp = (now or datetime.now()).isoformat(timespec="seconds")
    with db() as connection:
        return connection.execute(
            """
            SELECT * FROM words
            WHERE reps > 0 AND (due_at IS NULL OR due_at <= ?)
            ORDER BY due_at ASC, mastery ASC
            LIMIT ?
            """,
            (stamp, limit),
        ).fetchall()


def new_words(limit: int = 20, exclude_ids: Iterable[int] = ()) -> list[sqlite3.Row]:
    excluded = [int(item) for item in exclude_ids]
    placeholder = ""
    params: list[Any] = []
    if excluded:
        placeholder = f"AND id NOT IN ({','.join('?' for _ in excluded)})"
        params.extend(excluded)
    params.append(limit)
    with db() as connection:
        return connection.execute(
            f"""
            SELECT * FROM words
            WHERE reps = 0 {placeholder}
            ORDER BY created_at ASC, id ASC
            LIMIT ?
            """,
            params,
        ).fetchall()


def apply_review(word_id: int, quality: int) -> dict:
    """执行一次复习：更新词的状态，写入 reviews 和 daily。"""
    row = get_word(word_id)
    if row is None:
        raise KeyError(f"word {word_id} not found")

    result = srs.schedule(
        ease=row["ease"],
        interval_days=row["interval_days"],
        reps=row["reps"],
        lapses=row["lapses"],
        quality=quality,
    )
    with db() as connection:
        connection.execute(
            """
            UPDATE words
               SET ease = ?, interval_days = ?, reps = ?, lapses = ?,
                   due_at = ?, last_review = ?, mastery = ?
             WHERE id = ?
            """,
            (
                result["ease"],
                result["interval_days"],
                result["reps"],
                result["lapses"],
                result["due_at"],
                _now(),
                result["mastery"],
                word_id,
            ),
        )
        connection.execute(
            """
            INSERT INTO reviews (word_id, ts, quality, prev_interval, new_interval, correct)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                word_id,
                _now(),
                int(quality),
                row["interval_days"],
                result["interval_days"],
                1 if quality >= 3 else 0,
            ),
        )
    bump_daily(reviews=1)
    return result


def all_words(limit: int | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM words ORDER BY created_at DESC, id DESC"
    params: tuple = ()
    if limit:
        sql += " LIMIT ?"
        params = (limit,)
    with db() as connection:
        return connection.execute(sql, params).fetchall()


def search_words(query: str, limit: int = 100) -> list[sqlite3.Row]:
    like = f"%{query.strip()}%"
    with db() as connection:
        return connection.execute(
            """
            SELECT * FROM words
            WHERE word LIKE ? OR meaning LIKE ? OR tags LIKE ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (like, like, like, limit),
        ).fetchall()


def word_stats() -> dict:
    with db() as connection:
        row = connection.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN reps = 0 THEN 1 ELSE 0 END) AS fresh,
                SUM(CASE WHEN reps > 0 AND mastery < 80 THEN 1 ELSE 0 END) AS learning,
                SUM(CASE WHEN mastery >= 80 THEN 1 ELSE 0 END) AS mastered,
                SUM(CASE WHEN reps > 0 AND (due_at IS NULL OR due_at <= ?) THEN 1 ELSE 0 END) AS due
            FROM words
            """,
            (_now(),),
        ).fetchone()
    return {
        "total": row["total"] or 0,
        "fresh": row["fresh"] or 0,
        "learning": row["learning"] or 0,
        "mastered": row["mastered"] or 0,
        "due": row["due"] or 0,
    }


def recent_reviews(limit: int = 200) -> list[sqlite3.Row]:
    with db() as connection:
        return connection.execute(
            """
            SELECT r.ts, r.quality, w.word, w.meaning
              FROM reviews r JOIN words w ON w.id = r.word_id
             ORDER BY r.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()


# --------------------------------------------------------------------------- #
# 对话
# --------------------------------------------------------------------------- #
def create_conversation(scene: str, level: str, kind: str = "conversation") -> int:
    stamp = _now()
    with db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO conversations (scene, level, kind, started_at, updated_at, turns)
            VALUES (?, ?, ?, ?, ?, 0)
            """,
            (scene, level, kind, stamp, stamp),
        )
        return int(cursor.lastrowid)


def add_message(
    conversation_id: int,
    role: str,
    content_en: str = "",
    content_cn: str = "",
    extra: dict | None = None,
) -> None:
    with db() as connection:
        connection.execute(
            """
            INSERT INTO messages (conversation_id, role, content_en, content_cn, extra, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                role,
                content_en,
                content_cn,
                json.dumps(extra, ensure_ascii=False) if extra else None,
                _now(),
            ),
        )
        if role == "user":
            connection.execute(
                "UPDATE conversations SET turns = turns + 1, updated_at = ? WHERE id = ?",
                (_now(), conversation_id),
            )
        else:
            connection.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (_now(), conversation_id),
            )
    bump_daily(messages=1)


def conversation_messages(conversation_id: int) -> list[dict]:
    with db() as connection:
        rows = connection.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        ).fetchall()
    messages = []
    for row in rows:
        messages.append(
            {
                "role": row["role"],
                "content_en": row["content_en"],
                "content_cn": row["content_cn"],
                "extra": json.loads(row["extra"]) if row["extra"] else {},
                "created_at": row["created_at"],
            }
        )
    return messages


def finish_conversation(conversation_id: int, summary: dict) -> None:
    with db() as connection:
        connection.execute(
            "UPDATE conversations SET summary = ?, updated_at = ? WHERE id = ?",
            (json.dumps(summary, ensure_ascii=False), _now(), conversation_id),
        )


def recent_conversations(limit: int = 10, kind: str | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM conversations"
    params: list[Any] = []
    if kind:
        sql += " WHERE kind = ?"
        params.append(kind)
    sql += " ORDER BY updated_at DESC LIMIT ?"
    params.append(limit)
    with db() as connection:
        return connection.execute(sql, params).fetchall()


def conversation_count(kind: str | None = None) -> int:
    with db() as connection:
        if kind:
            row = connection.execute(
                "SELECT COUNT(*) AS n FROM conversations WHERE kind = ?", (kind,)
            ).fetchone()
        else:
            row = connection.execute("SELECT COUNT(*) AS n FROM conversations").fetchone()
    return int(row["n"] or 0)


def delete_conversation(conversation_id: int) -> None:
    with db() as connection:
        connection.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))


def words_added_on(day: str | None = None, limit: int = 20) -> list[dict]:
    """某天新加进生词表的词（默认今天）。"""
    day = day or date.today().isoformat()
    with db() as connection:
        rows = connection.execute(
            """
            SELECT word, phonetic, meaning, pos, mastery
              FROM words
             WHERE substr(created_at, 1, 10) = ?
             ORDER BY id
             LIMIT ?
            """,
            (day, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def words_reviewed_on(day: str | None = None, limit: int = 20) -> list[dict]:
    """某天复习过的词（用于「今天的词」兜底）。"""
    day = day or date.today().isoformat()
    with db() as connection:
        rows = connection.execute(
            """
            SELECT DISTINCT w.word, w.phonetic, w.meaning, w.pos, w.mastery
              FROM reviews r JOIN words w ON w.id = r.word_id
             WHERE substr(r.ts, 1, 10) = ?
             ORDER BY r.id DESC
             LIMIT ?
            """,
            (day, limit),
        ).fetchall()
    return [dict(row) for row in rows]


# --------------------------------------------------------------------------- #
# 发音记录
# --------------------------------------------------------------------------- #
def record_pron(
    target: str,
    transcript: str,
    score: int,
    accuracy: int,
    fluency: int,
    wpm: float,
    detail: dict,
) -> int:
    with db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO pron_records (target, transcript, score, accuracy, fluency, wpm, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                target,
                transcript,
                int(score),
                int(accuracy),
                int(fluency),
                float(wpm),
                json.dumps(detail, ensure_ascii=False),
                _now(),
            ),
        )
        new_id = int(cursor.lastrowid)
    bump_daily(pron=1)
    return new_id


def pron_best(target: str) -> int:
    with db() as connection:
        row = connection.execute(
            "SELECT MAX(score) AS best FROM pron_records WHERE target = ?", (target,)
        ).fetchone()
    return int(row["best"] or 0)


def pron_recent(limit: int = 20) -> list[sqlite3.Row]:
    with db() as connection:
        return connection.execute(
            "SELECT * FROM pron_records ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()


def conversation_detail(conversation_id: int) -> dict | None:
    """一条对话 + 它的全部消息 + 已解析的复盘/报告。"""
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
        ).fetchone()
    if row is None:
        return None
    detail = dict(row)
    summary = detail.get("summary")
    if isinstance(summary, str) and summary.strip():
        try:
            detail["summary"] = json.loads(summary)
        except json.JSONDecodeError:
            detail["summary"] = None
    else:
        detail["summary"] = None
    detail["messages"] = conversation_messages(conversation_id)
    return detail


def pron_daily(days: int = 30) -> list[dict]:
    """按天汇总跟读：次数和平均分。"""
    today = date.today()
    start = (today - timedelta(days=days - 1)).isoformat()
    with db() as connection:
        rows = connection.execute(
            """
            SELECT substr(created_at, 1, 10) AS day,
                   COUNT(*) AS count,
                   ROUND(AVG(score), 1) AS avg_score,
                   MAX(score) AS best
              FROM pron_records
             WHERE substr(created_at, 1, 10) >= ?
             GROUP BY day ORDER BY day
            """,
            (start,),
        ).fetchall()
    return [dict(row) for row in rows]


def review_history(limit: int = 200) -> list[dict]:
    with db() as connection:
        rows = connection.execute(
            """
            SELECT r.ts, r.quality, r.correct, r.new_interval, w.word, w.meaning
              FROM reviews r JOIN words w ON w.id = r.word_id
             ORDER BY r.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def practice_totals() -> dict:
    """历史记录页顶部的总览数字。"""
    with db() as connection:
        conversations = connection.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
        messages = connection.execute(
            "SELECT COUNT(*) FROM messages WHERE role = 'user'"
        ).fetchone()[0]
        pron = connection.execute("SELECT COUNT(*) FROM pron_records").fetchone()[0]
        reviews = connection.execute("SELECT COUNT(*) FROM reviews").fetchone()[0]
        days = connection.execute(
            "SELECT COUNT(DISTINCT substr(ts, 1, 10)) FROM reviews"
        ).fetchone()[0]
    return {
        "conversations": conversations,
        "messages": messages,
        "pron": pron,
        "reviews": reviews,
        "days": days,
    }


def wordbank_version() -> str:
    return str(_meta_get("wordbank_version", ""))


def set_wordbank_version(version: str) -> None:
    _meta_set("wordbank_version", version)


def refresh_personal_words() -> int:
    """词库释义更新后，把生词表里「从词库复制过来的」释义同步过来。

    用户手动添加或改过的词（source='manual'）不动。
    """
    with db() as connection:
        cursor = connection.execute(
            """
            UPDATE words
               SET meaning = (
                       SELECT wb.meaning FROM wordbank wb
                        WHERE wb.word = words.word COLLATE NOCASE
                   ),
                   phonetic = COALESCE(
                       NULLIF((SELECT wb.phonetic FROM wordbank wb
                                WHERE wb.word = words.word COLLATE NOCASE), ''),
                       phonetic
                   )
             WHERE source != 'manual'
               AND EXISTS (
                       SELECT 1 FROM wordbank wb WHERE wb.word = words.word COLLATE NOCASE
                   )
            """
        )
        return cursor.rowcount


def pron_stats() -> dict:
    with db() as connection:
        row = connection.execute(
            "SELECT COUNT(*) AS n, AVG(score) AS avg_score FROM pron_records"
        ).fetchone()
        recent = connection.execute(
            "SELECT AVG(score) AS avg_score FROM (SELECT score FROM pron_records ORDER BY id DESC LIMIT 10)"
        ).fetchone()
    return {
        "count": int(row["n"] or 0),
        "avg": round(float(row["avg_score"] or 0), 1),
        "recent_avg": round(float(recent["avg_score"] or 0), 1),
    }


# --------------------------------------------------------------------------- #
# 每日统计
# --------------------------------------------------------------------------- #
def bump_daily(**deltas: float) -> None:
    today = date.today().isoformat()
    allowed = {"minutes", "new_words", "reviews", "pron", "conversations", "messages"}
    values = {key: value for key, value in deltas.items() if key in allowed and value}
    if not values:
        return
    with db() as connection:
        connection.execute(
            "INSERT INTO daily (day) VALUES (?) ON CONFLICT(day) DO NOTHING", (today,)
        )
        assignments = ", ".join(f"{key} = {key} + ?" for key in values)
        connection.execute(
            f"UPDATE daily SET {assignments} WHERE day = ?",
            (*values.values(), today),
        )


def get_daily(day: str | None = None) -> dict:
    day = day or date.today().isoformat()
    with db() as connection:
        row = connection.execute("SELECT * FROM daily WHERE day = ?", (day,)).fetchone()
    if row is None:
        return {
            "day": day,
            "minutes": 0.0,
            "new_words": 0,
            "reviews": 0,
            "pron": 0,
            "conversations": 0,
            "messages": 0,
        }
    return {
        "day": row["day"],
        "minutes": float(row["minutes"] or 0),
        "new_words": int(row["new_words"] or 0),
        "reviews": int(row["reviews"] or 0),
        "pron": int(row["pron"] or 0),
        "conversations": int(row["conversations"] or 0),
        "messages": int(row["messages"] or 0),
    }


def daily_series(days: int = 14) -> list[dict]:
    today = date.today()
    start = today - timedelta(days=days - 1)
    with db() as connection:
        rows = connection.execute(
            "SELECT * FROM daily WHERE day >= ? ORDER BY day ASC", (start.isoformat(),)
        ).fetchall()
    found = {row["day"]: row for row in rows}
    series = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).isoformat()
        row = found.get(day)
        series.append(
            {
                "日期": day[5:],
                "复习单词": int(row["reviews"]) if row else 0,
                "跟读句子": int(row["pron"]) if row else 0,
                "对话轮次": int(row["messages"]) if row else 0,
            }
        )
    return series


def streak() -> int:
    """连续学习天数（从今天往前数有活动的日子）。"""
    with db() as connection:
        rows = connection.execute(
            """
            SELECT day FROM daily
            WHERE (reviews + pron + messages + new_words + conversations) > 0
            ORDER BY day DESC
            LIMIT 400
            """
        ).fetchall()
    active = {row["day"] for row in rows}
    if not active:
        return 0
    streak_days = 0
    cursor = date.today()
    # 今天没学也不算断，从今天或昨天开始数
    if cursor.isoformat() not in active:
        cursor = cursor - timedelta(days=1)
    while cursor.isoformat() in active:
        streak_days += 1
        cursor = cursor - timedelta(days=1)
    return streak_days


def totals() -> dict:
    with db() as connection:
        row = connection.execute(
            """
            SELECT COALESCE(SUM(minutes), 0) AS minutes,
                   COALESCE(SUM(reviews), 0) AS reviews,
                   COALESCE(SUM(pron), 0) AS pron,
                   COALESCE(SUM(new_words), 0) AS new_words,
                   COUNT(*) AS active_days
              FROM daily
            """
        ).fetchone()
        conv = connection.execute("SELECT COUNT(*) AS n FROM conversations").fetchone()
    return {
        "minutes": round(float(row["minutes"] or 0), 1),
        "reviews": int(row["reviews"] or 0),
        "pron": int(row["pron"] or 0),
        "new_words": int(row["new_words"] or 0),
        "active_days": int(row["active_days"] or 0),
        "conversations": int(conv["n"] or 0),
    }


def export_all() -> dict:
    with db() as connection:
        tables = {}
        for table in (
            "words",
            "reviews",
            "conversations",
            "messages",
            "pron_records",
            "daily",
            "errors",
        ):
            rows = connection.execute(f"SELECT * FROM {table}").fetchall()
            tables[table] = [dict(row) for row in rows]
    tables["exported_at"] = _now()
    return tables


def reset_learning() -> None:
    """清空学习进度，保留词库。"""
    with db() as connection:
        connection.execute("UPDATE words SET reps = 0, lapses = 0, ease = 2.5, interval_days = 0, mastery = 0, due_at = NULL, last_review = NULL")
        connection.execute("DELETE FROM reviews")
        connection.execute("DELETE FROM pron_records")
        connection.execute("DELETE FROM conversations")
        connection.execute("DELETE FROM messages")
        connection.execute("DELETE FROM daily")
        connection.execute("DELETE FROM errors")


# --------------------------------------------------------------------------- #
# 分级词库（只读参考库，不是个人复习队列）
# --------------------------------------------------------------------------- #
def import_wordbank(items: Iterable[dict], *, replace: bool = False) -> int:
    """把 content/wordbank.json 导入数据库。

    replace=True 时先清空词库表（内容更新后重新同步用）。
    用户自己的生词表（words 表）不受影响，它只存词面。
    """
    rows = [
        (
            item.get("word", ""),
            item.get("phonetic", ""),
            item.get("pos", ""),
            item.get("meaning", ""),
            item.get("tier", "A1"),
            " ".join(item.get("tags") or []),
            int(item.get("freq") or 0),
            1 if item.get("oxford") else 0,
            int(item.get("collins") or 0),
            item.get("example_en", ""),
            item.get("example_cn", ""),
        )
        for item in items
        if item.get("word")
    ]
    if not rows:
        return 0
    with db() as connection:
        if replace:
            connection.execute("DELETE FROM wordbank")
        connection.executemany(
            """
            INSERT OR IGNORE INTO wordbank
                (word, phonetic, pos, meaning, tier, tags, freq, oxford, collins,
                 example_en, example_cn)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return len(rows)


def wordbank_count() -> int:
    with db() as connection:
        row = connection.execute("SELECT COUNT(*) AS n FROM wordbank").fetchone()
    return int(row["n"] or 0)


def wordbank_stats(tier: str | None = None) -> dict:
    with db() as connection:
        if tier:
            row = connection.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN example_en <> '' THEN 1 ELSE 0 END) AS with_example
                  FROM wordbank WHERE tier = ?
                """,
                (tier,),
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN example_en <> '' THEN 1 ELSE 0 END) AS with_example
                  FROM wordbank
                """
            ).fetchone()
        tiers = connection.execute(
            "SELECT tier, COUNT(*) AS n FROM wordbank GROUP BY tier"
        ).fetchall()
    return {
        "total": int(row["total"] or 0),
        "with_example": int(row["with_example"] or 0),
        "tiers": {item["tier"]: int(item["n"]) for item in tiers},
    }


def wordbank_browse(
    tier: str | None = None,
    tag: str | None = None,
    query: str = "",
    *,
    only_new: bool = True,
    limit: int = 60,
    offset: int = 0,
) -> list[sqlite3.Row]:
    """浏览词库。only_new=True 时只返回还没进个人词库的词。"""
    where = ["1 = 1"]
    params: list[Any] = []
    if tier:
        where.append("w.tier = ?")
        params.append(tier)
    if tag:
        where.append("w.tags LIKE ?")
        params.append(f"%{tag}%")
    if query:
        where.append("(w.word LIKE ? OR w.meaning LIKE ?)")
        params.extend([f"%{query}%", f"%{query}%"])
    if only_new:
        where.append("NOT EXISTS (SELECT 1 FROM words p WHERE p.word = w.word)")

    sql = f"SELECT w.* FROM wordbank w WHERE {' AND '.join(where)} ORDER BY w.freq ASC, w.word ASC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with db() as connection:
        return connection.execute(sql, params).fetchall()


def wordbank_count_filtered(
    tier: str | None = None, tag: str | None = None, query: str = "", *, only_new: bool = True
) -> int:
    where = ["1 = 1"]
    params: list[Any] = []
    if tier:
        where.append("w.tier = ?")
        params.append(tier)
    if tag:
        where.append("w.tags LIKE ?")
        params.append(f"%{tag}%")
    if query:
        where.append("(w.word LIKE ? OR w.meaning LIKE ?)")
        params.extend([f"%{query}%", f"%{query}%"])
    if only_new:
        where.append("NOT EXISTS (SELECT 1 FROM words p WHERE p.word = w.word)")
    sql = f"SELECT COUNT(*) AS n FROM wordbank w WHERE {' AND '.join(where)}"
    with db() as connection:
        row = connection.execute(sql, params).fetchone()
    return int(row["n"] or 0)


def wordbank_next(tier: str, limit: int = 10) -> list[sqlite3.Row]:
    """按水平取还没学过的词，词频优先。找不到就放宽到相邻档位。"""
    order = ["A1", "A2", "B1", "B2"]
    index = order.index(tier) if tier in order else 0
    candidates = [order[index]] + [item for item in order if item != order[index]]
    with db() as connection:
        for current in candidates:
            rows = connection.execute(
                """
                SELECT w.* FROM wordbank w
                 WHERE w.tier = ?
                   AND NOT EXISTS (SELECT 1 FROM words p WHERE p.word = w.word)
                 ORDER BY w.freq ASC, w.word ASC
                 LIMIT ?
                """,
                (current, limit),
            ).fetchall()
            if rows:
                return rows
    return []


def wordbank_get(word: str) -> sqlite3.Row | None:
    with db() as connection:
        return connection.execute(
            "SELECT * FROM wordbank WHERE word = ? COLLATE NOCASE", (word.strip(),)
        ).fetchone()


def add_word_from_bank(word: str) -> int | None:
    """把词库里的词加进个人复习队列。"""
    entry = wordbank_get(word)
    if entry is None:
        return None
    word_id = add_word(
        entry["word"],
        meaning=entry["meaning"],
        phonetic=entry["phonetic"],
        pos=entry["pos"],
        example=entry["example_en"],
        example_cn=entry["example_cn"],
        tags=entry["tier"],
        source="bank",
    )
    return word_id


def add_bank_batch(words: Iterable[str]) -> int:
    added = 0
    for word in words:
        if add_word_from_bank(word) is not None:
            added += 1
    if added:
        bump_daily(new_words=added)
    return added


def known_words() -> int:
    """个人词库里已经开始学的词数（用于估算词汇量）。"""
    with db() as connection:
        row = connection.execute(
            "SELECT COUNT(*) AS n FROM words WHERE reps > 0"
        ).fetchone()
    return int(row["n"] or 0)


# --------------------------------------------------------------------------- #
# 错误档案（把每次纠错沉淀下来，才能针对性地复练）
# --------------------------------------------------------------------------- #
def log_error(
    original: str,
    better: str,
    *,
    category: str = "naturalness",
    why: str = "",
    source: str = "conversation",
    scene: str = "",
) -> None:
    original = (original or "").strip()
    better = (better or "").strip()
    if not original or not better:
        return
    if normalize_text(original) == normalize_text(better):
        return
    with db() as connection:
        exists = connection.execute(
            """
            SELECT 1 FROM errors
             WHERE original = ? AND better = ? AND fixed = 0 AND created_at > ?
            """,
            (original, better, (datetime.now() - timedelta(minutes=30)).isoformat(timespec="seconds")),
        ).fetchone()
        if exists:
            return
        connection.execute(
            """
            INSERT INTO errors (category, original, better, why, source, scene, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (category, original, better, why, source, scene, _now()),
        )


def normalize_text(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", (text or "").lower()))


def error_list(category: str | None = None, *, only_open: bool = True, limit: int = 100) -> list[sqlite3.Row]:
    where = ["1 = 1"]
    params: list[Any] = []
    if category and category != "全部":
        where.append("category = ?")
        params.append(category)
    if only_open:
        where.append("fixed = 0")
    params.append(limit)
    sql = f"SELECT * FROM errors WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?"
    with db() as connection:
        return connection.execute(sql, params).fetchall()


def error_stats() -> dict:
    with db() as connection:
        rows = connection.execute(
            "SELECT category, COUNT(*) AS n FROM errors WHERE fixed = 0 GROUP BY category"
        ).fetchall()
        recent = connection.execute(
            """
            SELECT COUNT(*) AS n FROM errors
             WHERE created_at >= ?
            """,
            ((datetime.now() - timedelta(days=7)).isoformat(timespec="seconds"),),
        ).fetchone()
        total = connection.execute("SELECT COUNT(*) AS n FROM errors").fetchone()
        fixed = connection.execute("SELECT COUNT(*) AS n FROM errors WHERE fixed = 1").fetchone()
    return {
        "by_category": {row["category"]: int(row["n"]) for row in rows},
        "open": sum(int(row["n"]) for row in rows),
        "recent_week": int(recent["n"] or 0),
        "total": int(total["n"] or 0),
        "fixed": int(fixed["n"] or 0),
    }


def mark_error_fixed(error_id: int, fixed: bool = True) -> None:
    with db() as connection:
        connection.execute("UPDATE errors SET fixed = ? WHERE id = ?", (1 if fixed else 0, error_id))


def weekday_series(days: int = 7) -> list[dict]:
    """最近 N 天的活动，用于周报。"""
    return daily_series(days)