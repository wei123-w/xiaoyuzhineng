from __future__ import annotations

import sqlite3
import uuid
import os
import json
import time
from datetime import datetime
from pathlib import Path

from xiaoyu_gis.config import DB_PATH, ensure_app_dirs
from xiaoyu_gis.security import CredentialStore


class Database:
    def __init__(self, path: Path = DB_PATH):
        self.path = Path(path)
        self.credentials = CredentialStore()

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self):
        ensure_app_dirs()
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS providers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    model TEXT NOT NULL,
                    secret_ref TEXT NOT NULL,
                    timeout INTEGER NOT NULL DEFAULT 90,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    protocol TEXT NOT NULL DEFAULT 'openai'
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP, mode TEXT NOT NULL DEFAULT 'internal'
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, state TEXT NOT NULL,
                    result TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS agents (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                    system_prompt TEXT NOT NULL, provider_id INTEGER, enabled INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS workflows (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                    definition TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS knowledge_items (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, source_path TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS python_scripts (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'desktop', state TEXT NOT NULL DEFAULT 'draft',
                    output TEXT NOT NULL DEFAULT '', task_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS notifications (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
                    message TEXT NOT NULL DEFAULT '', task_id TEXT NOT NULL DEFAULT '',
                    is_read INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS mcp_operations (
                    operation_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL DEFAULT '',
                    operation_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL,
                    delivery_attempts INTEGER NOT NULL DEFAULT 0,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    expires_at REAL NOT NULL,
                    last_delivery_at REAL NOT NULL DEFAULT 0,
                    started_at TEXT,
                    finished_at TEXT,
                    result TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    output_path TEXT NOT NULL DEFAULT '',
                    cancel_requested INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_mcp_operations_state_expiry
                    ON mcp_operations(state, expires_at, last_delivery_at);
                CREATE TABLE IF NOT EXISTS mcp_operation_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    operation_id TEXT NOT NULL,
                    previous_state TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    message TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_mcp_operation_events_id
                    ON mcp_operation_events(operation_id, id);
                CREATE TABLE IF NOT EXISTS pro_undo_records (
                    task_id TEXT PRIMARY KEY,
                    action_id TEXT NOT NULL,
                    project_uri TEXT NOT NULL,
                    target_key TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    before_json TEXT NOT NULL,
                    after_json TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL DEFAULT 'prepared',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_pro_undo_records_state_time
                    ON pro_undo_records(state, updated_at);
            """)
            db.execute("PRAGMA foreign_keys=ON")
            columns = {row[1] for row in db.execute("PRAGMA table_info(tasks)")}
            for name, declaration in (("started_at", "TEXT"), ("finished_at", "TEXT"),
                                      ("input_summary", "TEXT NOT NULL DEFAULT ''"),
                                      ("output_path", "TEXT NOT NULL DEFAULT ''"),
                                      ("error", "TEXT NOT NULL DEFAULT ''"),
                                      ("progress", "INTEGER NOT NULL DEFAULT 0"),
                                      ("progress_message", "TEXT NOT NULL DEFAULT ''"),
                                      ("elapsed_seconds", "REAL NOT NULL DEFAULT 0"),
                                      ("result_layers_json", "TEXT NOT NULL DEFAULT '[]'"),
                                      ("workflow_plan_json", "TEXT NOT NULL DEFAULT ''"),
                                      ("workflow_step_index", "INTEGER NOT NULL DEFAULT 0"),
                                      ("workflow_step_results_json", "TEXT NOT NULL DEFAULT '[]'")):
                if name not in columns:
                    db.execute(f"ALTER TABLE tasks ADD COLUMN {name} {declaration}")
            provider_columns = {row[1] for row in db.execute("PRAGMA table_info(providers)")}
            if "protocol" not in provider_columns:
                db.execute("ALTER TABLE providers ADD COLUMN protocol TEXT NOT NULL DEFAULT 'openai'")
            conversation_columns = {row[1] for row in db.execute("PRAGMA table_info(conversations)")}
            if "mode" not in conversation_columns:
                db.execute("ALTER TABLE conversations ADD COLUMN mode TEXT NOT NULL DEFAULT 'internal'")
            knowledge_columns = {row[1] for row in db.execute("PRAGMA table_info(knowledge_items)")}
            if "tags" not in knowledge_columns:
                db.execute("ALTER TABLE knowledge_items ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
            if "updated_at" not in knowledge_columns:
                db.execute("ALTER TABLE knowledge_items ADD COLUMN updated_at TEXT")
                db.execute("UPDATE knowledge_items SET updated_at=created_at WHERE updated_at IS NULL")

    def list_providers(self):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM providers ORDER BY is_default DESC, id").fetchall()
        return [self._provider_dict(row, include_secret=False) for row in rows]

    def get_provider(self, provider_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM providers WHERE id=?", (provider_id,)).fetchone()
        return self._provider_dict(row, include_secret=True) if row else None

    def get_default_provider(self):
        with self.connect() as db:
            row = db.execute("SELECT * FROM providers ORDER BY is_default DESC, id LIMIT 1").fetchone()
        return self._provider_dict(row, include_secret=True) if row else None

    def _provider_dict(self, row, include_secret):
        data = dict(row)
        data["is_default"] = bool(data["is_default"])
        data["has_secret"] = bool(self.credentials.get(data["secret_ref"]))
        if include_secret:
            data["api_key"] = self.credentials.get(data["secret_ref"]) or ""
        return data

    def save_provider(self, provider_id, name, base_url, model, secret, timeout, protocol="openai"):
        if not name or not base_url or not model:
            raise ValueError("配置名称、接口地址和模型标识不能为空。")
        base_url = base_url.rstrip("/")
        if not base_url.startswith(("https://", "http://")):
            raise ValueError("接口地址必须以 http:// 或 https:// 开头。")
        if provider_id:
            with self.connect() as db:
                row = db.execute("SELECT secret_ref FROM providers WHERE id=?", (provider_id,)).fetchone()
            if not row:
                provider_id = None
        if provider_id:
            ref = row["secret_ref"]
            if secret:
                self.credentials.set(ref, secret)
            if protocol != "local" and not secret and not self.credentials.get(ref):
                raise ValueError("请填写该模型服务的 API Key。")
            with self.connect() as db:
                db.execute("UPDATE providers SET name=?,base_url=?,model=?,timeout=?,protocol=? WHERE id=?",
                           (name, base_url, model, timeout, protocol, provider_id))
        else:
            if not secret and protocol != "local":
                raise ValueError("新配置需要提供 API 密钥。")
            ref = "xiaoyu-provider-" + uuid.uuid4().hex
            if secret:
                self.credentials.set(ref, secret)
            with self.connect() as db:
                cursor = db.execute("INSERT INTO providers(name,base_url,model,secret_ref,timeout,protocol) VALUES(?,?,?,?,?,?)",
                                    (name, base_url, model, ref, timeout, protocol))
                provider_id = cursor.lastrowid
        return provider_id

    def set_default_provider(self, provider_id):
        with self.connect() as db:
            db.execute("UPDATE providers SET is_default=0")
            db.execute("UPDATE providers SET is_default=1 WHERE id=?", (provider_id,))

    def delete_provider(self, provider_id):
        with self.connect() as db:
            row = db.execute("SELECT secret_ref FROM providers WHERE id=?", (provider_id,)).fetchone()
            if not row:
                return
            reference = row["secret_ref"]
            db.execute("UPDATE agents SET provider_id=NULL WHERE provider_id=?", (provider_id,))
            db.execute("DELETE FROM providers WHERE id=?", (provider_id,))
            replacement = db.execute("SELECT id FROM providers ORDER BY id LIMIT 1").fetchone()
            if replacement:
                db.execute("UPDATE providers SET is_default=1 WHERE id=?", (replacement["id"],))
        try:
            self.credentials.delete(reference)
        except Exception:
            pass

    def create_conversation(self, title="新对话", mode="internal"):
        mode = str(mode or "internal").strip().lower()
        if mode not in {"internal", "external"}:
            raise ValueError("对话模式无效。")
        conversation_id = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO conversations(id,title,mode) VALUES(?,?,?)", (conversation_id, str(title or "新对话")[:80], mode))
        return conversation_id

    def list_conversations(self, limit=50, mode=None):
        limit = max(1, min(int(limit), 500))
        with self.connect() as db:
            if mode in {"internal", "external"}:
                rows = db.execute("SELECT id,title,updated_at,mode FROM conversations WHERE mode=? ORDER BY updated_at DESC LIMIT ?", (mode, limit)).fetchall()
            else:
                rows = db.execute("SELECT id,title,updated_at,mode FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def get_messages(self, conversation_id):
        with self.connect() as db:
            rows = db.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id", (conversation_id,)).fetchall()
        return [dict(row) for row in rows]

    def rename_conversation(self, conversation_id, title):
        title = str(title or "").strip()[:80]
        if not title:
            raise ValueError("对话名称不能为空。")
        with self.connect() as db:
            cursor = db.execute("UPDATE conversations SET title=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (title, str(conversation_id)[:64]))
            if cursor.rowcount == 0:
                raise ValueError("找不到该对话。")

    def delete_conversation(self, conversation_id):
        conversation_id = str(conversation_id or "")[:64]
        with self.connect() as db:
            row = db.execute("SELECT id FROM conversations WHERE id=?", (conversation_id,)).fetchone()
            if not row:
                return False
            db.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
            db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
            db.execute("DELETE FROM settings WHERE key='active_conversation_id' AND value=?", (conversation_id,))
        return True

    def save_message(self, conversation_id, role, content):
        with self.connect() as db:
            db.execute("INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)",
                       (conversation_id, role, content))
            db.execute("UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (conversation_id,))

    def save_agent(self, agent_id, name, description, system_prompt, provider_id=None, enabled=True):
        if not name.strip() or not system_prompt.strip():
            raise ValueError("智能体名称和系统提示词不能为空。")
        agent_id = agent_id or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("""INSERT INTO agents(id,name,description,system_prompt,provider_id,enabled,updated_at)
                VALUES(?,?,?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                description=excluded.description,system_prompt=excluded.system_prompt,
                provider_id=excluded.provider_id,enabled=excluded.enabled,updated_at=CURRENT_TIMESTAMP""",
                       (agent_id, name.strip(), description.strip(), system_prompt.strip(), provider_id, int(enabled)))
        return agent_id

    def list_agents(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM agents ORDER BY name COLLATE NOCASE")]

    def delete_agent(self, agent_id):
        with self.connect() as db:
            db.execute("DELETE FROM agents WHERE id=?", (agent_id,))

    def save_workflow(self, workflow_id, name, description, definition):
        if not name.strip() or not definition:
            raise ValueError("工作流名称和步骤不能为空。")
        workflow_id = workflow_id or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("""INSERT INTO workflows(id,name,description,definition,updated_at)
                VALUES(?,?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                description=excluded.description,definition=excluded.definition,updated_at=CURRENT_TIMESTAMP""",
                       (workflow_id, name.strip(), description.strip(), definition))
        return workflow_id

    def list_workflows(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM workflows ORDER BY name COLLATE NOCASE")]

    def delete_workflow(self, workflow_id):
        with self.connect() as db:
            db.execute("DELETE FROM workflows WHERE id=?", (workflow_id,))

    def save_knowledge_item(self, title, source_path, content, tags="", item_id=None):
        if not title.strip() or not content.strip():
            raise ValueError("知识标题和正文不能为空。")
        item_id = item_id or uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO knowledge_items(id,title,source_path,content,tags,updated_at) VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)",
                       (item_id, title.strip(), source_path or "", content, tags.strip()))
        return item_id

    def update_knowledge_item(self, item_id, title, source_path, content, tags=""):
        if not title.strip() or not content.strip():
            raise ValueError("知识标题和正文不能为空。")
        with self.connect() as db:
            db.execute("UPDATE knowledge_items SET title=?,source_path=?,content=?,tags=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                       (title.strip(), source_path or "", content, tags.strip(), item_id))

    def find_knowledge_duplicate(self, source_path="", content=""):
        with self.connect() as db:
            if source_path:
                row = db.execute("SELECT id,title,source_path FROM knowledge_items WHERE source_path=? LIMIT 1", (source_path,)).fetchone()
                if row:
                    return {**dict(row), "match": "source"}
            if content:
                row = db.execute("SELECT id,title,source_path FROM knowledge_items WHERE content=? LIMIT 1", (content,)).fetchone()
                if row:
                    return {**dict(row), "match": "content"}
        return None

    def search_knowledge(self, query="", limit=100, tag="", sort="relevance"):
        query = query.strip()
        tag = tag.strip()
        terms = list(dict.fromkeys([query] + [part for part in query.split() if part])) if query else []
        score_sql = " + ".join(["(CASE WHEN title LIKE ? THEN 5 ELSE 0 END) + (CASE WHEN content LIKE ? THEN 1 ELSE 0 END) + (CASE WHEN tags LIKE ? THEN 3 ELSE 0 END)" for _ in terms])
        score_values = []
        for term in terms:
            pattern = f"%{term}%"
            score_values.extend([pattern, pattern, pattern])
        clauses, values = [], []
        if query:
            clauses.append("(" + " OR ".join(["title LIKE ? OR content LIKE ? OR tags LIKE ?" for _ in terms]) + ")")
            for term in terms:
                pattern = f"%{term}%"
                values.extend([pattern, pattern, pattern])
        if tag:
            clauses.append("(',' || tags || ',') LIKE ?")
            values.append(f"%,{tag},%")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        ordering = "updated_at DESC" if sort == "recent" or not query else "relevance DESC, updated_at DESC"
        with self.connect() as db:
            rows = db.execute(f"SELECT *,{score_sql if query else '0'} AS relevance FROM knowledge_items{where} ORDER BY {ordering} LIMIT ?",
                              [*score_values, *values, limit]).fetchall()
        return [dict(row) for row in rows]

    def delete_knowledge_item(self, item_id):
        with self.connect() as db:
            db.execute("DELETE FROM knowledge_items WHERE id=?", (item_id,))

    def get_setting(self, key, default=""):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        with self.connect() as db:
            db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))

    def backup_to(self, destination):
        destination = Path(destination).expanduser().resolve()
        if destination == self.path.resolve():
            raise ValueError("备份文件不能覆盖正在使用的数据库。")
        destination.parent.mkdir(parents=True, exist_ok=True)
        source = sqlite3.connect(self.path)
        target = sqlite3.connect(destination)
        try:
            source.backup(target)
            result = target.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise ValueError(f"备份数据库完整性检查失败：{result}")
        finally:
            target.close()
            source.close()
        return destination

    def restore_from(self, backup_path):
        backup_path = Path(backup_path).expanduser().resolve()
        if not backup_path.is_file():
            raise FileNotFoundError(f"找不到数据库备份：{backup_path}")
        if backup_path == self.path.resolve():
            raise ValueError("不能把当前正在使用的数据库恢复为自身。")
        temporary = self.path.with_name(self.path.name + ".restore.tmp")
        source = sqlite3.connect(backup_path)
        try:
            integrity = source.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise ValueError(f"备份数据库损坏：{integrity}")
            required = {"providers", "conversations", "messages", "settings", "tasks", "agents", "workflows", "knowledge_items"}
            existing = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            missing = required - existing
            if missing:
                raise ValueError("备份文件不是兼容的小鱼智能数据库，缺少表：" + "、".join(sorted(missing)))
            target = sqlite3.connect(temporary)
            try:
                source.backup(target)
                check = target.execute("PRAGMA integrity_check").fetchone()[0]
                if check != "ok":
                    raise ValueError(f"恢复副本完整性检查失败：{check}")
            finally:
                target.close()
        finally:
            source.close()
        rollback = self.path.with_name(f"{self.path.stem}.回滚_{datetime.now():%Y%m%d_%H%M%S_%f}{self.path.suffix}")
        self.backup_to(rollback)
        try:
            os.replace(temporary, self.path)
        except Exception:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return rollback

    def clear_tasks(self):
        with self.connect() as db:
            db.execute("DELETE FROM tasks")

    def clear_conversations(self):
        with self.connect() as db:
            db.execute("DELETE FROM messages")
            db.execute("DELETE FROM conversations")

    def get_agent(self, agent_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM agents WHERE id=? AND enabled=1", (agent_id,)).fetchone()
        return dict(row) if row else None

    def start_task(self, name, input_summary=""):
        task_id = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO tasks(id,name,state,input_summary,started_at) VALUES(?,?,'运行中',?,CURRENT_TIMESTAMP)",
                       (task_id, name, input_summary))
        return task_id

    def update_task_progress(self, task_id, progress=None, message="", output_path=None, result_layers=None):
        task_id = str(task_id or "")[:64]
        with self.connect() as db:
            row = db.execute("SELECT started_at,state FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row or row["state"] not in ("运行中", "等待确认"):
                return False
            values = []
            assignments = ["progress_message=?"]
            values.append(str(message or "")[:500])
            if progress is not None:
                assignments.append("progress=?")
                values.append(max(0, min(100, int(progress))))
            if output_path is not None:
                assignments.append("output_path=?")
                values.append(str(output_path)[:2000])
            if result_layers is not None:
                assignments.append("result_layers_json=?")
                values.append(json.dumps(result_layers if isinstance(result_layers, list) else [], ensure_ascii=False))
            assignments.append("elapsed_seconds=CASE WHEN started_at IS NULL THEN elapsed_seconds ELSE MAX(0,(julianday('now')-julianday(started_at))*86400) END")
            values.append(task_id)
            db.execute(f"UPDATE tasks SET {','.join(assignments)} WHERE id=?", values)
        return True

    def update_task_artifacts(self, task_id, output_path=None, result_layers=None, progress=None, progress_message=None, elapsed_seconds=None):
        task_id = str(task_id or "")[:64]
        assignments, values = [], []
        if output_path is not None:
            assignments.append("output_path=?")
            values.append(str(output_path)[:2000])
        if result_layers is not None:
            assignments.append("result_layers_json=?")
            values.append(json.dumps(result_layers if isinstance(result_layers, list) else [], ensure_ascii=False))
        if progress is not None:
            assignments.append("progress=?")
            values.append(max(0, min(100, int(progress))))
        if progress_message is not None:
            assignments.append("progress_message=?")
            values.append(str(progress_message)[:500])
        if elapsed_seconds is not None:
            assignments.append("elapsed_seconds=?")
            values.append(max(0.0, float(elapsed_seconds)))
        if not assignments:
            return False
        values.append(task_id)
        with self.connect() as db:
            cursor = db.execute(f"UPDATE tasks SET {','.join(assignments)} WHERE id=?", values)
        return cursor.rowcount > 0

    def update_task_workflow(self, task_id, plan=None, current_step=None, step_results=None, message=None, error=None):
        task_id = str(task_id or "")[:64]
        assignments, values = [], []
        if plan is not None:
            encoded = json.dumps(plan, ensure_ascii=False, separators=(",", ":"))
            if len(encoded.encode("utf-8")) > 1024 * 1024:
                raise ValueError("工作流计划超过 1 MB，无法安全保存。")
            if not isinstance(plan, dict) or not isinstance(plan.get("steps"), list) or not 1 <= len(plan["steps"]) <= 12:
                raise ValueError("工作流必须包含 1 至 12 个步骤。")
            assignments.append("workflow_plan_json=?")
            values.append(encoded)
        if current_step is not None:
            current_step = int(current_step)
            if not 0 <= current_step <= 12:
                raise ValueError("工作流步骤索引无效。")
            assignments.append("workflow_step_index=?")
            values.append(current_step)
        if step_results is not None:
            encoded_results = json.dumps(step_results if isinstance(step_results, list) else [], ensure_ascii=False, separators=(",", ":"))
            if len(encoded_results.encode("utf-8")) > 256 * 1024:
                raise ValueError("工作流步骤结果超过 256 KB。")
            assignments.append("workflow_step_results_json=?")
            values.append(encoded_results)
        if message is not None:
            assignments.append("progress_message=?")
            values.append(str(message)[:500])
        if error is not None:
            assignments.append("error=?")
            values.append(str(error)[:4000])
        if not assignments:
            return False
        values.append(task_id)
        with self.connect() as db:
            cursor = db.execute(f"UPDATE tasks SET {','.join(assignments)} WHERE id=?", values)
        return cursor.rowcount > 0

    def get_task(self, task_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (str(task_id or "")[:64],)).fetchone()
        return dict(row) if row else None

    def resume_workflow_task(self, task_id):
        task_id = str(task_id or "")[:64]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                return {"accepted": False, "message": "找不到该任务。"}
            if row["state"] != "失败" or not row["workflow_plan_json"]:
                return {"accepted": False, "message": "只有含已保存工作流计划的失败任务可以继续。"}
            try:
                plan = json.loads(row["workflow_plan_json"])
                results = json.loads(row["workflow_step_results_json"] or "[]")
            except (TypeError, json.JSONDecodeError):
                return {"accepted": False, "message": "已保存的工作流记录无法读取。"}
            steps = plan.get("steps", []) if isinstance(plan, dict) else []
            index = int(row["workflow_step_index"] or 0)
            if not isinstance(steps, list) or not steps or not 0 <= index < len(steps):
                return {"accepted": False, "message": "失败步骤位置无效，不能安全恢复。"}
            db.execute("UPDATE tasks SET state='运行中',started_at=CURRENT_TIMESTAMP,finished_at=NULL,error='',progress_message=? WHERE id=?",
                       (f"从第 {index + 1} 步恢复", task_id))
        return {"accepted": True, "task_id": task_id, "plan": plan, "current_step": index, "step_results": results}

    def finish_task(self, task_id, state, result="", output_path="", error="", result_layers=None, progress=None, elapsed_seconds=None):
        with self.connect() as db:
            previous = db.execute("SELECT name,state FROM tasks WHERE id=?", (task_id,)).fetchone()
            db.execute("UPDATE tasks SET state=?,result=?,output_path=?,error=?,finished_at=CURRENT_TIMESTAMP,"
                       "progress=COALESCE(?,progress),progress_message=?,"
                       "elapsed_seconds=COALESCE(?,CASE WHEN started_at IS NULL THEN elapsed_seconds ELSE MAX(0,(julianday('now')-julianday(started_at))*86400) END),"
                       "result_layers_json=COALESCE(?,result_layers_json) WHERE id=?",
                       (state, result, output_path, error, progress if progress is not None else (100 if state == "成功" else None),
                        "任务完成" if state == "成功" else "任务已结束", elapsed_seconds,
                        json.dumps(result_layers, ensure_ascii=False) if result_layers is not None else None, task_id))
            if previous and previous["state"] == "运行中" and state != "运行中":
                try:
                    detail = str(error or result or state).strip()[:1000]
                    notification_id = uuid.uuid4().hex
                    db.execute(
                        "INSERT INTO notifications(id,kind,title,message,task_id) VALUES(?,?,?,?,?)",
                        (notification_id, "task", str(previous["name"])[:120], f"任务{state}。{detail}", str(task_id)[:64]),
                    )
                except sqlite3.Error:
                    # 通知存储故障不得影响 GIS 任务完成记录。
                    pass

    @staticmethod
    def _mcp_operation(row, events=()):
        if not row:
            return None
        item = dict(row)
        try:
            item["payload"] = json.loads(item.pop("payload_json"))
        except (TypeError, json.JSONDecodeError):
            item["payload"] = {}
        item["cancel_requested"] = bool(item.get("cancel_requested"))
        item["events"] = [dict(event) for event in events]
        return item

    def create_mcp_operation(self, operation_id, operation_type, payload, summary, task_name, input_summary="", timeout_seconds=1800):
        operation_id = str(operation_id or "").strip()[:64]
        operation_type = str(operation_type or "").strip()[:40]
        summary = str(summary or "").strip()[:1000]
        if not operation_id or operation_type not in {"pro_action", "geoprocessing"}:
            raise ValueError("MCP 操作标识或类型无效。")
        payload_json = json.dumps(payload or {}, ensure_ascii=False, separators=(",", ":"))
        if len(payload_json.encode("utf-8")) > 256 * 1024:
            raise ValueError("MCP 操作计划不能超过 256 KiB。")
        timeout_seconds = max(60, min(int(timeout_seconds), 1800))
        task_id = uuid.uuid4().hex
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO tasks(id,name,state,input_summary,started_at) VALUES(?,?,'等待确认',?,CURRENT_TIMESTAMP)",
                (task_id, str(task_name or "ArcGIS Pro 操作")[:120], str(input_summary or summary)[:2000]),
            )
            db.execute(
                "INSERT INTO mcp_operations(operation_id,task_id,operation_type,payload_json,summary,state,expires_at) "
                "VALUES(?,?,?,?,?,'queued',?)",
                (operation_id, task_id, operation_type, payload_json, summary, now + timeout_seconds),
            )
            db.execute(
                "INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,'queued','mcp','操作已持久化并进入待投递队列。')",
                (operation_id, ""),
            )
        return task_id

    def get_mcp_operation(self, operation_id, include_events=True):
        operation_id = str(operation_id or "").strip()[:64]
        with self.connect() as db:
            row = db.execute("SELECT * FROM mcp_operations WHERE operation_id=?", (operation_id,)).fetchone()
            events = db.execute(
                "SELECT previous_state,state,source,message,created_at FROM mcp_operation_events WHERE operation_id=? ORDER BY id DESC LIMIT 20",
                (operation_id,),
            ).fetchall() if row and include_events else ()
        return self._mcp_operation(row, reversed(events))

    def list_pending_mcp_operations(self, limit=50):
        self.expire_mcp_operations()
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM mcp_operations WHERE state IN ('queued','received','awaiting_confirmation') "
                "ORDER BY created_at,operation_id LIMIT ?", (max(1, min(int(limit), 100)),)
            ).fetchall()
        return [self._mcp_operation(row, ()) for row in rows]

    def transition_mcp_operation(self, operation_id, state, source="", message="", result=None, error=None, output_path=None):
        allowed = {
            "queued": {"received", "failed", "cancelled", "expired"},
            "received": {"awaiting_confirmation", "failed", "cancelled", "expired"},
            "awaiting_confirmation": {"running", "failed", "cancelled", "expired"},
            "running": {"succeeded", "failed", "cancelled", "needs_reconciliation"},
            "needs_reconciliation": {"succeeded", "failed"},
        }
        terminal = {"succeeded", "failed", "cancelled", "expired"}
        operation_id = str(operation_id or "").strip()[:64]
        state = str(state or "").strip()[:40]
        if state not in set(allowed) | terminal:
            raise ValueError("MCP 操作状态无效。")
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM mcp_operations WHERE operation_id=?", (operation_id,)).fetchone()
            if not row:
                return False
            previous = row["state"]
            if previous == state:
                return True
            # Pro 进程重启后会重新领取仍在等待确认的同一操作；允许其重新回报收件，
            # 但不把持久化状态倒退，也不重复写入事件。
            if previous == "awaiting_confirmation" and state == "received":
                return True
            if state not in allowed.get(previous, set()):
                return False
            if previous in {"queued", "received", "awaiting_confirmation"} and state == "running" and row["expires_at"] <= now:
                db.execute("UPDATE mcp_operations SET state='expired',error='等待 Pro 确认超时',updated_at=CURRENT_TIMESTAMP,finished_at=CURRENT_TIMESTAMP WHERE operation_id=?", (operation_id,))
                db.execute("UPDATE tasks SET state='已过期',error='等待 Pro 确认超时',finished_at=CURRENT_TIMESTAMP WHERE id=?", (row["task_id"],))
                db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,'expired',?,'确认到达时操作已超过有效期。')", (operation_id, previous, str(source or "")[:40]))
                return False
            started_at = "CURRENT_TIMESTAMP" if state == "running" and not row["started_at"] else None
            finished_at = "CURRENT_TIMESTAMP" if state in terminal | {"needs_reconciliation"} else None
            db.execute(
                "UPDATE mcp_operations SET state=?,updated_at=CURRENT_TIMESTAMP,"
                "started_at=CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE started_at END,"
                "finished_at=CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE finished_at END,"
                "result=COALESCE(?,result),error=COALESCE(?,error),output_path=COALESCE(?,output_path),"
                "cancel_requested=CASE WHEN ? IN ('succeeded','failed','cancelled','expired') THEN 0 ELSE cancel_requested END "
                "WHERE operation_id=? AND state=?",
                (state, int(started_at is not None), int(finished_at is not None), result, error, output_path, state, operation_id, previous),
            )
            db.execute(
                "INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,?,?,?)",
                (operation_id, previous, state, str(source or "")[:40], str(message or "")[:1000]),
            )
            if state == "running":
                db.execute("UPDATE tasks SET state='运行中',error='' WHERE id=?", (row["task_id"],))
            elif state in terminal:
                task_state = {"succeeded": "成功", "failed": "失败", "cancelled": "已取消", "expired": "已过期"}[state]
                db.execute(
                    "UPDATE tasks SET state=?,result=COALESCE(?,result),error=COALESCE(?,error),output_path=COALESCE(?,output_path),finished_at=CURRENT_TIMESTAMP WHERE id=?",
                    (task_state, result, error, output_path, row["task_id"]),
                )
            elif state == "needs_reconciliation":
                db.execute("UPDATE tasks SET state='待核验',error=COALESCE(?,error),finished_at=CURRENT_TIMESTAMP WHERE id=?", (error, row["task_id"]))
        return True

    def claim_mcp_operations(self, limit=20, retry_interval=15, max_attempts=3):
        now = time.time()
        retry_interval = max(5, min(int(retry_interval), 60))
        max_attempts = max(1, min(int(max_attempts), 5))
        claimed = []
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            expired = db.execute(
                "SELECT operation_id,task_id,state FROM mcp_operations WHERE state IN ('queued','received','awaiting_confirmation') AND expires_at<=?",
                (now,),
            ).fetchall()
            for item in expired:
                db.execute("UPDATE mcp_operations SET state='expired',updated_at=CURRENT_TIMESTAMP,finished_at=CURRENT_TIMESTAMP WHERE operation_id=?", (item["operation_id"],))
                db.execute("UPDATE tasks SET state='已过期',error='等待 Pro 确认超时',finished_at=CURRENT_TIMESTAMP WHERE id=?", (item["task_id"],))
                db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,'expired','bridge','等待 Pro 确认超过 30 分钟。')", (item["operation_id"], item["state"]))
            rows = db.execute(
                "SELECT * FROM mcp_operations WHERE state IN ('queued','received','awaiting_confirmation') AND expires_at>? "
                "AND last_delivery_at<=? ORDER BY created_at,operation_id LIMIT ?",
                (now, now - retry_interval, max(1, min(int(limit), 50))),
            ).fetchall()
            for row in rows:
                if row["state"] == "queued" and row["delivery_attempts"] >= max_attempts:
                    db.execute("UPDATE mcp_operations SET state='failed',error='ArcGIS Pro 未在 3 次投递内确认收件',updated_at=CURRENT_TIMESTAMP,finished_at=CURRENT_TIMESTAMP WHERE operation_id=?", (row["operation_id"],))
                    db.execute("UPDATE tasks SET state='失败',error='ArcGIS Pro 未确认收件',finished_at=CURRENT_TIMESTAMP WHERE id=?", (row["task_id"],))
                    db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,'failed','bridge','自动投递 3 次仍未收到 Pro 回执。')", (row["operation_id"], row["state"]))
                    continue
                db.execute(
                    "UPDATE mcp_operations SET last_delivery_at=?,delivery_attempts=delivery_attempts+? WHERE operation_id=?",
                    (now, 1 if row["state"] == "queued" else 0, row["operation_id"]),
                )
                row_data = dict(row)
                row_data["delivery_attempts"] += 1 if row["state"] == "queued" else 0
                row_data["last_delivery_at"] = now
                claimed.append(self._mcp_operation(row_data, ()))
        return claimed

    def request_cancel_mcp_operation(self, operation_id, source="mcp"):
        operation = self.get_mcp_operation(operation_id, include_events=False)
        if not operation:
            return {"accepted": False, "state": "unknown", "message": "找不到该操作。"}
        if operation["state"] in {"queued", "received", "awaiting_confirmation"}:
            accepted = self.transition_mcp_operation(operation_id, "cancelled", source, "用户在执行前取消了操作。", error="用户取消")
            return {"accepted": accepted, "state": "cancelled" if accepted else operation["state"], "message": "操作已取消，尚未执行。" if accepted else "操作状态已变化，请重新查询。"}
        if operation["state"] == "cancelled":
            return {"accepted": True, "state": "cancelled", "message": "该操作已取消。"}
        if operation["state"] == "running":
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("UPDATE mcp_operations SET cancel_requested=1,updated_at=CURRENT_TIMESTAMP WHERE operation_id=? AND state='running'", (str(operation_id)[:64],))
                db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,'running','running',?,'已向 ArcGIS Pro 发出停止请求。')", (str(operation_id)[:64], str(source or "")[:40]))
            return {"accepted": True, "state": "running", "cancel_requested": True, "message": "已请求停止；不会回滚已产生的数据修改。"}
        return {"accepted": False, "state": operation["state"], "message": "该操作已结束，不能取消。"}

    def retry_mcp_operation(self, operation_id, source="mcp"):
        now = time.time()
        operation_id = str(operation_id or "").strip()[:64]
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM mcp_operations WHERE operation_id=?", (operation_id,)).fetchone()
            if not row:
                return {"accepted": False, "state": "unknown", "message": "找不到该操作。"}
            if row["state"] != "failed" or row["started_at"] or row["expires_at"] <= now:
                return {"accepted": False, "state": row["state"], "message": "只有未开始执行且未过期的投递失败操作可以重试。"}
            db.execute(
                "UPDATE mcp_operations SET state='queued',delivery_attempts=0,retry_count=retry_count+1,last_delivery_at=0,error='',result='',cancel_requested=0,updated_at=CURRENT_TIMESTAMP,finished_at=NULL WHERE operation_id=?",
                (operation_id,),
            )
            db.execute("UPDATE tasks SET state='等待确认',error='',finished_at=NULL WHERE id=?", (row["task_id"],))
            db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,'queued',?,'用户请求安全重试投递。')", (operation_id, row["state"], str(source or "")[:40]))
        return {"accepted": True, "state": "queued", "operation_id": operation_id, "retry_count": row["retry_count"] + 1}

    def recover_interrupted_mcp_operations(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT operation_id,task_id FROM mcp_operations WHERE state='running'").fetchall()
            for row in rows:
                db.execute("UPDATE mcp_operations SET state='needs_reconciliation',error='桌面端重启时操作仍处于执行中，需核验工程状态',updated_at=CURRENT_TIMESTAMP,finished_at=CURRENT_TIMESTAMP WHERE operation_id=?", (row["operation_id"],))
                db.execute("UPDATE tasks SET state='待核验',error='桌面端重启时操作仍处于执行中，需核验工程状态',finished_at=CURRENT_TIMESTAMP WHERE id=?", (row["task_id"],))
                db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,'running','needs_reconciliation','startup','进程重启前未收到操作终态；禁止自动重放。')", (row["operation_id"],))
        return len(rows)

    def expire_mcp_operations(self):
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT operation_id,task_id,state FROM mcp_operations WHERE state IN ('queued','received','awaiting_confirmation') AND expires_at<=?", (now,)).fetchall()
            for row in rows:
                db.execute("UPDATE mcp_operations SET state='expired',error='等待 Pro 确认超时',updated_at=CURRENT_TIMESTAMP,finished_at=CURRENT_TIMESTAMP WHERE operation_id=?", (row["operation_id"],))
                db.execute("UPDATE tasks SET state='已过期',error='等待 Pro 确认超时',finished_at=CURRENT_TIMESTAMP WHERE id=?", (row["task_id"],))
                db.execute("INSERT INTO mcp_operation_events(operation_id,previous_state,state,source,message) VALUES(?,?,'expired','bridge','等待 Pro 确认超过 30 分钟。')", (row["operation_id"], row["state"]))
        return len(rows)

    @staticmethod
    def _pro_undo_record(row):
        if not row:
            return None
        item = dict(row)
        for column in ("before_json", "after_json"):
            raw = item.pop(column, "")
            try:
                item[column.removesuffix("_json")] = json.loads(raw) if raw else {}
            except (TypeError, json.JSONDecodeError):
                item[column.removesuffix("_json")] = {}
        return item

    def prepare_pro_undo_record(self, task_id, action_id, project_uri, target_key, description, before_state):
        task_id = str(task_id or "").strip()[:64]
        action_id = str(action_id or "").strip()[:80]
        project_uri = str(project_uri or "").strip()[:2000]
        target_key = str(target_key or "").strip()[:500]
        if not task_id or not action_id or not project_uri or not target_key:
            raise ValueError("撤销记录缺少任务、工程或目标标识。")
        before_json = json.dumps(before_state or {}, ensure_ascii=False, separators=(",", ":"))
        if len(before_json.encode("utf-8")) > 4 * 1024 * 1024:
            raise ValueError("操作前状态过大，不能安全保存撤销点。")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "INSERT INTO pro_undo_records(task_id,action_id,project_uri,target_key,description,before_json,after_json,state) "
                "VALUES(?,?,?,?,?,?,?,'prepared')",
                (task_id, action_id, project_uri, target_key, str(description or "")[:500], before_json, ""),
            )
        return task_id

    def complete_pro_undo_record(self, task_id, after_state):
        after_json = json.dumps(after_state or {}, ensure_ascii=False, separators=(",", ":"))
        if len(after_json.encode("utf-8")) > 4 * 1024 * 1024:
            raise ValueError("操作后状态过大，撤销记录无法启用。")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                "UPDATE pro_undo_records SET after_json=?,state='available',updated_at=CURRENT_TIMESTAMP "
                "WHERE task_id=? AND state='prepared'",
                (after_json, str(task_id or "").strip()[:64]),
            )
            return cursor.rowcount == 1

    def get_pro_undo_record(self, task_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM pro_undo_records WHERE task_id=?", (str(task_id or "").strip()[:64],)).fetchone()
        return self._pro_undo_record(row)

    def list_pro_undo_records(self, limit=20):
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM pro_undo_records WHERE state='available' ORDER BY rowid DESC LIMIT ?",
                (max(1, min(int(limit), 50)),),
            ).fetchall()
        return [self._pro_undo_record(row) for row in rows]

    def finish_pro_undo_record(self, task_id, state):
        if state not in {"undone", "stale", "failed"}:
            raise ValueError("撤销记录状态无效。")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                "UPDATE pro_undo_records SET state=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=? AND state='available'",
                (state, str(task_id or "").strip()[:64]),
            )
            return cursor.rowcount == 1

    def add_notification(self, kind, title, message="", task_id=None):
        notification_id = uuid.uuid4().hex
        kind = str(kind or "system")[:30]
        title = str(title or "系统通知").strip()[:120]
        message = str(message or "").strip()[:1000]
        if not title:
            raise ValueError("通知标题不能为空。")
        with self.connect() as db:
            db.execute(
                "INSERT INTO notifications(id,kind,title,message,task_id) VALUES(?,?,?,?,?)",
                (notification_id, kind, title, message, str(task_id or "")[:64]),
            )
        return notification_id

    def list_notifications(self, limit=50):
        limit = max(1, min(int(limit), 50))
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM notifications ORDER BY created_at DESC,id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{**dict(row), "is_read": bool(row["is_read"])} for row in rows]

    def count_unread_notifications(self):
        with self.connect() as db:
            row = db.execute("SELECT COUNT(*) FROM notifications WHERE is_read=0").fetchone()
        return int(row[0])

    def mark_notification_read(self, notification_id):
        with self.connect() as db:
            db.execute("UPDATE notifications SET is_read=1 WHERE id=?", (str(notification_id)[:64],))

    def mark_all_notifications_read(self):
        with self.connect() as db:
            db.execute("UPDATE notifications SET is_read=1 WHERE is_read=0")

    def clear_read_notifications(self):
        with self.connect() as db:
            cursor = db.execute("DELETE FROM notifications WHERE is_read=1")
        return cursor.rowcount

    def list_tasks(self, query="", state="全部", limit=500):
        clauses, values = [], []
        if query.strip():
            pattern = f"%{query.strip()}%"
            clauses.append("(name LIKE ? OR input_summary LIKE ? OR result LIKE ? OR output_path LIKE ? OR error LIKE ?)")
            values.extend([pattern] * 5)
        if state and state != "全部":
            clauses.append("state=?")
            values.append(state)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        values.append(limit)
        with self.connect() as db:
            rows = db.execute(f"SELECT * FROM tasks{where} ORDER BY COALESCE(started_at,created_at) DESC LIMIT ?", values).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _python_script_dict(row):
        return dict(row) if row else None

    def list_python_scripts(self):
        with self.connect() as db:
            rows = db.execute(
                "SELECT id,name,source,state,task_id,created_at,updated_at,LENGTH(code) AS code_chars "
                "FROM python_scripts ORDER BY updated_at DESC,name COLLATE NOCASE"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_python_script(self, script_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM python_scripts WHERE id=?", (str(script_id),)).fetchone()
        return self._python_script_dict(row)

    def save_python_script(self, script_id, name, code, source="desktop"):
        name = str(name or "").strip()[:120]
        code = str(code or "")
        source = str(source or "desktop")
        if not name:
            raise ValueError("脚本名称不能为空。")
        if len(code.encode("utf-8")) > 1024 * 1024:
            raise ValueError("脚本源码不能超过 1 MiB。")
        if source not in {"desktop", "plugin"}:
            raise ValueError("脚本来源无效。")
        with self.connect() as db:
            if script_id:
                script_id = str(script_id)[:64]
                row = db.execute("SELECT state FROM python_scripts WHERE id=?", (script_id,)).fetchone()
                if not row:
                    raise ValueError("找不到要更新的脚本。")
                db.execute(
                    "UPDATE python_scripts SET name=?,code=?,source=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (name, code, source, script_id),
                )
            else:
                script_id = uuid.uuid4().hex
                db.execute(
                    "INSERT INTO python_scripts(id,name,code,source,state) VALUES(?,?,?,?,'draft')",
                    (script_id, name, code, source),
                )
            row = db.execute("SELECT * FROM python_scripts WHERE id=?", (script_id,)).fetchone()
        return self._python_script_dict(row)

    def update_python_script_state(self, script_id, state, output="", task_id=None, append_output=False):
        allowed_states = {"draft", "running", "succeeded", "failed", "canceled"}
        state = str(state or "")
        if state not in allowed_states:
            raise ValueError("脚本运行状态无效。")
        output = str(output or "")
        if len(output.encode("utf-8")) > 256 * 1024:
            output = output.encode("utf-8")[-256 * 1024:].decode("utf-8", errors="ignore")
        script_id = str(script_id)[:64]
        with self.connect() as db:
            row = db.execute("SELECT output FROM python_scripts WHERE id=?", (script_id,)).fetchone()
            if not row:
                raise ValueError("找不到要更新的脚本。")
            if append_output:
                output = row["output"] + output
                encoded = output.encode("utf-8")
                if len(encoded) > 256 * 1024:
                    output = encoded[-256 * 1024:].decode("utf-8", errors="ignore")
            if task_id is None:
                db.execute(
                    "UPDATE python_scripts SET state=?,output=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (state, output, script_id),
                )
            else:
                db.execute(
                    "UPDATE python_scripts SET state=?,output=?,task_id=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (state, output, str(task_id)[:64], script_id),
                )
            row = db.execute("SELECT * FROM python_scripts WHERE id=?", (script_id,)).fetchone()
        return self._python_script_dict(row)

    def delete_python_script(self, script_id):
        with self.connect() as db:
            cursor = db.execute("DELETE FROM python_scripts WHERE id=? AND state!='running'", (str(script_id)[:64],))
        return cursor.rowcount > 0
