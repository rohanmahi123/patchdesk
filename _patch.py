# Read app.py
with open('app.py', 'r') as f:
    code = f.read()

# 1. Add ticket_images table after comments table
old = '''    c.execute("""
        CREATE TABLE IF NOT EXISTS comments ('''
new = '''    c.execute("""
        CREATE TABLE IF NOT EXISTS ticket_images (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id INTEGER NOT NULL,
            filename  TEXT NOT NULL,
            FOREIGN KEY (ticket_id) REFERENCES tickets(id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS comments ('''
code = code.replace(old, new, 1)

# 2. Replace create_ticket image block
old = '''    image_path = None
    if "image" in request.files:
        f = request.files["image"]
        if f and f.filename and allowed_file(f.filename):
            fname = f"{secrets.token_hex(8)}_{secure_filename(f.filename)}"
            f.save(os.path.join(UPLOAD_DIR, fname))
            image_path = fname

    now = datetime.utcnow().isoformat()
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO tickets (title,description,type,priority,status,raised_by,assigned_to,image_path,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (title, description, ttype, priority, "open", raised_by, assigned_to, image_path, now, now)
    )
    conn.commit()
    ticket = dict(conn.execute("SELECT * FROM tickets WHERE id=?", (cur.lastrowid,)).fetchone())
    conn.close()
    return jsonify(ticket), 201'''
new = '''    now = datetime.utcnow().isoformat()
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO tickets (title,description,type,priority,status,raised_by,assigned_to,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (title, description, ttype, priority, "open", raised_by, assigned_to, now, now)
    )
    tid = cur.lastrowid
    for f in request.files.getlist("images"):
        if f and f.filename and allowed_file(f.filename):
            fname = f"{secrets.token_hex(8)}_{secure_filename(f.filename)}"
            f.save(os.path.join(UPLOAD_DIR, fname))
            conn.execute("INSERT INTO ticket_images (ticket_id,filename) VALUES (?,?)", (tid, fname))
    conn.commit()
    ticket = dict(conn.execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone())
    ticket["images"] = [r[0] for r in conn.execute("SELECT filename FROM ticket_images WHERE ticket_id=?", (tid,)).fetchall()]
    conn.close()
    return jsonify(ticket), 201'''
code = code.replace(old, new, 1)

# 3. Update get_ticket to include images
old = '''    ticket["comments"] = [dict(r) for r in conn.execute(
        "SELECT * FROM comments WHERE ticket_id=? ORDER BY created_at ASC", (tid,)).fetchall()]
    conn.close()
    return jsonify(ticket)'''
new = '''    ticket["comments"] = [dict(r) for r in conn.execute(
        "SELECT * FROM comments WHERE ticket_id=? ORDER BY created_at ASC", (tid,)).fetchall()]
    ticket["images"] = [r[0] for r in conn.execute(
        "SELECT filename FROM ticket_images WHERE ticket_id=?", (tid,)).fetchall()]
    conn.close()
    return jsonify(ticket)'''
code = code.replace(old, new, 1)

# 4. Update delete_ticket to also delete images
old = '''    conn.execute("DELETE FROM comments WHERE ticket_id=?", (tid,))
    conn.execute("DELETE FROM tickets WHERE id=?", (tid,))'''
new = '''    conn.execute("DELETE FROM comments WHERE ticket_id=?", (tid,))
    conn.execute("DELETE FROM ticket_images WHERE ticket_id=?", (tid,))
    conn.execute("DELETE FROM tickets WHERE id=?", (tid,))'''
code = code.replace(old, new, 1)

with open('app.py', 'w') as f:
    f.write(code)
print("app.py patched")
