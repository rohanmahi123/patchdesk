from flask import Flask, request, jsonify, render_template, session, send_from_directory
from flask_cors import CORS
import sqlite3, os, hashlib, secrets
from datetime import datetime
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = "patchdesk-secret-change-in-prod"
CORS(app, supports_credentials=True)

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "patchdesk.db")
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
ALLOWED    = {"png","jpg","jpeg","gif","webp"}
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ── DB ───────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db(); c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        created_at TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        type TEXT DEFAULT 'bug',
        priority TEXT DEFAULT 'medium',
        status TEXT DEFAULT 'open',
        raised_by TEXT NOT NULL,
        assigned_to TEXT,
        resolved_by TEXT,
        parent_id INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        FOREIGN KEY (parent_id) REFERENCES tickets(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS ticket_images (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL,
        filename TEXT NOT NULL,
        FOREIGN KEY (ticket_id) REFERENCES tickets(id))""")
    c.execute("""CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        ticket_id INTEGER NOT NULL,
        author TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (ticket_id) REFERENCES tickets(id))""")
    conn.commit()
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        now = datetime.utcnow().isoformat()
        for u,p,r in [("frontend","frontend123","member"),("backend","backend123","admin")]:
            conn.execute("INSERT INTO users (username,password,role,created_at) VALUES (?,?,?,?)",
                         (u, _hash(p), r, now))
        conn.commit()
    conn.close()

def _hash(pw): return hashlib.sha256(pw.encode()).hexdigest()
def allowed_file(fn): return '.' in fn and fn.rsplit('.',1)[1].lower() in ALLOWED

def login_required(f):
    from functools import wraps
    @wraps(f)
    def dec(*a,**kw):
        if "user" not in session: return jsonify({"error":"Unauthorized"}),401
        return f(*a,**kw)
    return dec

def can_see_ticket(ticket, username, role):
    """Visibility rule:
    - Admin sees all
    - Unassigned tickets visible to all
    - Assigned tickets only visible to assigned user + raiser
    """
    if role == "admin": return True
    if not ticket["assigned_to"] or ticket["assigned_to"] == "Unassigned": return True
    return ticket["assigned_to"] == username or ticket["raised_by"] == username

def ticket_is_locked(ticket):
    return ticket["status"] == "done"

init_db()

# ── STATIC ───────────────────────────────────────────────────
@app.route("/")
def index(): return render_template("index.html")

@app.route("/uploads/<path:filename>")
def uploaded_file(filename): return send_from_directory(UPLOAD_DIR, filename)

# ── AUTH ─────────────────────────────────────────────────────
@app.route("/api/auth/login", methods=["POST"])
def login():
    d = request.json or {}
    username = d.get("username","").strip().lower()
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE username=? AND password=?",
                        (username, _hash(d.get("password","")))).fetchone()
    conn.close()
    if not user: return jsonify({"error":"Invalid username or password"}),401
    session["user"] = {"id":user["id"],"username":user["username"],"role":user["role"]}
    return jsonify({"username":user["username"],"role":user["role"]})

@app.route("/api/auth/logout", methods=["POST"])
def logout(): session.clear(); return jsonify({"ok":True})

@app.route("/api/auth/me")
def me():
    if "user" not in session: return jsonify({"error":"Not logged in"}),401
    return jsonify(session["user"])

@app.route("/api/auth/register", methods=["POST"])
@login_required
def register():
    if session["user"]["role"] != "admin": return jsonify({"error":"Forbidden"}),403
    d = request.json or {}
    username = d.get("username","").strip().lower()
    password = d.get("password","")
    role     = d.get("role","member")
    if not username or not password: return jsonify({"error":"username and password required"}),400
    try:
        conn = get_db()
        conn.execute("INSERT INTO users (username,password,role,created_at) VALUES (?,?,?,?)",
                     (username,_hash(password),role,datetime.utcnow().isoformat()))
        conn.commit(); conn.close()
        return jsonify({"username":username,"role":role}),201
    except sqlite3.IntegrityError:
        return jsonify({"error":"Username already exists"}),409

@app.route("/api/auth/users")
@login_required
def list_users():
    conn = get_db()
    users = [{"id":r["id"],"username":r["username"],"role":r["role"]}
             for r in conn.execute("SELECT id,username,role FROM users ORDER BY id").fetchall()]
    conn.close(); return jsonify(users)

# ── TICKETS ──────────────────────────────────────────────────
def enrich(ticket, conn):
    t = dict(ticket)
    t["images"]   = [r[0] for r in conn.execute(
        "SELECT filename FROM ticket_images WHERE ticket_id=?", (t["id"],)).fetchall()]
    t["comments"] = [dict(r) for r in conn.execute(
        "SELECT * FROM comments WHERE ticket_id=? ORDER BY created_at ASC", (t["id"],)).fetchall()]
    # children (thread tickets)
    t["children"] = [{"id":r["id"],"title":r["title"],"status":r["status"]}
                     for r in conn.execute(
        "SELECT id,title,status FROM tickets WHERE parent_id=? ORDER BY created_at ASC",(t["id"],)).fetchall()]
    return t

@app.route("/api/tickets", methods=["GET"])
@login_required
def get_tickets():
    me = session["user"]
    conn = get_db()
    status   = request.args.get("status")
    priority = request.args.get("priority")
    q = "SELECT * FROM tickets WHERE 1=1"
    params = []
    if status:   q += " AND status=?";   params.append(status)
    if priority: q += " AND priority=?"; params.append(priority)
    q += " ORDER BY created_at DESC"
    rows = conn.execute(q, params).fetchall()
    tickets = []
    for row in rows:
        t = dict(row)
        t["images"] = [r[0] for r in conn.execute(
            "SELECT filename FROM ticket_images WHERE ticket_id=?", (t["id"],)).fetchall()]
        if can_see_ticket(t, me["username"], me["role"]):
            tickets.append(t)
    conn.close()
    return jsonify(tickets)

@app.route("/api/tickets", methods=["POST"])
@login_required
def create_ticket():
    title       = request.form.get("title","").strip()
    description = request.form.get("description","")
    ttype       = request.form.get("type","bug")
    priority    = request.form.get("priority","medium")
    parent_id   = request.form.get("parent_id") or None
    # Only admin can assign; members always submit unassigned
    if session["user"]["role"] == "admin":
        assigned_to = request.form.get("assigned_to","Unassigned")
    else:
        assigned_to = "Unassigned"
    raised_by = session["user"]["username"]
    if not title: return jsonify({"error":"title required"}),400
    now = datetime.utcnow().isoformat()
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO tickets (title,description,type,priority,status,raised_by,assigned_to,parent_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (title,description,ttype,priority,"open",raised_by,assigned_to,parent_id,now,now))
    tid = cur.lastrowid
    for f in request.files.getlist("images"):
        if f and f.filename and allowed_file(f.filename):
            fname = f"{secrets.token_hex(8)}_{secure_filename(f.filename)}"
            f.save(os.path.join(UPLOAD_DIR, fname))
            conn.execute("INSERT INTO ticket_images (ticket_id,filename) VALUES (?,?)",(tid,fname))
    conn.commit()
    ticket = enrich(conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone(), conn)
    conn.close()
    return jsonify(ticket),201

@app.route("/api/tickets/<int:tid>", methods=["GET"])
@login_required
def get_ticket(tid):
    me = session["user"]
    conn = get_db()
    row = conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
    if not row: return jsonify({"error":"Not found"}),404
    if not can_see_ticket(dict(row), me["username"], me["role"]):
        return jsonify({"error":"Forbidden"}),403
    ticket = enrich(row, conn)
    conn.close()
    return jsonify(ticket)

@app.route("/api/tickets/<int:tid>", methods=["PATCH"])
@login_required
def update_ticket(tid):
    me = session["user"]
    conn = get_db()
    row = conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
    if not row: return jsonify({"error":"Not found"}),404
    t = dict(row)

    # locked check — done tickets can't be changed
    if ticket_is_locked(t):
        return jsonify({"error":"Ticket is closed. Cannot be modified."}),403

    if not can_see_ticket(t, me["username"], me["role"]):
        return jsonify({"error":"Forbidden"}),403

    data = request.json or {}

    # Only admin can assign
    if "assigned_to" in data and me["role"] != "admin":
        return jsonify({"error":"Only admin can assign tickets"}),403

    allowed_fields = {"title","description","type","priority","status","assigned_to"}
    updates = {k:v for k,v in data.items() if k in allowed_fields}
    if not updates: return jsonify({"error":"Nothing to update"}),400

    # If being marked done, record who resolved it
    if updates.get("status") == "done":
        updates["resolved_by"] = me["username"]

    updates["updated_at"] = datetime.utcnow().isoformat()
    set_clause = ", ".join(f"{k}=?" for k in updates)
    conn.execute(f"UPDATE tickets SET {set_clause} WHERE id=?", list(updates.values())+[tid])
    conn.commit()
    ticket = enrich(conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone(), conn)
    conn.close()
    return jsonify(ticket)

@app.route("/api/tickets/<int:tid>", methods=["DELETE"])
@login_required
def delete_ticket(tid):
    me = session["user"]
    if me["role"] != "admin": return jsonify({"error":"Only admin can delete tickets"}),403
    conn = get_db()
    conn.execute("DELETE FROM comments WHERE ticket_id=?", (tid,))
    conn.execute("DELETE FROM ticket_images WHERE ticket_id=?", (tid,))
    conn.execute("DELETE FROM tickets WHERE id=?", (tid,))
    conn.commit(); conn.close()
    return jsonify({"deleted":tid})

# ── COMMENTS ────────────────────────────────────────────────
@app.route("/api/tickets/<int:tid>/comments", methods=["POST"])
@login_required
def add_comment(tid):
    me = session["user"]
    conn = get_db()
    row = conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()
    if not row: return jsonify({"error":"Not found"}),404
    # Comments allowed on done tickets (thread reference), but not status changes
    if not can_see_ticket(dict(row), me["username"], me["role"]):
        return jsonify({"error":"Forbidden"}),403
    data = request.json
    now  = datetime.utcnow().isoformat()
    cur  = conn.execute("INSERT INTO comments (ticket_id,author,body,created_at) VALUES (?,?,?,?)",
                        (tid, me["username"], data["body"], now))
    conn.commit()
    comment = dict(conn.execute("SELECT * FROM comments WHERE id=?", (cur.lastrowid,)).fetchone())
    conn.close()
    return jsonify(comment),201

# ── STATS ────────────────────────────────────────────────────
@app.route("/api/stats")
@login_required
def stats():
    me = session["user"]
    conn = get_db()
    # Stats respect visibility
    all_rows = [dict(r) for r in conn.execute("SELECT * FROM tickets").fetchall()]
    visible  = [t for t in all_rows if can_see_ticket(t, me["username"], me["role"])]
    counts = {s: sum(1 for t in visible if t["status"]==s)
              for s in ["open","in_progress","review","done"]}
    conn.close()
    return jsonify({"total":len(visible), **counts})

if __name__ == "__main__":

    app.run(host="0.0.0.0", port=5000)
