@echo off
chcp 65001 >nul
echo ===============================================================
echo   FinansTakip - Kisisel Finans ve Harcama Takip Web Uygulamasi
echo   Sivas Bilim ve Teknoloji Universitesi - CENG 371
echo   Ogrenci: Emir Kidir (230201056)
echo ===============================================================
echo.
python manage.py migrate
python manage.py seed_demo
echo.
echo Tarayicinizda http://127.0.0.1:8000 adresini acabilirsiniz...
start http://127.0.0.1:8000
python manage.py runserver 127.0.0.1:8000
pause
