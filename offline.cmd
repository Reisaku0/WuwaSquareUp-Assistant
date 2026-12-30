@echo off
setlocal
chcp 65001 >nul
set "PY=E:\Games\Tools\ok-ww\data\apps\ok-ww\python\python.exe"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "SIM=%~dp0simulator\offline.py"
if not exist "%PY%" goto missing
if not exist "%SIM%" goto missing
"%PY%" -B -s -X utf8 "%SIM%" %*
if errorlevel 1 goto failed
exit /b 0
:missing
echo 找不到本地 Python 或离线模拟器。
:failed
echo 离线推演未完成，可以查看上方的错误信息。
pause >nul
exit /b 1
