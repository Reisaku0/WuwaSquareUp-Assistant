@echo off
rem Called from a setlocal scope. Never guess another installation after an explicit override.
set "DUEL_APP="
set "DUEL_PY="
if defined OKWW_HOME (
    for %%D in ("%OKWW_HOME%" "%OKWW_HOME%\data\apps\ok-ww" "%OKWW_HOME%\..") do (
        if exist "%%~fD\python\python.exe" if exist "%%~fD\working\ok\task\task.py" (
            set "DUEL_APP=%%~fD"
            goto found
        )
    )
    echo OKWW_HOME 未指向有效的 OK-WW 安装目录。 1>&2
    exit /b 1
)
for %%D in ("%~dp0.." "%~dp0..\.." "%~dp0..\ok-ww" "%~dp0..\..\ok-ww" "E:\Games\Tools\ok-ww" "D:\Apps\ok-ww" "%LOCALAPPDATA%\Programs\ok-ww" "%ProgramFiles%\ok-ww") do (
    for %%A in ("%%~fD" "%%~fD\data\apps\ok-ww") do (
        if exist "%%~fA\python\python.exe" if exist "%%~fA\working\ok\task\task.py" (
            set "DUEL_APP=%%~fA"
            goto found
        )
    )
)
echo 未找到 OK-WW。可将本文件夹放在 ok-ww 旁，或将 OKWW_HOME 设为安装目录。 1>&2
exit /b 1
:found
set "DUEL_PY=%DUEL_APP%\python\python.exe"
exit /b 0
