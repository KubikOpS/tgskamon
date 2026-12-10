import os, json, hmac, secrets
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, Request, Form, Header, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, select, desc
from sqlalchemy.orm import declarative_base, sessionmaker

APP_NAME = os.getenv("APP_NAME", "tgskamon")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./tgskamon.db")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
NOTIFY_CHAT_ID = os.getenv("NOTIFY_CHAT_ID", "")

if not ADMIN_PASSWORD or len(ADMIN_PASSWORD) < 16:
    print("WARNING: Set a strong ADMIN_PASSWORD (16+ characters) in hosting environment.")
if not SESSION_SECRET or len(SESSION_SECRET) < 32:
    print("WARNING: Set SESSION_SECRET (32+ random characters) in hosting environment.")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
Session = sessionmaker(bind=engine)
Base = declarative_base()

class Event(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    kind = Column(String(80), index=True)
    source = Column(String(255), default="")
    actor = Column(String(255), default="")
    summary = Column(Text, default="")
    payload = Column(Text, default="{}")

Base.metadata.create_all(engine)
app = FastAPI(title=APP_NAME)
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET or secrets.token_urlsafe(48), https_only=True, same_site="lax")
templates = Jinja2Templates(directory="app/templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")

def is_admin(request: Request) -> bool:
    return bool(request.session.get("admin") is True)

def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(401, "Admin login required")

def add_event(kind, source="", actor="", summary="", payload=None):
    with Session() as db:
        item = Event(kind=kind, source=source, actor=actor, summary=summary,
                     payload=json.dumps(payload or {}, ensure_ascii=False))
        db.add(item)
        db.commit()

async def send_notice(message):
    if not BOT_TOKEN or not NOTIFY_CHAT_ID:
        return
    import httpx
    async with httpx.AsyncClient(timeout=10) as client:
        await client.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                          json={"chat_id": NOTIFY_CHAT_ID, "text": message[:3500]})

def parse_update(update):
    # The Bot API only sends updates from chats/channels where this bot is present
    # and authorized. It does not expose global presence or private chats.
    for key in ("message", "channel_post", "edited_message", "edited_channel_post"):
        if key in update:
            msg = update[key]
            chat = msg.get("chat", {})
            sender = msg.get("from", {})
            display = " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x)
            if sender.get("username"):
                display = (display + " @" + sender["username"]).strip()
            title = chat.get("title") or chat.get("username") or str(chat.get("id", ""))
            text = msg.get("text") or msg.get("caption") or "[медиа/событие без текста]"
            return key, title, display or "канал/анонимный автор", text[:400], msg
    if "my_chat_member" in update:
        obj = update["my_chat_member"]
        return "bot_membership", obj.get("chat", {}).get("title", ""), "", "Изменились права/статус бота", obj
    return None

@app.get("/health")
async def health():
    return {"ok": True, "app": APP_NAME}

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if is_admin(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse("login.html", {"request": request, "error": ""})

@app.post("/login")
async def login(request: Request, password: str = Form(...)):
    if not ADMIN_PASSWORD or not hmac.compare_digest(password, ADMIN_PASSWORD):
        return templates.TemplateResponse("login.html", {"request": request, "error": "Неверный пароль"}, status_code=401)
    request.session.clear()
    request.session["admin"] = True
    return RedirectResponse("/", status_code=303)

@app.post("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    if not is_admin(request):
        return RedirectResponse("/login", status_code=303)
    with Session() as db:
        events = db.scalars(select(Event).order_by(desc(Event.id)).limit(100)).all()
        total = db.query(Event).count()
    return templates.TemplateResponse("dashboard.html", {
        "request": request, "app_name": APP_NAME, "events": events, "total": total
    })

@app.get("/api/events")
async def api_events(request: Request, limit: int = 100):
    require_admin(request)
    limit = max(1, min(limit, 500))
    with Session() as db:
        events = db.scalars(select(Event).order_by(desc(Event.id)).limit(limit)).all()
        return [{"id": e.id, "time": e.created_at.isoformat() if e.created_at else None,
                 "kind": e.kind, "source": e.source, "actor": e.actor, "summary": e.summary}
                for e in events]

@app.post("/telegram/webhook")
async def webhook(request: Request, x_telegram_bot_api_secret_token: Optional[str] = Header(default=None)):
    if not WEBHOOK_SECRET or not hmac.compare_digest(WEBHOOK_SECRET, x_telegram_bot_api_secret_token or ""):
        raise HTTPException(403, "Webhook secret check failed")
    update = await request.json()
    parsed = parse_update(update)
    if parsed:
        kind, source, actor, summary, payload = parsed
        add_event(kind, source, actor, summary, payload)
        await send_notice(f"{APP_NAME}: {kind}\nИсточник: {source}\nАвтор: {actor}\n{summary}")
    return JSONResponse({"ok": True})