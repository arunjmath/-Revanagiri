@echo off
echo ============================================
echo  Starting Revanagiri Website
echo ============================================
echo.

call venv\Scripts\activate.bat
start http://localhost:5000
python app.py

pause
