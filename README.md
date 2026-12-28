# دل‌قرص | Del-Ghors

وب‌اپ فارسی برای مدیریت دارو و نوبت دکتر سالمندان، همراه با خانواده‌شان.

**وضعیت:** قرارداد تأیید شده و فاز ۱ در جریان است. اسکلت بک‌اند
(`P1-BE-01`) و پایه‌ی دیتابیس و Alembic (`P1-BE-02`) آماده است؛
رابط کاربری هنوز نوشته نشده است.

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

## اجرا با Docker Compose

```powershell
docker compose up --build -d
curl.exe http://localhost:8000/health
docker compose down
```

در حالت توسعه، Compose برای متغیرهای ضروری مقدار موقت محلی دارد؛ برای
استقرار واقعی باید متغیرها از یک `.env` محلی (ثبت‌نشده در گیت) تأمین شوند.
