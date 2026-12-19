@echo off
setlocal
pushd "%~dp0..\.." || exit /b 1
set "PYTHONPATH="
set "PYTHONHOME="
python -B -S -X utf8 -m scripts.checks.time_trial
set "code=%ERRORLEVEL%"
popd
pause
exit /b %code%
