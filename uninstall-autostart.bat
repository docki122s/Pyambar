@echo off
chcp 65001 >nul
title Dockigraph - remove auto start
set "F=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Dockigraph-autostart.vbs"
if exist "%F%" del /q "%F%"
if exist "%F%" goto bad
echo.
echo   DONE. Dockigraph will no longer start with Windows.
echo   انجام شد. دیگه با ویندوز خودکار اجرا نمی‌شه.
echo.
pause
exit /b
:bad
echo.
echo   FAILED to remove: %F%
pause
