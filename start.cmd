@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
call "%~dp0runtime.cmd" || exit /b 1
"%DUEL_PY%" -I -B -u -X utf8 "%~dp0cloud.py" "%DUEL_APP%\working" %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" pause >nul
exit /b %RC%
