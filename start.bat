@echo off
cd /d "%~dp0"
if not exist .venv\ready (
    echo First run: installing. This happens once.
    py -3 -m venv .venv || goto :nopython
    .venv\Scripts\python.exe -m pip install --prefer-binary -r requirements.txt || goto :failed
    echo ok> .venv\ready
)
start "" .venv\Scripts\pythonw.exe -m live_interpreter
exit /b 0

:nopython
echo Python 3.11 or newer is needed: https://www.python.org/downloads/
pause
exit /b 1

:failed
echo Installation failed. The message above says why.
pause
exit /b 1
