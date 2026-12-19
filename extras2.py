"""
فیز 3: نوٹیفکیشن (ان-ایپ + اختیاری WhatsApp Cloud API)، خودکار فیس ریمائنڈر، خودکار بیک اپ،
آن لائن داخلہ فارم، سرٹیفکیٹ، لائبریری، سٹور/میٹر، کتب وار پیش رفت، پاس ورڈ ری سیٹ۔
"""
import os
import re
import json
import time
import secrets
import shutil
import sqlite3
import subprocess
import threading
import urllib.request
import urllib.error
from datetime import datetime, date, timedelta

from flask import (render_template, request, redirect, url_for, flash, abort, jsonify, g,
                   send_from_directory)
from sqlalchemy import func, UniqueConstraint
from sqlalchemy.exc import IntegrityError

from app import (app, db, User, Category, Student, Attendance, Fee, Payment, role_required,
                 STAFF, MANAGE, FIN, SESSIONS, STATUS, students_q, can_see_student, visible_categories,
                 to_int, parse_date, today, now, wa_link, get_setting, set_setting, period_label,
                 save_photo, new_token, next_roll, INSTANCE_DIR, locked_minutes, register_fail,
                 clear_fails, rate_key, home_for)

BACKUP_DIR = os.environ.get("BACKUP_DIR") or os.path.join(INSTANCE_DIR, "backups")
try:
    os.makedirs(BACKUP_DIR, exist_ok=True)
except OSError:
    BACKUP_DIR = "/tmp/madrasa/backups"
    os.makedirs(BACKUP_DIR, exist_ok=True)


# =============================================================================
# ماڈلز
# =============================================================================
class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.String(500), default="")
    link = db.Column(db.String(200), default="")
    created = db.Column(db.DateTime, default=now, index=True)
    read = db.Column(db.Boolean, default=False, index=True)


class ReminderRun(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    day = db.Column(db.Date, nullable=False)
    kind = db.Column(db.String(20), default="fee")
    sent = db.Column(db.Integer, default=0)
    __table_args__ = (UniqueConstraint("day", "kind", name="uq_reminder_run"),)


class Admission(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    father_name = db.Column(db.String(120), default="")
    phone = db.Column(db.String(30), default="")
    address = db.Column(db.String(255), default="")
    dob = db.Column(db.String(20), default="")
    wanted = db.Column(db.String(120), default="")
    notes = db.Column(db.String(500), default="")
    photo = db.Column(db.String(120), default="")
    status = db.Column(db.String(10), default="pending")  # pending|accepted|rejected
    created = db.Column(db.DateTime, default=now)
    student_id = db.Column(db.Integer, nullable=True)


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    author = db.Column(db.String(120), default="")
    shelf = db.Column(db.String(40), default="")
    copies = db.Column(db.Integer, default=1)


class BookIssue(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(db.Integer, db.ForeignKey("book.id"), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    issued = db.Column(db.Date, default=today)
    due = db.Column(db.Date, nullable=False)
    returned = db.Column(db.Date, nullable=True)
    book = db.relationship("Book", backref="issues")
    student = db.relationship("Student")


class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    unit = db.Column(db.String(30), default="عدد")
    qty = db.Column(db.Integer, default=0)
    min_qty = db.Column(db.Integer, default=0)


class StockMove(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("item.id"), nullable=False, index=True)
    delta = db.Column(db.Integer, nullable=False)
    note = db.Column(db.String(200), default="")
    date = db.Column(db.Date, default=today)
    by_name = db.Column(db.String(120), default="")
    item = db.relationship("Item", backref="moves")


class MeterReading(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)  # electric|gas|water
    date = db.Column(db.Date, default=today)
    reading = db.Column(db.Float, nullable=False)
    bill = db.Column(db.Integer, default=0)


class Kitab(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=True)
    total_units = db.Column(db.Integer, default=100)
    unit_name = db.Column(db.String(30), default="صفحات")
    category = db.relationship("Category")


class KitabProgress(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    kitab_id = db.Column(db.Integer, db.ForeignKey("kitab.id"), nullable=False, index=True)
    done = db.Column(db.Integer, default=0)
    updated = db.Column(db.DateTime, default=now)
    kitab = db.relationship("Kitab")
    __table_args__ = (UniqueConstraint("student_id", "kitab_id", name="uq_kitab_prog"),)


METER_KINDS = {"electric": "بجلی", "gas": "گیس", "water": "پانی"}


# =============================================================================
# نوٹیفکیشن + WhatsApp Cloud API (اختیاری)
# =============================================================================
def wa_conf():
    return (get_setting("wa_token") or os.environ.get("WA_TOKEN", ""),
            get_setting("wa_phone_id") or os.environ.get("WA_PHONE_ID", ""))


def wa_ready():
    tok, pid = wa_conf()
    return bool(tok and pid)


def _wa_number(phone):
    p = re.sub(r"\D", "", phone or "")
    if p.startswith("0"):
        p = "92" + p[1:]
    return p if len(p) >= 11 else ""


def _wa_post(token, pid, number, text):
    try:
        body = {"messaging_product": "whatsapp", "to": number, "type": "text", "text": {"body": text[:900]}}
        req = urllib.request.Request(f"https://graph.facebook.com/v20.0/{pid}/messages", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        return True
    except Exception:  # noqa: BLE001
        return False


def send_wa(phone, text):
    """بیک گراؤنڈ میں بھیجتا ہے؛ کبھی ریکوئسٹ نہیں روکتا۔ نوٹ: غیر ٹیمپلیٹ پیغام صرف 24 گھنٹے کی ونڈو میں پہنچتا ہے"""
    tok, pid = wa_conf()
    num = _wa_number(phone)
    if not (tok and pid and num):
        return False
    if app.config.get("SYNC_NOTIFY"):
        return _wa_post(tok, pid, num, text)
    threading.Thread(target=_wa_post, args=(tok, pid, num, text), daemon=True).start()
    return True


def notify_user(user_id, title, body="", link=""):
    db.session.add(Notification(user_id=user_id, title=title[:200], body=body[:500], link=link[:200]))


def notify_parent(student, title, body="", link="", wa=False):
    """والدین کے ان-ایپ ان باکس میں؛ اور wa=True اور API لگی ہو تو WhatsApp بھی"""
    try:
        if student.parent_id:
            notify_user(student.parent_id, title, body, link)
            db.session.commit()
        if wa and wa_ready():
            phone = (student.parent.phone if student.parent and student.parent.phone else student.phone)
            send_wa(phone, f"{get_setting('madrasa_name')}\n{title}\n{body}")
    except Exception:  # noqa: BLE001
        db.session.rollback()


def notify_attendance(s, status, sess, method):
    try:
        if status == "present" and method == "qr" and get_setting("notify_scan") == "1":
            notify_parent(s, f"{s.name} مدرسے پہنچ گیا", f"{SESSIONS[sess]} کی حاضری {now():%H:%M} پر لگی", wa=True)
        elif status == "absent" and get_setting("notify_absent") == "1":
            notify_parent(s, f"{s.name} آج غیر حاضر ہے", f"{SESSIONS[sess]} کی حاضری میں غیر حاضر۔ خیریت کی اطلاع دیں۔", wa=True)
    except Exception:  # noqa: BLE001
        pass


def notify_notice(title, audience):
    roles = {"all": ("parent", "teacher"), "parents": ("parent",), "staff": ("teacher",)}.get(audience, ())
    for u in User.query.filter(User.role.in_(roles), User.active.is_(True)).all():
        notify_user(u.id, "نیا اعلان: " + title, "", "/notices")
    db.session.commit()


def unread_count():
    if not g.get("user"):
        return 0
    return Notification.query.filter_by(user_id=g.user.id, read=False).count()


@app.route("/inbox", methods=["GET", "POST"])
@role_required()
def inbox():
    if request.method == "POST":
        Notification.query.filter_by(user_id=g.user.id, read=False).update({"read": True})
        db.session.commit()
        return redirect(url_for("inbox"))
    items = Notification.query.filter_by(user_id=g.user.id).order_by(Notification.id.desc()).limit(80).all()
    unread = {n.id for n in items if not n.read}
    return render_template("inbox.html", items=items, unread=unread)


# ---- فیس ریمائنڈر ----------------------------------------------------------
def dues_by_student():
    out = {}
    for f in Fee.query.join(Student).filter(Student.active.is_(True)).all():
        if f.balance > 0:
            out.setdefault(f.student_id, [0, f.student])[0] += f.balance
    return sorted(((v[1], v[0]) for v in out.values()), key=lambda x: -x[1])


def run_fee_reminders(d=None, kind="fee", force=False):
    d = d or today()
    if not force and ReminderRun.query.filter_by(day=d, kind=kind).first():
        return 0
    n = 0
    for st, due in dues_by_student():
        txt = f"{st.name} کی فیس کے {due:,} روپے بقایا ہیں۔ براہِ کرم ادائیگی فرما دیں۔"
        if st.parent_id:
            notify_user(st.parent_id, "فیس کی یاد دہانی", txt, "/parent")
        if wa_ready():
            phone = (st.parent.phone if st.parent and st.parent.phone else st.phone)
            send_wa(phone, f"{get_setting('madrasa_name')}\n{txt}")
        n += 1
    if not force:
        try:
            db.session.add(ReminderRun(day=d, kind=kind, sent=n))
        except IntegrityError:
            db.session.rollback()
    db.session.commit()
    return n


@app.route("/reminders", methods=["GET", "POST"])
@role_required(*FIN)
def reminders():
    if request.method == "POST":
        n = run_fee_reminders(force=True)
        flash(f"{n} خاندانوں کو یاد دہانی بھیج دی گئی (والدین کے ان باکس میں" + (" اور WhatsApp پر)" if wa_ready() else "؛ WhatsApp API لگی نہیں)"), "ok")
        return redirect(url_for("reminders"))
    rows = dues_by_student()
    last = ReminderRun.query.filter_by(kind="fee").order_by(ReminderRun.day.desc()).first()
    return render_template("reminders.html", rows=rows, last=last, wa_on=wa_ready(),
                           days=get_setting("reminder_days"))


# =============================================================================
# خودکار بیک اپ + شیڈولر
# =============================================================================
def backup_files():
    try:
        names = [n for n in os.listdir(BACKUP_DIR) if n.startswith("madrasa-")]
    except OSError:
        return []
    out = []
    for n in sorted(names, reverse=True):
        p = os.path.join(BACKUP_DIR, n)
        out.append(dict(name=n, size=os.path.getsize(p) // 1024, at=datetime.fromtimestamp(os.path.getmtime(p))))
    return out


def prune_backups():
    keep = max(3, to_int(get_setting("backup_keep"), 14))
    for f in backup_files()[keep:]:
        try:
            os.remove(os.path.join(BACKUP_DIR, f["name"]))
        except OSError:
            pass


def backup_now():
    """SQLite: فائل کاپی (sqlite backup API)۔ PostgreSQL: pg_dump موجود ہو تو"""
    stamp = now().strftime("%Y%m%d-%H%M")
    url = db.engine.url
    if url.drivername.startswith("sqlite"):
        dst = os.path.join(BACKUP_DIR, f"madrasa-{stamp}.db")
        a, b = sqlite3.connect(url.database), sqlite3.connect(dst)
        try:
            a.backup(b)
        finally:
            b.close()
            a.close()
    elif shutil.which("pg_dump"):
        dst = os.path.join(BACKUP_DIR, f"madrasa-{stamp}.sql")
        try:
            subprocess.run(["pg_dump", "--no-owner", "-f", dst, db.engine.url.render_as_string(hide_password=False).replace("+psycopg2", "")],
                           check=True, timeout=300, capture_output=True)
        except Exception:  # noqa: BLE001
            if os.path.exists(dst):
                os.remove(dst)
            return None
    else:
        return None
    prune_backups()
    return dst


def _has_backup_today():
    tag = "madrasa-" + now().strftime("%Y%m%d")
    return any(f["name"].startswith(tag) for f in backup_files())


def scheduler_tick():
    """روزانہ: رات 2 بجے کے بعد بیک اپ؛ صبح 9 بجے کے بعد مقررہ تاریخوں پر فیس ریمائنڈر"""
    n = now()
    if n.hour >= 2 and not _has_backup_today():
        backup_now()
    days = {to_int(x) for x in (get_setting("reminder_days") or "").split(",") if x.strip()}
    if n.hour >= 9 and n.day in days:
        run_fee_reminders(today(), "fee")


def _loop():
    time.sleep(45)
    while True:
        try:
            with app.app_context():
                scheduler_tick()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(900)


if not os.environ.get("NO_SCHEDULER"):
    threading.Thread(target=_loop, daemon=True, name="madrasa-scheduler").start()


@app.route("/backup/now", methods=["POST"])
@role_required("superadmin")
def backup_make():
    p = backup_now()
    flash("بیک اپ بن گیا" if p else "بیک اپ نہیں بن سکا (PostgreSQL میں pg_dump درکار ہے؛ ہوسٹ کا اپنا بیک اپ استعمال کریں)", "ok" if p else "err")
    return redirect(url_for("backup"))


@app.route("/backup/file/<name>")
@role_required("superadmin")
def backup_file(name):
    if not re.fullmatch(r"madrasa-\d{8}-\d{4}\.(db|sql)", name):
        abort(404)
    return send_from_directory(BACKUP_DIR, name, as_attachment=True)


# =============================================================================
# آن لائن داخلہ فارم (عوامی)
# =============================================================================
@app.route("/admission", methods=["GET", "POST"])
def admission():
    from app import csrf_token
    csrf_token()
    if get_setting("admission_open") != "1":
        return render_template("admission.html", closed=True, done=False, cats=[])
    cats = Category.query.order_by(Category.name).all()
    if request.method == "POST":
        key = rate_key("adm", "form")
        if request.form.get("website"):  # honeypot
            return render_template("admission.html", closed=False, done=True, cats=cats)
        wait = locked_minutes(key)
        name, phone = request.form.get("name", "").strip(), request.form.get("phone", "").strip()
        if wait:
            flash(f"بہت زیادہ فارم بھیجے گئے، {wait} منٹ بعد کوشش کریں", "err")
        elif not name or len(re.sub(r"\D", "", phone)) < 10:
            flash("نام اور درست فون نمبر ضروری ہیں", "err")
        else:
            photo = ""
            try:
                photo = save_photo(request.files.get("photo")) or ""
            except Exception:  # noqa: BLE001
                photo = ""
            db.session.add(Admission(name=name[:120], father_name=request.form.get("father_name", "").strip()[:120], phone=phone[:30],
                                     address=request.form.get("address", "").strip()[:255], dob=request.form.get("dob", "")[:20],
                                     wanted=request.form.get("wanted", "").strip()[:120], notes=request.form.get("notes", "").strip()[:500],
                                     photo=photo))
            db.session.commit()
            register_fail(key, limit=5, minutes=60)  # فی گھنٹہ 5 فارم
            return render_template("admission.html", closed=False, done=True, cats=cats)
    return render_template("admission.html", closed=False, done=False, cats=cats)


@app.route("/admissions")
@role_required(*MANAGE)
def admissions():
    st = request.args.get("status", "pending")
    q = Admission.query
    if st in ("pending", "accepted", "rejected"):
        q = q.filter_by(status=st)
    return render_template("admissions.html", items=q.order_by(Admission.id.desc()).limit(200).all(), st=st,
                           cats=Category.query.order_by(Category.name).all())


def _temp_password():
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))


@app.route("/admissions/<int:aid>/<action>", methods=["POST"])
@role_required(*MANAGE)
def admission_decide(aid, action):
    a = db.get_or_404(Admission, aid)
    if action == "delete":
        db.session.delete(a)
        db.session.commit()
        return redirect(url_for("admissions"))
    if a.status != "pending" or action not in ("accept", "reject"):
        abort(400)
    if action == "reject":
        a.status = "rejected"
        db.session.commit()
        flash("فارم مسترد", "ok")
        return redirect(url_for("admissions"))
    cat = db.session.get(Category, to_int(request.form.get("category_id")))
    fee = (cat.fee if cat and cat.fee else to_int(get_setting("default_fee")))
    parent, msg = None, ""
    if request.form.get("make_parent") == "1":
        un = re.sub(r"\D", "", a.phone)
        parent = User.query.filter(func.lower(User.username) == un).first()
        if parent and parent.role != "parent":
            parent = None
        if not parent and un:
            pw = _temp_password()
            parent = User(username=un, name=(a.father_name or a.name + " کے والد")[:120], role="parent", phone=a.phone, must_change=True)
            parent.set_password(pw)
            db.session.add(parent)
            db.session.flush()
            msg = f" | والدین لاگ ان — یوزر: {un} پاس ورڈ: {pw}"
    s = Student(roll_no=next_roll(), name=a.name, father_name=a.father_name, category_id=cat.id if cat else None,
                parent_id=parent.id if parent else None, phone=a.phone, address=a.address, monthly_fee=fee,
                qr_token=new_token(), photo=a.photo or "")
    db.session.add(s)
    db.session.flush()
    a.status, a.student_id = "accepted", s.id
    db.session.commit()
    flash(f"داخلہ منظور — رول {s.roll_no}{msg}", "ok")
    return redirect(url_for("student_profile", sid=s.id))


# =============================================================================
# سرٹیفکیٹ
# =============================================================================
CERT_KINDS = {
    "hifz": ("سندِ تکمیلِ حفظِ قرآنِ مجید", "{name} ولد {father} نے اللہ تعالیٰ کے فضل و کرم سے قرآنِ مجید حفظ مکمل کر لیا۔ اللہ تعالیٰ اسے قبول فرمائے اور عمل کی توفیق عطا فرمائے۔"),
    "para": ("سندِ تکمیلِ پارہ جات", "{name} ولد {father} نے {para} پارے کامیابی کے ساتھ مکمل کیے۔"),
    "merit": ("سندِ امتیاز", "{name} ولد {father} نے امتحان میں شاندار کارکردگی دکھائی۔ اس پر یہ سند پیش کی جاتی ہے۔"),
    "attendance": ("سندِ حاضری", "{name} ولد {father} کی حاضری مثالی رہی۔"),
    "custom": ("سند", "{name} ولد {father}"),
}


@app.route("/students/<int:sid>/certificate")
@role_required(*STAFF)
def certificate(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    kind = request.args.get("kind") if request.args.get("kind") in CERT_KINDS else "hifz"
    title, body = CERT_KINDS[kind]
    title = request.args.get("title") or title
    body = request.args.get("text") or body
    body = body.format(name=s.name, father=s.father_name or "—", para=s.para_done)
    d = parse_date(request.args.get("date"), today())
    return render_template("certificate.html", s=s, kind=kind, title=title, body=body, d=d, kinds=CERT_KINDS)


# =============================================================================
# لائبریری
# =============================================================================
def open_count(book_id):
    return BookIssue.query.filter_by(book_id=book_id, returned=None).count()


@app.route("/library", methods=["GET", "POST"])
@role_required(*STAFF)
def library():
    if request.method == "POST":
        form = request.form.get("form")
        if form == "book" and g.user.role in MANAGE and request.form.get("title", "").strip():
            db.session.add(Book(title=request.form.get("title").strip()[:200], author=request.form.get("author", "").strip()[:120],
                                shelf=request.form.get("shelf", "").strip()[:40], copies=max(1, to_int(request.form.get("copies"), 1))))
            db.session.commit()
            flash("کتاب شامل ہو گئی", "ok")
        elif form == "issue":
            b = db.session.get(Book, to_int(request.form.get("book_id")))
            s = db.session.get(Student, to_int(request.form.get("student_id")))
            if not b or not s or not can_see_student(s):
                flash("کتاب اور طالب علم منتخب کریں", "err")
            elif open_count(b.id) >= b.copies:
                flash("اس کتاب کی کوئی کاپی دستیاب نہیں", "err")
            else:
                db.session.add(BookIssue(book_id=b.id, student_id=s.id, due=today() + timedelta(days=max(1, to_int(request.form.get("days"), 14)))))
                db.session.commit()
                flash("کتاب جاری ہو گئی", "ok")
        return redirect(url_for("library"))
    books = Book.query.order_by(Book.title).all()
    avail = {b.id: b.copies - open_count(b.id) for b in books}
    ids = [x for (x,) in students_q().filter(Student.active.is_(True)).with_entities(Student.id).all()]
    issues = BookIssue.query.filter(BookIssue.returned.is_(None), BookIssue.student_id.in_(ids or [0])).order_by(BookIssue.due).all()
    studs = students_q().filter(Student.active.is_(True)).order_by(Student.name).all()
    return render_template("library.html", books=books, avail=avail, issues=issues, studs=studs)


@app.route("/library/return/<int:iid>", methods=["POST"])
@role_required(*STAFF)
def library_return(iid):
    i = db.get_or_404(BookIssue, iid)
    if not can_see_student(i.student):
        abort(403)
    i.returned = today()
    db.session.commit()
    flash("کتاب واپس ہو گئی", "ok")
    return redirect(url_for("library"))


@app.route("/library/book/<int:bid>/delete", methods=["POST"])
@role_required(*MANAGE)
def book_delete(bid):
    b = db.get_or_404(Book, bid)
    if open_count(bid):
        flash("اس کتاب کی کاپیاں جاری ہیں", "err")
    else:
        BookIssue.query.filter_by(book_id=bid).delete()
        db.session.delete(b)
        db.session.commit()
    return redirect(url_for("library"))


# =============================================================================
# سٹور اور میٹر
# =============================================================================
@app.route("/inventory", methods=["GET", "POST"])
@role_required(*MANAGE)
def inventory():
    if request.method == "POST":
        form = request.form.get("form")
        if form == "item" and request.form.get("name", "").strip():
            db.session.add(Item(name=request.form.get("name").strip()[:120], unit=request.form.get("unit", "عدد").strip()[:30] or "عدد",
                                qty=max(0, to_int(request.form.get("qty"))), min_qty=max(0, to_int(request.form.get("min_qty")))))
            db.session.commit()
            flash("آئٹم شامل ہو گیا", "ok")
        elif form == "move":
            it = db.session.get(Item, to_int(request.form.get("item_id")))
            amt = to_int(request.form.get("amount"))
            delta = amt if request.form.get("dir") == "in" else -amt
            if not it or amt <= 0:
                flash("آئٹم اور مقدار درست لکھیں", "err")
            elif it.qty + delta < 0:
                flash(f"اسٹاک کم ہے (موجود: {it.qty})", "err")
            else:
                it.qty += delta
                db.session.add(StockMove(item_id=it.id, delta=delta, note=request.form.get("note", "").strip()[:200], by_name=g.user.name))
                db.session.commit()
                flash("اسٹاک اپڈیٹ ہو گیا", "ok")
        elif form == "meter":
            kind = request.form.get("kind")
            try:
                val = float(request.form.get("reading", ""))
            except ValueError:
                val = None
            if kind in METER_KINDS and val is not None and val >= 0:
                db.session.add(MeterReading(kind=kind, reading=val, date=parse_date(request.form.get("date"), today()),
                                            bill=max(0, to_int(request.form.get("bill")))))
                db.session.commit()
                flash("ریڈنگ درج ہو گئی", "ok")
            else:
                flash("ریڈنگ درست لکھیں", "err")
        return redirect(url_for("inventory"))
    items = Item.query.order_by(Item.name).all()
    moves = StockMove.query.order_by(StockMove.id.desc()).limit(25).all()
    rd = MeterReading.query.order_by(MeterReading.date.desc(), MeterReading.id.desc()).limit(40).all()
    allr = MeterReading.query.order_by(MeterReading.date, MeterReading.id).all()
    prev, usage = {}, {}
    for r in allr:
        usage[r.id] = (r.reading - prev[r.kind]) if r.kind in prev else None
        prev[r.kind] = r.reading
    return render_template("inventory.html", items=items, moves=moves, readings=rd, usage=usage, METER_KINDS=METER_KINDS)


# =============================================================================
# کتب وار پیش رفت (درسِ نظامی)
# =============================================================================
@app.route("/kitabs", methods=["GET", "POST"])
@role_required(*STAFF)
def kitabs():
    if request.method == "POST":
        if g.user.role not in MANAGE:
            abort(403)
        name = request.form.get("name", "").strip()
        if name:
            db.session.add(Kitab(name=name[:150], category_id=to_int(request.form.get("category_id")) or None,
                                 total_units=max(1, to_int(request.form.get("total_units"), 100)),
                                 unit_name=request.form.get("unit_name", "صفحات").strip()[:30] or "صفحات"))
            db.session.commit()
            flash("کتاب شامل ہو گئی", "ok")
        return redirect(url_for("kitabs"))
    return render_template("kitabs.html", items=Kitab.query.order_by(Kitab.name).all(), cats=Category.query.order_by(Category.name).all())


@app.route("/kitabs/<int:kid>/delete", methods=["POST"])
@role_required(*MANAGE)
def kitab_delete(kid):
    k = db.get_or_404(Kitab, kid)
    KitabProgress.query.filter_by(kitab_id=kid).delete()
    db.session.delete(k)
    db.session.commit()
    return redirect(url_for("kitabs"))


@app.route("/kitabs/<int:kid>/progress", methods=["GET", "POST"])
@role_required(*STAFF)
def kitab_progress_page(kid):
    k = db.get_or_404(Kitab, kid)
    q = students_q().filter(Student.active.is_(True))
    if k.category_id:
        q = q.filter(Student.category_id == k.category_id)
    studs = q.order_by(Student.roll_no).all()
    if request.method == "POST":
        for s in studs:
            raw = request.form.get(f"d_{s.id}", "").strip()
            if raw == "":
                continue
            val = max(0, min(k.total_units, to_int(raw)))
            row = KitabProgress.query.filter_by(student_id=s.id, kitab_id=k.id).first()
            if row:
                row.done, row.updated = val, now()
            else:
                db.session.add(KitabProgress(student_id=s.id, kitab_id=k.id, done=val))
        db.session.commit()
        flash("پیش رفت محفوظ ہو گئی", "ok")
        return redirect(url_for("kitab_progress_page", kid=kid))
    prog = {p.student_id: p.done for p in KitabProgress.query.filter(KitabProgress.kitab_id == kid, KitabProgress.student_id.in_([s.id for s in studs] or [0]))}
    return render_template("kitab_progress.html", k=k, studs=studs, prog=prog)


def kitab_progress_for(s):
    rows = KitabProgress.query.filter_by(student_id=s.id).all()
    return [dict(k=r.kitab, done=r.done, pct=round(r.done * 100 / max(1, r.kitab.total_units))) for r in rows]


# =============================================================================
# پاس ورڈ ری سیٹ (والدین/اساتذہ کے لیے، ایڈمن کی طرف سے)
# =============================================================================
@app.route("/users/<int:uid>/reset", methods=["POST"])
@role_required(*MANAGE)
def user_reset(uid):
    u = db.get_or_404(User, uid)
    if u.role == "superadmin" or u.id == g.user.id or (g.user.role != "superadmin" and u.role not in ("teacher", "parent")):
        abort(403)
    pw = _temp_password()
    u.set_password(pw)
    u.must_change = True
    db.session.commit()
    link = wa_link(u.phone, f"{get_setting('madrasa_name')} — آپ کا نیا لاگ ان\nیوزر: {u.username}\nعارضی پاس ورڈ: {pw}\nلاگ ان کے بعد اپنا پاس ورڈ بدل لیں۔")
    from markupsafe import Markup, escape
    extra = Markup(f' — <a target="_blank" href="{escape(link)}">واٹس ایپ پر بھیجیں</a>') if link else ""
    flash(Markup("عارضی پاس ورڈ: <b class='num'>") + pw + Markup("</b> (صرف ایک بار دکھایا جا رہا ہے)") + extra, "ok")
    return redirect(url_for("user_edit", uid=uid))


# =============================================================================
# ٹیمپلیٹ کانٹیکسٹ
# =============================================================================
@app.context_processor
def extras2_ctx():
    import extras
    def pc():
        d = dict(extras.pending_counts() or {})
        if g.get("user") and g.user.role in MANAGE:
            d["adm"] = Admission.query.filter_by(status="pending").count()
        return d
    return dict(unread_count=unread_count, pending_counts=pc, backup_files=backup_files, wa_ready=wa_ready,
                kitab_progress_for=kitab_progress_for, METER_KINDS=METER_KINDS, CERT_KINDS=CERT_KINDS)
