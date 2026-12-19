# آن لائن چلانے کی گائیڈ (Railway یا VPS)

## Railway (آسان)
1. کوڈ GitHub پر ڈالیں ← Railway میں New Project ← Deploy from GitHub.
2. **PostgreSQL** شامل کریں (Add → Database → PostgreSQL) — `DATABASE_URL` خود لگ جاتا ہے۔
3. **Volume** بنائیں اور `/data` پر ماؤنٹ کریں (طلبہ کی تصاویر اور بیک اپ یہاں رہیں گے؛ ورنہ ہر ڈپلائے پر ضائع ہوں گی)۔
4. Variables میں یہ لگائیں:
   - `SECRET_KEY` = لمبا بے ترتیب متن
   - `COOKIE_SECURE` = `1`
   - `INSTANCE_DIR` = `/data`
   - `INITIAL_ADMIN_PASSWORD` = مضبوط پاس ورڈ
   - `TZ_NAME` = `Asia/Karachi`
5. ڈپلائے ہو جائے تو Domain کھولیں؛ HTTPS خود ہوتا ہے (کیمرہ/QR اور PWA کے لیے ضروری)۔
6. `superadmin` سے لاگ ان کر کے پاس ورڈ بدلیں (سسٹم خود بدلوائے گا اگر ڈیفالٹ تھا)۔
7. بیک اپ: PostgreSQL کا اپنا بیک اپ (Railway Backups) آن کریں۔ تصاویر کے لیے `/data/uploads` کی کاپی کبھی کبھی لیں۔

## VPS (Ubuntu) — Docker
```
docker build -t madrasa .
docker run -d --restart=always -p 8000:8000 -v /srv/madrasa:/data --env-file .env madrasa
```
سامنے Nginx/Caddy لگا کر HTTPS (Let's Encrypt) لگائیں۔ ڈاکر امیج میں `pg_dump` شامل ہے، لہٰذا PostgreSQL ہو تو روزانہ خودکار بیک اپ `/data/backups` میں بنے گا۔

## ایک سے زیادہ مدرسے / شاخیں
ہر مدرسے کے لیے الگ ڈپلائمنٹ (الگ `DATABASE_URL` اور `INSTANCE_DIR`) سب سے محفوظ اور آسان ہے۔ ایک ہی ڈیٹا بیس میں کئی شاخیں (branch_id) اس ورژن میں نہیں ہیں۔

## Neon (PostgreSQL) سیٹ اپ
1. Neon میں پروجیکٹ بنائیں، ٹیبلز پہلی بار ایپ چلنے پر خود بن جاتے ہیں (create_all) اور سپر ایڈمن بھی خود بنتا ہے۔
2. ایپ کے ماحول (`.env` یا Vercel/Railway/Render کے Environment Variables) میں رکھیں:
   - `DATABASE_URL=postgresql://USER:PASSWORD@HOST/neondb?sslmode=require`
   - `SECRET_KEY=` (لمبی random قدر) اور `COOKIE_SECURE=1`
3. `.env` کبھی GitHub پر اپ لوڈ نہ کریں (`.gitignore` میں شامل ہے)۔
4. بیک اپ: PostgreSQL میں ایپ `pg_dump` سے بیک اپ بناتی ہے (اگر سرور پر موجود ہو)؛ ورنہ Neon کنسول کا Restore/Branch استعمال کریں۔

## Vercel پر چلانا (کوئی کمانڈ نہیں)
1. vercel.com ← Add New ← Project ← GitHub ریپو `madarsa_system` منتخب کریں (Framework: Flask یا Other، سب ڈیفالٹ؛ انٹری فائل جڑ والی app.py ہے)۔
2. Settings ← Environment Variables میں یہ رکھیں:
   - `DATABASE_URL` = Neon کا pooled کنکشن اسٹرنگ
   - `SECRET_KEY` = لمبا random متن
   - `INITIAL_ADMIN_PASSWORD` = سپر ایڈمن کا پہلا پاس ورڈ (اختیاری)
   - اختیاری: `GEMINI_API_KEY` یا `GROQ_API_KEY`
3. Deploy دبائیں۔ Vercel پر `COOKIE_SECURE`، `NO_SCHEDULER` اور `/tmp` والا فولڈر ایپ خود سیٹ کرتی ہے۔
4. نوٹ: سرورلیس میں خودکار بیک اپ/ریمائنڈر شیڈولر نہیں چلتا (Neon کا اپنا بیک اپ/Restore استعمال کریں)، اور تصاویر ڈیٹا بیس میں محفوظ ہوتی ہیں۔
