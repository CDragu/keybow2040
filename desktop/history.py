"""Versioned local workspace history. Separate from pairing secrets and audit."""
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

SCHEMA_VERSION = 1


def canonical_directory(path):
    directory = Path(path).expanduser().resolve()
    if not directory.is_dir():
        raise ValueError("Choose an existing project folder.")
    return os.path.normcase(str(directory))


class HistoryStore:
    def __init__(self, path=":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=0.25)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        try:
            self._initialize()
        except Exception:
            self.db.close()
            raise

    def _initialize(self):
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise ValueError("Workspace history was created by a newer app. Preserve it and update Keybow.")
        if version == 0:
            self.db.executescript("""
                BEGIN;
                CREATE TABLE projects(id TEXT PRIMARY KEY, directory TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL);
                CREATE TABLE conversations(id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id), title TEXT NOT NULL,
                    backend TEXT NOT NULL CHECK(backend IN ('real','simulator')),
                    thread_id TEXT, draft TEXT NOT NULL DEFAULT '',
                    readonly_reason TEXT NOT NULL DEFAULT '',
                    pinned INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
                    created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                    updated TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
                CREATE TABLE turns(id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    state TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT '',
                    created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
                CREATE TABLE messages(id INTEGER PRIMARY KEY,
                    turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                    content TEXT NOT NULL, UNIQUE(turn_id,role));
                CREATE INDEX turn_conversation ON turns(conversation_id);
                CREATE TABLE slots(slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 1 AND 4),
                    conversation_id TEXT UNIQUE REFERENCES conversations(id) ON DELETE SET NULL);
                INSERT INTO slots(slot) VALUES(1),(2),(3),(4);
                CREATE TABLE preferences(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                PRAGMA user_version=1;
                COMMIT;
            """)
        with self.db:
            self.db.execute("UPDATE turns SET state='interrupted', outcome=? "
                            "WHERE state IN ('working','approval')",
                            ("Previous run interrupted; approvals are stale. Submit a new request to continue.",))

    def project(self, directory):
        path = canonical_directory(directory)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO projects(id,directory,title) VALUES(?,?,?)",
                            (uuid4().hex, path, Path(path).name or path))
        return dict(self.db.execute("SELECT * FROM projects WHERE directory=?", (path,)).fetchone())

    def projects(self):
        return [dict(row) for row in self.db.execute("SELECT * FROM projects ORDER BY title,directory")]

    def create_chat(self, project_id, title, backend="real"):
        if not title.strip() or backend not in ("real", "simulator"):
            raise ValueError("A chat needs a title and a supported backend.")
        identity = uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO conversations(id,project_id,title,backend) VALUES(?,?,?,?)",
                            (identity, project_id, title.strip(), backend))
        return identity

    def chat(self, identity):
        row = self.db.execute("SELECT c.*,p.directory FROM conversations c JOIN projects p "
                              "ON p.id=c.project_id WHERE c.id=?", (identity,)).fetchone()
        if row is None:
            raise ValueError("This conversation no longer exists.")
        return dict(row)

    def chats(self, search="", *, archived=False, project_id=None):
        query = "SELECT c.*,p.directory FROM conversations c JOIN projects p ON p.id=c.project_id WHERE c.archived=?"
        args = [int(archived)]
        if project_id:
            query += " AND c.project_id=?"
            args.append(project_id)
        if search.strip():
            literal = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = "%" + literal + "%"
            query += " AND (c.title LIKE ? ESCAPE '\\' OR c.draft LIKE ? ESCAPE '\\' OR p.directory LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM turns t JOIN messages m ON m.turn_id=t.id WHERE t.conversation_id=c.id AND m.content LIKE ? ESCAPE '\\'))"
            args.extend([like] * 4)
        query += " ORDER BY c.pinned DESC,c.updated DESC,c.id"
        return [dict(row) for row in self.db.execute(query, args)]

    def update_chat(self, identity, **fields):
        allowed = {"draft", "thread_id", "readonly_reason", "pinned", "archived", "title"}
        if not fields or not fields.keys() <= allowed:
            raise ValueError("Unsupported conversation metadata.")
        self.chat(identity)
        with self.db:
            if fields.get('archived'):
                self.db.execute("UPDATE slots SET conversation_id=NULL WHERE conversation_id=?", (identity,))
            self.db.execute("UPDATE conversations SET " + ",".join(key + "=?" for key in fields)
                            + ",updated=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                            (*fields.values(), identity))

    def preference(self, key, default=None):
        row = self.db.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_preference(self, key, value):
        with self.db:
            self.db.execute("INSERT INTO preferences(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, str(value)))

    def slots(self):
        return dict(self.db.execute("SELECT slot,conversation_id FROM slots ORDER BY slot").fetchall())

    def assign(self, slot, identity):
        if slot not in (1, 2, 3, 4):
            raise ValueError("Choose a slot from 1 to 4.")
        if identity and self.chat(identity)["archived"]:
            raise ValueError("Restore the archived chat before assigning it.")
        with self.db:
            if identity:
                self.db.execute("UPDATE slots SET conversation_id=NULL WHERE conversation_id=?", (identity,))
            self.db.execute("UPDATE slots SET conversation_id=? WHERE slot=?", (identity, slot))

    def delete_chat(self, identity):
        with self.db:
            self.db.execute("DELETE FROM conversations WHERE id=?", (identity,))
            self.db.execute("DELETE FROM preferences WHERE key='selected_chat' AND value=?", (identity,))

    def begin_turn(self, identity, prompt):
        self.chat(identity)
        turn = uuid4().hex
        with self.db:
            self.db.execute("INSERT INTO turns(id,conversation_id,state) VALUES(?,?,'working')", (turn, identity))
            self.db.execute("INSERT INTO messages(turn_id,role,content) VALUES(?,'user',?)", (turn, prompt))
            self.db.execute("INSERT INTO messages(turn_id,role,content) VALUES(?,'assistant','')", (turn,))
        return turn

    def snapshot(self, turn, output, state, outcome, *, thread_id=None):
        with self.db:
            self.db.execute("UPDATE messages SET content=? WHERE turn_id=? AND role='assistant'", (output, turn))
            self.db.execute("UPDATE turns SET state=?,outcome=? WHERE id=?", (state, outcome, turn))
            if thread_id:
                self.db.execute("UPDATE conversations SET thread_id=? WHERE id=(SELECT conversation_id FROM turns WHERE id=?)",
                                (thread_id, turn))

    def turns(self, identity):
        return [dict(row) for row in self.db.execute("""
            SELECT t.*,u.content AS prompt,a.content AS output FROM turns t
            JOIN messages u ON u.turn_id=t.id AND u.role='user'
            JOIN messages a ON a.turn_id=t.id AND a.role='assistant'
            WHERE t.conversation_id=? ORDER BY t.rowid
        """, (identity,))]

    def latest_result(self, identity):
        row = self.db.execute('SELECT id,state FROM turns WHERE conversation_id=? ORDER BY rowid DESC LIMIT 1',
                              (identity,)).fetchone()
        return dict(row) if row else None

    def export_markdown(self, identity):
        chat = self.chat(identity)
        parts = [f"# {chat['title']}", f"Project: {chat['directory']}", f"Backend: {chat['backend']}"]
        for turn in self.turns(identity):
            parts.extend(["## You", turn['prompt'], "## Assistant", turn['output'],
                          f"Status: {turn['state']} · {turn['outcome']}"])
        return "\n\n".join(parts) + "\n"

    def close(self):
        self.db.close()
