@echo off
echo ============================================
echo  Revanagiri Website - Installing dependencies
echo ============================================
echo.

if not exist venv (
    echo Creating virtual environment...
    python -m venv venv
)

echo Activating virtual environment...
call venv\Scripts\activate.bat

echo Installing required packages...
pip install -r requirements.txt

echo.
echo ============================================
echo  Done! Dependencies installed.
echo  Next: run start.bat to launch the site
echo ============================================
pause
