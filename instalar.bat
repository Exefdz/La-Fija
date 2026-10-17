@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo.
echo  Instalando lo necesario (nba_api y requests)...
echo.
where py >nul 2>nul && (py -m pip install --upgrade nba_api requests) || (python -m pip install --upgrade nba_api requests)
echo.
echo  Listo. Ahora hace doble clic en actualizar.bat
pause
