@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
call "%~dp0runtime.cmd" || exit /b 1
if not exist "%~dp0simulator\offline.py" (
    echo 找不到本地离线模拟器。 1>&2
    exit /b 1
)
"%DUEL_PY%" -I -B -X utf8 -c "import runpy,sys,os; sys.argv.pop(0); sys.path.insert(0,os.path.dirname(sys.argv[0])); runpy.run_path(sys.argv[0],run_name='__main__')" "%~dp0simulator\offline.py" %*
exit /b %ERRORLEVEL%
