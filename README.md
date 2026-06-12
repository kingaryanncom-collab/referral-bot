# 🤖 TABReferral Bot

ربات تلگرام پیشرفته برای تبادل لینک‌های رفرال بین کاربران به‌صورت رندوم.

---

## 📁 ساختار پروژه

```
TABReferral_bot/
├── main.py              # نقطه ورود ربات
├── config.py            # تنظیمات و متغیرها
├── db.py                # لایه دیتابیس (SQLite)
├── matchmaking.py       # موتور مچ‌میکینگ
├── handlers/
│   ├── start.py         # /start و ثبت لینک
│   ├── match.py         # /match، /cancel، تایید، گزارش
│   └── profile.py       # /profile، /leaderboard
├── admin/
│   └── panel.py         # /admin پنل ادمین
├── requirements.txt
├── Dockerfile
└── .env.example
```

---

## ⚙️ نصب و راه‌اندازی

### پیش‌نیازها
- Python 3.11+
- pip

### مراحل

```bash
# ۱. کلون یا کپی پروژه
cd TABReferral_bot

# ۲. ساخت محیط مجازی (اختیاری)
python -m venv venv
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows

# ۳. نصب وابستگی‌ها
pip install -r requirements.txt

# ۴. تنظیم متغیرهای محیطی
cp .env.example .env
# فایل .env را ویرایش کنید

# ۵. اجرا
python main.py
```

---

## 🔧 تنظیمات (.env)

```env
BOT_TOKEN=YOUR_BOT_TOKEN
ADMIN_IDS=123456789,987654321   # آیدی عددی ادمین‌ها
DB_PATH=bot.db
```

---

## 🚀 دیپلوی روی Railway

1. پروژه را به GitHub پوش کنید
2. در Railway روی **New Project > Deploy from GitHub** کلیک کنید
3. متغیرهای `BOT_TOKEN` و `ADMIN_IDS` را در بخش Variables اضافه کنید
4. دیپلوی خودکار انجام می‌شود

---

## 🚀 دیپلوی روی VPS

```bash
# نصب Docker
apt install docker.io -y

# بیلد
docker build -t tabreferral .

# اجرا با محیط .env
docker run -d --env-file .env --name tabreferral tabreferral
```

---

## 📋 دستورات ربات

| دستور | توضیح |
|-------|-------|
| `/start` | شروع و ثبت‌نام |
| `/match` | ورود به صف مچ |
| `/cancel` | خروج از صف |
| `/profile` | مشاهده پروفایل |
| `/leaderboard` | برترین کاربران |
| `/setlink` | ثبت لینک رفرال |
| `/admin` | پنل ادمین (فقط ادمین) |

---

## 🎯 ویژگی‌های اصلی

- **مچ رندوم دو نفره** با الگوریتم shuffle
- **سیستم تایید** (هر دو باید تایید کنند)
- **Timeout** برای مچ (۵ دقیقه) و صف (۱۰ دقیقه)
- **امتیازدهی** و **سیستم سطح** (۵ سطح)
- **ضد تقلب**: محدودیت روزانه، فاصله زمانی بین درخواست‌ها
- **عضویت اجباری** در کانال (بعد از اولین مچ)
- **پنل ادمین**: آمار، بلاک، پیام همگانی

---

## 🔐 امنیت

- هر کاربر فقط با کاربر جدید مچ می‌شود (جلوگیری از تکرار)
- جلوگیری از مچ با خود
- محدودیت ۲۰ مچ در روز
- ۳۰ ثانیه فاصله بین درخواست‌ها
- اعتبارسنجی URL لینک رفرال
