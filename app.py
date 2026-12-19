"""
مدرسہ مینجمنٹ سسٹم  (Madrasa Pro)
Flask + SQLAlchemy | اردو RTL | PWA | QR + Manual حاضری | فیس | 4 رولز
چلانے کے لیے:  python app.py
"""
import os
import re
import sys
import io
import base64
import secrets
from datetime import datetime, date, timedelta
from functools import wraps
from urllib.parse import quote
from zoneinfo import ZoneInfo

import qrcode
from PIL import Image
from markupsafe import Markup
from flask import (Flask, render_template, request, redirect, url_for, session,
                   flash, abort, jsonify, g, make_response, send_from_directory, Response)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, UniqueConstraint
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _load_dotenv():
    """سادہ .env لوڈر (اضافی پیکیج کے بغیر): KEY=VALUE، # سے کمنٹ"""
    path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.split(" #")[0].strip().strip('"').strip("'")
            if k.strip() and v:
                os.environ.setdefault(k.strip(), v)


_load_dotenv()
ON_VERCEL = bool(os.environ.get("VERCEL"))          # Vercel خود یہ متغیر سیٹ کرتا ہے
if ON_VERCEL:                                        # سرورلیس: صرف /tmp لکھنے کے قابل ہے
    os.environ.setdefault("NO_SCHEDULER", "1")
    os.environ.setdefault("COOKIE_SECURE", "1")
INSTANCE_DIR = os.environ.get("INSTANCE_DIR") or ("/tmp/madrasa" if ON_VERCEL else os.path.join(BASE_DIR, "instance"))
UPLOAD_DIR = os.path.join(INSTANCE_DIR, "uploads")
try:
    os.makedirs(UPLOAD_DIR, exist_ok=True)
except OSError:
    INSTANCE_DIR = "/tmp/madrasa"
    UPLOAD_DIR = os.path.join(INSTANCE_DIR, "uploads")
    os.makedirs(UPLOAD_DIR, exist_ok=True)

try:
    TZ = ZoneInfo(os.environ.get("TZ_NAME", "Asia/Karachi"))
except Exception:  # Windows par tzdata na ho to Karachi (UTC+5, bina DST) use hoga
    from datetime import timezone
    TZ = timezone(timedelta(hours=5), "PKT")


def _secret_key():
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    path = os.path.join(INSTANCE_DIR, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    with open(path) as f:
        return f.read().strip()


def _db_url():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///madrasa.db"  # instance/madrasa.db
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql://"):   # requirements میں psycopg2 ہے
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


app = Flask(__name__, instance_path=INSTANCE_DIR)
app.config.update(
    SECRET_KEY=_secret_key(),
    SQLALCHEMY_DATABASE_URI=_db_url(),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
)
if app.config["SQLALCHEMY_DATABASE_URI"].startswith("postgresql"):
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 240, "pool_size": 2, "max_overflow": 2}
db = SQLAlchemy(app)

# ----------------------------------------------------------------------------
# مستقل لیبلز
# ----------------------------------------------------------------------------
ROLE_LABELS = {"superadmin": "سپر ایڈمن", "admin": "ایڈمن", "teacher": "استاد", "parent": "والدین", "accountant": "محاسب (اکاؤنٹنٹ)"}
SESSIONS = {"morning": "صبح", "zuhr": "بعد نماز ظہر"}
STATUS = {"present": "حاضر", "absent": "غیر حاضر", "leave": "رخصت", "late": "دیر سے"}
MONTHS_UR = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست",
             "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
WEEKDAYS_UR = ["پیر", "منگل", "بدھ", "جمعرات", "جمعہ", "ہفتہ", "اتوار"]
STAFF = ("superadmin", "admin", "teacher")
MANAGE = ("superadmin", "admin")
FIN = ("superadmin", "admin", "accountant")  # فیس / اکاؤنٹس
DEFAULT_SETTINGS = {
    "madrasa_name": "جامعہ مدرسہ",
    "tagline": "علم و عمل کا گہوارہ",
    "address": "",
    "phone": "",
    "default_fee": "500",
    "receipt_note": "جزاک اللہ خیرا — فیس کی ادائیگی کا شکریہ",
    "sibling_discount": "0",
    "pay_info": "",
    "ai_provider": "gemini",
    "ai_model": "",
    "ai_key": "",
    "wa_token": "",
    "wa_phone_id": "",
    "notify_scan": "1",
    "notify_absent": "1",
    "reminder_days": "1,10",
    "admission_open": "1",
    "backup_keep": "14",
}
SECRET_SETTINGS = ("ai_key", "wa_token")  # ٹیمپلیٹس میں نظر نہیں آتیں


def now():
    return datetime.now(TZ).replace(tzinfo=None)


def today():
    return now().date()


def current_session():
    return "morning" if now().hour < 12 else "zuhr"


# ----------------------------------------------------------------------------
# ماڈلز
# ----------------------------------------------------------------------------
class Setting(db.Model):
    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Text, default="")


class UploadFile(db.Model):
    """تصاویر ڈیٹا بیس میں (سرورلیس/Vercel پر ڈسک مستقل نہیں ہوتی)"""
    name = db.Column(db.String(60), primary_key=True)
    data = db.Column(db.LargeBinary, nullable=False)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    phone = db.Column(db.String(30), default="")
    active = db.Column(db.Boolean, default=True)
    must_change = db.Column(db.Boolean, default=False)
    created = db.Column(db.DateTime, default=now)

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check(self, pw):
        return check_password_hash(self.password_hash, pw)

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.role, self.role)


class LoginAttempt(db.Model):
    """لاگ ان / عوامی فارم کی حد (rate limit)"""
    key = db.Column(db.String(120), primary_key=True)
    fails = db.Column(db.Integer, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    last = db.Column(db.DateTime, default=now)


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    fee = db.Column(db.Integer, default=0)
    teacher_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    teacher = db.relationship("User", backref="categories")


class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    roll_no = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    father_name = db.Column(db.String(120), default="")
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=True)
    parent_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    phone = db.Column(db.String(30), default="")
    address = db.Column(db.String(255), default="")
    photo = db.Column(db.String(120), default="")
    qr_token = db.Column(db.String(40), unique=True, nullable=False, index=True)
    monthly_fee = db.Column(db.Integer, default=0)
    admission_date = db.Column(db.Date, default=today)
    notes = db.Column(db.String(255), default="")
    active = db.Column(db.Boolean, default=True)
    discount_pct = db.Column(db.Integer, default=0)   # رعایت % (یتیم / مستحق وغیرہ)
    para_done = db.Column(db.Integer, default=0)      # مکمل پارے
    is_boarder = db.Column(db.Boolean, default=False)
    room_id = db.Column(db.Integer, nullable=True)

    category = db.relationship("Category", backref="students")
    parent = db.relationship("User", foreign_keys=[parent_id], backref="children")


class Attendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    session = db.Column(db.String(10), nullable=False)
    status = db.Column(db.String(10), nullable=False)
    method = db.Column(db.String(10), default="manual")  # manual | qr
    marked_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    marked_at = db.Column(db.DateTime, default=now)
    student = db.relationship("Student", backref="attendance")
    __table_args__ = (UniqueConstraint("student_id", "date", "session", name="uq_att"),)


class Fee(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    title = db.Column(db.String(80), default="ماہانہ فیس")
    period = db.Column(db.String(7), default="", index=True)  # YYYY-MM
    amount = db.Column(db.Integer, default=0)
    discount = db.Column(db.Integer, default=0)
    due_date = db.Column(db.Date, nullable=True)
    created = db.Column(db.DateTime, default=now)
    student = db.relationship("Student", backref="fees")
    payments = db.relationship("Payment", backref="fee", lazy="selectin", cascade="all, delete-orphan")

    @property
    def net(self):
        return max(0, (self.amount or 0) - (self.discount or 0))

    @property
    def paid(self):
        return sum(p.amount for p in self.payments)

    @property
    def balance(self):
        return max(0, self.net - self.paid)

    @property
    def status(self):
        if self.balance <= 0:
            return "paid"
        return "partial" if self.paid > 0 else "unpaid"


class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fee_id = db.Column(db.Integer, db.ForeignKey("fee.id"), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)
    paid_on = db.Column(db.DateTime, default=now, index=True)
    received_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    note = db.Column(db.String(200), default="")
    receipt_no = db.Column(db.String(30), default="")
    receiver = db.relationship("User", foreign_keys=[received_by])


# ----------------------------------------------------------------------------
# ہیلپرز
# ----------------------------------------------------------------------------
def get_setting(key):
    row = db.session.get(Setting, key)
    return row.value if row and row.value is not None else DEFAULT_SETTINGS.get(key, "")


def all_settings():
    d = {k: v for k, v in DEFAULT_SETTINGS.items() if k not in SECRET_SETTINGS}
    for r in Setting.query.all():
        if r.key not in SECRET_SETTINGS:
            d[r.key] = r.value
    return d


def set_setting(key, value):
    row = db.session.get(Setting, key)
    if row:
        row.value = value
    else:
        db.session.add(Setting(key=key, value=value))


def parse_date(s, default=None):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return default


def to_int(v, default=0):
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return default


def period_label(p):
    try:
        y, m = p.split("-")
        return f"{MONTHS_UR[int(m) - 1]} {y}"
    except Exception:
        return p or "—"


def period_options():
    t = today()
    out = []
    for k in range(-12, 3):
        y, m = t.year, t.month + k
        while m < 1:
            m += 12
            y -= 1
        while m > 12:
            m -= 12
            y += 1
        out.append(f"{y}-{m:02d}")
    return out


def wa_link(phone, text):
    p = re.sub(r"\D", "", phone or "")
    if not p:
        return ""
    if p.startswith("0"):
        p = "92" + p[1:]
    return f"https://wa.me/{p}?text={quote(text)}"


def qr_data_uri(token, box=8):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box, border=2)
    qr.add_data(token)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0b1730", back_color="white").convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def new_token():
    while True:
        t = "MQ-" + secrets.token_hex(5).upper()
        if not Student.query.filter_by(qr_token=t).first():
            return t


def next_roll():
    n = (db.session.query(func.max(Student.id)).scalar() or 0) + 1
    while Student.query.filter_by(roll_no=f"{n:04d}").first():
        n += 1
    return f"{n:04d}"


def save_photo(file):
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in ("jpg", "jpeg", "png", "webp"):
        flash("صرف JPG / PNG / WEBP تصویر قبول ہے", "err")
        return None
    try:
        img = Image.open(file.stream).convert("RGB")
        img.thumbnail((480, 480))
        name = secrets.token_hex(8) + ".jpg"
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85)
        data = buf.getvalue()
        if not db.engine.url.drivername.startswith("sqlite"):
            db.session.add(UploadFile(name=name, data=data))   # PostgreSQL: تصویر ڈیٹا بیس میں
            db.session.commit()
        else:
            with open(os.path.join(UPLOAD_DIR, name), "wb") as fh:
                fh.write(data)
        return name
    except Exception:
        flash("تصویر محفوظ نہیں ہو سکی", "err")
        return None


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def students_q():
    """موجودہ صارف کے رول کے مطابق نظر آنے والے طلبہ"""
    q = Student.query
    u = g.user
    if u.role == "teacher":
        ids = [c.id for c in u.categories]
        q = q.filter(Student.category_id.in_(ids or [0]))
    elif u.role == "parent":
        q = q.filter(Student.parent_id == u.id)
    return q


def can_see_student(s):
    return students_q().filter(Student.id == s.id).first() is not None


def visible_categories():
    if g.user.role == "teacher":
        return Category.query.filter(Category.teacher_id == g.user.id).order_by(Category.name).all()
    return Category.query.order_by(Category.name).all()


def discount_pct(s):
    """طالب علم کی رعایت % : ذاتی رعایت یا (سیٹنگ کے مطابق) سبلنگ رعایت"""
    pct = s.discount_pct or 0
    sib = to_int(get_setting("sibling_discount"))
    if sib and s.parent_id:
        kids = Student.query.filter_by(parent_id=s.parent_id, active=True).order_by(Student.id).all()
        if kids and kids[0].id != s.id:
            pct = max(pct, sib)
    return max(0, min(100, pct))


def mark_attendance(student, d, sess, status, method):
    a = Attendance.query.filter_by(student_id=student.id, date=d, session=sess).first()
    if a:
        a.status, a.method, a.marked_by, a.marked_at = status, method, g.user.id, now()
    else:
        a = Attendance(student_id=student.id, date=d, session=sess, status=status,
                       method=method, marked_by=g.user.id, marked_at=now())
        db.session.add(a)
    return a


def role_required(*roles):
    def deco(f):
        @wraps(f)
        def wrapper(*a, **k):
            if not g.user:
                if request.path.startswith("/api/"):
                    return jsonify(ok=False, msg="لاگ ان ختم ہو گیا، دوبارہ لاگ ان کریں"), 401
                nxt = request.full_path.rstrip("?") if request.method == "GET" else None
                return redirect(url_for("login", next=nxt))
            if roles and g.user.role not in roles:
                abort(403)
            return f(*a, **k)
        return wrapper
    return deco


def home_for(user):
    if user.role == "parent":
        return url_for("parent_home")
    if user.role == "accountant":
        return url_for("fees")
    return url_for("dashboard")


# ----------------------------------------------------------------------------
# ہکس
# ----------------------------------------------------------------------------
@app.before_request
def before():
    g.user = None
    uid = session.get("uid")
    if uid:
        u = db.session.get(User, uid)
        if u and u.active:
            g.user = u
        else:
            session.pop("uid", None)
    if (g.user and g.user.must_change and request.endpoint not in
            ("change_password", "logout", "static", "sw", "manifest", "offline", "uploads", "healthz")):
        return redirect(url_for("change_password"))
    if request.method == "POST":
        tok = request.form.get("_csrf") or request.headers.get("X-CSRF-Token") or ""
        if not tok or not secrets.compare_digest(tok, session.get("_csrf", "")):
            if request.path.startswith("/api/"):
                return jsonify(ok=False, msg="سیشن ختم ہو گیا، صفحہ ریفریش کریں"), 400
            abort(400)


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    if app.config.get("SESSION_COOKIE_SECURE"):
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return resp


@app.route("/healthz")
def healthz():
    return "ok"


@app.context_processor
def inject():
    return dict(S=all_settings(), ROLE_LABELS=ROLE_LABELS, SESSIONS=SESSIONS, STATUS=STATUS,
                csrf_token=csrf_token, period_label=period_label, wa_link=wa_link,
                qr_uri=qr_data_uri, today=today(), now_dt=now(), MANAGE=MANAGE, STAFF=STAFF,
                current_session=current_session(),
                has_jameel=os.path.exists(os.path.join(BASE_DIR, "static", "fonts", "JameelNooriNastaleeq.ttf")))


@app.template_filter("money")
def money(v):
    return f"{int(v or 0):,}"


@app.template_filter("dmy")
def dmy(d):
    return d.strftime("%d-%m-%Y") if d else "—"


def fmt_tm(d):
    return d.strftime("%I:%M %p") if d else "—"


@app.template_filter("tm")
def tm(d):
    # LTR میں لپیٹا تاکہ اردو صفحے میں وقت الٹا نہ ہو
    return Markup('<span class="ltr">%s</span>' % fmt_tm(d))


@app.template_filter("wd")
def wd(d):
    return WEEKDAYS_UR[d.weekday()] if d else ""


@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def err(e):
    msgs = {400: "درخواست درست نہیں / سیشن ختم ہو گیا", 403: "آپ کو اس صفحے کی اجازت نہیں",
            404: "صفحہ نہیں ملا", 413: "فائل بہت بڑی ہے"}
    code = getattr(e, "code", 500)
    return render_template("error.html", code=code, msg=msgs.get(code, "خرابی")), code


# ----------------------------------------------------------------------------
# PWA
# ----------------------------------------------------------------------------
@app.route("/manifest.json")
def manifest():
    s = all_settings()
    data = {
        "name": s["madrasa_name"], "short_name": s["madrasa_name"][:12],
        "description": "مدرسہ مینجمنٹ سسٹم — حاضری، QR کارڈز اور فیس",
        "start_url": "/", "scope": "/", "display": "standalone", "orientation": "any",
        "lang": "ur", "dir": "rtl", "background_color": "#f3f6fb", "theme_color": "#ffffff",
        "icons": [
            {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    r = jsonify(data)
    r.headers["Content-Type"] = "application/manifest+json"
    return r


@app.route("/sw.js")
def service_worker():
    r = make_response(send_from_directory(os.path.join(BASE_DIR, "static"), "sw.js"))
    r.headers["Content-Type"] = "application/javascript"
    r.headers["Service-Worker-Allowed"] = "/"
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.route("/offline")
def offline():
    return render_template("offline.html")


@app.route("/uploads/<path:fn>")
def uploads(fn):
    if not g.user:
        abort(403)
    if os.path.exists(os.path.join(UPLOAD_DIR, fn)):
        return send_from_directory(UPLOAD_DIR, fn, max_age=86400)
    row = db.session.get(UploadFile, fn)
    if not row:
        abort(404)
    return Response(row.data, mimetype="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ----------------------------------------------------------------------------
# لاگ ان / لاگ آؤٹ / پاس ورڈ
# ----------------------------------------------------------------------------
MAX_FAILS, LOCK_MIN = 5, 10


def rate_key(prefix, ident):
    ip = (request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0]).strip()
    return f"{prefix}:{ip}:{ident}"[:120]


def locked_minutes(key):
    a = db.session.get(LoginAttempt, key)
    if a and a.locked_until and a.locked_until > now():
        return max(1, int((a.locked_until - now()).total_seconds() // 60) + 1)
    return 0


def register_fail(key, limit=MAX_FAILS, minutes=LOCK_MIN):
    a = db.session.get(LoginAttempt, key)
    if not a:
        a = LoginAttempt(key=key, fails=0)
        db.session.add(a)
    if a.locked_until and a.locked_until <= now():
        a.fails, a.locked_until = 0, None
    a.fails = (a.fails or 0) + 1
    a.last = now()
    if a.fails >= limit:
        a.locked_until = now() + timedelta(minutes=minutes)
        a.fails = 0
    db.session.commit()


def clear_fails(key):
    a = db.session.get(LoginAttempt, key)
    if a:
        db.session.delete(a)
        db.session.commit()


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(home_for(g.user))
    if request.method == "POST":
        un = request.form.get("username", "").strip().lower()
        pw = request.form.get("password", "")
        key = rate_key("login", un)
        wait = locked_minutes(key)
        if wait:
            flash(f"بہت زیادہ غلط کوششیں۔ {wait} منٹ بعد دوبارہ کوشش کریں", "err")
            return render_template("login.html", next=request.args.get("next", "")), 429
        u = User.query.filter(func.lower(User.username) == un).first()
        if u and u.active and u.check(pw):
            clear_fails(key)
            session.clear()
            session["uid"] = u.id
            session.permanent = True
            csrf_token()
            nxt = request.form.get("next") or ""
            if u.must_change:
                return redirect(url_for("change_password"))
            if nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(home_for(u))
        register_fail(key)
        flash("یوزر نیم یا پاس ورڈ درست نہیں", "err")
    return render_template("login.html", next=request.args.get("next", ""))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/password", methods=["GET", "POST"])
@role_required()
def change_password():
    if request.method == "POST":
        old, new, new2 = (request.form.get(k, "") for k in ("old", "new", "new2"))
        if not g.user.check(old):
            flash("موجودہ پاس ورڈ غلط ہے", "err")
        elif new == old or new.lower() in ("admin123", "password", "123456", "12345678"):
            flash("نیا پاس ورڈ پرانے یا عام پاس ورڈ جیسا نہیں ہونا چاہیے", "err")
        elif len(new) < 6:
            flash("نیا پاس ورڈ کم از کم 6 حروف کا ہو", "err")
        elif new != new2:
            flash("نئے پاس ورڈ آپس میں نہیں ملتے", "err")
        else:
            g.user.set_password(new)
            g.user.must_change = False
            db.session.commit()
            flash("پاس ورڈ تبدیل ہو گیا", "ok")
            return redirect(home_for(g.user))
    return render_template("password.html")


@app.route("/")
def index():
    if not g.user:
        return redirect(url_for("login"))
    return redirect(home_for(g.user))


# ----------------------------------------------------------------------------
# ڈیش بورڈ
# ----------------------------------------------------------------------------
def day_stats(d, ids):
    out = {}
    for sess in SESSIONS:
        rows = db.session.query(Attendance.status, func.count()).filter(
            Attendance.date == d, Attendance.session == sess,
            Attendance.student_id.in_(ids or [0])).group_by(Attendance.status).all()
        c = dict(rows)
        marked = sum(c.values())
        out[sess] = dict(present=c.get("present", 0) + c.get("late", 0), absent=c.get("absent", 0),
                         leave=c.get("leave", 0), unmarked=max(0, len(ids) - marked))
    return out


@app.route("/dashboard")
@role_required(*STAFF)
def dashboard():
    ids = [x for (x,) in students_q().filter(Student.active.is_(True)).with_entities(Student.id).all()]
    total = len(ids)
    stats = day_stats(today(), ids)
    week = []
    for k in range(6, -1, -1):
        d = today() - timedelta(days=k)
        st = day_stats(d, ids)
        week.append(dict(date=d, morning=st["morning"]["present"], zuhr=st["zuhr"]["present"]))
    data = dict(total=total, stats=stats, week=week,
                cat_count=len(visible_categories()))
    if g.user.role in MANAGE:
        first = today().replace(day=1)
        collected = db.session.query(func.coalesce(func.sum(Payment.amount), 0)).filter(
            Payment.paid_on >= datetime.combine(first, datetime.min.time())).scalar()
        net = db.session.query(func.coalesce(func.sum(Fee.amount - Fee.discount), 0)).scalar()
        paid = db.session.query(func.coalesce(func.sum(Payment.amount), 0)).scalar()
        data.update(collected=collected, outstanding=max(0, net - paid),
                    teachers=User.query.filter_by(role="teacher", active=True).count(),
                    parents=User.query.filter_by(role="parent", active=True).count(),
                    recent=Payment.query.order_by(Payment.paid_on.desc()).limit(6).all())
    return render_template("dashboard.html", **data)


# ----------------------------------------------------------------------------
# کیٹیگریز (حفظ / ناظرہ / وغیرہ)
# ----------------------------------------------------------------------------
@app.route("/categories", methods=["GET", "POST"])
@role_required(*MANAGE)
def categories():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("نام لکھیں", "err")
        else:
            db.session.add(Category(name=name, fee=to_int(request.form.get("fee")),
                                    teacher_id=to_int(request.form.get("teacher_id")) or None))
            db.session.commit()
            flash("کیٹیگری شامل ہو گئی", "ok")
        return redirect(url_for("categories"))
    cats = Category.query.order_by(Category.name).all()
    teachers = User.query.filter_by(role="teacher", active=True).order_by(User.name).all()
    return render_template("categories.html", cats=cats, teachers=teachers)


@app.route("/categories/<int:cid>/edit", methods=["POST"])
@role_required(*MANAGE)
def category_edit(cid):
    c = db.get_or_404(Category, cid)
    c.name = request.form.get("name", c.name).strip() or c.name
    c.fee = to_int(request.form.get("fee"))
    c.teacher_id = to_int(request.form.get("teacher_id")) or None
    db.session.commit()
    flash("محفوظ ہو گیا", "ok")
    return redirect(url_for("categories"))


@app.route("/categories/<int:cid>/delete", methods=["POST"])
@role_required(*MANAGE)
def category_delete(cid):
    c = db.get_or_404(Category, cid)
    if c.students:
        flash("اس کیٹیگری میں طلبہ موجود ہیں، پہلے انہیں منتقل کریں", "err")
    else:
        db.session.delete(c)
        db.session.commit()
        flash("حذف ہو گئی", "ok")
    return redirect(url_for("categories"))


# ----------------------------------------------------------------------------
# طلبہ
# ----------------------------------------------------------------------------
@app.route("/students")
@role_required(*STAFF)
def students():
    q = students_q()
    text = request.args.get("q", "").strip()
    cat = to_int(request.args.get("category"))
    show = request.args.get("show", "active")
    if text:
        like = f"%{text}%"
        q = q.filter(db.or_(Student.name.like(like), Student.father_name.like(like),
                            Student.roll_no.like(like), Student.phone.like(like)))
    if cat:
        q = q.filter(Student.category_id == cat)
    if show == "active":
        q = q.filter(Student.active.is_(True))
    elif show == "inactive":
        q = q.filter(Student.active.is_(False))
    page = max(1, to_int(request.args.get("page"), 1))
    p = q.order_by(Student.roll_no).paginate(page=page, per_page=30, error_out=False)
    return render_template("students.html", p=p, cats=visible_categories(), text=text, cat=cat, show=show)


def _student_form_data(s):
    s.name = request.form.get("name", "").strip()
    s.father_name = request.form.get("father_name", "").strip()
    s.category_id = to_int(request.form.get("category_id")) or None
    s.parent_id = to_int(request.form.get("parent_id")) or None
    s.phone = request.form.get("phone", "").strip()
    s.address = request.form.get("address", "").strip()
    s.notes = request.form.get("notes", "").strip()
    fee_in = request.form.get("monthly_fee", "").strip()
    if fee_in != "":
        s.monthly_fee = to_int(fee_in)
    elif not s.monthly_fee:
        c = db.session.get(Category, s.category_id) if s.category_id else None
        s.monthly_fee = c.fee if c and c.fee else to_int(get_setting("default_fee"))
    s.admission_date = parse_date(request.form.get("admission_date"), today())
    s.active = request.form.get("active", "1") == "1"
    s.discount_pct = max(0, min(100, to_int(request.form.get("discount_pct"))))
    s.para_done = max(0, min(30, to_int(request.form.get("para_done"))))
    s.is_boarder = request.form.get("is_boarder") == "1"
    s.room_id = (to_int(request.form.get("room_id")) or None) if s.is_boarder else None
    roll = request.form.get("roll_no", "").strip()
    if roll:
        s.roll_no = roll
    ph = save_photo(request.files.get("photo"))
    if ph:
        s.photo = ph


@app.route("/students/new", methods=["GET", "POST"])
@role_required(*MANAGE)
def student_new():
    parents = User.query.filter_by(role="parent", active=True).order_by(User.name).all()
    cats = Category.query.order_by(Category.name).all()
    if request.method == "POST":
        s = Student(qr_token=new_token(), roll_no=next_roll())
        _student_form_data(s)
        if not s.name:
            flash("طالب علم کا نام ضروری ہے", "err")
        elif Student.query.filter(Student.roll_no == s.roll_no).first():
            flash("یہ رول نمبر پہلے سے موجود ہے", "err")
        else:
            db.session.add(s)
            db.session.commit()
            flash("طالب علم شامل ہو گیا — QR کارڈ تیار ہے", "ok")
            return redirect(url_for("student_profile", sid=s.id))
    return render_template("student_form.html", s=None, parents=parents, cats=cats, roll=next_roll())


@app.route("/students/<int:sid>/edit", methods=["GET", "POST"])
@role_required(*MANAGE)
def student_edit(sid):
    s = db.get_or_404(Student, sid)
    parents = User.query.filter_by(role="parent", active=True).order_by(User.name).all()
    cats = Category.query.order_by(Category.name).all()
    if request.method == "POST":
        old_roll = s.roll_no
        _student_form_data(s)
        dup = Student.query.filter(Student.roll_no == s.roll_no, Student.id != s.id).first()
        if not s.name:
            flash("نام ضروری ہے", "err")
            db.session.rollback()
        elif dup:
            flash("یہ رول نمبر پہلے سے موجود ہے", "err")
            db.session.rollback()
        else:
            db.session.commit()
            flash("محفوظ ہو گیا", "ok")
            return redirect(url_for("student_profile", sid=s.id))
        s = db.session.get(Student, sid)
    return render_template("student_form.html", s=s, parents=parents, cats=cats, roll=s.roll_no)


@app.route("/students/<int:sid>/regen", methods=["POST"])
@role_required(*MANAGE)
def student_regen(sid):
    s = db.get_or_404(Student, sid)
    s.qr_token = new_token()
    db.session.commit()
    flash("نیا QR بن گیا — پرانا کارڈ اب کام نہیں کرے گا، نیا پرنٹ کریں", "ok")
    return redirect(url_for("student_profile", sid=sid))


@app.route("/students/<int:sid>/toggle", methods=["POST"])
@role_required(*MANAGE)
def student_toggle(sid):
    s = db.get_or_404(Student, sid)
    s.active = not s.active
    db.session.commit()
    flash("طالب علم فعال ہے" if s.active else "طالب علم غیر فعال کر دیا گیا", "ok")
    return redirect(url_for("student_profile", sid=sid))


@app.route("/students/<int:sid>")
@role_required()
def student_profile(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    start = today() - timedelta(days=29)
    recs = (Attendance.query.filter(Attendance.student_id == s.id, Attendance.date >= start)
            .order_by(Attendance.date.desc(), Attendance.session).all())
    counts = {k: 0 for k in STATUS}
    for r in recs:
        counts[r.status] = counts.get(r.status, 0) + 1
    marked = sum(counts.values())
    pct = round((counts["present"] + counts["late"]) * 100 / marked) if marked else 0
    fees = []
    if g.user.role != "teacher":
        fees = Fee.query.filter_by(student_id=s.id).order_by(Fee.period.desc(), Fee.id.desc()).all()
    due = sum(f.balance for f in fees)
    return render_template("student_profile.html", s=s, recs=recs[:40], counts=counts, pct=pct,
                           fees=fees, due=due)


@app.route("/students/<int:sid>/qr.png")
@role_required()
def student_qr_png(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    raw = qr_data_uri(s.qr_token, box=12).split(",", 1)[1]
    r = make_response(base64.b64decode(raw))
    r.headers["Content-Type"] = "image/png"
    r.headers["Content-Disposition"] = f'inline; filename="{s.roll_no}.png"'
    return r


@app.route("/cards")
@role_required(*STAFF)
def cards():
    q = students_q().filter(Student.active.is_(True))
    cat = to_int(request.args.get("category"))
    ids = [to_int(x) for x in request.args.get("ids", "").split(",") if x.strip()]
    if cat:
        q = q.filter(Student.category_id == cat)
    if ids:
        q = q.filter(Student.id.in_(ids))
    items = q.order_by(Student.category_id, Student.roll_no).all() if (cat or ids or request.args.get("all")) else None
    return render_template("cards.html", items=items, cats=visible_categories(), cat=cat)


@app.route("/students/<int:sid>/card")
@role_required()
def student_card(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    return render_template("cards.html", items=[s], cats=[], cat=0, single=True)


# ----------------------------------------------------------------------------
# صارفین (ایڈمن / استاد / والدین)
# ----------------------------------------------------------------------------
def assignable_roles():
    return ["admin", "accountant", "teacher", "parent"] if g.user.role == "superadmin" else ["teacher", "parent"]


def manageable_users():
    q = User.query
    if g.user.role != "superadmin":
        q = q.filter(User.role.in_(["teacher", "parent"]))
    return q


@app.route("/users")
@role_required(*MANAGE)
def users():
    role = request.args.get("role", "")
    text = request.args.get("q", "").strip()
    q = manageable_users()
    if role:
        q = q.filter(User.role == role)
    if text:
        like = f"%{text}%"
        q = q.filter(db.or_(User.name.like(like), User.username.like(like), User.phone.like(like)))
    items = q.order_by(User.role, User.name).all()
    return render_template("users.html", items=items, role=role, text=text)


@app.route("/users/new", methods=["GET", "POST"])
@role_required(*MANAGE)
def user_new():
    if request.method == "POST":
        un = request.form.get("username", "").strip().lower()
        name = request.form.get("name", "").strip()
        role = request.form.get("role")
        pw = request.form.get("password", "")
        if role not in assignable_roles():
            abort(403)
        if not (un and name):
            flash("نام اور یوزر نیم ضروری ہیں", "err")
        elif len(pw) < 6:
            flash("پاس ورڈ کم از کم 6 حروف کا ہو", "err")
        elif User.query.filter(func.lower(User.username) == un).first():
            flash("یہ یوزر نیم پہلے سے موجود ہے", "err")
        else:
            u = User(username=un, name=name, role=role, phone=request.form.get("phone", "").strip())
            u.set_password(pw)
            u.must_change = True  # پہلی بار لاگ ان پر اپنا پاس ورڈ رکھے
            db.session.add(u)
            db.session.commit()
            flash("صارف بن گیا", "ok")
            return redirect(url_for("users"))
    return render_template("user_form.html", u=None, roles=assignable_roles(),
                           pre_role=request.args.get("role", "teacher"))


@app.route("/users/<int:uid>/edit", methods=["GET", "POST"])
@role_required(*MANAGE)
def user_edit(uid):
    u = db.get_or_404(User, uid)
    if g.user.role != "superadmin" and u.role not in ("teacher", "parent"):
        abort(403)
    if request.method == "POST":
        u.name = request.form.get("name", u.name).strip() or u.name
        u.phone = request.form.get("phone", "").strip()
        role = request.form.get("role", u.role)
        if role in assignable_roles() and u.id != g.user.id and u.role != "superadmin":
            u.role = role
        pw = request.form.get("password", "")
        if pw:
            if len(pw) < 6:
                flash("پاس ورڈ کم از کم 6 حروف کا ہو", "err")
                return redirect(url_for("user_edit", uid=uid))
            u.set_password(pw)
            u.must_change = u.id != g.user.id
        if u.id != g.user.id:
            u.active = request.form.get("active", "1") == "1"
        db.session.commit()
        flash("محفوظ ہو گیا", "ok")
        return redirect(url_for("users"))
    return render_template("user_form.html", u=u, roles=assignable_roles(), pre_role=u.role)


# ----------------------------------------------------------------------------
# حاضری — دستی
# ----------------------------------------------------------------------------
@app.route("/attendance/manual", methods=["GET", "POST"])
@role_required(*STAFF)
def attendance_manual():
    cats = visible_categories()
    if request.method == "POST":
        d = parse_date(request.form.get("date"), today())
        sess = request.form.get("session")
        cid = to_int(request.form.get("category"))
        if sess not in SESSIONS:
            abort(400)
        if g.user.role == "teacher" and d != today():
            flash("استاد صرف آج کی حاضری لگا سکتے ہیں", "err")
            return redirect(url_for("attendance_manual"))
        rows = students_q().filter(Student.active.is_(True), Student.category_id == cid).all()
        n = 0
        notes = []
        for s in rows:
            st = request.form.get(f"st_{s.id}")
            if st in STATUS:
                mark_attendance(s, d, sess, st, "manual")
                n += 1
                if st == "absent" and d == today():
                    notes.append(s)
        db.session.commit()
        for s in notes:
            extras2.notify_attendance(s, "absent", sess, "manual")
        flash(f"{n} طلبہ کی حاضری محفوظ ہو گئی", "ok")
        return redirect(url_for("attendance_manual", date=d.isoformat(), session=sess, category=cid))

    d = parse_date(request.args.get("date"), today())
    sess = request.args.get("session") if request.args.get("session") in SESSIONS else current_session()
    cid = to_int(request.args.get("category")) or (cats[0].id if cats else 0)
    rows, existing = [], {}
    if cid:
        rows = students_q().filter(Student.active.is_(True), Student.category_id == cid).order_by(Student.roll_no).all()
        for a in Attendance.query.filter(Attendance.date == d, Attendance.session == sess,
                                         Attendance.student_id.in_([r.id for r in rows] or [0])).all():
            existing[a.student_id] = a
    return render_template("attendance_manual.html", cats=cats, rows=rows, existing=existing,
                           d=d, sess=sess, cid=cid)


# ----------------------------------------------------------------------------
# حاضری — QR اسکین
# ----------------------------------------------------------------------------
@app.route("/attendance/scan")
@role_required(*STAFF)
def attendance_scan():
    recent = (Attendance.query.filter(Attendance.date == today(), Attendance.method == "qr",
                                      Attendance.student_id.in_(
                                          [x for (x,) in students_q().with_entities(Student.id).all()] or [0]))
              .order_by(Attendance.marked_at.desc()).limit(8).all())
    return render_template("attendance_scan.html", recent=recent)


@app.route("/api/scan", methods=["POST"])
@role_required(*STAFF)
def api_scan():
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip().upper()
    sess = data.get("session") if data.get("session") in SESSIONS else current_session()
    if not token:
        return jsonify(ok=False, msg="QR خالی ہے"), 400
    if token.startswith("ST-"):
        import extras
        return extras.scan_staff(token)
    s = Student.query.filter_by(qr_token=token).first()
    if not s:
        return jsonify(ok=False, msg="یہ کارڈ سسٹم میں نہیں ملا"), 404
    if not s.active:
        return jsonify(ok=False, msg="یہ طالب علم غیر فعال ہے", name=s.name), 400
    if not can_see_student(s):
        return jsonify(ok=False, msg="یہ طالب علم آپ کی کلاس کا نہیں", name=s.name), 403
    d = today()
    ex = Attendance.query.filter_by(student_id=s.id, date=d, session=sess).first()
    info = dict(name=s.name, father=s.father_name, roll=s.roll_no,
                category=s.category.name if s.category else "",
                photo=url_for("uploads", fn=s.photo) if s.photo else "",
                session=SESSIONS[sess])
    if ex and ex.status in ("present", "late"):
        return jsonify(ok=True, duplicate=True, msg="حاضری پہلے ہی لگ چکی ہے", time=fmt_tm(ex.marked_at), **info)
    mark_attendance(s, d, sess, "present", "qr")
    db.session.commit()
    extras2.notify_attendance(s, "present", sess, "qr")
    return jsonify(ok=True, duplicate=False, msg="حاضری لگ گئی", time=fmt_tm(now()), **info)


# ----------------------------------------------------------------------------
# حاضری رپورٹ
# ----------------------------------------------------------------------------
@app.route("/attendance/report")
@role_required(*STAFF)
def attendance_report():
    t = today()
    d1 = parse_date(request.args.get("from"), t.replace(day=1))
    d2 = parse_date(request.args.get("to"), t)
    cid = to_int(request.args.get("category"))
    sess = request.args.get("session", "")
    sq = students_q().filter(Student.active.is_(True))
    if cid:
        sq = sq.filter(Student.category_id == cid)
    studs = sq.order_by(Student.roll_no).all()
    ids = [s.id for s in studs] or [0]
    aq = Attendance.query.filter(Attendance.date >= d1, Attendance.date <= d2, Attendance.student_id.in_(ids))
    if sess in SESSIONS:
        aq = aq.filter(Attendance.session == sess)
    recs = aq.all()
    summary = {s.id: {k: 0 for k in STATUS} for s in studs}
    for r in recs:
        summary[r.student_id][r.status] += 1
    rows = []
    for s in studs:
        c = summary[s.id]
        tot = sum(c.values())
        pct = round((c["present"] + c["late"]) * 100 / tot) if tot else None
        rows.append((s, c, tot, pct))
    absent = sorted([r for r in recs if r.status == "absent"], key=lambda r: (r.date, r.student.name), reverse=True)[:300]
    return render_template("attendance_report.html", rows=rows, absent=absent, d1=d1, d2=d2,
                           cid=cid, sess=sess, cats=visible_categories())


# ----------------------------------------------------------------------------
# فیس
# ----------------------------------------------------------------------------
@app.route("/fees")
@role_required(*FIN)
def fees():
    period = request.args.get("period", today().strftime("%Y-%m"))
    cid = to_int(request.args.get("category"))
    status = request.args.get("status", "")
    text = request.args.get("q", "").strip()
    q = Fee.query.join(Student)
    if period != "all":
        q = q.filter(Fee.period == period)
    if cid:
        q = q.filter(Student.category_id == cid)
    if text:
        like = f"%{text}%"
        q = q.filter(db.or_(Student.name.like(like), Student.father_name.like(like), Student.roll_no.like(like)))
    items = q.order_by(Student.roll_no, Fee.id).all()
    if status in ("paid", "partial", "unpaid"):
        items = [f for f in items if f.status == status]
    elif status == "due":
        items = [f for f in items if f.balance > 0]
    tot = dict(net=sum(f.net for f in items), paid=sum(f.paid for f in items),
               balance=sum(f.balance for f in items))
    return render_template("fees.html", items=items[:400], more=len(items) > 400, tot=tot, period=period,
                           cid=cid, status=status, text=text, cats=Category.query.order_by(Category.name).all(),
                           periods=period_options())


@app.route("/fees/generate", methods=["POST"])
@role_required(*FIN)
def fees_generate():
    period = request.form.get("period", "")
    title = request.form.get("title", "").strip() or "ماہانہ فیس"
    cid = to_int(request.form.get("category"))
    if not re.fullmatch(r"\d{4}-\d{2}", period):
        flash("مہینہ منتخب کریں", "err")
        return redirect(url_for("fees"))
    q = Student.query.filter(Student.active.is_(True))
    if cid:
        q = q.filter(Student.category_id == cid)
    created = 0
    y, m = int(period[:4]), int(period[5:])
    for s in q.all():
        amt = s.monthly_fee or 0
        if amt <= 0:
            continue
        if Fee.query.filter_by(student_id=s.id, period=period, title=title).first():
            continue
        pct = discount_pct(s)
        db.session.add(Fee(student_id=s.id, title=title, period=period, amount=amt,
                           discount=amt * pct // 100, due_date=date(y, m, min(10, 28))))
        created += 1
    db.session.commit()
    flash(f"{created} طلبہ کے لیے {period_label(period)} کی فیس بن گئی", "ok")
    return redirect(url_for("fees", period=period))


@app.route("/fees/new", methods=["GET", "POST"])
@role_required(*FIN)
def fee_new():
    studs = Student.query.filter(Student.active.is_(True)).order_by(Student.roll_no).all()
    if request.method == "POST":
        sid = to_int(request.form.get("student_id"))
        s = db.session.get(Student, sid)
        amt = to_int(request.form.get("amount"))
        if not s or amt <= 0:
            flash("طالب علم اور رقم درست لکھیں", "err")
        else:
            f = Fee(student_id=s.id, title=request.form.get("title", "").strip() or "دیگر فیس",
                    period=request.form.get("period", ""), amount=amt,
                    discount=to_int(request.form.get("discount")),
                    due_date=parse_date(request.form.get("due_date")))
            db.session.add(f)
            db.session.commit()
            flash("فیس واؤچر بن گیا", "ok")
            return redirect(url_for("fee_detail", fid=f.id))
    return render_template("fee_form.html", studs=studs, periods=period_options(),
                           sid=to_int(request.args.get("student_id")))


@app.route("/fees/<int:fid>")
@role_required(*FIN)
def fee_detail(fid):
    f = db.get_or_404(Fee, fid)
    return render_template("fee_detail.html", f=f)


@app.route("/fees/<int:fid>/edit", methods=["POST"])
@role_required(*FIN)
def fee_edit(fid):
    f = db.get_or_404(Fee, fid)
    f.amount = to_int(request.form.get("amount"), f.amount)
    f.discount = to_int(request.form.get("discount"))
    f.title = request.form.get("title", f.title).strip() or f.title
    db.session.commit()
    flash("فیس اپڈیٹ ہو گئی", "ok")
    return redirect(url_for("fee_detail", fid=fid))


@app.route("/fees/<int:fid>/delete", methods=["POST"])
@role_required(*FIN)
def fee_delete(fid):
    f = db.get_or_404(Fee, fid)
    if f.payments:
        flash("جس فیس پر ادائیگی ہو چکی ہو وہ حذف نہیں ہو سکتی", "err")
        return redirect(url_for("fee_detail", fid=fid))
    db.session.delete(f)
    db.session.commit()
    flash("فیس حذف ہو گئی", "ok")
    return redirect(url_for("fees"))


@app.route("/fees/<int:fid>/pay", methods=["POST"])
@role_required(*FIN)
def fee_pay(fid):
    f = db.get_or_404(Fee, fid)
    amt = to_int(request.form.get("amount"))
    if amt <= 0:
        flash("رقم درست لکھیں", "err")
    elif amt > f.balance:
        flash(f"رقم بقایا ({f.balance:,}) سے زیادہ نہیں ہو سکتی", "err")
    else:
        p = Payment(fee_id=f.id, amount=amt, received_by=g.user.id, note=request.form.get("note", "").strip())
        db.session.add(p)
        db.session.flush()
        p.receipt_no = f"R{now():%y%m}-{p.id:05d}"
        db.session.commit()
        flash("ادائیگی درج ہو گئی", "ok")
        return redirect(url_for("receipt", pid=p.id))
    return redirect(url_for("fee_detail", fid=fid))


@app.route("/payments/<int:pid>/receipt")
@role_required()
def receipt(pid):
    p = db.get_or_404(Payment, pid)
    if g.user.role == "teacher":
        abort(403)
    if g.user.role == "parent" and p.fee.student.parent_id != g.user.id:
        abort(403)
    return render_template("receipt.html", p=p, f=p.fee, s=p.fee.student)


# ----------------------------------------------------------------------------
# والدین
# ----------------------------------------------------------------------------
@app.route("/parent")
@role_required("parent")
def parent_home():
    kids = Student.query.filter_by(parent_id=g.user.id, active=True).order_by(Student.name).all()
    info = []
    start = today() - timedelta(days=29)
    for s in kids:
        recs = Attendance.query.filter(Attendance.student_id == s.id, Attendance.date >= start).all()
        marked = len(recs)
        pres = sum(1 for r in recs if r.status in ("present", "late"))
        today_rec = {r.session: r.status for r in recs if r.date == today()}
        due = sum(f.balance for f in s.fees)
        info.append(dict(s=s, pct=round(pres * 100 / marked) if marked else 0, marked=marked,
                         today=today_rec, due=due))
    return render_template("parent_home.html", info=info)


# ----------------------------------------------------------------------------
# سیٹنگز
# ----------------------------------------------------------------------------
@app.route("/settings", methods=["GET", "POST"])
@role_required("superadmin")
def settings():
    if request.method == "POST":
        for k in DEFAULT_SETTINGS:
            v = request.form.get(k, "").strip()
            if k in SECRET_SETTINGS and not v:
                continue  # خالی = پرانی key برقرار
            set_setting(k, v)
        if request.form.get("clear_ai_key"):
            set_setting("ai_key", "")
        db.session.commit()
        flash("سیٹنگز محفوظ ہو گئیں", "ok")
        return redirect(url_for("settings"))
    return render_template("settings.html", has_ai_key=bool(get_setting("ai_key")), has_wa_token=bool(get_setting("wa_token")))


# ----------------------------------------------------------------------------
# ڈیٹا بیس تیاری
# ----------------------------------------------------------------------------
def ensure_columns():
    """پرانے ڈیٹا بیس میں نئے کالم خود بخود شامل کرتا ہے"""
    from sqlalchemy import inspect, text
    insp = inspect(db.engine)
    cols = {c["name"] for c in insp.get_columns("student")}
    want = {"discount_pct": "INTEGER DEFAULT 0", "para_done": "INTEGER DEFAULT 0",
            "is_boarder": "BOOLEAN DEFAULT FALSE", "room_id": "INTEGER"}
    for name, ddl in want.items():
        if name not in cols:
            db.session.execute(text(f"ALTER TABLE student ADD COLUMN {name} {ddl}"))
    ucols = {c["name"] for c in insp.get_columns("user")}
    if "must_change" not in ucols:
        db.session.execute(text('ALTER TABLE "user" ADD COLUMN must_change BOOLEAN DEFAULT FALSE'))
    db.session.commit()


def init_db():
    db.create_all()
    ensure_columns()
    if not User.query.filter_by(role="superadmin").first():
        pw = os.environ.get("INITIAL_ADMIN_PASSWORD", "admin123")
        u = User(username="superadmin", name="سپر ایڈمن", role="superadmin")
        u.set_password(pw)
        u.must_change = pw == "admin123"  # ڈیفالٹ پاس ورڈ ہو تو پہلے لاگ ان پر بدلوانا لازمی
        db.session.add(u)
        db.session.commit()
        print(f"[سیٹ اپ] سپر ایڈمن بنا دیا گیا → یوزر: superadmin  پاس ورڈ: {pw}  (لاگ ان کے بعد بدل لیں)")


if __name__ == "__main__":  # python app.py چلانے پر extras کو یہی ماڈیول ملے
    sys.modules["app"] = sys.modules["__main__"]
import extras  # noqa: E402,F401  (نئے ماڈیولز: سبق، امتحان، اسٹاف، اکاؤنٹس، AI وغیرہ)
import extras2  # noqa: E402,F401  (فیز 3: نوٹیفکیشن، داخلہ، سرٹیفکیٹ، لائبریری، کتب، بیک اپ شیڈولر)

with app.app_context():
    init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("DEBUG") == "1")
