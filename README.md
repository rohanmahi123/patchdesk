# 🎫 PatchDesk — Team Ticket System

A lightweight ticket management system for small dev teams.  
**Flask backend + HTML/JS frontend + SQLite DB.**

## 🚀 Quick Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the server
python app.py

# 3. Open in browser
http://localhost:5000
```

## 📁 Structure

```
patchdesk/
├── app.py              ← Flask REST API (all routes)
├── requirements.txt    ← flask, flask-cors
├── patchdesk.db        ← SQLite DB (auto-created on first run)
└── templates/
    └── index.html      ← Full frontend (HTML + CSS + JS)
```

## 🔌 API Endpoints

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/api/tickets` | List tickets (filterable by status, priority) |
| POST | `/api/tickets` | Create new ticket |
| GET | `/api/tickets/:id` | Get ticket + comments |
| PATCH | `/api/tickets/:id` | Update ticket (status, assign, etc.) |
| DELETE | `/api/tickets/:id` | Delete ticket |
| POST | `/api/tickets/:id/comments` | Add comment |
| GET | `/api/stats` | Dashboard stats |

## 👥 Adding More People

In the app, click your name in the top-right → "Add a new person".  
Names are stored locally in the browser. You can also hardcode more defaults in `index.html`.

## 🏷 Ticket Fields

- **Type**: Bug 🐛 / Feature ✨ / Question ❓ / Chore 🔧
- **Priority**: High 🔥 / Medium ⚡ / Low 💧
- **Status Flow**: Open → In Progress → Review → Done
- **Raised By**: Who filed it
- **Assigned To**: Who should fix it

## 🛠 Future Ideas

- [ ] Email notifications
- [ ] GitHub/GitLab integration (link commits to tickets)
- [ ] File attachments
- [ ] Due dates
- [ ] Labels/tags
- [ ] Deploy to Railway / Render (just set `DATABASE_URL`)
