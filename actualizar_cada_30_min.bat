@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py
:loop
echo.
echo  [%date% %time%] Actualizando...
%PY% actualizar.py
echo  Proxima actualizacion en 30 minutos. Cerra esta ventana para frenar.
timeout /t 1800 /nobreak >nul
goto loop
