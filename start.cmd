@echo off
setlocal
chcp 65001 >nul
set "APP=E:\Games\Tools\ok-ww\data\apps\ok-ww"
if not exist "%APP%\working\ok_tasks\BlockDuelTask.py" goto missing
if not exist "%APP%\python\python.exe" goto missing
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
"%APP%\python\python.exe" -B -s -u "%~dp0cloud.py" "%APP%\working"
set "RC=%ERRORLEVEL%"
goto done
:missing
echo 未找到 OKWW 或方块对决任务，请检查安装目录。
set "RC=1"
:done
echo.
echo 任务已结束，可关闭此窗口。
pause >nul
exit /b %RC%
