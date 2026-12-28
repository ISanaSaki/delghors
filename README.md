# دل‌قرص | Del-Ghors

وب‌اپ فارسی برای مدیریت دارو و نوبت دکتر سالمندان، همراه با خانواده‌شان.

**وضعیت:** قرارداد تأیید شده و فاز ۱ در جریان است. اسکلت بک‌اند
(`P1-BE-01`) آماده است؛ رابط کاربری هنوز نوشته نشده است.

- Backend: FastAPI, PostgreSQL
- Frontend: React, TypeScript
- Mobile (later): Capacitor

این برنامه جایگزین پزشک یا داروساز نیست.

## اجرای بک‌اند (توسعه محلی)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
```

برای اجرای مستقیم API، فایل `backend/.env` را با نام‌های موجود در
`backend/.env.example` و مقدارهای محلی بسازید، سپس:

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
