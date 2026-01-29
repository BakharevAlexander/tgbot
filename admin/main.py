from fastapi import FastAPI, Request, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
import pandas as pd
from io import BytesIO
from sqlalchemy import text, select, inspect
from bot.db import sync_engine, async_session
from bot.models import Base, Staff, StaffRole, ReferralKey
import os
import shutil
from urllib.parse import quote

app = FastAPI()
templates = Jinja2Templates(directory="admin/templates")
PHOTO_DIR = "photos"
os.makedirs(PHOTO_DIR, exist_ok=True)

def verify_auth(request: Request):
    auth = request.cookies.get("auth")
    if auth != os.getenv("ADMIN_SECRET", "secret123"):
        raise HTTPException(status_code=401, detail="Login required")

def ensure_tables_created():
    inspector = inspect(sync_engine)
    existing_tables = set(inspector.get_table_names())
    expected_tables = {
        'users', 'referral_visits', 'staff', 'staff_roles',
        'tariffs', 'subscriptions', 'referral_keys'
    }
    if not expected_tables.issubset(existing_tables):
        Base.metadata.create_all(bind=sync_engine, checkfirst=True)

@app.get("/login")
async def login_page():
    return HTMLResponse('''
    <!DOCTYPE html>
    <html lang="en" data-theme="light">
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Login — Referral Bot</title>
        <link rel="stylesheet" href="https://unpkg.com/@picocss/pico@latest/css/pico.min.css">
    </head>
    <body>
        <main class="container">
            <h1>Админка Referral Bot</h1>
            <form method="post">
                <label for="password">Пароль</label>
                <input type="password" name="password" id="password" required>
                <button type="submit">Войти</button>
            </form>
        </main>
    </body>
    </html>
    ''')

@app.post("/login")
async def do_login(password: str = Form(...)):
    if password == os.getenv("ADMIN_PASS"):
        response = RedirectResponse("/", status_code=303)
        response.set_cookie("auth", os.getenv("ADMIN_SECRET", "secret123"), httponly=True, max_age=3600)
        return response
    return HTMLResponse('''
    <!DOCTYPE html>
    <html data-theme="light">
    <head><meta charset="utf-8"><title>Error</title>
    <link rel="stylesheet" href="https://unpkg.com/@picocss/pico@latest/css/pico.min.css"></head>
    <body><main class="container"><h2>Ошибка</h2><p>Неверный пароль.</p><a href="/login">← Назад</a></main></body>
    </html>
    ''', status_code=401)

@app.get("/", response_class=HTMLResponse)
async def tariffs_page(request: Request):
    verify_auth(request)
    ensure_tables_created()
    with sync_engine.connect() as conn:
        tariffs = conn.execute(text("SELECT * FROM tariffs ORDER BY created_at")).fetchall()
    return templates.TemplateResponse("tariffs.html", {"request": request, "tariffs": tariffs})

@app.post("/tariff")
async def create_tariff(
    key: str = Form(...),
    name: str = Form(...),
    price: int = Form(...),
    instructions: str = Form(...),
    photo: UploadFile = File(None)
):
    photo_path = None
    if photo and photo.filename:
        ext = os.path.splitext(photo.filename)[1].lower()
        if ext in ('.jpg', '.jpeg', '.png'):
            safe_key = "".join(c for c in key if c.isalnum() or c in ('-', '_'))
            filename = f"{safe_key}{ext}"
            path = os.path.join(PHOTO_DIR, filename)
            with open(path, "wb") as f:
                shutil.copyfileobj(photo.file, f)
            photo_path = path

    from bot.models import Tariff
    async with async_session() as session:
        tariff = Tariff(
            key=key,
            name=name,
            price=price,
            instructions=instructions,
            photo_path=photo_path
        )
        session.add(tariff)
        await session.commit()

    return RedirectResponse("/", status_code=303)

@app.get("/staff", response_class=HTMLResponse)
async def staff_page(request: Request):
    verify_auth(request)
    ensure_tables_created()
    with sync_engine.connect() as conn:
        staff = conn.execute(text("""
            SELECT s.id, s.tg_id, s.name,
                   array_agg(sr.role) FILTER (WHERE sr.role IS NOT NULL) AS roles
            FROM staff s
            LEFT JOIN staff_roles sr ON s.id = sr.staff_id
            GROUP BY s.id, s.tg_id, s.name
            ORDER BY s.created_at
        """)).fetchall()
    return templates.TemplateResponse("staff.html", {"request": request, "staff": staff})

@app.post("/staff")
async def add_staff_role(tg_id: int = Form(...), role: str = Form(...), name: str = Form(...)):
    async with async_session() as session:
        result = await session.execute(select(Staff).where(Staff.tg_id == tg_id))
        staff = result.scalar_one_or_none()
        if not staff:
            staff = Staff(tg_id=tg_id, name=name)
            session.add(staff)
            await session.commit()
            await session.refresh(staff)

        existing = await session.execute(
            select(StaffRole).where(StaffRole.staff_id == staff.id, StaffRole.role == role)
        )
        if not existing.scalar_one_or_none():
            staff_role = StaffRole(staff_id=staff.id, role=role)
            session.add(staff_role)
            await session.commit()

    return RedirectResponse("/staff", status_code=303)

@app.post("/staff/delete")
async def delete_staff(staff_id: int = Form(...)):
    async with async_session() as session:
        staff = await session.get(Staff, staff_id)
        if staff:
            await session.delete(staff)
            await session.commit()
    return RedirectResponse("/staff", status_code=303)

@app.get("/reflinks", response_class=HTMLResponse)
async def reflinks_page(request: Request):
    verify_auth(request)
    ensure_tables_created()
    query = """
        SELECT rk.key, rk.created_at,
               COUNT(r.id) AS used_count
        FROM referral_keys rk
        LEFT JOIN referral_visits r ON rk.key = r.ref_source
        GROUP BY rk.id, rk.key, rk.created_at
        ORDER BY rk.created_at DESC
    """
    with sync_engine.connect() as conn:
        links = conn.execute(text(query)).fetchall()
    return templates.TemplateResponse("reflinks.html", {
        "request": request,
        "links": links,
        "bot_username": os.getenv("BOT_USERNAME", "your_bot")
    })

@app.post("/reflink")
async def generate_reflink(request: Request, source: str = Form(...)):
    verify_auth(request)
    ensure_tables_created()
    
    async with async_session() as session:
        existing = await session.execute(select(ReferralKey).where(ReferralKey.key == source))
        if not existing.scalar_one_or_none():
            key = ReferralKey(key=source)
            session.add(key)
            await session.commit()

    bot_username = os.getenv("BOT_USERNAME", "your_bot")
    link = f"https://t.me/{bot_username}?start={quote(source)}"
    return HTMLResponse(f'''
    <!DOCTYPE html>
    <html data-theme="light">
    <head><meta charset="utf-8"><title>Реферальная ссылка</title>
    <link rel="stylesheet" href="https://unpkg.com/@picocss/pico@latest/css/pico.min.css"></head>
    <body>
        <main class="container">
            <h2>✅ Ссылка создана</h2>
            <p><strong>Ключ:</strong> <code>{source}</code></p>
            <p><strong>Ссылка:</strong></p>
            <p><a href="{link}" target="_blank">{link}</a></p>
            <button onclick="navigator.clipboard.writeText('{link}').then(() => alert('Скопировано!'))">📋 Копировать</button>
            <br><br>
            <a href="/reflinks">← Все реферальные ссылки</a>
        </main>
    </body>
    </html>
    ''')

@app.get("/export", response_class=HTMLResponse)
async def export_page(request: Request):
    verify_auth(request)
    ensure_tables_created()
    return templates.TemplateResponse("export.html", {"request": request})

@app.post("/export/subscriptions.xlsx")
async def export_subscriptions(request: Request):
    verify_auth(request)
    ensure_tables_created()
    query = """
    SELECT
        u.tg_id,
        u.username,
        u.first_name,
        u.last_name,
        rv_first.visited_at AS first_visit,
        rv_last.visited_at AS last_visit,
        COUNT(rv.id) AS total_visits,
        s.tariff_key,
        s.ref_source AS purchase_ref_source,
        s.discount_percent,
        s.final_price,
        COALESCE(s.status, 'lead') AS status
    FROM users u
    LEFT JOIN referral_visits rv ON rv.user_id = u.tg_id
    LEFT JOIN (
        SELECT user_id, MIN(visited_at) AS visited_at
        FROM referral_visits
        GROUP BY user_id
    ) rv_first ON rv_first.user_id = u.tg_id
    LEFT JOIN (
        SELECT user_id, MAX(visited_at) AS visited_at
        FROM referral_visits
        GROUP BY user_id
    ) rv_last ON rv_last.user_id = u.tg_id
    LEFT JOIN subscriptions s ON s.user_id = u.tg_id
    GROUP BY u.tg_id, u.username, u.first_name, u.last_name,
             rv_first.visited_at, rv_last.visited_at,
             s.tariff_key, s.ref_source, s.discount_percent, s.final_price, s.status
    ORDER BY rv_last.visited_at DESC NULLS LAST
    """
    df = pd.read_sql(text(query), sync_engine.connect())

    for col in ['first_visit', 'last_visit', 'created_at', 'expires_at']:
        if col in df.columns and not df[col].isnull().all():
            df[col] = pd.to_datetime(df[col], errors='coerce').dt.tz_localize(None)

    output = BytesIO()
    df.to_excel(output, index=False, sheet_name="Leads_and_Subscriptions")
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=leads_subscriptions.xlsx"}
    )
