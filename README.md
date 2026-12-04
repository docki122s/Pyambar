<div align="center">
  <img src="docs/social-preview.png" alt="Dockigraph Messenger — product preview" width="100%">
  <h1>Dockigraph Messenger</h1>
  <p><strong>A self-hosted, Persian-first messaging platform with web, Android, social and cloud modules.</strong></p>
  <p>
    <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-blue.svg"></a>
    <img alt="Python" src="https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white">
    <img alt="Platform" src="https://img.shields.io/badge/Platforms-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey">
    <img alt="Release" src="https://img.shields.io/badge/Project%20version-7.0-6f42c1">
  </p>
  <p>Web app · Android app · Groups & channels · Voice/video · Games · Cloud Drive · Ghab social</p>
</div>

> **Project status:** This repository is a community-facing source release of Dockigraph v7.0. The project includes substantial functionality and test scripts, but it has not been independently security-audited or validated as a production-ready public service. Review the deployment and security notes before exposing a server to the internet.

## Overview

Dockigraph is a self-hosted messaging system designed around a Persian right-to-left experience. The main service provides real-time messaging and a web interface; an Android application is included, alongside two companion services that can be launched with the main app.

### Highlights

- **Messaging:** private chats, groups, channels, replies, forwarding, editing, pinned messages, saved messages, folders and archive.
- **Reactions & rich content:** multiple reactions, animated effects, stickers, voice messages, files, polls and quiz-style polls.
- **Calls & shared activities:** voice/video calls, group calls, watch/listening rooms and built-in games (chess, Mafia and Mensch).
- **Web app:** installable PWA, responsive interface, Persian RTL layout and local assets.
- **Android:** Kotlin application with native and WebView-based screens. See [`android/README-android.md`](android/README-android.md).
- **Cloud Drive:** companion file-storage service with single sign-on integration.
- **Ghab (قاب):** companion social service for posts, stories, profiles and media.

Feature availability can depend on the selected launcher options, installed optional dependencies, browser permissions and deployment configuration.

## Screenshots

| Chat list | Channel & conversation |
|---|---|
| ![Chat list](docs/screenshots/chat-list.jpg) | ![Channel chat](docs/screenshots/channel-chat.jpg) |
| **Sign-in** | **Cloud Drive** |
| ![Sign-in](docs/screenshots/login.jpg) | ![Cloud Drive](docs/screenshots/cloud-drive.jpg) |

More screenshots are available in [`docs/screenshots/`](docs/screenshots/).

## Quick start

### Windows

1. Install **Python 3.9 or newer** from [python.org](https://www.python.org/downloads/). On Windows, enable **Add Python to PATH** during setup.
2. Download or clone this repository.
3. Double-click `start.bat`.
4. On the first run, the launcher creates a local `.venv` and installs the dependencies listed in `requirements-all.txt` (internet access may be required if the bundled `wheels/` directory is empty).

### Linux / macOS

1. Install **Python 3.9 or newer** and its `venv` support.
2. Clone or extract this repository, then open a terminal in the project directory.
3. Run:

   ```bash
   chmod +x start.sh
   ./start.sh
   ```

   The launcher creates `.venv` and prepares the required packages on first run.

### Manual setup

If you prefer to manage the Python environment yourself:

```bash
python3 -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-all.txt
python start.py
```

When the launcher is ready, open the local web address printed in the terminal. The default web interface is `https://127.0.0.1:8081` when HTTPS is available.

## Services and default ports

| Component | Default port | Purpose |
|---|---:|---|
| Main TCP/TLS service | `8765` | Native client / internal messaging protocol |
| Web app + WebSocket gateway | `8081` | Browser and PWA interface |
| Cloud Drive | `8082` | Companion cloud-storage service |
| Ghab (قاب) | `8084` | Companion social service |

The launcher can bind the main services to the LAN so other devices can connect. Use `--local` to restrict the launcher to the local machine. Ports can be overridden for the companion services with `DOCKIGRAPH_DRIVE_PORT` and `DOCKIGRAPH_GHAB_PORT`.

### Launcher options

```bash
python start.py --local                 # local machine only
python start.py --http                   # use HTTP instead of HTTPS (not recommended)
python start.py --no-drive               # do not launch Cloud Drive
python start.py --no-ghab                # do not launch Ghab
python start.py --no-datasheet           # skip the desktop data-sheet window
python start.py --no-install              # do not attempt automatic dependency installation
python start.py --browser                 # open the web app in a browser
```

Options can be combined, for example `python start.py --local --no-ghab`.

## Android app

The Android project is in [`android/`](android/). For building an APK, configuring a signing key, installing the app and connecting it to a server, follow the [Android guide](android/README-android.md).

The included GitHub Actions workflow can build a debug APK when manually triggered. A release APK signed with your own permanent key requires configuring the documented repository secrets first. Never commit a keystore or signing passwords.

## Configuration, data and backups

- Runtime databases, uploads, generated certificates, logs and service secrets belong under `data/` or the companion services' data directories.
- Runtime data and signing materials are excluded by `.gitignore`; keep those exclusions in place.
- Back up the runtime data directories before upgrading or moving a server. Do not overwrite or delete your live `data/` directory when replacing application files.
- Cloud Drive has a sample environment file at [`cloud-drive/.env.example`](cloud-drive/.env.example). Copy it to a local `.env` only when configuring that service, and replace every example/empty secret with a strong random value.
- Do not publish real passwords, API tokens, private keys, certificates, database files, user uploads or personal information.

## Security and deployment warning

Dockigraph handles private messages, accounts and uploaded files. Treat a fresh installation as a development/self-hosting setup until you have reviewed the code and hardened the deployment.

- The launcher may create a **self-signed HTTPS certificate**. Browsers will warn about it; that warning is not equivalent to a publicly trusted TLS certificate.
- Do not expose the default ports directly to the public internet without a deployment review. For an internet-facing deployment, use a properly configured reverse proxy and publicly trusted TLS, firewall rules, strong unique secrets, secure backups and monitoring.
- Change all administrator credentials and secrets before use. Never reuse production credentials in tests.
- Keep Python and dependencies updated. Review the security notes in [`SECURITY.md`](SECURITY.md) before reporting or deploying.
- The MIT license does not constitute a security guarantee, warranty or compliance certification.

## Tests and development

The repository contains Python test scripts (`test_*.py`), Cloud Drive tests under `cloud-drive/tests/`, and Android JVM tests under `android/jvmtest/`. Several top-level test scripts start local services and create temporary databases; run them in an isolated development environment, not against a live instance.

A syntax-only check for the Python sources:

```bash
python -m compileall -q .
```

For architecture, protocol details and development conventions, see [`DEVELOPER_GUIDE.md`](DEVELOPER_GUIDE.md). For the existing Persian user manual, see [`docs/MANUAL.fa.md`](docs/MANUAL.fa.md); parts of that manual describe earlier releases and should be cross-checked against v7.0 behavior.

## Contributing

Bug reports, reproducible test cases, documentation improvements and focused pull requests are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) before opening a pull request. Please do not include private user data, production database files, credentials or generated signing assets.

## License

Dockigraph is released under the [MIT License](LICENSE).

---

## فارسی

**چاکتوربت** یک پیام‌رسان خودمیزبان با رابط فارسی و راست‌چین است. این مخزن شامل سرور اصلی، وب‌اپ/PWA، اپ اندروید و دو سرویس جانبی «فضای ابری» و «قاب» است.

### امکانات شاخص

- گفت‌وگوی خصوصی، گروه و کانال، پاسخ و بازنشر پیام، پیام ذخیره‌شده و پوشه‌بندی گفتگوها
- واکنش‌های چندگانه و متحرک، استیکر، پیام صوتی، فایل، نظرسنجی و آزمون
- تماس صوتی و تصویری، اتاق تماشا/گوش‌دادن و بازی‌های شطرنج، مافیا و منچ
- وب‌اپ قابل نصب (PWA) و اپ اندروید
- فضای ابری و شبکه اجتماعی قاب با ورود یکپارچه

### راه‌اندازی سریع

- **ویندوز:** پایتون ۳٫۹ یا جدیدتر را نصب کن و `start.bat` را اجرا کن.
- **لینوکس/مک:** در پوشه پروژه دستورهای `chmod +x start.sh` و سپس `./start.sh` را اجرا کن.
- در اجرای اول، محیط مجازی و وابستگی‌ها آماده می‌شوند. اگر پوشه `wheels/` بسته‌های لازم را نداشته باشد، اتصال اینترنت برای دریافت وابستگی‌ها لازم است.

آدرس وب پیش‌فرض پس از راه‌اندازی در ترمینال نمایش داده می‌شود (معمولاً `https://127.0.0.1:8081`). پورت‌های پیش‌فرض سرویس‌ها: `8765`، `8081`، `8082` و `8084`.

**نکته امنیتی:** گواهی HTTPS پیش‌فرض ممکن است خودامضا باشد. قبل از انتشار روی اینترنت، تنظیم TLS معتبر، فایروال، رمزهای قوی، پشتیبان‌گیری و بررسی امنیتی مستقل ضروری است. فایل‌های دیتابیس، آپلودها، کلیدها و رمزهای واقعی را در Git قرار نده.

برای جزئیات بیشتر راهنمای [اپ اندروید](android/README-android.md)، [راهنمای توسعه](DEVELOPER_GUIDE.md)، [راهنمای فارسی](docs/MANUAL.fa.md) و [سیاست امنیتی](SECURITY.md) را ببین.
