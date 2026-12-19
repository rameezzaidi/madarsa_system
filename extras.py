"""
نئے ماڈیولز (فیز 2): سبق ٹریکنگ، امتحان، اسٹاف/تنخواہ، اکاؤنٹس، ادائیگی ثبوت، رخصت،
نوٹس، ٹائم ٹیبل، ہاسٹل، اعلانات، آڈٹ، بیک اپ/امپورٹ، رپورٹس اور AI۔
"""
import os
import io
import csv
import json
import time
import shutil
import sqlite3
import secrets
import tempfile
import urllib.request
import urllib.error
from datetime import datetime, date, timedelta

from flask import (render_template, request, redirect, url_for, flash, abort, jsonify, g,
                   Response, send_file)
from sqlalchemy import func, UniqueConstraint

from app import (app, db, User, Category, Student, Attendance, Fee, Payment, role_required,
                 STAFF, MANAGE, FIN, SESSIONS, STATUS, students_q, can_see_student, visible_categories,
                 to_int, parse_date, today, now, mark_attendance, wa_link, get_setting, set_setting,
                 period_label, period_options, fmt_tm, save_photo, UPLOAD_DIR, new_token, next_roll,
                 WEEKDAYS_UR, MONTHS_UR, discount_pct, TZ)

# =============================================================================
# ماڈلز
# =============================================================================
KINDS = {"sabaq": "سبق", "sabqi": "سبقی", "manzil": "منزل"}
QUALITY = {"excellent": "ممتاز", "good": "اچھا", "average": "درمیانہ", "weak": "کمزور", "naga": "ناغہ"}
NOTE_KINDS = {"discipline": "نظم و ضبط", "meeting": "والدین سے ملاقات", "praise": "تعریف / حوصلہ افزائی"}
PROOF_METHODS = {"jazzcash": "جیز کیش", "easypaisa": "ایزی پیسہ", "bank": "بینک ٹرانسفر", "other": "دیگر"}
DONATION_KINDS = {"chanda": "عام چندہ", "zakat": "زکوٰۃ", "sadqa": "صدقات", "fitra": "فطرانہ", "other": "دیگر"}
EXPENSE_CATS = ["تنخواہ", "راشن / کھانا", "بجلی / گیس / پانی", "کرایہ", "مرمت", "کتابیں / اسٹیشنری", "دیگر"]
STAFF_ST = {"present": "حاضر", "absent": "غیر حاضر", "leave": "رخصت", "late": "دیر سے"}
DAYS = [(5, "ہفتہ"), (6, "اتوار"), (0, "پیر"), (1, "منگل"), (2, "بدھ"), (3, "جمعرات"), (4, "جمعہ")]


class Sabaq(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    kind = db.Column(db.String(10), nullable=False)
    text = db.Column(db.String(200), default="")
    quality = db.Column(db.String(10), default="good")
    teacher_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    student = db.relationship("Student", backref="sabaq_logs")
    __table_args__ = (UniqueConstraint("student_id", "date", "kind", name="uq_sabaq"),)


class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=True)
    date = db.Column(db.Date, default=today)
    subjects = db.Column(db.String(400), default="")
    total_marks = db.Column(db.Integer, default=100)
    category = db.relationship("Category")

    @property
    def subj_list(self):
        return [x.strip() for x in (self.subjects or "").split(",") if x.strip()]


class Mark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exam.id"), nullable=False, index=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    subject = db.Column(db.String(80), nullable=False)
    obtained = db.Column(db.Float, default=0)
    __table_args__ = (UniqueConstraint("exam_id", "student_id", "subject", name="uq_mark"),)


class ExamRemark(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey("exam.id"), nullable=False)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    text = db.Column(db.Text, default="")
    __table_args__ = (UniqueConstraint("exam_id", "student_id", name="uq_remark"),)


class Employee(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    designation = db.Column(db.String(80), default="")
    phone = db.Column(db.String(30), default="")
    salary = db.Column(db.Integer, default=0)
    join_date = db.Column(db.Date, default=today)
    qr_token = db.Column(db.String(40), unique=True, nullable=False)
    active = db.Column(db.Boolean, default=True)


class StaffAttendance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employee.id"), nullable=False, index=True)
    date = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(10), nullable=False)
    method = db.Column(db.String(10), default="manual")
    marked_at = db.Column(db.DateTime, default=now)
    employee = db.relationship("Employee", backref="attendance")
    __table_args__ = (UniqueConstraint("employee_id", "date", name="uq_staff_att"),)


class Advance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employee.id"), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)
    date = db.Column(db.Date, default=today)
    note = db.Column(db.String(200), default="")
    adjusted = db.Column(db.Boolean, default=False)
    employee = db.relationship("Employee", backref="advances")


class Salary(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.Integer, db.ForeignKey("employee.id"), nullable=False, index=True)
    period = db.Column(db.String(7), nullable=False, index=True)
    base = db.Column(db.Integer, default=0)
    absent_days = db.Column(db.Integer, default=0)
    deduction = db.Column(db.Integer, default=0)
    advance_ded = db.Column(db.Integer, default=0)
    other_ded = db.Column(db.Integer, default=0)
    bonus = db.Column(db.Integer, default=0)
    note = db.Column(db.String(200), default="")
    paid = db.Column(db.Boolean, default=False)
    paid_on = db.Column(db.DateTime, nullable=True)
    employee = db.relationship("Employee", backref="salaries")
    __table_args__ = (UniqueConstraint("employee_id", "period", name="uq_salary"),)

    @property
    def net(self):
        return (self.base or 0) - (self.deduction or 0) - (self.advance_ded or 0) - (self.other_ded or 0) + (self.bonus or 0)


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, default=today, index=True)
    category = db.Column(db.String(80), default="دیگر")
    title = db.Column(db.String(200), nullable=False)
    amount = db.Column(db.Integer, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"))


class Donation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, default=today, index=True)
    donor = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), default="")
    kind = db.Column(db.String(10), default="chanda")
    amount = db.Column(db.Integer, nullable=False)
    note = db.Column(db.String(200), default="")
    receipt_no = db.Column(db.String(30), default="")
    created_by = db.Column(db.Integer, db.ForeignKey("user.id"))


class PaymentProof(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fee_id = db.Column(db.Integer, db.ForeignKey("fee.id"), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)
    method = db.Column(db.String(12), default="jazzcash")
    txn_id = db.Column(db.String(80), default="")
    image = db.Column(db.String(120), default="")
    status = db.Column(db.String(10), default="pending")  # pending|approved|rejected
    note = db.Column(db.String(200), default="")
    created = db.Column(db.DateTime, default=now)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    fee = db.relationship("Fee", backref="proofs")


class LeaveRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    from_date = db.Column(db.Date, nullable=False)
    to_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(300), default="")
    status = db.Column(db.String(10), default="pending")
    created = db.Column(db.DateTime, default=now)
    decided_by = db.Column(db.Integer, db.ForeignKey("user.id"))
    student = db.relationship("Student", backref="leaves")


class Note(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False, index=True)
    kind = db.Column(db.String(12), default="discipline")
    text = db.Column(db.String(500), nullable=False)
    date = db.Column(db.Date, default=today)
    by_name = db.Column(db.String(120), default="")
    student = db.relationship("Student", backref="notes_log")


class TimetableSlot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey("category.id"), nullable=False, index=True)
    weekday = db.Column(db.Integer, nullable=False)
    period_no = db.Column(db.Integer, default=1)
    start = db.Column(db.String(8), default="")
    end = db.Column(db.String(8), default="")
    subject = db.Column(db.String(100), nullable=False)
    teacher_name = db.Column(db.String(100), default="")
    category = db.relationship("Category")


class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    capacity = db.Column(db.Integer, default=10)


Student.room = db.relationship(Room, primaryjoin="Student.room_id==Room.id", foreign_keys=[Student.room_id],
                               viewonly=True)


class Guest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    guest_name = db.Column(db.String(120), nullable=False)
    relation = db.Column(db.String(60), default="")
    phone = db.Column(db.String(30), default="")
    in_at = db.Column(db.DateTime, default=now)
    out_at = db.Column(db.DateTime, nullable=True)
    student = db.relationship("Student")


class Notice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, default="")
    audience = db.Column(db.String(10), default="all")  # all|parents|staff
    pinned = db.Column(db.Boolean, default=False)
    created = db.Column(db.DateTime, default=now)
    by_name = db.Column(db.String(120), default="")


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    at = db.Column(db.DateTime, default=now, index=True)
    user_name = db.Column(db.String(120), default="")
    role = db.Column(db.String(20), default="")
    action = db.Column(db.String(80), default="")
    path = db.Column(db.String(200), default="")
    ip = db.Column(db.String(60), default="")


# =============================================================================
# عمومی ہیلپرز
# =============================================================================
def grade_of(pct):
    for lim, gr in ((90, "A+"), (80, "A"), (70, "B"), (60, "C"), (50, "D")):
        if pct >= lim:
            return gr
    return "F"


def csv_response(name, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    data = "\ufeff" + buf.getvalue()  # BOM تاکہ Excel میں اردو درست کھلے
    return Response(data, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def visible_student_ids(active=True):
    q = students_q()
    if active:
        q = q.filter(Student.active.is_(True))
    return [x for (x,) in q.with_entities(Student.id).all()]


def attendance_pct(sid, days=30):
    start = today() - timedelta(days=days - 1)
    recs = Attendance.query.filter(Attendance.student_id == sid, Attendance.date >= start).all()
    if not recs:
        return None, 0
    pres = sum(1 for r in recs if r.status in ("present", "late"))
    return round(pres * 100 / len(recs)), len(recs)


def exam_summary_for_student(s):
    out = []
    marks = Mark.query.filter_by(student_id=s.id).all()
    by_exam = {}
    for m in marks:
        by_exam.setdefault(m.exam_id, []).append(m)
    for eid, ms in by_exam.items():
        ex = db.session.get(Exam, eid)
        if not ex:
            continue
        mx = max(1, len(ex.subj_list)) * ex.total_marks
        tot = sum(m.obtained for m in ms)
        pct = round(tot * 100 / mx)
        out.append(dict(exam=ex, pct=pct, grade=grade_of(pct), total=tot, max=mx))
    out.sort(key=lambda x: x["exam"].date or today(), reverse=True)
    return out


# =============================================================================
# ٹیمپلیٹ فنکشنز (ہر صفحے پر دستیاب)
# =============================================================================
def latest_notices(n=4):
    if not g.get("user"):
        return []
    role = g.user.role
    q = Notice.query
    if role == "parent":
        q = q.filter(Notice.audience.in_(["all", "parents"]))
    elif role == "teacher":
        q = q.filter(Notice.audience.in_(["all", "staff"]))
    return q.order_by(Notice.pinned.desc(), Notice.created.desc()).limit(n).all()


def absent_streak():
    """مسلسل 3 دن غیر حاضر طلبہ"""
    if not g.get("user") or g.user.role == "parent":
        return []
    ids = visible_student_ids()
    if not ids:
        return []
    dates = [d for (d,) in db.session.query(Attendance.date).filter(Attendance.student_id.in_(ids))
             .distinct().order_by(Attendance.date.desc()).limit(3).all()]
    if len(dates) < 3:
        return []
    rows = (db.session.query(Attendance.student_id)
            .filter(Attendance.date.in_(dates), Attendance.status == "absent", Attendance.student_id.in_(ids))
            .group_by(Attendance.student_id).having(func.count(func.distinct(Attendance.date)) == 3).limit(15).all())
    sids = [r[0] for r in rows]
    return Student.query.filter(Student.id.in_(sids or [0])).all()


def pending_counts():
    if not g.get("user"):
        return {}
    if g.user.role in FIN:
        return dict(proofs=PaymentProof.query.filter_by(status="pending").count(),
                    leaves=LeaveRequest.query.filter_by(status="pending").count())
    if g.user.role == "teacher":
        ids = visible_student_ids(False)
        return dict(proofs=0, leaves=LeaveRequest.query.filter(LeaveRequest.status == "pending",
                                                                LeaveRequest.student_id.in_(ids or [0])).count())
    return {}


def profile_extras(s):
    return dict(
        sabaq=Sabaq.query.filter_by(student_id=s.id).order_by(Sabaq.date.desc(), Sabaq.id.desc()).limit(15).all(),
        notes=Note.query.filter_by(student_id=s.id).order_by(Note.date.desc(), Note.id.desc()).limit(10).all(),
        exams=exam_summary_for_student(s),
        leaves=LeaveRequest.query.filter_by(student_id=s.id).order_by(LeaveRequest.id.desc()).limit(5).all(),
        room=db.session.get(Room, s.room_id) if s.room_id else None,
    )


@app.context_processor
def extras_ctx():
    return dict(latest_notices=latest_notices, absent_streak=absent_streak, pending_counts=pending_counts,
                profile_extras=profile_extras, all_rooms=lambda: Room.query.order_by(Room.name).all(), KINDS=KINDS, QUALITY=QUALITY, NOTE_KINDS=NOTE_KINDS,
                PROOF_METHODS=PROOF_METHODS, DONATION_KINDS=DONATION_KINDS, EXPENSE_CATS=EXPENSE_CATS,
                STAFF_ST=STAFF_ST, DAYS=DAYS, grade_of=grade_of, ai_ready=ai_ready, MONTHS_UR=MONTHS_UR)


# =============================================================================
# آڈٹ لاگ (ہر کامیاب POST کا ریکارڈ)
# =============================================================================
AUDIT_SKIP = {"api_scan", "logout", "login", "ai_chat", "ai_student", "static"}


@app.after_request
def audit_hook(resp):
    try:
        if (request.method == "POST" and g.get("user") and resp.status_code in (200, 302)
                and request.endpoint not in AUDIT_SKIP):
            db.session.add(AuditLog(user_name=g.user.name, role=g.user.role, action=request.endpoint or "",
                                    path=request.path[:200], ip=(request.remote_addr or "")[:60]))
            db.session.commit()
    except Exception:
        db.session.rollback()
    return resp


@app.route("/audit")
@role_required(*MANAGE)
def audit():
    rows = AuditLog.query.order_by(AuditLog.id.desc()).limit(300).all()
    return render_template("audit.html", rows=rows)


# =============================================================================
# سبق / سبقی / منزل ٹریکنگ
# =============================================================================
@app.route("/sabaq", methods=["GET", "POST"])
@role_required(*STAFF)
def sabaq():
    cats = visible_categories()
    if request.method == "POST":
        d = parse_date(request.form.get("date"), today())
        kind = request.form.get("kind")
        cid = to_int(request.form.get("category"))
        if kind not in KINDS:
            abort(400)
        if g.user.role == "teacher" and d != today():
            flash("استاد صرف آج کا سبق درج کر سکتے ہیں", "err")
            return redirect(url_for("sabaq"))
        n = 0
        for s in students_q().filter(Student.active.is_(True), Student.category_id == cid).all():
            txt = request.form.get(f"t_{s.id}", "").strip()[:200]
            q = request.form.get(f"q_{s.id}", "good")
            ex = Sabaq.query.filter_by(student_id=s.id, date=d, kind=kind).first()
            if not txt and q != "naga":
                if ex:
                    db.session.delete(ex)
                continue
            if q not in QUALITY:
                q = "good"
            if ex:
                ex.text, ex.quality, ex.teacher_id = txt, q, g.user.id
            else:
                db.session.add(Sabaq(student_id=s.id, date=d, kind=kind, text=txt, quality=q, teacher_id=g.user.id))
            n += 1
        db.session.commit()
        flash(f"{n} طلبہ کا {KINDS[kind]} محفوظ ہو گیا", "ok")
        return redirect(url_for("sabaq", date=d.isoformat(), kind=kind, category=cid))
    d = parse_date(request.args.get("date"), today())
    kind = request.args.get("kind") if request.args.get("kind") in KINDS else "sabaq"
    cid = to_int(request.args.get("category")) or (cats[0].id if cats else 0)
    rows = students_q().filter(Student.active.is_(True), Student.category_id == cid).order_by(Student.roll_no).all() if cid else []
    ex = {r.student_id: r for r in Sabaq.query.filter(Sabaq.date == d, Sabaq.kind == kind,
                                                      Sabaq.student_id.in_([s.id for s in rows] or [0])).all()}
    return render_template("sabaq.html", cats=cats, rows=rows, ex=ex, d=d, kind=kind, cid=cid)


@app.route("/students/<int:sid>/para", methods=["POST"])
@role_required(*STAFF)
def student_para(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    s.para_done = max(0, min(30, to_int(request.form.get("para_done"))))
    db.session.commit()
    flash("پارے اپڈیٹ ہو گئے", "ok")
    return redirect(url_for("student_profile", sid=sid))


# =============================================================================
# امتحانات اور رزلٹ
# =============================================================================
def compute_result(exam, studs):
    mx_each = exam.total_marks
    subs = exam.subj_list
    marks = Mark.query.filter(Mark.exam_id == exam.id, Mark.student_id.in_([s.id for s in studs] or [0])).all()
    table = {}
    for m in marks:
        table.setdefault(m.student_id, {})[m.subject] = m.obtained
    rows = []
    for s in studs:
        mm = table.get(s.id, {})
        tot = sum(mm.values())
        mx = max(1, len(subs)) * mx_each
        pct = round(tot * 100 / mx, 1) if mm else None
        fails = [x for x in subs if x in mm and mm[x] < mx_each * 0.4]
        rows.append(dict(s=s, marks=mm, total=tot, max=mx, pct=pct,
                         grade=grade_of(pct) if pct is not None else "—", fail=bool(fails)))
    ranked = sorted([r for r in rows if r["pct"] is not None], key=lambda r: -r["total"])
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    for r in rows:
        r.setdefault("rank", None)
    return rows


@app.route("/exams", methods=["GET", "POST"])
@role_required(*STAFF)
def exams():
    if request.method == "POST":
        if g.user.role not in MANAGE:
            abort(403)
        name = request.form.get("name", "").strip()
        subs = ",".join(x.strip() for x in request.form.get("subjects", "").replace("،", ",").split(",") if x.strip())
        if not name or not subs:
            flash("امتحان کا نام اور مضامین ضروری ہیں", "err")
        else:
            db.session.add(Exam(name=name, category_id=to_int(request.form.get("category_id")) or None,
                                date=parse_date(request.form.get("date"), today()), subjects=subs,
                                total_marks=max(1, to_int(request.form.get("total_marks"), 100))))
            db.session.commit()
            flash("امتحان بن گیا", "ok")
        return redirect(url_for("exams"))
    items = Exam.query.order_by(Exam.date.desc(), Exam.id.desc()).all()
    return render_template("exams.html", items=items, cats=Category.query.order_by(Category.name).all())


def _exam_students(ex):
    q = students_q().filter(Student.active.is_(True))
    if ex.category_id:
        q = q.filter(Student.category_id == ex.category_id)
    return q.order_by(Student.roll_no).all()


@app.route("/exams/<int:eid>/marks", methods=["GET", "POST"])
@role_required(*STAFF)
def exam_marks(eid):
    ex = db.get_or_404(Exam, eid)
    studs = _exam_students(ex)
    subs = ex.subj_list
    if request.method == "POST":
        n = 0
        for s in studs:
            for i, sub in enumerate(subs):
                raw = request.form.get(f"m_{s.id}_{i}", "").strip()
                row = Mark.query.filter_by(exam_id=ex.id, student_id=s.id, subject=sub).first()
                if raw == "":
                    if row:
                        db.session.delete(row)
                    continue
                try:
                    val = max(0.0, min(float(raw), float(ex.total_marks)))
                except ValueError:
                    continue
                if row:
                    row.obtained = val
                else:
                    db.session.add(Mark(exam_id=ex.id, student_id=s.id, subject=sub, obtained=val))
                n += 1
        db.session.commit()
        flash(f"{n} نمبر محفوظ ہو گئے", "ok")
        return redirect(url_for("exam_result", eid=ex.id))
    table = {}
    for m in Mark.query.filter(Mark.exam_id == ex.id, Mark.student_id.in_([s.id for s in studs] or [0])).all():
        table[(m.student_id, m.subject)] = m.obtained
    return render_template("exam_marks.html", ex=ex, studs=studs, subs=subs, table=table)


@app.route("/exams/<int:eid>/result")
@role_required(*STAFF)
def exam_result(eid):
    ex = db.get_or_404(Exam, eid)
    rows = compute_result(ex, _exam_students(ex))
    return render_template("exam_result.html", ex=ex, rows=rows, subs=ex.subj_list)


@app.route("/exams/<int:eid>/delete", methods=["POST"])
@role_required(*MANAGE)
def exam_delete(eid):
    ex = db.get_or_404(Exam, eid)
    Mark.query.filter_by(exam_id=eid).delete()
    ExamRemark.query.filter_by(exam_id=eid).delete()
    db.session.delete(ex)
    db.session.commit()
    flash("امتحان حذف ہو گیا", "ok")
    return redirect(url_for("exams"))


@app.route("/exams/<int:eid>/card/<int:sid>")
@role_required()
def report_card(eid, sid):
    ex = db.get_or_404(Exam, eid)
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    rows = compute_result(ex, _exam_students_all(ex))
    me = next((r for r in rows if r["s"].id == s.id), None)
    if not me or me["pct"] is None:
        flash("اس طالب علم کا رزلٹ ابھی درج نہیں", "err")
        return redirect(url_for("student_profile", sid=sid))
    rem = ExamRemark.query.filter_by(exam_id=eid, student_id=sid).first()
    pct30, marked = attendance_pct(s.id)
    return render_template("report_card.html", ex=ex, s=s, me=me, subs=ex.subj_list, remark=rem.text if rem else "",
                           count=len([r for r in rows if r["pct"] is not None]), att=pct30, marked=marked)


def _exam_students_all(ex):
    """رینک کے لیے پوری کلاس (والدین کو بھی صحیح رینک ملے)"""
    q = Student.query.filter(Student.active.is_(True))
    if ex.category_id:
        q = q.filter(Student.category_id == ex.category_id)
    return q.order_by(Student.roll_no).all()


@app.route("/exams/<int:eid>/remark/<int:sid>", methods=["POST"])
@role_required(*STAFF)
def exam_remark(eid, sid):
    ex = db.get_or_404(Exam, eid)
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    text = request.form.get("text", "").strip()
    if request.form.get("action") == "ai":
        ok, out = ai_ask(AI_SYSTEM, "اس طالب علم کے امتحانی نتیجے پر استاد کی طرف سے 2 سے 3 جملوں کا حوصلہ افزا مگر ایماندار ریمارک اردو میں لکھیں۔\n" + student_brief(s))
        if not ok:
            flash(out, "err")
            return redirect(url_for("report_card", eid=eid, sid=sid))
        text = out.strip()
    row = ExamRemark.query.filter_by(exam_id=eid, student_id=sid).first()
    if row:
        row.text = text
    else:
        db.session.add(ExamRemark(exam_id=eid, student_id=sid, text=text))
    db.session.commit()
    flash("ریمارک محفوظ ہو گیا", "ok")
    return redirect(url_for("report_card", eid=eid, sid=sid))


# =============================================================================
# نظم و ضبط / ملاقات نوٹس
# =============================================================================
@app.route("/students/<int:sid>/notes", methods=["POST"])
@role_required(*STAFF)
def note_add(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    kind = request.form.get("kind")
    text = request.form.get("text", "").strip()
    if kind in NOTE_KINDS and text:
        db.session.add(Note(student_id=sid, kind=kind, text=text[:500], by_name=g.user.name,
                            date=parse_date(request.form.get("date"), today())))
        db.session.commit()
        flash("نوٹ محفوظ ہو گیا", "ok")
    else:
        flash("نوٹ لکھیں", "err")
    return redirect(url_for("student_profile", sid=sid))


@app.route("/notes/<int:nid>/delete", methods=["POST"])
@role_required(*MANAGE)
def note_delete(nid):
    n = db.get_or_404(Note, nid)
    sid = n.student_id
    db.session.delete(n)
    db.session.commit()
    return redirect(url_for("student_profile", sid=sid))


# =============================================================================
# رخصت کی درخواستیں
# =============================================================================
@app.route("/leaves", methods=["GET", "POST"])
@role_required()
def leaves():
    if request.method == "POST":
        if g.user.role != "parent":
            abort(403)
        s = db.session.get(Student, to_int(request.form.get("student_id")))
        d1 = parse_date(request.form.get("from_date"))
        d2 = parse_date(request.form.get("to_date")) or d1
        if not s or s.parent_id != g.user.id or not d1:
            flash("بچہ اور تاریخ درست منتخب کریں", "err")
        elif d2 < d1 or (d2 - d1).days > 30:
            flash("تاریخیں درست نہیں (زیادہ سے زیادہ 31 دن)", "err")
        else:
            db.session.add(LeaveRequest(student_id=s.id, from_date=d1, to_date=d2,
                                        reason=request.form.get("reason", "").strip()[:300]))
            db.session.commit()
            flash("درخواست بھیج دی گئی", "ok")
        return redirect(url_for("leaves"))
    ids = visible_student_ids(False)
    items = LeaveRequest.query.filter(LeaveRequest.student_id.in_(ids or [0])).order_by(LeaveRequest.id.desc()).limit(100).all()
    kids = students_q().filter(Student.active.is_(True)).all() if g.user.role == "parent" else []
    return render_template("leaves.html", items=items, kids=kids)


@app.route("/leaves/<int:lid>/<action>", methods=["POST"])
@role_required(*STAFF)
def leave_decide(lid, action):
    lr = db.get_or_404(LeaveRequest, lid)
    if not can_see_student(lr.student) or action not in ("approve", "reject") or lr.status != "pending":
        abort(403 if action in ("approve", "reject") else 400)
    lr.decided_by = g.user.id
    if action == "approve":
        lr.status = "approved"
        d = lr.from_date
        while d <= lr.to_date:
            for sess in SESSIONS:
                mark_attendance(lr.student, d, sess, "leave", "manual")
            d += timedelta(days=1)
        flash("منظور — ان تاریخوں کی حاضری میں «رخصت» لگ گئی", "ok")
    else:
        lr.status = "rejected"
        flash("درخواست مسترد", "ok")
    db.session.commit()
    import extras2
    extras2.notify_parent(lr.student, "رخصت کی درخواست " + ("منظور" if lr.status == "approved" else "مسترد"),
                          f"{lr.student.name}: {lr.from_date:%d-%m} تا {lr.to_date:%d-%m}", "/leaves")
    return redirect(url_for("leaves"))


# =============================================================================
# فیس کا ادائیگی ثبوت (JazzCash / Easypaisa / Bank)
# =============================================================================
@app.route("/fees/<int:fid>/proof", methods=["GET", "POST"])
@role_required("parent", *MANAGE)
def fee_proof(fid):
    f = db.get_or_404(Fee, fid)
    if g.user.role == "parent" and f.student.parent_id != g.user.id:
        abort(403)
    if request.method == "POST":
        amt = to_int(request.form.get("amount"))
        if amt <= 0 or amt > f.balance:
            flash(f"رقم 1 سے {f.balance:,} کے درمیان لکھیں", "err")
        else:
            img = save_photo(request.files.get("image"))
            method = request.form.get("method")
            db.session.add(PaymentProof(fee_id=f.id, amount=amt, method=method if method in PROOF_METHODS else "other",
                                        txn_id=request.form.get("txn_id", "").strip()[:80], image=img or ""))
            db.session.commit()
            flash("ثبوت بھیج دیا گیا — مدرسہ آفس تصدیق کے بعد فیس درج کرے گا", "ok")
        return redirect(url_for("fee_proof", fid=fid))
    return render_template("proof_form.html", f=f, proofs=PaymentProof.query.filter_by(fee_id=fid).order_by(PaymentProof.id.desc()).all())


@app.route("/proofs")
@role_required(*FIN)
def proofs():
    st = request.args.get("status", "pending")
    q = PaymentProof.query
    if st in ("pending", "approved", "rejected"):
        q = q.filter_by(status=st)
    return render_template("proofs.html", items=q.order_by(PaymentProof.id.desc()).limit(200).all(), st=st)


@app.route("/proofs/<int:pid>/<action>", methods=["POST"])
@role_required(*FIN)
def proof_decide(pid, action):
    p = db.get_or_404(PaymentProof, pid)
    if p.status != "pending" or action not in ("approve", "reject"):
        abort(400)
    p.reviewed_by = g.user.id
    if action == "approve":
        amt = min(p.amount, p.fee.balance)
        if amt <= 0:
            flash("یہ فیس پہلے ہی ادا ہو چکی ہے", "err")
            return redirect(url_for("proofs"))
        pay = Payment(fee_id=p.fee_id, amount=amt, received_by=g.user.id,
                      note=f"آن لائن: {PROOF_METHODS.get(p.method, '')} {p.txn_id}".strip())
        db.session.add(pay)
        db.session.flush()
        pay.receipt_no = f"R{now():%y%m}-{pay.id:05d}"
        p.status = "approved"
        flash("منظور — فیس درج ہو گئی", "ok")
    else:
        p.status = "rejected"
        p.note = request.form.get("note", "").strip()[:200]
        flash("ثبوت مسترد", "ok")
    db.session.commit()
    import extras2
    extras2.notify_parent(p.fee.student, "ادائیگی ثبوت " + ("منظور — فیس درج ہو گئی" if p.status == "approved" else "مسترد"),
                          f"{p.fee.student.name}: {p.amount:,} روپے", "/parent")
    return redirect(url_for("proofs"))


# =============================================================================
# اسٹاف: ریکارڈ، حاضری (QR/دستی)، ایڈوانس، تنخواہ
# =============================================================================
def new_staff_token():
    while True:
        t = "ST-" + secrets.token_hex(5).upper()
        if not Employee.query.filter_by(qr_token=t).first():
            return t


def scan_staff(token):
    if g.user.role not in MANAGE:
        return jsonify(ok=False, msg="اسٹاف کی حاضری صرف ایڈمن لگا سکتا ہے"), 403
    e = Employee.query.filter_by(qr_token=token).first()
    if not e or not e.active:
        return jsonify(ok=False, msg="یہ اسٹاف کارڈ نہیں ملا"), 404
    info = dict(name=e.name, father=e.designation, roll="", category="اسٹاف", photo="", session="اسٹاف حاضری")
    ex = StaffAttendance.query.filter_by(employee_id=e.id, date=today()).first()
    if ex and ex.status in ("present", "late"):
        return jsonify(ok=True, duplicate=True, msg="آج کی حاضری پہلے ہی لگ چکی ہے", time=fmt_tm(ex.marked_at), **info)
    if ex:
        ex.status, ex.method, ex.marked_at = "present", "qr", now()
    else:
        db.session.add(StaffAttendance(employee_id=e.id, date=today(), status="present", method="qr"))
    db.session.commit()
    return jsonify(ok=True, duplicate=False, msg="اسٹاف حاضری لگ گئی", time=fmt_tm(now()), **info)


@app.route("/staff", methods=["GET", "POST"])
@role_required(*MANAGE)
def staff():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if not name:
            flash("نام لکھیں", "err")
        else:
            db.session.add(Employee(name=name, designation=request.form.get("designation", "").strip(),
                                    phone=request.form.get("phone", "").strip(),
                                    salary=max(0, to_int(request.form.get("salary"))),
                                    join_date=parse_date(request.form.get("join_date"), today()),
                                    qr_token=new_staff_token()))
            db.session.commit()
            flash("اسٹاف شامل ہو گیا", "ok")
        return redirect(url_for("staff"))
    return render_template("staff.html", items=Employee.query.order_by(Employee.active.desc(), Employee.name).all())


@app.route("/staff/<int:eid>/edit", methods=["GET", "POST"])
@role_required(*MANAGE)
def staff_edit(eid):
    e = db.get_or_404(Employee, eid)
    if request.method == "POST":
        e.name = request.form.get("name", e.name).strip() or e.name
        e.designation = request.form.get("designation", "").strip()
        e.phone = request.form.get("phone", "").strip()
        e.salary = max(0, to_int(request.form.get("salary")))
        e.active = request.form.get("active", "1") == "1"
        db.session.commit()
        flash("محفوظ ہو گیا", "ok")
        return redirect(url_for("staff"))
    return render_template("staff_edit.html", e=e, advances=Advance.query.filter_by(employee_id=eid).order_by(Advance.id.desc()).limit(20).all())


@app.route("/staff/<int:eid>/advance", methods=["POST"])
@role_required(*MANAGE)
def staff_advance(eid):
    e = db.get_or_404(Employee, eid)
    amt = to_int(request.form.get("amount"))
    if amt > 0:
        db.session.add(Advance(employee_id=e.id, amount=amt, note=request.form.get("note", "").strip()[:200]))
        db.session.commit()
        flash("ایڈوانس درج ہو گیا — اگلی تنخواہ سے کٹے گا", "ok")
    return redirect(url_for("staff_edit", eid=eid))


@app.route("/staff/<int:eid>/card")
@role_required(*MANAGE)
def staff_card(eid):
    return render_template("staff_card.html", e=db.get_or_404(Employee, eid))


@app.route("/staff/attendance", methods=["GET", "POST"])
@role_required(*MANAGE)
def staff_attendance():
    if request.method == "POST":
        d = parse_date(request.form.get("date"), today())
        n = 0
        for e in Employee.query.filter_by(active=True).all():
            st = request.form.get(f"st_{e.id}")
            if st in STAFF_ST:
                row = StaffAttendance.query.filter_by(employee_id=e.id, date=d).first()
                if row:
                    row.status, row.method, row.marked_at = st, "manual", now()
                else:
                    db.session.add(StaffAttendance(employee_id=e.id, date=d, status=st, method="manual"))
                n += 1
        db.session.commit()
        flash(f"{n} اسٹاف کی حاضری محفوظ", "ok")
        return redirect(url_for("staff_attendance", date=d.isoformat()))
    d = parse_date(request.args.get("date"), today())
    emps = Employee.query.filter_by(active=True).order_by(Employee.name).all()
    ex = {a.employee_id: a for a in StaffAttendance.query.filter_by(date=d).all()}
    return render_template("staff_attendance.html", emps=emps, ex=ex, d=d)


@app.route("/staff/payroll", methods=["GET", "POST"])
@role_required(*FIN)
def payroll():
    if request.method == "POST":
        period = request.form.get("period", "")
        if len(period) != 7:
            abort(400)
        y, m = int(period[:4]), int(period[5:])
        first = date(y, m, 1)
        last = (date(y + (m == 12), (m % 12) + 1, 1) - timedelta(days=1))
        n = 0
        for e in Employee.query.filter_by(active=True).all():
            if Salary.query.filter_by(employee_id=e.id, period=period).first():
                continue
            absent = StaffAttendance.query.filter(StaffAttendance.employee_id == e.id, StaffAttendance.date >= first,
                                                  StaffAttendance.date <= last, StaffAttendance.status == "absent").count()
            ded = round((e.salary or 0) / 30 * absent)
            advs = Advance.query.filter_by(employee_id=e.id, adjusted=False).all()
            adv_total = min(sum(a.amount for a in advs), max(0, (e.salary or 0) - ded))
            left = adv_total
            for a in advs:  # صرف اتنے ایڈوانس ایڈجسٹ جتنا تنخواہ میں سے کٹ سکے
                if a.amount <= left:
                    a.adjusted = True
                    left -= a.amount
            db.session.add(Salary(employee_id=e.id, period=period, base=e.salary or 0, absent_days=absent,
                                  deduction=ded, advance_ded=adv_total - left))
            n += 1
        db.session.commit()
        flash(f"{n} اسٹاف کی تنخواہ بن گئی", "ok")
        return redirect(url_for("payroll", period=period))
    period = request.args.get("period", today().strftime("%Y-%m"))
    items = Salary.query.filter_by(period=period).join(Employee).order_by(Employee.name).all()
    tot = dict(net=sum(s.net for s in items), paid=sum(s.net for s in items if s.paid))
    return render_template("payroll.html", items=items, period=period, periods=period_options(), tot=tot)


@app.route("/payroll/<int:sid>/update", methods=["POST"])
@role_required(*FIN)
def salary_update(sid):
    s = db.get_or_404(Salary, sid)
    if s.paid:
        flash("ادا شدہ تنخواہ میں تبدیلی نہیں ہو سکتی", "err")
    else:
        s.bonus = max(0, to_int(request.form.get("bonus")))
        s.other_ded = max(0, to_int(request.form.get("other_ded")))
        s.note = request.form.get("note", "").strip()[:200]
        db.session.commit()
        flash("اپڈیٹ ہو گیا", "ok")
    return redirect(url_for("payroll", period=s.period))


@app.route("/payroll/<int:sid>/pay", methods=["POST"])
@role_required(*FIN)
def salary_pay(sid):
    s = db.get_or_404(Salary, sid)
    if not s.paid:
        s.paid, s.paid_on = True, now()
        db.session.commit()
        flash("تنخواہ ادا شمار ہو گئی", "ok")
    return redirect(url_for("payroll", period=s.period))


@app.route("/payroll/<int:sid>/slip")
@role_required(*FIN)
def salary_slip(sid):
    return render_template("payslip.html", s=db.get_or_404(Salary, sid))


# =============================================================================
# اکاؤنٹس: اخراجات، چندہ / زکوٰۃ، مجموعی حساب
# =============================================================================
def month_range(period):
    y, m = int(period[:4]), int(period[5:])
    first = date(y, m, 1)
    nxt = date(y + (m == 12), (m % 12) + 1, 1)
    return first, nxt


@app.route("/accounts", methods=["GET", "POST"])
@role_required(*FIN)
def accounts():
    if request.method == "POST":
        kind = request.form.get("form")
        amt = to_int(request.form.get("amount"))
        if amt <= 0:
            flash("رقم درست لکھیں", "err")
        elif kind == "expense" and request.form.get("title", "").strip():
            db.session.add(Expense(date=parse_date(request.form.get("date"), today()), category=request.form.get("category", "دیگر"),
                                   title=request.form.get("title").strip()[:200], amount=amt, created_by=g.user.id))
            db.session.commit()
            flash("خرچ درج ہو گیا", "ok")
        elif kind == "donation" and request.form.get("donor", "").strip():
            dk = request.form.get("dkind")
            d = Donation(date=parse_date(request.form.get("date"), today()), donor=request.form.get("donor").strip()[:120],
                         phone=request.form.get("phone", "").strip(), kind=dk if dk in DONATION_KINDS else "other",
                         amount=amt, note=request.form.get("note", "").strip()[:200], created_by=g.user.id)
            db.session.add(d)
            db.session.flush()
            d.receipt_no = f"D{now():%y%m}-{d.id:05d}"
            db.session.commit()
            flash("چندہ درج ہو گیا", "ok")
            return redirect(url_for("donation_receipt", did=d.id))
        else:
            flash("تمام ضروری خانے پُر کریں", "err")
        return redirect(url_for("accounts"))
    period = request.args.get("period", today().strftime("%Y-%m"))
    first, nxt = month_range(period)
    fees_in = db.session.query(func.coalesce(func.sum(Payment.amount), 0)).filter(
        Payment.paid_on >= datetime.combine(first, datetime.min.time()), Payment.paid_on < datetime.combine(nxt, datetime.min.time())).scalar()
    exps = Expense.query.filter(Expense.date >= first, Expense.date < nxt).order_by(Expense.date.desc(), Expense.id.desc()).all()
    dons = Donation.query.filter(Donation.date >= first, Donation.date < nxt).order_by(Donation.date.desc(), Donation.id.desc()).all()
    sal_out = sum(s.net for s in Salary.query.filter(Salary.paid.is_(True), Salary.paid_on >= datetime.combine(first, datetime.min.time()),
                                                      Salary.paid_on < datetime.combine(nxt, datetime.min.time())).all())
    tot = dict(fees=fees_in, dons=sum(d.amount for d in dons), exps=sum(e.amount for e in exps), sal=sal_out)
    tot["net"] = tot["fees"] + tot["dons"] - tot["exps"] - tot["sal"]
    zakat = sum(d.amount for d in dons if d.kind == "zakat")
    return render_template("accounts.html", period=period, periods=period_options(), exps=exps, dons=dons, tot=tot, zakat=zakat)


@app.route("/accounts/<kind>/<int:rid>/delete", methods=["POST"])
@role_required(*FIN)
def account_delete(kind, rid):
    row = db.session.get(Expense if kind == "expense" else Donation, rid)
    if kind not in ("expense", "donation") or not row:
        abort(404)
    db.session.delete(row)
    db.session.commit()
    flash("حذف ہو گیا", "ok")
    return redirect(url_for("accounts"))


@app.route("/donations/<int:did>/receipt")
@role_required(*FIN)
def donation_receipt(did):
    return render_template("donation_receipt.html", d=db.get_or_404(Donation, did))


# =============================================================================
# ٹائم ٹیبل
# =============================================================================
@app.route("/timetable", methods=["GET", "POST"])
@role_required()
def timetable():
    if request.method == "POST":
        if g.user.role not in MANAGE:
            abort(403)
        subj = request.form.get("subject", "").strip()
        cid = to_int(request.form.get("category_id"))
        if subj and cid and to_int(request.form.get("weekday"), -1) in range(7):
            db.session.add(TimetableSlot(category_id=cid, weekday=to_int(request.form.get("weekday")),
                                         period_no=max(1, to_int(request.form.get("period_no"), 1)),
                                         start=request.form.get("start", "").strip()[:8], end=request.form.get("end", "").strip()[:8],
                                         subject=subj[:100], teacher_name=request.form.get("teacher_name", "").strip()[:100]))
            db.session.commit()
            flash("پیریڈ شامل ہو گیا", "ok")
        else:
            flash("کیٹیگری، دن اور مضمون ضروری ہیں", "err")
        return redirect(url_for("timetable", category=cid))
    if g.user.role == "parent":
        cat_ids = sorted({s.category_id for s in students_q().all() if s.category_id})
        cats = Category.query.filter(Category.id.in_(cat_ids or [0])).all()
    else:
        cats = visible_categories() if g.user.role == "teacher" else Category.query.order_by(Category.name).all()
    cid = to_int(request.args.get("category")) or (cats[0].id if cats else 0)
    if cid not in [c.id for c in cats]:
        cid = cats[0].id if cats else 0
    slots = TimetableSlot.query.filter_by(category_id=cid).order_by(TimetableSlot.period_no).all() if cid else []
    grid, periods = {}, sorted({s.period_no for s in slots})
    for s in slots:
        grid[(s.period_no, s.weekday)] = s
    return render_template("timetable.html", cats=cats, cid=cid, grid=grid, periods=periods, slots=slots)


@app.route("/timetable/<int:tid>/delete", methods=["POST"])
@role_required(*MANAGE)
def timetable_delete(tid):
    t = db.get_or_404(TimetableSlot, tid)
    cid = t.category_id
    db.session.delete(t)
    db.session.commit()
    return redirect(url_for("timetable", category=cid))


# =============================================================================
# ہاسٹل / بورڈنگ
# =============================================================================
@app.route("/hostel", methods=["GET", "POST"])
@role_required(*MANAGE)
def hostel():
    if request.method == "POST":
        form = request.form.get("form")
        if form == "room" and request.form.get("name", "").strip():
            db.session.add(Room(name=request.form.get("name").strip(), capacity=max(1, to_int(request.form.get("capacity"), 10))))
            db.session.commit()
            flash("کمرہ شامل ہو گیا", "ok")
        elif form == "guest":
            s = db.session.get(Student, to_int(request.form.get("student_id")))
            if s and request.form.get("guest_name", "").strip():
                db.session.add(Guest(student_id=s.id, guest_name=request.form.get("guest_name").strip()[:120],
                                     relation=request.form.get("relation", "").strip()[:60], phone=request.form.get("phone", "").strip()))
                db.session.commit()
                flash("مہمان کی آمد درج ہو گئی", "ok")
        return redirect(url_for("hostel"))
    rooms = Room.query.order_by(Room.name).all()
    boarders = Student.query.filter_by(active=True, is_boarder=True).order_by(Student.name).all()
    by_room = {}
    for s in boarders:
        by_room.setdefault(s.room_id, []).append(s)
    guests = Guest.query.order_by(Guest.id.desc()).limit(30).all()
    return render_template("hostel.html", rooms=rooms, by_room=by_room, boarders=boarders, guests=guests,
                           unassigned=by_room.get(None, []))


@app.route("/hostel/guest/<int:gid>/out", methods=["POST"])
@role_required(*MANAGE)
def guest_out(gid):
    gst = db.get_or_404(Guest, gid)
    gst.out_at = now()
    db.session.commit()
    return redirect(url_for("hostel"))


@app.route("/hostel/room/<int:rid>/delete", methods=["POST"])
@role_required(*MANAGE)
def room_delete(rid):
    r = db.get_or_404(Room, rid)
    if Student.query.filter_by(room_id=rid).count():
        flash("اس کمرے میں طلبہ ہیں، پہلے منتقل کریں", "err")
    else:
        db.session.delete(r)
        db.session.commit()
    return redirect(url_for("hostel"))


# =============================================================================
# اعلانات
# =============================================================================
@app.route("/notices", methods=["GET", "POST"])
@role_required()
def notices():
    if request.method == "POST":
        if g.user.role not in MANAGE:
            abort(403)
        title = request.form.get("title", "").strip()
        if title:
            aud = request.form.get("audience")
            db.session.add(Notice(title=title[:200], body=request.form.get("body", "").strip(),
                                  audience=aud if aud in ("all", "parents", "staff") else "all",
                                  pinned=request.form.get("pinned") == "1", by_name=g.user.name))
            db.session.commit()
            import extras2
            extras2.notify_notice(title, aud if aud in ("all", "parents", "staff") else "all")
            flash("اعلان شائع ہو گیا", "ok")
        return redirect(url_for("notices"))
    return render_template("notices.html", items=latest_notices(100))


@app.route("/notices/<int:nid>/delete", methods=["POST"])
@role_required(*MANAGE)
def notice_delete(nid):
    db.session.delete(db.get_or_404(Notice, nid))
    db.session.commit()
    return redirect(url_for("notices"))


# =============================================================================
# رپورٹس / ایکسپورٹ (Excel میں کھلنے والی CSV)
# =============================================================================
@app.route("/reports")
@role_required(*FIN)
def reports():
    t = today()
    return render_template("reports.html", d1=t.replace(day=1), d2=t, period=t.strftime("%Y-%m"), periods=period_options())


@app.route("/export/<kind>.csv")
@role_required(*FIN)
def export_csv(kind):
    period = request.args.get("period", today().strftime("%Y-%m"))
    if kind == "students":
        rows = [[s.roll_no, s.name, s.father_name, s.category.name if s.category else "", s.phone, s.address, s.monthly_fee,
                 s.discount_pct, s.para_done, "ہاں" if s.is_boarder else "", "فعال" if s.active else "غیر فعال"]
                for s in Student.query.order_by(Student.roll_no).all()]
        return csv_response("students.csv", ["رول", "نام", "ولدیت", "کیٹیگری", "فون", "پتہ", "ماہانہ فیس", "رعایت%", "پارے", "بورڈر", "حیثیت"], rows)
    if kind == "fees":
        q = Fee.query.join(Student)
        if period != "all":
            q = q.filter(Fee.period == period)
        rows = [[f.student.roll_no, f.student.name, f.student.category.name if f.student.category else "", f.title, period_label(f.period),
                 f.amount, f.discount, f.paid, f.balance, f.status] for f in q.order_by(Student.roll_no).all()]
        return csv_response(f"fees-{period}.csv", ["رول", "نام", "کیٹیگری", "مد", "مہینہ", "رقم", "رعایت", "ادا", "بقایا", "حیثیت"], rows)
    if kind == "attendance":
        d1 = parse_date(request.args.get("from"), today().replace(day=1))
        d2 = parse_date(request.args.get("to"), today())
        recs = Attendance.query.filter(Attendance.date >= d1, Attendance.date <= d2).order_by(Attendance.date, Attendance.student_id).all()
        rows = [[r.date.isoformat(), r.student.roll_no, r.student.name, SESSIONS[r.session], STATUS[r.status],
                 "QR" if r.method == "qr" else "دستی"] for r in recs]
        return csv_response("attendance.csv", ["تاریخ", "رول", "نام", "وقت", "حیثیت", "طریقہ"], rows)
    if kind == "accounts":
        first, nxt = month_range(period)
        rows = [["خرچ", e.date.isoformat(), e.category, e.title, e.amount] for e in Expense.query.filter(Expense.date >= first, Expense.date < nxt)]
        rows += [["چندہ", d.date.isoformat(), DONATION_KINDS.get(d.kind, ""), d.donor, d.amount] for d in Donation.query.filter(Donation.date >= first, Donation.date < nxt)]
        return csv_response(f"accounts-{period}.csv", ["قسم", "تاریخ", "زمرہ", "تفصیل", "رقم"], rows)
    if kind == "payroll":
        rows = [[s.employee.name, s.employee.designation, s.period, s.base, s.absent_days, s.deduction, s.advance_ded, s.other_ded,
                 s.bonus, s.net, "ادا" if s.paid else "باقی"] for s in Salary.query.filter_by(period=period).all()]
        return csv_response(f"payroll-{period}.csv", ["نام", "عہدہ", "مہینہ", "بنیادی", "غیر حاضری دن", "کٹوتی", "ایڈوانس", "دیگر کٹوتی", "بونس", "خالص", "حیثیت"], rows)
    abort(404)


# =============================================================================
# Excel / CSV سے طلبہ امپورٹ
# =============================================================================
IMPORT_COLS = ["name", "father_name", "category", "phone", "address", "monthly_fee", "parent_username"]


def read_table(f):
    fn = (f.filename or "").lower()
    if fn.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
        return [["" if c is None else str(c).strip() for c in row] for row in wb.active.iter_rows(values_only=True)]
    text = f.read().decode("utf-8-sig", errors="replace")
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text))]


@app.route("/import/template.csv")
@role_required(*MANAGE)
def import_template():
    return csv_response("students-template.csv", IMPORT_COLS, [["محمد احمد", "محمد اسلم", "حفظ", "03001234567", "کراچی", "1000", ""]])


@app.route("/import", methods=["GET", "POST"])
@role_required(*MANAGE)
def import_students():
    report = None
    if request.method == "POST":
        f = request.files.get("file")
        if not f or not f.filename:
            flash("فائل منتخب کریں", "err")
            return redirect(url_for("import_students"))
        try:
            table = read_table(f)
        except Exception as ex:  # noqa: BLE001
            flash(f"فائل نہیں پڑھی جا سکی: {ex}", "err")
            return redirect(url_for("import_students"))
        if not table:
            flash("فائل خالی ہے", "err")
            return redirect(url_for("import_students"))
        head = [h.lower() for h in table[0]]
        idx = {c: head.index(c) for c in IMPORT_COLS if c in head}
        if "name" not in idx:
            flash("پہلی قطار میں کالم کا نام «name» ضروری ہے (ٹیمپلیٹ ڈاؤن لوڈ کریں)", "err")
            return redirect(url_for("import_students"))
        added, skipped = 0, []
        cats = {c.name: c for c in Category.query.all()}
        for n, row in enumerate(table[1:], start=2):
            def val(c):
                return row[idx[c]].strip() if c in idx and idx[c] < len(row) else ""
            name = val("name")
            if not name:
                continue
            cname = val("category")
            cat = cats.get(cname) if cname else None
            if cname and not cat:
                cat = Category(name=cname, fee=to_int(val("monthly_fee")))
                db.session.add(cat)
                db.session.flush()
                cats[cname] = cat
            par = User.query.filter_by(username=val("parent_username").lower(), role="parent").first() if val("parent_username") else None
            fee = to_int(val("monthly_fee")) or (cat.fee if cat and cat.fee else to_int(get_setting("default_fee")))
            db.session.add(Student(roll_no=next_roll(), name=name[:120], father_name=val("father_name")[:120], category_id=cat.id if cat else None,
                                   parent_id=par.id if par else None, phone=val("phone")[:30], address=val("address")[:255],
                                   monthly_fee=fee, qr_token=new_token()))
            db.session.flush()
            added += 1
        db.session.commit()
        report = dict(added=added, skipped=skipped)
        flash(f"{added} طلبہ امپورٹ ہو گئے", "ok")
    return render_template("import.html", report=report)


# =============================================================================
# بیک اپ / ریسٹور (SQLite)
# =============================================================================
def sqlite_path():
    url = db.engine.url
    return url.database if url.drivername.startswith("sqlite") else None


@app.route("/backup")
@role_required("superadmin")
def backup():
    return render_template("backup.html", is_sqlite=bool(sqlite_path()))


@app.route("/backup/download")
@role_required("superadmin")
def backup_download():
    path = sqlite_path()
    if not path:
        flash("PostgreSQL کے لیے pg_dump استعمال کریں", "err")
        return redirect(url_for("backup"))
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    src, dst = sqlite3.connect(path), sqlite3.connect(tmp.name)
    src.backup(dst)
    dst.close()
    src.close()
    resp = send_file(tmp.name, as_attachment=True, download_name=f"madrasa-backup-{now():%Y%m%d-%H%M}.db")
    resp.call_on_close(lambda: os.path.exists(tmp.name) and os.remove(tmp.name))
    return resp


@app.route("/backup/restore", methods=["POST"])
@role_required("superadmin")
def backup_restore():
    path = sqlite_path()
    if not path:
        flash("ریسٹور صرف SQLite کے لیے ہے۔ PostgreSQL (Neon) میں ریسٹور Neon کنسول کے Restore / Branch سے کریں", "err")
        return redirect(url_for("backup"))
    f = request.files.get("file")
    if not f or not f.filename:
        flash("فائل منتخب کریں", "err")
        return redirect(url_for("backup"))
    if request.form.get("confirm") != "RESTORE":
        flash("تصدیق کے لیے خانے میں RESTORE لکھیں", "err")
        return redirect(url_for("backup"))
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    f.save(tmp.name)
    tmp.close()
    try:
        con = sqlite3.connect(tmp.name)
        names = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
        con.close()
        if not {"student", "user"} <= names:
            raise ValueError("یہ مدرسہ پرو کا بیک اپ نہیں لگتا")
    except Exception as ex:  # noqa: BLE001
        os.remove(tmp.name)
        flash(f"ریسٹور ناکام: {ex}", "err")
        return redirect(url_for("backup"))
    safety = path + f".before-restore-{now():%Y%m%d%H%M%S}"
    db.session.remove()
    db.engine.dispose()
    shutil.copy(path, safety)
    shutil.copy(tmp.name, path)
    os.remove(tmp.name)
    flash("ریسٹور مکمل — سرور دوبارہ چلائیں۔ پرانا ڈیٹا instance فولڈر میں .before-restore فائل میں محفوظ ہے", "ok")
    return redirect(url_for("backup"))


# =============================================================================
# AI (مفت Gemini یا Groq)
# =============================================================================
AI_SYSTEM = ("آپ ایک مدرسے کے مددگار معاون ہیں۔ صرف دیے گئے ڈیٹا کی بنیاد پر، مہذب، سادہ اور مختصر اردو میں جواب دیں۔ "
             "اگر جواب ڈیٹا میں نہ ہو تو صاف کہیں کہ ڈیٹا میں موجود نہیں۔ اعداد و شمار اپنی طرف سے نہ بنائیں۔ "
             "دینی احکام یا فتویٰ نہ دیں۔")
_AI_HITS = {}


def ai_settings():
    prov = (get_setting("ai_provider") or "gemini").lower()
    key = get_setting("ai_key") or os.environ.get("GEMINI_API_KEY" if prov == "gemini" else "GROQ_API_KEY", "")
    model = get_setting("ai_model") or ("gemini-flash-latest" if prov == "gemini" else "llama-3.3-70b-versatile")
    return prov, key, model


def ai_ready():
    return bool(ai_settings()[1])


def ai_ask(system, prompt, timeout=45):
    prov, key, model = ai_settings()
    if not key:
        return False, "AI کی key نہیں لگی۔ سپر ایڈمن: سیٹنگز ← AI میں مفت Gemini / Groq key ڈالیں۔"
    uid = g.user.id if g.get("user") else 0
    hits = [t for t in _AI_HITS.get(uid, []) if time.time() - t < 3600]
    if len(hits) >= 40:
        return False, "ایک گھنٹے میں AI کی حد (40 سوال) پوری ہو گئی۔ بعد میں کوشش کریں۔"
    hits.append(time.time())
    _AI_HITS[uid] = hits
    try:
        if prov == "groq":
            body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}], "temperature": 0.4}
            req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
            return True, data["choices"][0]["message"]["content"]
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.4}}
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
        return True, "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.load(e).get("error", {}).get("message", "")[:160]
        except Exception:  # noqa: BLE001
            pass
        return False, f"AI سروس نے خرابی دی ({e.code}). {detail}"
    except Exception as e:  # noqa: BLE001
        return False, f"AI سے رابطہ نہیں ہو سکا: {type(e).__name__}"


def student_brief(s):
    pct, marked = attendance_pct(s.id)
    lines = [f"نام: {s.name}", f"ولدیت: {s.father_name or '—'}", f"کیٹیگری: {s.category.name if s.category else '—'}", f"مکمل پارے: {s.para_done}/30"]
    start = today() - timedelta(days=29)
    recs = Attendance.query.filter(Attendance.student_id == s.id, Attendance.date >= start).all()
    cnt = {k: sum(1 for r in recs if r.status == k) for k in STATUS}
    lines.append("پچھلے 30 دن حاضری: " + (f"{pct}% (" + "، ".join(f"{STATUS[k]} {v}" for k, v in cnt.items()) + ")" if pct is not None else "ریکارڈ نہیں"))
    sab = Sabaq.query.filter_by(student_id=s.id).order_by(Sabaq.date.desc(), Sabaq.id.desc()).limit(10).all()
    if sab:
        lines.append("حالیہ سبق: " + "؛ ".join(f"{x.date:%d/%m} {KINDS[x.kind]} {x.text} ({QUALITY[x.quality]})" for x in sab))
    for e in exam_summary_for_student(s)[:3]:
        lines.append(f"امتحان {e['exam'].name}: {e['pct']}% گریڈ {e['grade']}")
    for n in Note.query.filter_by(student_id=s.id).order_by(Note.id.desc()).limit(3).all():
        lines.append(f"نوٹ ({NOTE_KINDS[n.kind]}): {n.text}")
    due = sum(f.balance for f in s.fees)
    lines.append(f"بقایا فیس: {due}")
    return "\n".join(lines)


def build_context():
    role = g.user.role
    if role == "parent":
        kids = students_q().filter(Student.active.is_(True)).all()
        return "\n\n".join(student_brief(k) for k in kids) or "کوئی بچہ منسلک نہیں"
    ids = visible_student_ids()
    d = today()
    out = [f"آج کی تاریخ: {d.isoformat()}", f"کل فعال طلبہ: {len(ids)}"]
    for sess, lab in SESSIONS.items():
        rows = dict(db.session.query(Attendance.status, func.count()).filter(Attendance.date == d, Attendance.session == sess,
                                                                              Attendance.student_id.in_(ids or [0])).group_by(Attendance.status).all())
        out.append(f"آج {lab}: حاضر {rows.get('present', 0) + rows.get('late', 0)}، غیر حاضر {rows.get('absent', 0)}، رخصت {rows.get('leave', 0)}")
    streak = absent_streak()
    out.append("مسلسل 3 دن غیر حاضر: " + ("، ".join(s.name for s in streak) if streak else "کوئی نہیں"))
    start = d - timedelta(days=29)
    top = (db.session.query(Student.name, func.count(Attendance.id)).join(Attendance, Attendance.student_id == Student.id)
           .filter(Attendance.status == "absent", Attendance.date >= start, Student.id.in_(ids or [0]))
           .group_by(Student.id).order_by(func.count(Attendance.id).desc()).limit(8).all())
    out.append("30 دن میں سب سے زیادہ غیر حاضریاں: " + ("، ".join(f"{n} ({c})" for n, c in top) if top else "کوئی نہیں"))
    weak = (db.session.query(Student.name, func.count(Sabaq.id)).join(Sabaq, Sabaq.student_id == Student.id)
            .filter(Sabaq.quality.in_(["weak", "naga"]), Sabaq.date >= start, Student.id.in_(ids or [0]))
            .group_by(Student.id).order_by(func.count(Sabaq.id).desc()).limit(8).all())
    out.append("30 دن میں کمزور/ناغہ سبق والے: " + ("، ".join(f"{n} ({c})" for n, c in weak) if weak else "کوئی نہیں"))
    if role in MANAGE:
        first = d.replace(day=1)
        coll = db.session.query(func.coalesce(func.sum(Payment.amount), 0)).filter(Payment.paid_on >= datetime.combine(first, datetime.min.time())).scalar()
        net = db.session.query(func.coalesce(func.sum(Fee.amount - Fee.discount), 0)).scalar()
        paid = db.session.query(func.coalesce(func.sum(Payment.amount), 0)).scalar()
        out.append(f"اس ماہ فیس وصول: {coll}، کل بقایا: {max(0, net - paid)}")
        dues = sorted(((s, sum(f.balance for f in s.fees)) for s in Student.query.filter_by(active=True).all()), key=lambda x: -x[1])[:8]
        out.append("سب سے زیادہ بقایا: " + "، ".join(f"{s.name} ({v})" for s, v in dues if v > 0))
        fm, nx = month_range(d.strftime("%Y-%m"))
        exp = db.session.query(func.coalesce(func.sum(Expense.amount), 0)).filter(Expense.date >= fm, Expense.date < nx).scalar()
        don = db.session.query(func.coalesce(func.sum(Donation.amount), 0)).filter(Donation.date >= fm, Donation.date < nx).scalar()
        out.append(f"اس ماہ اخراجات: {exp}، چندہ: {don}")
    return "\n".join(out)[:7000]


@app.route("/ai", methods=["GET", "POST"])
@role_required()
def ai_chat():
    answer, q = None, ""
    if request.method == "POST":
        q = request.form.get("q", "").strip()[:500]
        if q:
            ok, answer = ai_ask(AI_SYSTEM, f"ڈیٹا:\n{build_context()}\n\nسوال: {q}")
            if not ok:
                flash(answer, "err")
                answer = None
    presets = ["اس ہفتے کن بچوں پر توجہ دینی چاہیے؟", "آج کی حاضری کا خلاصہ لکھیں", "کمزور سبق والے بچوں کے لیے کیا مشورہ ہے؟"]
    if g.user.role in MANAGE:
        presets += ["فیس کی وصولی بہتر کرنے کے لیے کیا کریں؟", "اس ماہ کے مالی حالات کا مختصر جائزہ دیں"]
    if g.user.role == "parent":
        presets = ["میرے بچے کی کارکردگی کا خلاصہ بتائیں", "بچے کی بہتری کے لیے گھر پر کیا کروں؟"]
    return render_template("ai.html", answer=answer, q=q, presets=presets)


@app.route("/ai/student/<int:sid>", methods=["POST"])
@role_required()
def ai_student(sid):
    s = db.get_or_404(Student, sid)
    if not can_see_student(s):
        abort(403)
    mode = request.form.get("mode", "summary")
    if g.user.role == "parent" and mode not in ("summary",):
        abort(403)
    tasks = {
        "summary": "اس طالب علم کی مجموعی کارکردگی کا 4 سے 5 جملوں میں جائزہ لکھیں: مضبوط پہلو، کمزوری، اور اگلے ہفتے کے لیے 2 عملی مشورے۔",
        "absent_msg": "والدین کو واٹس ایپ کے لیے ایک مختصر، نرم اور مہذب پیغام لکھیں کہ بچہ غیر حاضر رہا/رہتا ہے، خیریت پوچھیں اور وجہ بتانے کی درخواست کریں۔ صرف پیغام کا متن دیں۔",
        "fee_msg": "والدین کو واٹس ایپ کے لیے فیس کی نرم یاد دہانی کا مختصر پیغام لکھیں (بقایا رقم ڈیٹا کے مطابق)۔ صرف پیغام کا متن دیں۔",
        "praise_msg": "والدین کو بچے کی اچھی کارکردگی پر مبارکباد کا مختصر پیغام لکھیں۔ صرف پیغام کا متن دیں۔",
    }
    if mode not in tasks:
        abort(400)
    ok, text = ai_ask(AI_SYSTEM, tasks[mode] + f"\nمدرسے کا نام: {get_setting('madrasa_name')}\n\nڈیٹا:\n" + student_brief(s))
    if not ok:
        return jsonify(ok=False, text=text)
    wa = wa_link(s.phone, text.strip()) if mode.endswith("_msg") else ""
    return jsonify(ok=True, text=text.strip(), wa=wa)
