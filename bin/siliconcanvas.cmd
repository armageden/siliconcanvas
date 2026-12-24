@echo off
setlocal
set "ROOT=%~dp0.."
if defined PYTHONPATH (
  set "PYTHONPATH=%ROOT%;%PYTHONPATH%"
) else (
  set "PYTHONPATH=%ROOT%"
)
where py >nul 2>nul
if %ERRORLEVEL%==0 (
  py -m siliconcanvas %*
) else (
  python -m siliconcanvas %*
)
