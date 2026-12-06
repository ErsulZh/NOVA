@echo off
setlocal EnableExtensions
chcp 65001 >nul
title NOVA - Webots

rem  Start_NOVA.bat          open the NOVA project in Webots
rem  Start_NOVA.bat check    only show what was found

set "ROOT=%~dp0"
set "PROJECT=%ROOT%NOVA"
set "WORLD_REL=worlds\NOVA_home.wbt"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

rem ---- Webots R2025a
set "WEBOTS="
if defined WEBOTS_HOME if exist "%WEBOTS_HOME%\msys64\mingw64\bin\webotsw.exe" set "WEBOTS=%WEBOTS_HOME%\msys64\mingw64\bin\webotsw.exe"
if not defined WEBOTS if exist "%ROOT%..\Webots_Runtime\msys64\mingw64\bin\webotsw.exe" set "WEBOTS=%ROOT%..\Webots_Runtime\msys64\mingw64\bin\webotsw.exe"
if not defined WEBOTS if exist "%ROOT%..\..\Webots_Runtime\msys64\mingw64\bin\webotsw.exe" set "WEBOTS=%ROOT%..\..\Webots_Runtime\msys64\mingw64\bin\webotsw.exe"
if not defined WEBOTS if exist "%LOCALAPPDATA%\Programs\Webots\msys64\mingw64\bin\webotsw.exe" set "WEBOTS=%LOCALAPPDATA%\Programs\Webots\msys64\mingw64\bin\webotsw.exe"
if not defined WEBOTS if exist "%ProgramFiles%\Webots\msys64\mingw64\bin\webotsw.exe" set "WEBOTS=%ProgramFiles%\Webots\msys64\mingw64\bin\webotsw.exe"
if not defined WEBOTS for /f "delims=" %%W in ('where webotsw.exe 2^>nul') do if not defined WEBOTS set "WEBOTS=%%W"

rem ---- Python with tkinter for the controller and the control panel
set "PYDIR="
for /f "delims=" %%P in ('python -c "import sys, tkinter, os; print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%P"
if not defined PYDIR for /f "delims=" %%P in ('py -3 -c "import sys, tkinter, os; print(os.path.dirname(sys.executable))" 2^>nul') do set "PYDIR=%%P"
if defined PYDIR set "PATH=%PYDIR%;%PYDIR%\Scripts;%PATH%"

if /i "%~1"=="check" goto check

if not exist "%PROJECT%\%WORLD_REL%" (
  echo  [!] %PROJECT%\%WORLD_REL% табылмады.
  goto fail
)
if not defined WEBOTS (
  echo  [!] Webots R2025a табылмады.
  echo      Орнатыңыз: https://github.com/cyberbotics/webots/releases/tag/R2025a
  goto fail
)
if not defined PYDIR (
  echo  [!] tkinter бар Python табылмады - контроллер мен пульт ашылмайды.
  echo      python.org сайтынан Python 3.12 орнатып, "Add to PATH" белгісін қойыңыз.
  goto fail
)

rem Webots Python controllers can fail on Cyrillic paths. Create a fresh junction
rem without ever removing an existing folder or junction belonging to the user.
set "RUNDIR=%PROJECT%"
set "LINK=%TEMP%\NOVA_Webots_%RANDOM%_%RANDOM%"
if not exist "%LINK%" mklink /J "%LINK%" "%PROJECT%" >nul 2>&1
if exist "%LINK%\%WORLD_REL%" set "RUNDIR=%LINK%"

echo  NOVA Webots-та ашылуда...
echo    Webots : %WEBOTS%
echo    Python : %PYDIR%
echo    Әлем   : %RUNDIR%\%WORLD_REL%
echo  Симуляция Real-time режимінде өзі басталады, пульт бөлек терезеде ашылады.
start "" "%WEBOTS%" --mode=realtime "%RUNDIR%\%WORLD_REL%"
goto end

:check
echo Project : %PROJECT%
echo Webots  : %WEBOTS%
echo Python  : %PYDIR%
goto end

:fail
echo.
pause

:end
endlocal
