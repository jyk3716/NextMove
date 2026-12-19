@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYEXE="
if exist ".runtime\Scripts\python.exe" (
    ".runtime\Scripts\python.exe" -S -c "import sqlite3,ssl" >nul 2>&1 && set "PYEXE=.runtime\Scripts\python.exe"
)
for %%V in (3.12 3.13 3.11) do if not defined PYEXE (
    py -%%V -S -c "import sqlite3,ssl" >nul 2>&1 && set "PYEXE=py -%%V"
)
if not defined PYEXE set "PYEXE=python"
%PYEXE% -B -S -X utf8 -m scripts.checks.network
set "RC=%ERRORLEVEL%"
popd
if /i not "%~1"=="--no-pause" pause
exit /b %RC%
