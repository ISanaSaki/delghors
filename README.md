# دل‌قرص | Del-Ghors

وب‌اپ فارسی برای مدیریت دارو و نوبت دکتر سالمندان، همراه با خانواده‌شان.

**وضعیت:** قرارداد تأیید شده است. پیاده‌سازی بک‌اند فاز ۱ تا `P1-BE-12`
انجام شده و برای بازبینی ثبت شده است؛ زیرساخت فرانت‌اند (`P1-FE-01`) در حال
پیاده‌سازی است.

- Backend: FastAPI, PostgreSQL
- Frontend: React, TypeScript
- Mobile (later): Capacitor

این برنامه جایگزین پزشک یا داروساز نیست.

## اجرای بک‌اند (توسعه محلی)

فایل `backend/.env` را با نام‌های موجود در `backend/.env.example` و
مقدارهای محلی بسازید (این فایل در گیت ثبت نمی‌شود).

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
docker compose -f ..\docker-compose.yml up -d db
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
```

تست‌های دیتابیس به PostgreSQL روی `localhost:5433` (پورت میزبان کانتینر
`db`) نیاز دارند و دیتابیس `delghors_test` را خودشان می‌سازند (یا از
`TEST_DATABASE_URL` استفاده می‌کنند). مهاجرت‌ها با Alembic در
`backend/alembic` هستند:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade base
```

برای اجرای مستقیم API:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

سلامت سرویس: `http://localhost:8000/health`

## پروفایل‌ها، پیش‌نویس و تنظیمات

مسیرهای `/api/v1/care-profiles` (فهرست و ساخت) و
`/api/v1/care-profiles/{profile_id}` (خواندن و ویرایش) پیاده‌سازی شده‌اند.
ساخت پروفایل یک پیش‌نویس `pending_activation` با جعبه‌ی دارو (۲، ۴ یا ۶ خانه؛
پیش‌فرض ۴)، پیوند `setup` برای سازنده و مهلت ۷ روزه می‌سازد. پیش‌نویس تا
فعال‌شدن هیچ رویداد دوزی ندارد و پس از انقضا به‌صورت تنبل (lazy) همراه با
داده‌های وابسته حذف می‌شود و فقط ردیف حسابرسی با شناسه‌ی پروفایل می‌ماند.

تنظیمات مجاز: نام نمایشی ۱ تا ۸۰ نویسه، منطقه‌ی زمانی معتبر IANA، پنجره‌ی
دوز ۱۵ تا ۲۴۰ دقیقه و «بعداً» ۵ تا ۶۰ دقیقه و کمتر از پنجره‌ی دوز. تغییر
تنظیمات روی پروفایل فعال ابتدا تا زمان فعلی catch-up می‌کند و فقط رویدادهای
آینده را بازتولید یا به‌روزرسانی می‌کند؛ تغییر منطقه‌ی زمانی که نوبت جدید
امروز برای داروی تأییدشده‌ی امروز بسازد، بدون
`confirm_duplicate_today=true` با `409 duplicate_today_warning` متوقف می‌شود.

## ورود سالمند، رضایت و نشست

همراه سازنده‌ی پیش‌نویس (یا مدیر فعال) با
`POST /api/v1/care-profiles/{profile_id}/elder-login-codes` یک کد شش‌رقمی
یک‌بارمصرف با اعتبار ۵ دقیقه و پیوند/QR اختصاصی پروفایل می‌سازد؛ کد فقط به‌صورت
هش HMAC-SHA-256 ذخیره می‌شود و هر کد جدید کدهای قبلی را باطل می‌کند. سالمند
با `POST /api/v1/auth/elder/redeem` (شناسه‌ی چالش + کد) وارد می‌شود؛ خطای کد
نادرست، منقضی، مصرف‌شده یا باطل‌شده یکسان و `401 invalid_or_expired_code`
است. هر ورود جدید، نشست سالمند قبلی همان پروفایل را جایگزین می‌کند و رویداد
جایگزینی در حسابرسی ثبت می‌شود.

سالمندِ پیش‌نویس فقط به `GET/POST /api/v1/elder/consent`، `GET /api/v1/auth/me`،
`POST /api/v1/auth/refresh` و `POST /api/v1/auth/logout` دسترسی دارد. پذیرش
رضایت پروفایل را فعال می‌کند و رویدادهای دوز را فقط برای زمان‌های بعد از
اکنون می‌سازد؛ رد رضایت پیش‌نویس را همراه با همه‌ی داده‌های وابسته حذف می‌کند
و کوکی‌ها را پاک می‌کند.

نشست سالمند ۳۶۵ روزه و لغزان است: `dg_refresh` (اوپک ۲۵۶ بیتی، `HttpOnly`)
و `dg_csrf` در طول نشست ثابت می‌مانند و در هر استفاده‌ی موفق یا `refresh` تمدید
می‌شوند؛ retry پس از گم‌شدن پاسخ refresh نشست را باطل نمی‌کند. در فاز ۱ کد
بازیابی چاپی یا passkey وجود ندارد؛ اگر هیچ همراه فعالی نباشد، خروج سالمند
بدون تأیید صریح `{"confirm_no_manager": true}` با
`409 logout_confirmation_required` متوقف می‌شود و پس از خروج، ورود مجدد فقط با
کد جدیدی که همراه می‌سازد ممکن است.

## لغو و بازگرداندن رضایت همراه

فقط سالمندِ پروفایل فعال به این مسیرها دسترسی دارد (همراه `403 forbidden` و
نشست سالمندِ در انتظار رضایت `409 profile_not_active` می‌گیرد):

- `GET /api/v1/care-profiles/{profile_id}/companions` فهرست صفحه‌بندی‌شده‌ی
  همراهان پروفایل را به ترتیب `created_at` و `id` برمی‌گرداند و پیوندهای
  لغوشده را هم شامل می‌شود تا سالمند بتواند دوباره اجازه بدهد.
- `POST /api/v1/care-profiles/{profile_id}/companions/{link_id}/revoke` پیوند
  را `revoked` می‌کند، `consent_revoked_at` را ثبت می‌کند و همه‌ی چالش‌های
  ورود استفاده‌نشده‌ی پروفایل را باطل می‌کند؛ داده و نشست سالمند دست‌نخورده
  می‌ماند و درخواست بعدی همراه روی مسیرهای پروفایل `404` می‌گیرد. تکرار لغو
  بی‌اثر است و `consent_revoked_at` و حسابرسی را دوباره تغییر نمی‌دهد.
- `POST /api/v1/care-profiles/{profile_id}/companions/{link_id}/grant` فقط
  همان پیوند لغوشده را دوباره `active` می‌کند
  (`consent_granted_at=now`، `consent_revoked_at=null`، نقش همان `manager`)
  و همراه جدیدی نمی‌سازد؛ فراخوانی روی پیوند فعال بی‌اثر و روی پیوند `setup`
  با `409 link_not_revoked` رد می‌شود. در فاز ۱ مسیر افزودن همراه جدید وجود
  ندارد.

لغو آخرین همراه فعال، `has_active_manager=false` و `no_manager_warning=true`
را در پروفایل فعال می‌کند و محافظ خروج سالمند (بخش پیشین) را فعال می‌کند تا
وقتی سالمند دوباره اجازه بدهد.

## احراز هویت همراه

مسیرهای احراز هویت زیر `/api/v1/auth` هستند: ثبت‌نام
(`POST /companion/register`)، ورود (`POST /companion/login`)، تازه‌سازی
(`POST /refresh`)، خروج (`POST /logout`) و اطلاعات نشست (`GET /me`).
نشست با access token پانزده‌دقیقه‌ای و کوکی چرخشی `dg_refresh` (سی روز)
مدیریت می‌شود؛ `refresh` و `logout` هدر `X-CSRF-Token` برابر کوکی
`dg_csrf` می‌خواهند.

بازیابی رمز عبور از طریق کاربر خودکار انجام نمی‌شود و هیچ مسیر عمومی برای
آن وجود ندارد. اپراتور سرور با دستور زیر (بدون ارسال رمز در آرگومان یا
متغیر محیطی) رمز جدید را دو بار با ورودی مخفی می‌گیرد، رمز را عوض می‌کند و
همه‌ی نشست‌های همراه آن کاربر را باطل می‌کند:

```powershell
docker compose exec api python -m app.cli reset-companion-password --username <username>
# یا در محیط مجازی بک‌اند:
.\.venv\Scripts\python.exe -m app.cli reset-companion-password --username <username>
```

## اجرا با Docker Compose

```powershell
docker compose up --build -d
docker compose exec api alembic upgrade head
curl.exe http://localhost:8000/health
docker compose down
```

در حالت توسعه، Compose برای متغیرهای ضروری مقدار موقت محلی دارد؛ برای
استقرار واقعی باید متغیرها از یک `.env` محلی (ثبت‌نشده در گیت) تأمین شوند.

## اجرای فرانت‌اند (توسعه محلی)

ابتدا API را روی `http://localhost:8000` اجرا کنید، سپس در ترمینال جدا:

```powershell
cd frontend
npm ci
npm run dev
```

Vite درخواست‌های `/api` را به API محلی هدایت می‌کند. کنترل‌های پروژه:

```powershell
npm run lint
npm run typecheck
npm test
npm run build
```

پس از تغییر OpenAPI بک‌اند، API محلی را اجرا و typeهای فرانت‌اند را دوباره
تولید کنید:

```powershell
npm run generate:api
```
