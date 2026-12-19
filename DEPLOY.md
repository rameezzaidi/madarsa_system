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
