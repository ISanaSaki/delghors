# دل‌قرص | Del-Ghors

وب‌اپ فارسی برای مدیریت دارو و نوبت دکتر سالمندان، همراه با خانواده‌شان.

**وضعیت:** قرارداد تأیید شده و فاز ۱ در جریان است. اسکلت بک‌اند
(`P1-BE-01`)، پایه‌ی دیتابیس و Alembic (`P1-BE-02`)، احراز هویت همراه
(`P1-BE-03`) و پروفایل‌ها، پیش‌نویس و تنظیمات (`P1-BE-04`) آماده‌اند؛ رابط
کاربری هنوز نوشته نشده است.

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
