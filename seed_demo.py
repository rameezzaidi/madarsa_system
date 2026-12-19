"""ڈیمو ڈیٹا:  python seed_demo.py
(پہلے سے ڈیٹا ہو تو دوبارہ نہیں بناتا)"""
import random
from datetime import timedelta
from app import (app, db, User, Category, Student, Attendance, Fee, Payment,
                 new_token, today, now, period_options, set_setting)

NAMES = ["محمد احمد", "عبداللہ", "حسن علی", "حسین رضا", "ابراہیم", "اسماعیل", "یوسف", "زکریا",
         "عمر فاروق", "عثمان غنی", "بلال", "سلمان", "حمزہ", "طلحہ", "زبیر", "انس", "خالد", "عمار", "فہد"]
FATHERS = ["محمد اسلم", "عبدالرحمٰن", "غلام مصطفیٰ", "محمد یوسف", "عبدالکریم", "محمد ریاض"]


def user(username, name, role, pw, phone=""):
    u = User.query.filter_by(username=username).first()
    if not u:
        u = User(username=username, name=name, role=role, phone=phone)
        u.set_password(pw)
        db.session.add(u)
        db.session.flush()
    return u


with app.app_context():
    if Student.query.count():
        print("ڈیٹا پہلے سے موجود ہے — ڈیمو نہیں بنایا گیا")
        raise SystemExit
    set_setting("madrasa_name", "جامعہ دارالقرآن")
    set_setting("tagline", "علم و عمل کا گہوارہ")
    user("admin", "منتظم مدرسہ", "admin", "admin123")
    t1 = user("teacher1", "قاری عبدالرحمٰن", "teacher", "teacher123", "03001234567")
    t2 = user("teacher2", "قاری محمد یوسف", "teacher", "teacher123", "03111234567")
    parents = [user(f"parent{i}", f"{FATHERS[i - 1]}", "parent", "parent123", f"0300{1000000 + i}") for i in range(1, 7)]
    hifz = Category(name="حفظ", fee=1000, teacher_id=t1.id)
    nazra = Category(name="ناظرہ", fee=500, teacher_id=t2.id)
    qaida = Category(name="قاعدہ", fee=400, teacher_id=t2.id)
    db.session.add_all([hifz, nazra, qaida])
    db.session.flush()
    cats = [hifz, nazra, qaida]
    studs = []
    for i, n in enumerate(NAMES, 1):
        c = cats[i % 3]
        p = parents[i % len(parents)]
        s = Student(roll_no=f"{i:04d}", name=n, father_name=p.name, category_id=c.id, parent_id=p.id,
                    phone=p.phone, monthly_fee=c.fee, qr_token=new_token(), address="کراچی")
        db.session.add(s)
        db.session.flush()
        studs.append(s)
    random.seed(7)
    for k in range(10):
        d = today() - timedelta(days=k)
        if d.weekday() == 4:  # جمعہ چھٹی
            continue
        for s in studs:
            for sess in ("morning", "zuhr"):
                r = random.random()
                st = "present" if r < .86 else ("absent" if r < .95 else "leave")
                db.session.add(Attendance(student_id=s.id, date=d, session=sess, status=st,
                                          method=random.choice(["qr", "manual"]), marked_by=t1.id, marked_at=now()))
    cur = today().strftime("%Y-%m")
    prev = (today().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    for per in (prev, cur):
        for s in studs:
            f = Fee(student_id=s.id, title="ماہانہ فیس", period=per, amount=s.monthly_fee)
            db.session.add(f)
            db.session.flush()
            r = random.random()
            if r < .6:
                db.session.add(Payment(fee_id=f.id, amount=f.net, received_by=1, receipt_no=f"R-D{f.id:05d}"))
            elif r < .75:
                db.session.add(Payment(fee_id=f.id, amount=f.net // 2, received_by=1, receipt_no=f"R-D{f.id:05d}"))
    db.session.commit()
    # ---- نئے ماڈیولز کا ڈیمو ----
    import extras as X
    from datetime import timedelta as _td
    studs = Student.query.order_by(Student.id).all()
    adm = User.query.filter_by(username="admin").first()
    db.session.add_all([
        X.Notice(title="کل مدرسہ جلد بند ہو گا", body="جمعہ کے اجتماع کی وجہ سے چھٹی 12 بجے ہو گی۔", audience="all", pinned=True, by_name="مہتمم"),
        X.Notice(title="سہ ماہی امتحان", body="امتحان اگلے ہفتے شروع ہوں گے۔", audience="parents", by_name="مہتمم")])
    for i, st in enumerate(studs[:8]):
        for k, q in (("sabaq", "good"), ("sabqi", "average"), ("manzil", "excellent" if i % 3 else "weak")):
            db.session.add(X.Sabaq(student_id=st.id, date=today(), kind=k, text=f"پارہ {i % 5 + 1} رکوع {i % 4 + 1}", quality=q, teacher_id=adm.id))
        st.para_done = (i * 3) % 30
    ex = X.Exam(name="ماہانہ امتحان", date=today(), subjects="قرآن,تجوید,اردو,ریاضی", total_marks=50)
    db.session.add(ex); db.session.flush()
    for i, st in enumerate(studs[:10]):
        for j, sub in enumerate(ex.subj_list):
            db.session.add(X.Mark(exam_id=ex.id, student_id=st.id, subject=sub, obtained=max(8, 48 - i * 2 - j * 3)))
    e1 = X.Employee(name="قاری عبدالرحمن", designation="استاد", phone="03001112222", salary=30000, qr_token=X.new_staff_token())
    e2 = X.Employee(name="مولوی یوسف", designation="استاد", phone="03003334444", salary=25000, qr_token=X.new_staff_token())
    db.session.add_all([e1, e2]); db.session.flush()
    db.session.add(X.StaffAttendance(employee_id=e1.id, date=today(), status="present", method="qr"))
    db.session.add(X.Advance(employee_id=e2.id, amount=3000, note="ضرورت"))
    db.session.add(X.Expense(title="ماہانہ راشن", category="راشن / کھانا", amount=45000))
    db.session.add(X.Expense(title="بجلی کا بل", category="بجلی / گیس / پانی", amount=12000))
    d = X.Donation(donor="حاجی محمد اکرم", kind="zakat", amount=20000, receipt_no="D-DEMO-1")
    db.session.add(d)
    r1 = X.Room(name="کمرہ 1", capacity=6); db.session.add(r1); db.session.flush()
    for st in studs[:3]:
        st.is_boarder, st.room_id = True, r1.id
    for n, (wd, per, sub) in enumerate([(5, 1, "ناظرہ قرآن"), (5, 2, "تجوید"), (6, 1, "اردو"), (0, 1, "ریاضی"), (1, 1, "دینیات")]):
        db.session.add(X.TimetableSlot(category_id=studs[0].category_id, weekday=wd, period_no=per, start="08:00", end="08:45", subject=sub, teacher_name="قاری عبدالرحمن"))
    db.session.add(X.Note(student_id=studs[1].id, kind="discipline", text="کلاس میں دیر سے آیا", by_name="استاد"))
    db.session.commit()
    for _u in User.query.all():
        _u.must_change = False  # ڈیمو لاگ ان سیدھے چلیں (اصل استعمال میں ایسا نہ کریں)
    import extras2 as X2
    acc = User(username="accountant1", name="محاسب", role="accountant", phone="03005556666"); acc.set_password("acc12345"); acc.must_change = False
    db.session.add(acc)
    db.session.add_all([X2.Book(title="ریاض الصالحین", author="امام نووی", shelf="A1", copies=2), X2.Book(title="نور الایضاح", author="", shelf="B2", copies=1)])
    db.session.add_all([X2.Item(name="چاول", unit="کلو", qty=50, min_qty=20), X2.Item(name="آٹا", unit="کلو", qty=10, min_qty=30)])
    k = X2.Kitab(name="شرح وقایہ", category_id=studs[0].category_id, total_units=200, unit_name="صفحات"); db.session.add(k); db.session.flush()
    for i, st in enumerate(studs[:5]):
        db.session.add(X2.KitabProgress(student_id=st.id, kitab_id=k.id, done=20 + i * 25))
    db.session.add(X2.Admission(name="نیا طالب علم", father_name="ولد", phone="03001234500", wanted="حفظ"))
    db.session.commit()
    print("ڈیمو ڈیٹا بن گیا ✔")
    print("محاسب: accountant1/acc12345")
    print("لاگ ان:  superadmin/admin123 • admin/admin123 • teacher1/teacher123 • parent1/parent123")
