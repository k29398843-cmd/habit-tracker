#!/usr/bin/env python3
import http.server
import json
import sqlite3
import os
import uuid
from datetime import datetime

PORT = int(os.environ.get("PORT", 3000))
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'habits.db')

# ── Database ──────────────────────────────────────────
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
conn.execute('PRAGMA journal_mode = WAL')
conn.execute('PRAGMA foreign_keys = ON')
conn.execute('''CREATE TABLE IF NOT EXISTS habits (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
)''')
conn.execute('''CREATE TABLE IF NOT EXISTS records (
    habit_id TEXT NOT NULL,
    date TEXT NOT NULL,
    PRIMARY KEY (habit_id, date),
    FOREIGN KEY (habit_id) REFERENCES habits(id) ON DELETE CASCADE
)''')
conn.commit()


def today():
    return datetime.now().strftime('%Y-%m-%d')


# ── HTTP Handler ──────────────────────────────────────
class HabitHandler(http.server.BaseHTTPRequestHandler):

    # ── Routing ──
    def do_GET(self):
        if self.path == '/api/habits':
            return self.handle_get_habits()
        self.serve_static()

    def do_POST(self):
        data = self.read_json()
        if self.path == '/api/habits':
            return self.handle_add_habit(data)
        if self.path == '/api/toggle':
            return self.handle_toggle(data)
        self.send_json(404, {'error': 'Not found'})

    def do_DELETE(self):
        if self.path.startswith('/api/habits/'):
            habit_id = self.path.split('/api/habits/', 1)[1]
            return self.handle_delete_habit(habit_id)
        self.send_json(404, {'error': 'Not found'})

    # ── API handlers ──
    def handle_get_habits(self):
        today_str = today()
        cur = conn.execute('''
            SELECT h.id, h.name, h.created_at,
                   CASE WHEN r.habit_id IS NOT NULL THEN 1 ELSE 0 END
            FROM habits h
            LEFT JOIN records r ON r.habit_id = h.id AND r.date = ?
            ORDER BY h.created_at ASC
        ''', (today_str,))
        rows = [{'id': r[0], 'name': r[1], 'created_at': r[2], 'done': bool(r[3])}
                for r in cur.fetchall()]
        self.send_json(200, rows)

    def handle_add_habit(self, data):
        name = (data.get('name') or '').strip()
        if not name:
            return self.send_json(400, {'error': '习惯名称不能为空'})
        habit_id = str(uuid.uuid4())
        created_at = datetime.now().isoformat()
        conn.execute('INSERT INTO habits (id, name, created_at) VALUES (?, ?, ?)',
                     (habit_id, name, created_at))
        conn.commit()
        self.send_json(201, {'id': habit_id, 'name': name,
                             'created_at': created_at, 'done': False})

    def handle_delete_habit(self, habit_id):
        conn.execute('DELETE FROM habits WHERE id = ?', (habit_id,))
        conn.commit()
        self.send_json(200, {'success': True})

    def handle_toggle(self, data):
        habit_id = data.get('habitId')
        if not habit_id:
            return self.send_json(400, {'error': '缺少 habitId'})
        today_str = today()
        cur = conn.execute('SELECT 1 FROM records WHERE habit_id = ? AND date = ?',
                           (habit_id, today_str))
        if cur.fetchone():
            conn.execute('DELETE FROM records WHERE habit_id = ? AND date = ?',
                         (habit_id, today_str))
            done = False
        else:
            conn.execute('INSERT INTO records (habit_id, date) VALUES (?, ?)',
                         (habit_id, today_str))
            done = True
        conn.commit()
        self.send_json(200, {'habitId': habit_id, 'done': done})

    # ── Static file serving ──
    def serve_static(self):
        path = self.path
        if path == '/':
            path = '/index.html'

        root = os.path.dirname(os.path.abspath(__file__))
        filepath = os.path.normpath(os.path.join(root, path.lstrip('/'))).rstrip('/')

        if not filepath.startswith(root) or not os.path.isfile(filepath):
            self.send_error(404)
            return

        ext = os.path.splitext(filepath)[1].lower()
        ctype = {
            '.html': 'text/html; charset=utf-8',
            '.js':   'application/javascript; charset=utf-8',
            '.css':  'text/css; charset=utf-8',
            '.json': 'application/json; charset=utf-8',
            '.png':  'image/png',
            '.jpg':  'image/jpeg',
            '.svg':  'image/svg+xml',
            '.ico':  'image/x-icon',
        }.get(ext, 'application/octet-stream')

        with open(filepath, 'rb') as f:
            content = f.read()
        self.send_response(200)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    # ── Helpers ──
    def read_json(self):
        length = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(length) if length else b'{}'
        return json.loads(raw) if raw else {}

    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f'[{datetime.now().strftime("%H:%M:%S")}] {fmt % args}')


# ── Start ─────────────────────────────────────────────
if __name__ == '__main__':
    server = http.server.ThreadingHTTPServer(('0.0.0.0', PORT), HabitHandler)
    print(f'✅ 习惯打卡已启动 → http://localhost:{PORT}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n👋 服务已关闭')
        conn.close()
        server.server_close()
