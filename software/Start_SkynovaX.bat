
@echo off
title SKYNOVAX - STARTING SYSTEM

cd /d "%~dp0"

echo =====================================
echo          SKYNOVAX SYSTEM
echo =====================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo Python is not installed or not in PATH.
    echo Run Setup_SkynovaX.bat after installing Python.
    pause
    exit /b 1
)

echo Starting sensor logger...
start "SkynovaX Sensor Logger" cmd /k python SkynovaX_Logger.py

timeout /t 3 /nobreak >nul

echo Starting dashboard...
start "SkynovaX Dashboard" cmd /k python -m streamlit run SkynovaX_Dashboard.py

timeout /t 5 /nobreak >nul

start "" http://localhost:8501

echo.
echo SKYNOVAX IS RUNNING.
echo Keep both command windows open.
echo Close them when finished.
echo.
pause
