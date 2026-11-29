
@echo off
title SKYNOVAX - SOFTWARE SETUP

echo =====================================
echo       SKYNOVAX SOFTWARE SETUP
echo =====================================
echo.

where python >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON=python"
    goto INSTALL
)

where py >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON=py"
    goto INSTALL
)

echo Python was not found.
echo Please install Python 3.11 or newer.
echo https://www.python.org/downloads/
echo.
pause
exit /b 1

:INSTALL
echo Python detected.
echo Installing required libraries...
echo.

%PYTHON% -m pip install --upgrade pip
%PYTHON% -m pip install -r "%~dp0requirements.txt"

if errorlevel 1 (
    echo.
    echo Installation failed. Check your internet connection.
    pause
    exit /b 1
)

echo.
echo =====================================
echo       SETUP COMPLETED!
echo =====================================
echo.
pause
