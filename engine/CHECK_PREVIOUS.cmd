@echo off
setlocal
pushd "%~dp0" || exit /b 1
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
if "%~1"=="" (
    %PYEXE% -I -X utf8 evaluations\inspect_v032.py
) else (
    %PYEXE% -I -X utf8 evaluations\inspect_v032.py "%~f1"
)
:finish
popd
pause
