@echo off
title Twiggy Genie Launcher
set "ROOT=%~dp0"

echo Starting Twiggy Genie Backend + MCP server on http://127.0.0.1:8000 ...
start "Twiggy Backend + MCP" cmd /k "cd /d "%ROOT%backend" && .venv\Scripts\uvicorn.exe app.main:app --reload --port 8000"

timeout /t 2 /nobreak >nul

echo Starting Twiggy Genie Frontend on http://localhost:5173 ...
start "Twiggy Frontend" cmd /k "cd /d "%ROOT%frontend" && npm.cmd run dev"

timeout /t 3 /nobreak >nul
start "" http://localhost:5173
