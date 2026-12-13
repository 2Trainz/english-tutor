@echo off
rem Starts the English tutor on http://127.0.0.1:7230 and opens it in Chrome.
rem Uses the Python that the Japanese tutor uses; set ET_PY to use another one.
cd /d "%~dp0"
if "%ET_PY%"=="" set "ET_PY=%~dp0..\japanese-tutor\.venv-hear\Scripts\python.exe"
if not exist "%ET_PY%" set "ET_PY=py"
curl -s -m 2 http://127.0.0.1:11434/api/version >nul 2>&1 || echo Ollama is not answering: translation (訳) will be off. Everything else works.
start "English tutor" /min "%ET_PY%" -I server.py
for /l %%i in (1,1,20) do (
  curl -s -m 1 http://127.0.0.1:7230/api/health >nul 2>&1 && goto up
  timeout /t 1 /nobreak >nul
)
echo The server did not answer in 20 seconds. See tutor.log in this folder.
pause
exit /b 1
:up
start chrome http://127.0.0.1:7230/
