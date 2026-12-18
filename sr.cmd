@echo off
rem Short start of sunReeview from the source folder: sr [options]. Works from any directory.
where uv >nul 2>nul
if errorlevel 1 (
    echo uv is not installed. Install it first: https://docs.astral.sh/uv/getting-started/installation/ 1>&2
    exit /b 127
)
uv run --quiet --project "%~dp0." sunreeview %*
exit /b %errorlevel%
