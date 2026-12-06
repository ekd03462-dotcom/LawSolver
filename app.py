# اسم الملف: app.py
# امسح أي كود قديم وحط ده كله من الأول للآخر

import subprocess
import sys
import os
import time
import random

# ==========================================
# 0. الماكينة الأوتوماتيكية لتنزيل المكتبات
# ==========================================
def install_missing_packages():
    print("[*] جاري فحص المكتبات وتنزيل الناقص... استنى شوية.")
    packages = {
        "fastapi": "fastapi",
        "uvicorn": "uvicorn",
        "requests": "requests",
        "pymupdf": "pymupdf",
        "pytesseract": "pytesseract",
        "PIL": "pillow",
        "passlib": "passlib[bcrypt]",
        "jose": "python-jose[cryptography]",
        "multipart": "python-multipart"
    }
    for module, pip_name in packages.items():
        try:
            __import__(module)
        except ImportError:
            print(f"[*] بنزل {pip_name}...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", pip_name, "--quiet"])
    print("[✅] كل المكتبات جاهزة!")

install_missing_packages()

# ==========================================
# 1. الاستيراد
# ==========================================
import uvicorn
import webbrowser
import threading
import sqlite3
import logging
import re
import uuid
import base64
import requests
import json
import pymupdf
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException, Request, File, UploadFile, Depends, status
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse # ضفنا PlainTextResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from starlette.middleware.base import BaseHTTPMiddleware
from pydantic import BaseModel
from typing import Optional
import pytesseract
from PIL import Image
from jose import JWTError, jwt
from passlib.context import CryptContext

# ==========================================
# 2. إعدادات الـ OCR
# ==========================================
paths = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe")
]
for p in paths:
    if os.path.exists(p):
        pytesseract.pytesseract.tesseract_cmd = p
        break

# ==========================================
# 3. إعدادات المصادقة (Authentication)
# ==========================================
SECRET_KEY = "axiom-super-secret-key-change-in-production"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7 # 7 days

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

# ==========================================
# 4. إعدادات اللوجات والمراقبة
# ==========================================
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s')

class AnalyticsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        return response

# ==========================================
# 5. إعدادات الذكاء الاصطناعي (مع Retry)
# ==========================================
API_KEY = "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"
API_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL_NAME = "openai/gpt-oss-120b" 

app = FastAPI()
app.add_middleware(AnalyticsMiddleware)

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logging.error(f"Unhandled error: {exc}")
    return JSONResponse(status_code=500, content={"detail": f"السيرفر واجه مشكلة: {str(exc)}"})

def call_llm(prompt: str, max_retries: int = 5) -> str:
    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    payload = {"model": MODEL_NAME, "messages": [{"role": "user", "content": prompt}], "temperature": 0.2}
    
    for attempt in range(max_retries):
        try:
            response = requests.post(API_URL, headers=headers, json=payload, timeout=90)
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                wait_time = float(retry_after) if retry_after else (2 ** attempt) + random.uniform(0, 1)
                logging.warning(f"Rate limit hit. Waiting {wait_time:.2f}s...")
                time.sleep(wait_time)
                continue
            response.raise_for_status()
            data = response.json()
            if "choices" in data:
                return data["choices"][0]["message"]["content"]
            else:
                error_msg = data.get("error", {}).get("message", str(data))
                raise Exception(f"Groq API Error: {error_msg}")
        except requests.exceptions.RequestException as e:
            if attempt == max_retries - 1:
                raise HTTPException(status_code=500, detail=f"مشكلة في الاتصال بعد {max_retries} محاولات: {str(e)}")
            wait_time = (2 ** attempt) + random.uniform(0, 1)
            time.sleep(wait_time)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"مشكلة في AI: {str(e)}")
    raise HTTPException(status_code=500, detail="فشل الاتصال بالذكاء الاصطناعي.")

# ==========================================
# 6. قاعدة البيانات
# ==========================================
def get_db():
    return sqlite3.connect("law_solver.db", check_same_thread=False, timeout=15)

SUBJECT_MAP = {
    "منطق": "المنطق القانوني", "دستوري": "القانون الدستوري", "فقه": "الفقه الإسلامي",
    "تاريخ": "تاريخ القانون", "اجرام": "علم الإجرام", "اقتصاد": "الاقتصاد السياسي",
    "نظرية": "نظرية القانون", "دولي": "القانون الدولي العام"
}

def init_db_and_scan():
    conn = get_db()
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT UNIQUE,
            email TEXT UNIQUE,
            hashed_password TEXT,
            is_admin BOOLEAN DEFAULT 0,
            expires_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS access_codes (
            code TEXT PRIMARY KEY,
            duration_days INTEGER,
            is_used BOOLEAN DEFAULT 0,
            used_by TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    cursor.execute("CREATE TABLE IF NOT EXISTS books (id TEXT PRIMARY KEY, title TEXT, subject TEXT)")
    cursor.execute("CREATE TABLE IF NOT EXISTS chunks (id TEXT PRIMARY KEY, book_id TEXT, text TEXT, page INT)")
    
    try:
        cursor.execute("ALTER TABLE chunks ADD COLUMN page INT")
    except sqlite3.OperationalError:
        pass

    cursor.execute("""
        DELETE FROM books WHERE id IN (
            SELECT b.id FROM books b 
            LEFT JOIN chunks c ON b.id = c.book_id 
            WHERE c.page IS NULL OR c.id IS NULL
            GROUP BY b.id
        )
    """)
    conn.commit()
    conn.close()

    conn = get_db()
    cursor = conn.cursor()
    pdf_files = [f for f in os.listdir('.') if f.lower().endswith('.pdf')]
    if pdf_files:
        print(f"[*] لقيت {len(pdf_files)} ملفات PDF. جاري فحصهم وقراءتهم...")
        for file in pdf_files:
            title = file.replace(".pdf", "")
            cursor.execute("SELECT id FROM books WHERE title = ?", (title,))
            if cursor.fetchone():
                continue

            subject = "عام"
            for key, val in SUBJECT_MAP.items():
                if key in title:
                    subject = val
                    break

            book_id = str(uuid.uuid4())
            cursor.execute("INSERT INTO books VALUES (?, ?, ?)", (book_id, title, subject))
            
            try:
                doc = pymupdf.open(file)
                chunk_count = 0
                print(f"  - بقرا {title}...")
                inserts = []
                for page_num, page in enumerate(doc, start=1):
                    text = page.get_text()
                    if not text or len(text.strip()) < 20:
                        try:
                            pix = page.get_pixmap(dpi=150)
                            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                            text = pytesseract.image_to_string(img, lang='ara')
                        except: pass
                    if text and len(text.strip()) > 20:
                        for c in split_text(text):
                            inserts.append((str(uuid.uuid4()), book_id, c, page_num))
                            chunk_count += 1
                if inserts:
                    cursor.executemany("INSERT INTO chunks VALUES (?, ?, ?, ?)", inserts)
                    print(f"  - {title}: {chunk_count} قطعة.")
            except Exception as e:
                print(f"  - فشل قراءة {title}: {e}")

    conn.commit()
    conn.close()

def split_text(text, size=800, overlap=150):
    text = re.sub(r"\s+", " ", text).strip()
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + int(size * 0.6), end)
            if cut != -1: end = cut
        chunks.append(text[start:end].strip())
        start = max(end - overlap, start + 1)
    return [c for c in chunks if len(c) > 50]

def normalize_arabic(text):
    text = re.sub(r'[\u064B-\u065F]', '', text) 
    text = re.sub(r'[أإآ]', 'ا', text) 
    text = re.sub(r'ة', 'ه', text) 
    return text.lower()

def retrieve_context(question, subject=None):
    q_norm = normalize_arabic(question)
    words = [w for w in q_norm.split() if len(w) > 2]
    if not words: return "", []

    conn = get_db()
    cursor = conn.cursor()
    like_conditions = " OR ".join(["c.text LIKE ?"] * len(words))
    params = [f"%{w}%" for w in words]
    
    query = f"SELECT c.text, b.title FROM chunks c JOIN books b ON c.book_id = b.id WHERE ({like_conditions})"
    if subject:
        query += " AND b.subject = ?"
        params.append(subject)
    query += " LIMIT 30"
    cursor.execute(query, tuple(params))
    results = cursor.fetchall()
    conn.close()

    if not results: return "", []

    scored_chunks = []
    for text, title in results:
        t_norm = normalize_arabic(text)
        score = sum(1 for w in words if w in t_norm)
        scored_chunks.append((score, text, title))
            
    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    top_chunks = scored_chunks[:3] 
    
    context = "\n\n".join([f"من كتاب ({title}): {text}" for _, text, title in top_chunks])
    
    unique_titles = set()
    for _, _, title in top_chunks:
        unique_titles.add(title)
    citations = [{"title": t} for t in unique_titles]
    
    return context, citations

def get_tools_context(subject, start_page=None, end_page=None, limit=10):
    conn = get_db()
    cursor = conn.cursor()
    query = "SELECT c.text, b.title, c.page FROM chunks c JOIN books b ON c.book_id = b.id WHERE b.subject = ?"
    params = [subject]
    
    if start_page is not None and end_page is not None:
        query += " AND c.page BETWEEN ? AND ?"
        params.extend([start_page, end_page])
        
    query += " ORDER BY c.page ASC LIMIT ?"
    params.append(limit)
    
    cursor.execute(query, tuple(params))
    results = cursor.fetchall()
    conn.close()

    if not results: return ""
    context = "\n\n".join([f"(صفحة {page}) من كتاب ({title}):\n{text}" for text, title, page in results])
    return context

# ==========================================
# 7. نماذج Pydantic
# ==========================================
class UserCreate(BaseModel):
    username: str
    email: str
    password: str
    access_code: Optional[str] = None

class UserInDB(UserCreate):
    hashed_password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    username: Optional[str] = None

class CodeGenerate(BaseModel):
    duration_days: int

# ==========================================
# 8. دوال المصادقة (Auth Helpers)
# ==========================================
def get_user(db, username: str):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
    user = cursor.fetchone()
    if user:
        return {
            "id": user[0], "username": user[1], "email": user[2], 
            "hashed_password": user[3], "is_admin": user[4], "expires_at": user[5]
        }
    return None

async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
        token_data = TokenData(username=username)
    except JWTError:
        raise credentials_exception
    
    db = get_db()
    user = get_user(db, username=token_data.username)
    db.close()
    if user is None:
        raise credentials_exception
    
    if not user["is_admin"] and user["expires_at"]:
        expiry_date = datetime.fromisoformat(user["expires_at"])
        if datetime.utcnow() > expiry_date:
            raise HTTPException(status_code=403, detail="انتهت صلاحية اشتراكك. يرجى التواصل مع الإدارة.")
            
    return user

def require_admin(current_user: dict = Depends(get_current_user)):
    if not current_user["is_admin"]:
        raise HTTPException(status_code=403, detail="غير مصرح لك بالدخول هنا.")
    return current_user

# ==========================================
# 9. مسارات السيو (SEO Routes)
# ==========================================
@app.get("/robots.txt", response_class=PlainTextResponse)
def robots_txt():
    return """User-agent: *
Allow: /
Sitemap: https://YOUR-DOMAIN.com/sitemap.xml"""

@app.get("/sitemap.xml", response_class=PlainTextResponse)
def sitemap_xml():
    return """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://YOUR-DOMAIN.com/</loc>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>"""

# ==========================================
# 10. مسارات المصادقة والأكواد
# ==========================================
@app.post("/register", response_model=Token)
def register(user: UserCreate):
    db = get_db()
    cursor = db.cursor()
    
    cursor.execute("SELECT COUNT(*) FROM users")
    user_count = cursor.fetchone()[0]
    is_first_user = (user_count == 0)

    if not is_first_user:
        if not user.access_code:
            db.close()
            raise HTTPException(status_code=400, detail="يجب إدخال كود التفعيل.")
            
        cursor.execute("SELECT * FROM access_codes WHERE code = ? AND is_used = 0", (user.access_code,))
        code_data = cursor.fetchone()
        if not code_data:
            db.close()
            raise HTTPException(status_code=400, detail="كود التفعيل غير صحيح أو مستخدم بالفعل.")

    cursor.execute("SELECT * FROM users WHERE username = ? OR email = ?", (user.username, user.email))
    if cursor.fetchone():
        db.close()
        raise HTTPException(status_code=400, detail="Username or email already registered")
    
    hashed_password = get_password_hash(user.password)
    user_id = str(uuid.uuid4())
    
    is_admin = 1 if is_first_user else 0
    expires_at = None
    
    if not is_first_user:
        duration = code_data[1]
        expires_at = (datetime.utcnow() + timedelta(days=duration)).isoformat()
        cursor.execute("UPDATE access_codes SET is_used = 1, used_by = ? WHERE code = ?", (user.username, user.access_code))

    cursor.execute("INSERT INTO users (id, username, email, hashed_password, is_admin, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                   (user_id, user.username, user.email, hashed_password, is_admin, expires_at))
    db.commit()
    db.close()
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(data={"sub": user.username}, expires_delta=access_token_expires)
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/token", response_model=Token)
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends()):
    db = get_db()
    user = get_user(db, username=form_data.username)
    db.close()
    
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    if not user["is_admin"] and user["expires_at"]:
        if datetime.utcnow() > datetime.fromisoformat(user["expires_at"]):
            raise HTTPException(status_code=403, detail="انتهت صلاحية الاشتراك.")
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(data={"sub": user["username"]}, expires_delta=access_token_expires)
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/users/me")
async def read_users_me(current_user: dict = Depends(get_current_user)):
    return {
        "username": current_user["username"], 
        "email": current_user["email"],
        "is_admin": current_user["is_admin"],
        "expires_at": current_user["expires_at"]
    }

@app.post("/admin/generate_code")
def generate_code(req: CodeGenerate, admin: dict = Depends(require_admin)):
    code = "AX-" + str(uuid.uuid4())[:8].upper()
    db = get_db()
    cursor = db.cursor()
    cursor.execute("INSERT INTO access_codes (code, duration_days) VALUES (?, ?)", (code, req.duration_days))
    db.commit()
    db.close()
    return {"message": "تم إنشاء الكود بنجاح", "code": code, "duration": req.duration_days}

@app.get("/admin/codes")
def get_codes(admin: dict = Depends(require_admin)):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("SELECT code, duration_days, is_used, used_by, created_at FROM access_codes ORDER BY created_at DESC")
    codes = cursor.fetchall()
    db.close()
    return [{"code": c[0], "duration": c[1], "is_used": c[2], "used_by": c[3], "created_at": c[4]} for c in codes]

@app.delete("/admin/codes/{code}")
def delete_code(code: str, admin: dict = Depends(require_admin)):
    db = get_db()
    cursor = db.cursor()
    cursor.execute("DELETE FROM access_codes WHERE code = ?", (code,))
    db.commit()
    db.close()
    return {"message": "تم مسح الكود بنجاح"}

# ==========================================
# 11. الواجهة (HTML + CSS + JS) مع السيو
# ==========================================
HTML_CONTENT = """
<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>منصة المستشار محمد عبد الحكيم | حل أسئلة القانون</title>
    
    <!-- إعدادات السيو لجوجل -->
    <meta name="description" content="منصة المستشار محمد عبد الحكيم لحل أسئلة القانون، تلخيص المواد، والامتحانات التفاعلية بالذكاء الاصطناعي.">
    <meta name="keywords" content="قانون, حل أسئلة, كلية الحقوق, مذكرات قانونية, امتحانات قانون, المستشار محمد عبد الحكيم">
    <meta name="author" content="المستشار محمد عبد الحكيم">
    
    <script src="https://cdn.tailwindcss.com?plugins=typography"></script>
    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/html2pdf.js/0.10.1/html2pdf.bundle.min.js"></script>
    <script src="https://unpkg.com/aos@2.3.1/dist/aos.js"></script>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    <link href="https://unpkg.com/aos@2.3.1/dist/aos.css" rel="stylesheet">
    
    <style>
        @import url("https://fonts.googleapis.com/css2?family=Tajawal:wght@400;700;900&display=swap");
        :root { --font-primary: "Tajawal", Arial, sans-serif; --brand-navy: #1F2839; --brand-gold: #B69D74; --brand-gold-light: #C9B587; --brand-gold-dark: #A68B5B; --brand-cream: #F5F5EF; }
        body { font-family: var(--font-primary); background-color: #090A0F; color: var(--brand-cream); overflow-x: hidden; }
        #canvas-bg { position: fixed; top: 0; left: 0; width: 100%; height: 100%; z-index: 0; pointer-events: none; }
        .glow-bg { position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); width: 800px; height: 800px; background: radial-gradient(circle, rgba(182, 157, 116, 0.12) 0%, rgba(9, 10, 15, 0) 65%); z-index: -1; pointer-events: none; }
        .glass { background: rgba(31, 40, 57, 0.4); border: 1px solid rgba(182, 157, 116, 0.15); backdrop-filter: blur(20px); }
        .search-bar { background: rgba(31, 40, 57, 0.4); border: 1px solid rgba(182, 157, 116, 0.3); transition: all 0.4s ease; }
        .search-bar:focus-within { border-color: rgba(182, 157, 116, 0.8); box-shadow: 0 0 30px rgba(182, 157, 116, 0.15); background: rgba(31, 40, 57, 0.6); }
        .text-gold { color: var(--brand-gold); }
        .bg-gold { background: linear-gradient(135deg, var(--brand-gold) 0%, var(--brand-gold-dark) 100%); }
        .loader { border: 3px solid rgba(255, 255, 255, 0.1); border-left-color: var(--brand-gold); border-radius: 50%; width: 24px; height: 24px; animation: spin 0.8s linear infinite; margin: 0 auto; }
        @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
        .prose-custom { line-height: 2.2 !important; background-color: rgba(31, 40, 57, 0.6); color: var(--brand-cream); padding: 25px; border-radius: 16px; border: 1px solid rgba(182, 157, 116, 0.2); }
        .prose-custom h1, .prose-custom h2, .prose-custom h3 { color: var(--brand-gold); margin-top: 2rem !important; margin-bottom: 1rem !important; padding-bottom: 0.5rem; border-bottom: 1px solid rgba(182, 157, 116, 0.2); font-weight: 800; }
        .prose-custom p { margin-top: 1rem !important; margin-bottom: 1rem !important; color: var(--brand-cream); font-size: 1.1rem; }
        .prose-custom strong { color: var(--brand-gold-light); font-weight: bold; background: rgba(182, 157, 116, 0.15); padding: 2px 6px; border-radius: 4px; }
        .prose-custom img { max-width: 100%; border-radius: 12px; box-shadow: 0 10px 30px rgba(0,0,0,0.5); margin: 2rem auto; display: block; border: 2px solid rgba(182, 157, 116, 0.3); }
        .gold-logo { filter: drop-shadow(0 0 25px rgba(182, 157, 116, 0.6)); animation: float 6s ease-in-out infinite; }
        @keyframes float { 0% { transform: translateY(0px); } 50% { transform: translateY(-10px); } 100% { transform: translateY(0px); } }
    </style>
</head>
<body class="min-h-screen p-4 relative" onload="AOS.init(); initParticles(); checkAuth();">
    <canvas id="canvas-bg"></canvas>

    <div id="authScreen" class="fixed inset-0 z-[100] flex items-center justify-center bg-[#090A0F]">
        <div class="glass p-8 rounded-3xl w-full max-w-md border border-gold/20 shadow-2xl">
            <div class="text-center mb-8">
                <i class="fa-solid fa-scale-balanced text-6xl text-gold mb-4"></i>
                <h2 class="text-3xl font-bold text-white">منصة المستشار</h2>
                <p class="text-slate-400 mt-2">سجل دخولك للوصول إلى المنصة</p>
            </div>
            
            <div class="flex mb-6 border-b border-slate-700">
                <button onclick="switchAuthTab('login')" id="tab-login" class="flex-1 py-2 text-gold font-bold border-b-2 border-gold">تسجيل الدخول</button>
                <button onclick="switchAuthTab('register')" id="tab-register" class="flex-1 py-2 text-slate-400 hover:text-white transition-colors">إنشاء حساب</button>
            </div>

            <form id="loginForm" class="space-y-4">
                <div><label class="block text-sm font-bold text-slate-300 mb-2">اسم المستخدم</label><input type="text" id="loginUsername" required class="w-full bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-white focus:outline-none focus:border-gold"></div>
                <div><label class="block text-sm font-bold text-slate-300 mb-2">كلمة المرور</label><input type="password" id="loginPassword" required class="w-full bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-white focus:outline-none focus:border-gold"></div>
                <button type="submit" class="w-full bg-gold text-black font-bold py-3 rounded-xl hover:opacity-90 transition-all">دخول</button>
            </form>

            <form id="registerForm" class="space-y-4 hidden">
                <div><label class="block text-sm font-bold text-slate-300 mb-2">اسم المستخدم</label><input type="text" id="regUsername" required class="w-full bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-white focus:outline-none focus:border-gold"></div>
                <div><label class="block text-sm font-bold text-slate-300 mb-2">البريد الإلكتروني</label><input type="email" id="regEmail" required class="w-full bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-white focus:outline-none focus:border-gold"></div>
                <div><label class="block text-sm font-bold text-slate-300 mb-2">كلمة المرور</label><input type="password" id="regPassword" required class="w-full bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-white focus:outline-none focus:border-gold"></div>
                <div><label class="block text-sm font-bold text-slate-300 mb-2">كود التفعيل (إذا لم تكن أول مستخدم)</label><input type="text" id="regCode" class="w-full bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-white focus:outline-none focus:border-gold" placeholder="أدخل الكود هنا"></div>
                <button type="submit" class="w-full bg-gold text-black font-bold py-3 rounded-xl hover:opacity-90 transition-all">إنشاء الحساب</button>
            </form>
            <div id="authError" class="hidden mt-4 p-3 bg-red-900/40 border border-red-500/50 rounded-xl text-red-200 text-sm text-center"></div>
        </div>
    </div>

    <div id="appContent" class="hidden">
        <nav class="sticky top-0 z-40 mb-6 px-8 py-4 rounded-2xl flex justify-between items-center max-w-6xl mx-auto glass" data-aos="fade-down">
            <div class="flex items-center gap-3"><i class="fa-solid fa-scale-balanced text-4xl text-gold gold-logo"></i><span class="font-bold text-2xl text-white tracking-wide">منصة المستشار</span></div>
            <div class="flex items-center gap-4">
                <span id="welcomeUser" class="text-gold font-bold text-sm"></span>
                <button onclick="toggleTab('admin')" id="adminBtn" class="hidden border border-gold/50 text-gold px-4 py-2 rounded-lg hover:bg-gold hover:text-black transition-all font-bold text-sm"><i class="fa-solid fa-user-shield"></i> لوحة التحكم</button>
                <button onclick="logout()" class="border border-red-500/50 text-red-400 px-5 py-2 rounded-lg hover:bg-red-600 hover:text-white transition-all font-bold text-sm">تسجيل خروج</button>
            </div>
        </nav>

        <div class="max-w-6xl mx-auto mt-8 relative z-10">
            <header class="text-center mb-16 relative flex flex-col items-center" data-aos="fade-up">
                <div class="glow-bg"></div>
                <div class="mb-8 relative"><i class="fa-solid fa-scale-balanced text-[8rem] text-gold gold-logo"></i></div>
                <div class="glass px-4 py-1.5 rounded-full text-xs text-slate-300 mb-6 border border-white/10 flex items-center gap-2"><span class="w-2 h-2 rounded-full bg-gold animate-pulse"></span> منصة قانونية متكاملة</div>
                <h1 class="text-3xl md:text-5xl font-extrabold text-white mb-4 tracking-tight leading-tight">استشارتك القانونية <br><span class="text-gold">صارت أسهل</span></h1>
                <p class="text-slate-400 text-sm md:text-base max-w-2xl mx-auto mb-10 leading-relaxed">منصة ذكية تفهم الكتب القانونية وتجيب على أسئلتك بدقة واحترافية. وفر ساعات المراجعة وخذ قرارك وأنت مرتاح.</p>

                <div class="w-full max-w-4xl mx-auto relative group z-50">
                    <form id="askForm" class="search-bar rounded-3xl flex flex-col p-4 shadow-2xl gap-4">
                        <div class="flex items-center w-full bg-black/20 rounded-2xl px-4 py-2 border border-white/5">
                            <i class="fa-solid fa-magnifying-glass text-slate-500 ml-3 text-xl"></i>
                            <input type="text" id="question" required class="w-full bg-transparent border-none outline-none text-white text-lg py-3 placeholder-slate-500" placeholder="اكتب سؤالك القانوني هنا... (مثال: ما هي خصائص القاعدة القانونية؟)">
                        </div>
                        <div class="flex flex-col md:flex-row gap-4 w-full">
                            <select id="bookSelect" class="flex-1 bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-sm text-white focus:outline-none focus:border-gold transition-colors cursor-pointer"><option value="">كل الكتب</option></select>
                            <select id="questionType" class="flex-1 bg-slate-900/80 border border-slate-700 rounded-xl p-3 text-sm text-white focus:outline-none focus:border-gold transition-colors cursor-pointer"><option value="tf">صح وغلط</option><option value="essay">مقالي</option></select>
                            <button type="submit" class="bg-gold text-black font-bold px-8 py-3 rounded-xl hover:opacity-90 transition-all flex items-center justify-center gap-2 whitespace-nowrap">اطلب الحل <i class="fa-solid fa-arrow-left"></i></button>
                        </div>
                    </form>
                </div>
            </header>

            <div class="flex flex-wrap justify-center gap-4 mb-20" data-aos="fade-up" data-aos-delay="100">
                <button onclick="toggleTab('upload')" class="glass hover:bg-white/10 text-white px-6 py-3 rounded-xl text-sm transition-all flex items-center gap-2 border border-white/5"><i class="fa-solid fa-cloud-arrow-up text-gold"></i> إضافة كتاب</button>
                <button onclick="toggleTab('summarize')" class="glass hover:bg-white/10 text-white px-6 py-3 rounded-xl text-sm transition-all flex items-center gap-2 border border-white/5"><i class="fa-solid fa-book-open text-gold"></i> التلخيص والشرح</button>
                <button onclick="toggleTab('exam')" class="glass hover:bg-white/10 text-white px-6 py-3 rounded-xl text-sm transition-all flex items-center gap-2 border border-white/5"><i class="fa-solid fa-file-pen text-gold"></i> الامتحانات</button>
                <button onclick="toggleTab('stats')" class="glass hover:bg-white/10 text-white px-6 py-3 rounded-xl text-sm transition-all flex items-center gap-2 border border-white/5"><i class="fa-solid fa-chart-pie text-gold"></i> إدارة المكتبة</button>
            </div>

            <main class="glass p-8 md:p-10 rounded-3xl hidden max-w-4xl mx-auto mb-20 border border-gold/10 shadow-[0_0_50px_rgba(182,157,116,0.05)]" id="main-content" data-aos="fade-up">
                <div class="flex justify-end mb-4"><button onclick="closeMainContent()" class="text-slate-400 hover:text-white bg-slate-800/50 p-2 rounded-lg transition-colors"><i class="fa-solid fa-xmark text-xl"></i></button></div>

                <div id="section-admin" class="hidden space-y-6">
                    <h3 class="text-gold font-bold text-xl mb-4"><i class="fa-solid fa-user-shield ml-2"></i> لوحة تحكم الأدمن</h3>
                    <div class="bg-slate-800/50 p-5 rounded-2xl border border-slate-700">
                        <h4 class="text-white font-bold mb-4">إنشاء كود تفعيل جديد</h4>
                        <div class="flex gap-4">
                            <input type="number" id="codeDuration" placeholder="عدد الأيام (مثلاً: 30)" class="flex-1 bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white">
                            <button onclick="generateCode()" class="bg-gold text-black font-bold px-6 py-3 rounded-lg text-sm hover:opacity-90">توليد الكود</button>
                        </div>
                        <div id="generatedCodeBox" class="hidden mt-4 p-4 bg-green-900/30 border border-green-500/50 rounded-lg text-center"><p class="text-slate-300 text-sm">الكود الجديد:</p><p id="newCodeText" class="text-2xl font-mono font-bold text-green-400"></p></div>
                    </div>
                    <div class="bg-slate-800/50 p-5 rounded-2xl border border-slate-700">
                        <h4 class="text-white font-bold mb-4">الأكواد الحالية</h4>
                        <div class="overflow-x-auto">
                            <table class="w-full text-sm text-left">
                                <thead class="text-xs text-slate-400 uppercase bg-slate-900/50"><tr><th class="px-4 py-2">الكود</th><th class="px-4 py-2">المدة</th><th class="px-4 py-2">الحالة</th><th class="px-4 py-2">إجراء</th></tr></thead>
                                <tbody id="codesTableBody"></tbody>
                            </table>
                        </div>
                    </div>
                </div>

                <div id="result" class="hidden space-y-6">
                    <div class="flex justify-between items-center mb-4 border-b border-slate-700 pb-3">
                        <h3 class="text-gold font-bold text-xl"><i class="fa-solid fa-check-circle ml-2"></i> الإجابة:</h3>
                        <button onclick="downloadPDF('result')" class="text-xs bg-slate-800 hover:bg-slate-700 text-white py-1.5 px-4 rounded-lg border border-slate-600 transition-colors"><i class="fa-solid fa-download ml-1"></i> تحميل PDF</button>
                    </div>
                    <div id="answerText" class="prose-custom text-sm leading-relaxed"></div>
                    <ul id="citationsList" class="flex flex-wrap gap-2 text-xs mt-6 pt-3 border-t border-slate-700"></ul>
                </div>

                <div id="section-upload" class="hidden space-y-6">
                    <h3 class="text-gold font-bold text-xl mb-4"><i class="fa-solid fa-cloud-arrow-up ml-2"></i> إضافة كتاب جديد</h3>
                    <input type="file" id="fileInput" accept=".pdf" class="hidden">
                    <label for="fileInput" class="cursor-pointer block bg-slate-900/50 border-2 border-dashed border-slate-600 hover:border-gold hover:bg-slate-800/50 rounded-2xl p-10 text-center transition-all"><i class="fa-solid fa-file-pdf text-5xl text-gold mb-4"></i><span class="text-gold font-bold block text-lg">اضغط لاختيار ملف PDF</span></label>
                    <button id="uploadBtn" onclick="uploadBook()" class="w-full bg-gold text-black font-bold py-4 rounded-xl text-base shadow-lg transition-all hover:opacity-90">رفع الكتاب الآن</button>
                    <div id="uploadProgressContainer" class="hidden mt-6 bg-slate-900/80 p-5 rounded-xl border border-slate-700"><div class="flex justify-between text-sm font-bold mb-3"><span id="uploadStatusText" class="text-gold">جاري تجهيز الملف...</span><span id="uploadTimerText" class="text-gold">0%</span></div><div class="w-full bg-slate-800 rounded-full h-3 overflow-hidden shadow-inner"><div id="uploadProgressBar" class="bg-gold h-3 rounded-full transition-all duration-300" style="width: 0%"></div></div></div>
                </div>

                <div id="section-summarize" class="hidden space-y-6">
                    <h3 class="text-gold font-bold text-xl mb-4"><i class="fa-solid fa-book-open ml-2"></i> التلخيص والشرح</h3>
                    <div class="mb-4"><select id="sumBookSelect" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"></select></div>
                    <div class="grid grid-cols-2 gap-4 mb-5"><input type="number" id="sumStartPage" placeholder="من صفحة" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"><input type="number" id="sumEndPage" placeholder="إلى صفحة" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"></div>
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-5"><button onclick="processText('summarize')" class="bg-teal-600 hover:bg-teal-500 text-white font-bold py-3 rounded-xl text-sm">لخصلي</button><button onclick="processText('explain')" class="bg-blue-600 hover:bg-blue-500 text-white font-bold py-3 rounded-xl text-sm">اشرحلي</button></div>
                    <div id="toolLoading" class="hidden text-center mt-6"><div class="loader mb-2"></div><p class="text-gold text-sm animate-pulse font-bold">جاري معالجة النصوص...</p></div>
                    <div id="toolResultContainer" class="hidden mt-6 bg-slate-900/95 p-6 rounded-xl border border-slate-700 shadow-2xl relative"><div class="flex flex-wrap justify-between items-center mb-4 border-b border-slate-700 pb-3 gap-2"><h3 class="text-gold font-bold text-lg" id="toolResultTitle">النتيجة:</h3><button onclick="downloadPDF('toolResultContainer')" class="text-xs bg-slate-800 hover:bg-slate-700 text-white py-1.5 px-4 rounded-lg border border-slate-600"><i class="fa-solid fa-download ml-1"></i> PDF</button></div><div id="toolResult" class="prose-custom max-w-none"></div></div>
                </div>

                <div id="section-exam" class="hidden space-y-6">
                    <h3 class="text-gold font-bold text-xl mb-4"><i class="fa-solid fa-file-pen ml-2"></i> إنشاء امتحان تفاعلي</h3>
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-5"><select id="examBookSelect" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"></select><select id="examType" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"><option value="tf">أسئلة (صح أو غلط)</option><option value="essay">أسئلة مقالية</option></select></div>
                    <div class="grid grid-cols-2 gap-4 mb-5"><input type="number" id="examStartPage" placeholder="من صفحة" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"><input type="number" id="examEndPage" placeholder="إلى صفحة" class="w-full bg-slate-900 border border-slate-600 rounded-lg p-3 text-sm text-white"></div>
                    <button onclick="startExam()" class="w-full bg-gold text-black font-bold py-3 rounded-xl text-sm shadow-md hover:opacity-90"><i class="fa-solid fa-play ml-2"></i> ابدأ الامتحان</button>
                    <div id="examResultContainer" class="hidden mt-6 bg-white p-6 rounded-xl border border-gray-300 shadow-2xl relative"><div class="flex justify-between items-center mb-4 border-b border-gray-300 pb-3"><h3 class="text-[#0b4a8b] font-bold text-lg">نتيجة الامتحان:</h3><button onclick="downloadPDF('examResultContainer')" class="text-xs bg-gray-100 hover:bg-gray-200 text-gray-800 py-1.5 px-4 rounded-lg border border-gray-300"><i class="fa-solid fa-download ml-1"></i> تحميل PDF</button></div><div id="examResultContent" class="exam-result-content"></div></div>
                </div>

                <div id="section-stats" class="hidden space-y-4">
                    <h3 class="text-gold font-bold text-xl mb-4"><i class="fa-solid fa-database ml-2"></i> إدارة مكتبتك</h3>
                    <ul id="statsList" class="text-sm space-y-3"></ul>
                </div>
            </main>
            
            <footer class="text-center mt-12 mb-6 text-slate-500 text-xs border-t border-slate-800 pt-6">
                <p>تصميم وتطوير وبرمجة: <strong class="text-gold text-sm">المستشار محمد عبد الحكيم</strong></p>
                <p class="mt-1">جميع الحقوق محفوظة &copy; 2024</p>
            </footer>
        </div>
    </div>

    <div id="examInterface" class="fixed inset-0 bg-gray-100 z-50 hidden flex flex-col font-sans">
        <div class="bg-[#1F2839] text-white p-4 shadow-md flex justify-between items-center relative"><div><h2 id="examTitle" class="font-bold text-lg">اختبار أعمال فصلية</h2><p id="examSubject" class="text-xs text-gold-light mt-1">المادة</p></div><div class="flex flex-col items-center"><div class="bg-black/30 rounded-lg px-4 py-1.5 flex items-center gap-2 border border-gold/20"><span class="text-xl">⏱️</span><span id="examTimer" class="font-mono text-xl font-bold text-gold">120:00</span></div><span class="text-[10px] text-gray-300 mt-1">الوقت المتبقي</span></div></div>
        <div class="bg-white text-slate-800 p-3 text-center text-xs border-b border-gray-300 shadow-sm z-10"><span id="progressText">تم الإجابة على 0 من 0 سؤال</span><div class="w-full bg-gray-200 h-1.5 mt-2 rounded-full overflow-hidden"><div id="progressBar" class="bg-gold h-1.5 w-0 transition-all duration-300"></div></div></div>
        <div class="flex-1 overflow-y-auto p-4 md:p-8 bg-[#f8f9fa]"><div class="max-w-2xl mx-auto"><div class="bg-white rounded-xl shadow-sm border border-gray-200 p-6 mb-4"><div class="flex items-start gap-4 mb-6"><div class="bg-[#1F2839] text-gold w-8 h-8 flex items-center justify-center rounded-lg font-bold text-sm shrink-0" id="questionNumberBox">1</div><h3 class="text-slate-800 font-bold text-base leading-relaxed mt-1" id="questionText"></h3></div><div id="optionsContainer" class="space-y-3"></div></div></div></div>
        <div class="bg-white p-4 border-t border-gray-300 shadow-[0_-4px_6px_-1px_rgba(0,0,0,0.05)] z-10"><div class="max-w-2xl mx-auto flex flex-col gap-4"><div class="flex justify-between items-center w-full"><button onclick="nextQuestion()" id="btnNext" class="px-6 py-2 bg-[#1F2839] text-white rounded-lg font-bold hover:bg-black flex items-center gap-2"><span>السؤال التالي</span><span>❮</span></button><button onclick="prevQuestion()" id="btnPrev" class="px-6 py-2 bg-gray-100 text-gray-600 border border-gray-300 rounded-lg font-bold hover:bg-gray-200 flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"><span>❯</span><span>السؤال السابق</span></button></div><div id="questionNav" class="flex flex-wrap justify-center gap-2"></div><button onclick="submitExam()" id="btnSubmit" class="hidden w-full py-3 bg-[#B69D74] text-black rounded-lg font-bold hover:opacity-90 shadow-md text-lg mt-2">تسليم الامتحان</button></div></div>
    </div>

    <script>
        AOS.init({ duration: 800, once: true });
        marked.setOptions({ breaks: true, gfm: true });
        
        let isAdminUser = false;

        function checkAuth() {
            const token = localStorage.getItem('token');
            if (token) {
                document.getElementById('authScreen').style.display = 'none';
                document.getElementById('appContent').classList.remove('hidden');
                fetchUserProfile();
                loadBooks();
            } else {
                document.getElementById('authScreen').style.display = 'flex';
                document.getElementById('appContent').classList.add('hidden');
            }
        }

        function switchAuthTab(tab) {
            if (tab === 'login') {
                document.getElementById('loginForm').classList.remove('hidden'); document.getElementById('registerForm').classList.add('hidden');
                document.getElementById('tab-login').classList.add('text-gold', 'border-gold'); document.getElementById('tab-login').classList.remove('text-slate-400');
                document.getElementById('tab-register').classList.remove('text-gold', 'border-gold'); document.getElementById('tab-register').classList.add('text-slate-400');
            } else {
                document.getElementById('loginForm').classList.add('hidden'); document.getElementById('registerForm').classList.remove('hidden');
                document.getElementById('tab-register').classList.add('text-gold', 'border-gold'); document.getElementById('tab-register').classList.remove('text-slate-400');
                document.getElementById('tab-login').classList.remove('text-gold', 'border-gold'); document.getElementById('tab-login').classList.add('text-slate-400');
            }
            document.getElementById('authError').classList.add('hidden');
        }

        document.getElementById('loginForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const formData = new URLSearchParams();
            formData.append('username', document.getElementById('loginUsername').value);
            formData.append('password', document.getElementById('loginPassword').value);
            try {
                const res = await fetch('/token', { method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: formData });
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail || "Login failed");
                localStorage.setItem('token', data.access_token); checkAuth();
            } catch (err) {
                document.getElementById('authError').textContent = "❌ " + err.message; document.getElementById('authError').classList.remove('hidden');
            }
        });

        document.getElementById('registerForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            try {
                const res = await fetch('/register', {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ username: document.getElementById('regUsername').value, email: document.getElementById('regEmail').value, password: document.getElementById('regPassword').value, access_code: document.getElementById('regCode').value })
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail || "Registration failed");
                localStorage.setItem('token', data.access_token); checkAuth();
            } catch (err) {
                document.getElementById('authError').textContent = "❌ " + err.message; document.getElementById('authError').classList.remove('hidden');
            }
        });

        async function fetchUserProfile() {
            try {
                const res = await fetch('/users/me', { headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} });
                if (res.ok) {
                    const data = await res.json();
                    document.getElementById('welcomeUser').textContent = `أهلاً، ${data.username}`;
                    isAdminUser = data.is_admin === 1;
                    if (isAdminUser) document.getElementById('adminBtn').classList.remove('hidden');
                }
            } catch (e) {}
        }

        function logout() { localStorage.removeItem('token'); window.location.reload(); }

        async function generateCode() {
            const duration = document.getElementById('codeDuration').value;
            if (!duration) return alert('أدخل عدد الأيام أولاً');
            try {
                const res = await fetch('/admin/generate_code', { method: 'POST', headers: {'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('token')}`}, body: JSON.stringify({ duration_days: parseInt(duration) }) });
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail);
                document.getElementById('generatedCodeBox').classList.remove('hidden'); document.getElementById('newCodeText').textContent = data.code;
                loadAdminCodes();
            } catch (err) { alert(err.message); }
        }

        async function loadAdminCodes() {
            try {
                const res = await fetch('/admin/codes', { headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} });
                const codes = await res.json(); const tbody = document.getElementById('codesTableBody'); tbody.innerHTML = '';
                codes.forEach(c => {
                    const status = c.is_used ? '<span class="text-red-400">مستخدم</span>' : '<span class="text-green-400">متاح</span>';
                    tbody.innerHTML += `<tr class="border-b border-slate-700"><td class="px-4 py-2 font-mono text-gold">${c.code}</td><td class="px-4 py-2">${c.duration} يوم</td><td class="px-4 py-2">${status}</td><td class="px-4 py-2"><button onclick="deleteCode('${c.code}')" class="text-red-400 hover:text-red-300"><i class="fa-solid fa-trash"></i></button></td></tr>`;
                });
            } catch (e) {}
        }

        async function deleteCode(code) {
            if (!confirm('هل أنت متأكد من مسح هذا الكود نهائياً؟')) return;
            try { await fetch(`/admin/codes/${code}`, { method: 'DELETE', headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} }); loadAdminCodes(); } catch (e) { alert("فشل المسح"); }
        }

        let currentTab = null; 
        function toggleTab(tab) {
            const mainContent = document.getElementById('main-content'); const resultDiv = document.getElementById('result');
            if (currentTab === tab) { currentTab = null; mainContent.classList.add('hidden'); return; }
            currentTab = tab; mainContent.classList.remove('hidden'); resultDiv.classList.add('hidden');
            ['upload', 'summarize', 'exam', 'stats', 'admin'].forEach(t => { document.getElementById('section-' + t).classList.add('hidden'); });
            document.getElementById('section-' + tab).classList.remove('hidden');
            if (tab === 'stats') loadStats(); if (tab === 'admin') loadAdminCodes();
        }

        function closeMainContent() { document.getElementById('main-content').classList.add('hidden'); currentTab = null; }

        document.getElementById('askForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const mainContent = document.getElementById('main-content'); const resultDiv = document.getElementById('result');
            mainContent.classList.remove('hidden'); resultDiv.classList.remove('hidden');
            ['upload', 'summarize', 'exam', 'stats', 'admin'].forEach(t => { document.getElementById('section-' + t).classList.add('hidden'); });
            resultDiv.innerHTML = '<div class="text-center mt-6"><div class="loader mb-2"></div><p class="text-gold text-sm animate-pulse font-bold">جاري البحث والتحليل...</p></div>';
            try {
                const data = await safeFetch('/ask', {
                    method: 'POST', headers: {'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('token')}`},
                    body: JSON.stringify({ question: document.getElementById('question').value, subject: document.getElementById('bookSelect').value, question_type: document.getElementById('questionType').value })
                });
                resultDiv.innerHTML = `<div class="flex justify-between items-center mb-4 border-b border-slate-700 pb-3"><h3 class="text-gold font-bold text-xl"><i class="fa-solid fa-check-circle ml-2"></i> الإجابة:</h3><button onclick="downloadPDF('result')" class="text-xs bg-slate-800 hover:bg-slate-700 text-white py-1.5 px-4 rounded-lg border border-slate-600"><i class="fa-solid fa-download ml-1"></i> PDF</button></div><div id="answerText" class="prose-custom text-sm leading-relaxed"></div><ul id="citationsList" class="flex flex-wrap gap-2 text-xs mt-6 pt-3 border-t border-slate-700"></ul>`;
                renderContent('answerText', data.answer); document.getElementById('citationsList').innerHTML = data.citations.map(c => `<li class="bg-gold/10 border border-gold/30 px-3 py-1 rounded-lg text-gold">📖 ${c.title}</li>`).join('');
            } catch (err) { resultDiv.innerHTML = `<div class="p-4 bg-red-900/40 border border-red-500/50 rounded-xl text-red-200 text-center">❌ ${err.message}</div>`; }
        });

        async function loadBooks() { 
            try {
                const res = await fetch('/books', { headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} });
                const books = await res.json();
                ['bookSelect', 'sumBookSelect', 'examBookSelect'].forEach(id => { document.getElementById(id).innerHTML = id === 'bookSelect' ? '<option value="">كل الكتب</option>' : ''; });
                books.forEach(b => {
                    document.getElementById('bookSelect').innerHTML += `<option value="${b.subject}">${b.title}</option>`;
                    document.getElementById('sumBookSelect').innerHTML += `<option value="${b.subject}">${b.title}</option>`;
                    document.getElementById('examBookSelect').innerHTML += `<option value="${b.subject}">${b.title}</option>`;
                });
            } catch (e) {}
        }

        async function loadStats() {
            try {
                const res = await fetch('/stats', { headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} }); const data = await res.json(); const list = document.getElementById('statsList');
                list.innerHTML = data.length === 0 ? '<li class="text-center text-slate-400">مفيش كتب في المكتبة.</li>' : '';
                data.forEach(book => {
                    const status = book.chunks > 0 ? '✅' : '❌ (صور)';
                    list.innerHTML += `<li class="bg-slate-800/50 p-4 rounded-xl border border-slate-700 flex justify-between items-center shadow-md"><div><span class="font-bold text-base text-slate-200">${book.title}</span><span class="${book.chunks > 0 ? 'text-green-400' : 'text-red-400'} block text-xs mt-1">${book.chunks} قطعة ${status}</span></div><button onclick="deleteBook('${book.title}')" class="bg-red-600/20 hover:bg-red-600 text-red-400 hover:text-white px-4 py-2 rounded-lg border border-red-500/30"><i class="fa-solid fa-trash"></i> حذف</button></li>`;
                });
            } catch (e) {}
        }

        async function deleteBook(title) {
            if (!confirm(`هل أنت متأكد من مسح كتاب (${title}) نهائياً؟`)) return;
            try { await fetch(`/books/${encodeURIComponent(title)}`, { method: 'DELETE', headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} }); loadStats(); loadBooks(); } catch (e) {}
        }

        async function safeFetch(url, options) {
            const res = await fetch(url, options); const contentType = res.headers.get("content-type");
            if (contentType && contentType.indexOf("application/json") !== -1) { const data = await res.json(); if (!res.ok) throw new Error(data.detail || "خطأ"); return data; }
            throw new Error("رد غير متوقع");
        }

        async function uploadBook() {
            const fileInput = document.getElementById('fileInput'); if (!fileInput.files.length) return alert('اختار ملف الأول!');
            const formData = new FormData(); formData.append("file", fileInput.files[0]);
            const progressContainer = document.getElementById('uploadProgressContainer'); const progressBar = document.getElementById('uploadProgressBar'); const timerText = document.getElementById('uploadTimerText'); const statusText = document.getElementById('uploadStatusText'); const uploadBtn = document.getElementById('uploadBtn');
            progressContainer.classList.remove('hidden'); progressBar.style.width = '0%'; timerText.textContent = '0%'; statusText.textContent = "جاري قراءة الملف..."; statusText.className = 'text-gold font-bold'; uploadBtn.disabled = true; uploadBtn.classList.add('opacity-50');
            let progress = 0;
            let timer = setInterval(() => {
                if (progress < 30) progress += Math.random() * 5; else if (progress < 85) progress += Math.random() * 2; else if (progress < 98) progress += Math.random() * 0.5; if (progress > 98) progress = 98; 
                progressBar.style.width = `${progress}%`; timerText.textContent = `${Math.floor(progress)}%`;
                if (progress > 30 && progress < 98) { statusText.textContent = "جاري استخراج النصوص (OCR)..."; statusText.className = 'text-yellow-400 font-bold animate-pulse'; }
            }, 400);
            try {
                const data = await safeFetch('/upload', { method: 'POST', body: formData, headers: {'Authorization': `Bearer ${localStorage.getItem('token')}`} });
                clearInterval(timer); progressBar.style.width = '100%'; timerText.textContent = '100%'; statusText.textContent = "✅ " + data.message; statusText.className = 'text-green-400 font-bold'; setTimeout(() => { progressContainer.classList.add('hidden'); }, 5000); loadBooks(); 
            } catch (err) { clearInterval(timer); statusText.textContent = "❌ " + err.message; statusText.className = 'text-red-400 font-bold'; progressBar.style.width = '100%'; } finally { uploadBtn.disabled = false; uploadBtn.classList.remove('opacity-50'); }
        }

        async function processText(action) {
            document.getElementById('toolLoading').classList.remove('hidden'); document.getElementById('toolResultContainer').classList.add('hidden');
            const subject = document.getElementById('sumBookSelect').value; const startPage = document.getElementById('sumStartPage').value; const endPage = document.getElementById('sumEndPage').value;
            if (!subject) return alert('اختار كتاب الأول!');
            try {
                const data = await safeFetch('/process_text', {
                    method: 'POST', headers: {'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('token')}`},
                    body: JSON.stringify({ subject: subject, start_page: startPage ? parseInt(startPage) : null, end_page: endPage ? parseInt(endPage) : null, action: action })
                });
                document.getElementById('toolResultTitle').textContent = action === 'summarize' ? 'التلخيص:' : 'الشرح:'; renderContent('toolResult', data.answer); document.getElementById('toolResultContainer').classList.remove('hidden');
            } catch (err) { document.getElementById('toolResult').innerHTML = `<p class="text-red-500">❌ ${err.message}</p>`; document.getElementById('toolResultContainer').classList.remove('hidden'); } finally { document.getElementById('toolLoading').classList.add('hidden'); }
        }

        function renderContent(elementId, markdownText) {
            const el = document.getElementById(elementId); el.innerHTML = marked.parse(markdownText);
            const images = el.querySelectorAll('img'); images.forEach(img => { img.onerror = function() { this.src = 'https://images.unsplash.com/photo-1589829545856-d10d557cf95f?auto=format&fit=crop&w=800&q=80'; } });
        }

        function downloadPDF(elementId) { 
            const element = document.getElementById(elementId);
            const opt = { margin: 10, filename: 'منصة_المستشار.pdf', image: { type: 'jpeg', quality: 0.98 }, html2canvas: { scale: 2, backgroundColor: '#090A0F' }, jsPDF: { unit: 'mm', format: 'a4', orientation: 'portrait' } };
            const clone = element.cloneNode(true); clone.style.color = '#F5F5EF'; clone.style.backgroundColor = '#090A0F';
            html2pdf().set(opt).from(clone).save();
        }

        let examData = [], currentQuestionIdx = 0, userAnswers = {}, timerInterval, timeLeft = 120 * 60; 

        async function startExam() {
            document.getElementById('examResultContainer').classList.add('hidden');
            const subject = document.getElementById('examBookSelect').value; const examType = document.getElementById('examType').value; const startPage = document.getElementById('examStartPage').value; const endPage = document.getElementById('examEndPage').value;
            if (!subject) return alert("اختار كتاب الأول!");
            const btn = event.target; const originalText = btn.innerHTML; btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin ml-2"></i> جاري إنشاء الامتحان...'; btn.disabled = true;
            try {
                const data = await safeFetch('/exam', {
                    method: 'POST', headers: {'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('token')}`},
                    body: JSON.stringify({ subject: subject, exam_type: examType, start_page: startPage ? parseInt(startPage) : null, end_page: endPage ? parseInt(endPage) : null })
                });
                if (examType === 'tf') {
                    examData = JSON.parse(data.answer); currentQuestionIdx = 0; userAnswers = {}; timeLeft = 120 * 60;
                    document.getElementById('examSubject').textContent = subject; document.getElementById('examInterface').classList.remove('hidden'); document.getElementById('btnSubmit').classList.add('hidden');
                    renderExamQuestion(); renderNavButtons(); clearInterval(timerInterval); timerInterval = setInterval(updateTimer, 1000);
                } else { renderContent('examResultContent', data.answer); document.getElementById('examResultContainer').classList.remove('hidden'); }
            } catch (err) { alert("❌ " + err.message); } finally { btn.innerHTML = originalText; btn.disabled = false; }
        }

        function updateTimer() {
            if (timeLeft <= 0) { clearInterval(timerInterval); alert("انتهى الوقت!"); submitExam(); return; }
            timeLeft--; const m = Math.floor(timeLeft / 60).toString().padStart(2, '0'); const s = (timeLeft % 60).toString().padStart(2, '0');
            document.getElementById('examTimer').textContent = `${m}:${s}`;
        }

        function renderExamQuestion() {
            const q = examData[currentQuestionIdx]; document.getElementById('questionNumberBox').textContent = currentQuestionIdx + 1; document.getElementById('questionText').textContent = q.question;
            const optionsContainer = document.getElementById('optionsContainer'); optionsContainer.innerHTML = '';
            ['صح', 'خطأ'].forEach(opt => {
                const isSelected = userAnswers[currentQuestionIdx] === opt;
                const div = document.createElement('div');
                div.className = `border rounded-lg p-4 cursor-pointer flex items-center justify-between transition-all duration-200 ${isSelected ? 'border-[#B69D74] bg-[#B69D74]/10 ring-1 ring-[#B69D74]' : 'border-gray-300 hover:border-[#B69D74] hover:bg-[#B69D74]/5'}`;
                div.innerHTML = `<span class="text-slate-800 font-bold text-base">${opt}</span><div class="w-5 h-5 rounded-full border flex items-center justify-center ${isSelected ? 'border-[#B69D74]' : 'border-gray-400'}">${isSelected ? '<div class="w-3 h-3 rounded-full bg-[#B69D74]"></div>' : ''}</div>`;
                div.onclick = () => selectAnswer(opt); optionsContainer.appendChild(div);
            });
            document.getElementById('btnPrev').disabled = currentQuestionIdx === 0;
            if (currentQuestionIdx === examData.length - 1) { document.getElementById('btnNext').classList.add('hidden'); document.getElementById('btnSubmit').classList.remove('hidden'); }
            else { document.getElementById('btnNext').classList.remove('hidden'); document.getElementById('btnSubmit').classList.add('hidden'); }
            updateProgress();
        }

        function selectAnswer(opt) { userAnswers[currentQuestionIdx] = opt; renderExamQuestion(); renderNavButtons(); }
        function nextQuestion() { if (currentQuestionIdx < examData.length - 1) { currentQuestionIdx++; renderExamQuestion(); } }
        function prevQuestion() { if (currentQuestionIdx > 0) { currentQuestionIdx--; renderExamQuestion(); } }
        function updateProgress() { const answered = Object.keys(userAnswers).length; const total = examData.length; document.getElementById('progressText').textContent = `تم الإجابة على ${answered} من ${total} سؤال`; document.getElementById('progressBar').style.width = `${(answered/total)*100}%`; }

        function renderNavButtons() {
            const nav = document.getElementById('questionNav'); nav.innerHTML = '';
            examData.forEach((_, idx) => {
                const isAnswered = userAnswers[idx] !== undefined; const isCurrent = idx === currentQuestionIdx;
                let bgClass = 'bg-gray-100 text-gray-600 border border-gray-200';
                if (isCurrent) bgClass = 'bg-[#B69D74] text-black border border-[#B69D74]'; else if (isAnswered) bgClass = 'bg-[#1F2839] text-white border border-blue-900';
                const btn = document.createElement('button'); btn.className = `w-8 h-8 rounded flex items-center justify-center font-bold text-sm transition-all ${bgClass}`;
                btn.textContent = idx + 1; btn.onclick = () => { currentQuestionIdx = idx; renderExamQuestion(); renderNavButtons(); }; nav.appendChild(btn);
            });
        }

        function submitExam() {
            clearInterval(timerInterval); let score = 0;
            examData.forEach((q, idx) => { if (userAnswers[idx] === q.correct_answer) score++; });
            let resultsHTML = `<h2 class="text-2xl font-bold text-center mb-6 text-[#0b4a8b]">النتيجة: ${score} من ${examData.length}</h2><div class="space-y-4">`;
            examData.forEach((q, idx) => {
                const userAns = userAnswers[idx]; const isCorrect = userAns === q.correct_answer;
                const color = isCorrect ? 'text-green-600' : 'text-red-600'; const icon = isCorrect ? '✅' : '❌';
                resultsHTML += `<div class="p-4 border rounded-xl ${isCorrect ? 'border-green-200 bg-green-50' : 'border-red-200 bg-red-50'}"><p class="font-bold text-slate-800">${idx + 1}. ${q.question}</p><p class="${color} mt-2 text-sm font-bold">${icon} إجابتك: ${userAns || 'لم تجب'}</p>${!isCorrect ? `<p class="text-green-600 mt-1 text-sm font-bold">الإجابة الصحيحة: ${q.correct_answer}</p>` : ''}<p class="text-slate-600 mt-2 text-xs">الشرح: ${q.explanation}</p></div>`;
            });
            resultsHTML += `</div>`; document.getElementById('examInterface').classList.add('hidden'); document.getElementById('examResultContent').innerHTML = resultsHTML; document.getElementById('examResultContainer').classList.remove('hidden');
        }

        const canvas = document.getElementById('canvas-bg'), ctx = canvas.getContext('2d');
        let particles = [], mouse = { x: null, y: null, radius: 200 };
        window.addEventListener('mousemove', (e) => { mouse.x = e.x; mouse.y = e.y; });
        function resizeCanvas() { canvas.width = window.innerWidth; canvas.height = window.innerHeight; }
        window.addEventListener('resize', resizeCanvas); resizeCanvas();
        class Particle {
            constructor() { this.x = Math.random() * canvas.width; this.y = Math.random() * canvas.height; this.vx = (Math.random() - 0.5) * 0.5; this.vy = (Math.random() - 0.5) * 0.5; this.size = Math.random() * 3 + 1.5; this.baseX = this.x; this.baseY = this.y; this.density = (Math.random() * 30) + 1; this.color = Math.random() > 0.5 ? '#B69D74' : '#475569'; }
            draw() { ctx.fillStyle = this.color; ctx.beginPath(); ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2); ctx.fill(); }
            update() { let dx = mouse.x - this.x, dy = mouse.y - this.y, distance = Math.sqrt(dx * dx + dy * dy); if (distance < mouse.radius) { let forceDirectionX = dx / distance, forceDirectionY = dy / distance; let force = (mouse.radius - distance) / mouse.radius; this.x -= forceDirectionX * force * this.density * 0.5; this.y -= forceDirectionY * force * this.density * 0.5; } else { if (this.x !== this.baseX) { let dx = this.x - this.baseX; this.x -= dx / 20; } if (this.y !== this.baseY) { let dy = this.y - this.baseY; this.y -= dy / 20; } } }
        }
        function initParticles() { particles = []; let numberOfParticles = (canvas.width * canvas.height) / 10000; for (let i = 0; i < numberOfParticles; i++) { particles.push(new Particle()); } }
        function animateParticles() { ctx.clearRect(0, 0, canvas.width, canvas.height); for (let i = 0; i < particles.length; i++) { particles[i].draw(); particles[i].update(); for (let j = i; j < particles.length; j++) { let dx = particles[i].x - particles[j].x, dy = particles[i].y - particles[j].y, distance = Math.sqrt(dx * dx + dy * dy); if (distance < 200) { ctx.beginPath(); ctx.strokeStyle = `rgba(182, 157, 116, ${0.2 - distance/1500})`; ctx.lineWidth = 1; ctx.moveTo(particles[i].x, particles[i].y); ctx.lineTo(particles[j].x, particles[j].y); ctx.stroke(); } } } requestAnimationFrame(animateParticles); }
        initParticles(); animateParticles();
    </script>
</body>
</html>
"""

def get_html():
    return HTML_CONTENT

# ==========================================
# 12. مسارات السيرفر المحمية
# ==========================================
class AskIn(BaseModel):
    question: str
    subject: Optional[str] = None
    question_type: Optional[str] = "tf"

class ToolIn(BaseModel):
    subject: str
    exam_type: Optional[str] = "tf"
    start_page: Optional[int] = None
    end_page: Optional[int] = None
    action: Optional[str] = "summarize"

@app.get("/")
def serve_frontend():
    return HTMLResponse(content=get_html())

@app.get("/books")
def get_books_list(current_user: dict = Depends(get_current_user)):
    conn = get_db(); cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT title, subject FROM books")
    books = cursor.fetchall(); conn.close()
    return [{"title": b[0], "subject": b[1]} for b in books]

@app.delete("/books/{title}")
def delete_book(title: str, current_user: dict = Depends(get_current_user)):
    conn = get_db(); cursor = conn.cursor()
    cursor.execute("SELECT id FROM books WHERE title = ?", (title,))
    book = cursor.fetchone()
    if book:
        cursor.execute("DELETE FROM chunks WHERE book_id = ?", (book[0],))
        cursor.execute("DELETE FROM books WHERE id = ?", (book[0],))
        conn.commit()
    conn.close()
    return {"message": "تم حذف الكتاب بنجاح"}

@app.get("/stats")
def get_stats(current_user: dict = Depends(get_current_user)):
    conn = get_db(); cursor = conn.cursor()
    cursor.execute("SELECT b.title, COUNT(c.id) FROM books b LEFT JOIN chunks c ON b.id = c.book_id GROUP BY b.id")
    stats = cursor.fetchall(); conn.close()
    return [{"title": s[0], "chunks": s[1]} for s in stats]

@app.post("/ask")
def ask(body: AskIn, current_user: dict = Depends(get_current_user)):
    context, citations = retrieve_context(body.question, body.subject)
    if not context: raise HTTPException(status_code=422, detail="مفيش نص مرتبط.")

    format_rule = "السؤال من نوع (صح أو خطأ). يجب أن تبدأ إجابتك بكلمة 'صح' أو 'غلط' مباشرة، ثم تشرح السبب." if body.question_type == "tf" else "السؤال مقالي. أجب بتفصيل واذكر الأحكام والشروط."
    
    prompt = f"""أنت أستاذ قانون خبير. أجب على السؤال التالي بناءً على النص المرفق. 
استخدم النص المرفق كمرجع أساسي. إذا لم تجد الإجابة الحرفية المباشرة، استنتج الإجابة من القواعد العامة والمبادئ القانونية المرتبطة بالموضوع أو من النص.
**ممنوع تماماً** أن تكتب "غير موجود في النص" إلا إذا كان السؤال لا علاقة له بالقانون أو بالنص المرفق من قريب أو من بعيد.
النص:
{context}

السؤال: {body.question}
{format_rule}
الإجابة:"""
    return {"status": "approved", "answer": call_llm(prompt), "citations": citations}

@app.post("/upload")
async def upload_book(file: UploadFile = File(...), current_user: dict = Depends(get_current_user)):
    if not file.filename.endswith(".pdf"): raise HTTPException(400, "ملفات PDF بس!")
    content = await file.read()
    try: doc = pymupdf.open(stream=content, filetype="pdf")
    except: raise HTTPException(400, "الملف تالف.")
    
    book_id = str(uuid.uuid4()); title = file.filename.replace(".pdf", ""); subject = "عام"
    for key, val in SUBJECT_MAP.items():
        if key in title: subject = val; break

    conn = get_db(); cursor = conn.cursor()
    cursor.execute("SELECT id FROM books WHERE title = ?", (title,))
    existing = cursor.fetchone()
    if existing:
        cursor.execute("DELETE FROM chunks WHERE book_id = ?", (existing[0],))
        cursor.execute("DELETE FROM books WHERE id = ?", (existing[0],))
        
    cursor.execute("INSERT INTO books VALUES (?, ?, ?)", (book_id, title, subject))
    
    chunk_count = 0; inserts = []
    try:
        for page_num, page in enumerate(doc, start=1):
            text = page.get_text()
            if not text or len(text.strip()) < 20:
                try:
                    pix = page.get_pixmap(dpi=150)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    text = pytesseract.image_to_string(img, lang='ara')
                except: pass
            if text and len(text.strip()) > 20:
                for c in split_text(text):
                    inserts.append((str(uuid.uuid4()), book_id, c, page_num)); chunk_count += 1
        cursor.executemany("INSERT INTO chunks VALUES (?, ?, ?, ?)", inserts); conn.commit()
    except Exception as e:
        conn.rollback(); raise HTTPException(400, f"مشكلة: {e}")
    finally: conn.close()
    
    return {"message": f"تم رفع {title} بنجاح! ({chunk_count} قطعة)"}

@app.post("/process_text")
def process_text(body: ToolIn, current_user: dict = Depends(get_current_user)):
    context = get_tools_context(body.subject, body.start_page, body.end_page)
    if not context: raise HTTPException(400, "مفيش نصوص في الصفحات دي.")
    
    if body.action == "summarize":
        prompt = f"""أنت أستاذ قانون. لخصلي أهم النقاط والأحكام في النص ده بأسلوب احترافي جداً.
أرجوك استخدم تنسيق Markdown (عناوين، نقاط، خط عريض) عشان الكلام يطلع منظم وشكله جميل. ابتعد عن الحشو والكلام الزايد.
**مهم جداً**: ضيف صورة توضيحية معبرة عن الموضوع في وسط الكلام باستخدام تنسيق Markdown للصور (مثلاً: ![قانون](https://source.unsplash.com/800x600/?law,justice,courtroom)).
النص:
{context}
التلخيص:"""
    else:
        prompt = f"""أنت أستاذ قانون. اشرحلي النص ده بالتفصيل وبأسلوب مبسط كأنك بتشرح لطالب في الكلية.
استخدم تنسيق Markdown (عناوين، نقاط، خط عريض) عشان الكلام يطلع منظم.
**مهم جداً**: 
1. ضيف صورة توضيحية معبرة عن الموضوع في وسط الكلام باستخدام تنسيق Markdown للصور.
2. ممنوع استخدام أي أكواد رسم (Mermaid) نهائياً.
النص:
{context}
الشرح:"""
    return {"answer": call_llm(prompt)}

@app.post("/exam")
def generate_exam(body: ToolIn, current_user: dict = Depends(get_current_user)):
    context = get_tools_context(body.subject, body.start_page, body.end_page)
    if not context: raise HTTPException(400, "مفيش كتب للمادة دي.")
    
    definition_rule = "اعتمد بشكل أساسي على التعريفات، المفاهيم، والشروط القانونية الموجودة في النص."
    
    if body.exam_type == "essay":
         prompt = f"أنت أستاذ قانون. {definition_rule} اعمل امتحان مكون من 5 أسئلة مقالية مع الإجابات النموذجية. استخدم تنسيق Markdown.\nالنص:\n{context}\nالامتحان:"
         return {"answer": call_llm(prompt)}
         
    prompt = f"""أنت أستاذ قانون. {definition_rule} اعمل امتحان مكون من 5 أسئلة (صح أو خطأ) من النص ده.
يجب أن يكون الرد **كود JSON فقط** بدون أي كلام إضافي.
التنسيق:
[
  {{"question": "السؤال", "correct_answer": "صح", "explanation": "السبب"}}
]
النص:
{context}
"""
    raw = call_llm(prompt); start = raw.find('['); end = raw.rfind(']') + 1
    if start != -1 and end != 0: return {"answer": raw[start:end]}
    raise HTTPException(400, "الـ AI رجع رد مش مفهوم.")

# ==========================================
# 13. التشغيل
# ==========================================
def open_browser():
    time.sleep(1.5)
    webbrowser.open("http://127.0.0.1:8000")

if __name__ == "__main__":
    init_db_and_scan() 
    print("="*50)
    print("🌐 السيرفر شغال! جاري فتح المتصفح...")
    print("="*50)
    threading.Thread(target=open_browser, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8000)