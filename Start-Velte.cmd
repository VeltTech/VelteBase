@echo off
setlocal
cd /d "%~dp0"
set "VELTE_PY=python"
if exist ".venv\Scripts\python.exe" set "VELTE_PY=.venv\Scripts\python.exe"
"%VELTE_PY%" -c "import flask, sqlalchemy, psycopg, requests, yaml, filelock, waitress" >nul 2>nul
if errorlevel 1 (
  if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto failed
  )
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
  set "VELTE_PY=.venv\Scripts\python.exe"
)
if not exist "node_modules\@supabase\supabase-js\dist\umd\supabase.js" (
  call npm ci --ignore-scripts --no-audit --no-fund
  if errorlevel 1 goto failed
)
node "ui\scripts\check-build.mjs"
if errorlevel 1 (
  echo Building the updated console interface. This can take a minute.
  pushd ui
  if not exist "node_modules\.bin\next.cmd" (
    call npm ci --no-audit --no-fund
    if errorlevel 1 (popd & goto failed)
  )
  call npm run build
  if errorlevel 1 (popd & goto failed)
  popd
)
echo Keep this window open. The console will open in your browser.
echo If Docker is offline, requests will wait until you start Docker Desktop.
"%VELTE_PY%" manage.py serve --open-browser
if errorlevel 1 goto failed
exit /b 0
:failed
echo Velte could not start. Review the message above.
pause
exit /b 1
