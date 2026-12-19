@echo off
setlocal
pushd "%~dp0.." || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "PYTHONHOME="
set "PYEXE="
for %%V in (3.12 3.13 3.11) do if not defined PYEXE (
    py -%%V -c "import venv" >nul 2>&1 && set "PYEXE=py -%%V"
)
if not defined PYEXE (
    python -c "import venv,sys;sys.exit(0 if (3,11) <= sys.version_info[:2] <= (3,13) else 1)" >nul 2>&1 && set "PYEXE=python"
)
if not defined PYEXE (
    echo Please install Python 3.12 from python.org with the launcher and try again.
    goto finish
)
echo Select ONE installed local model. Up to 20 requests. No model download.
echo 1. qwen3:4b
echo 2. qwen3.5:4b
choice /C 12Q /N /M "Select 1, 2 or Q to cancel: "
if errorlevel 3 goto finish
if errorlevel 2 (set "TRIAL=--small053") else if errorlevel 1 (set "TRIAL=--base053") else goto finish
%PYEXE% -I -X utf8 service\start.py %TRIAL%
set "result=%errorlevel%"
goto done
:finish
set "result=1"
:done
popd
pause
exit /b %result%
