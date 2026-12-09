@echo off
REM Build Chaucer for Windows: dist\Chaucer\Chaucer.exe and (if Inno Setup is installed) an installer.
cd /d "%~dp0\.."
if not exist .venv-build python -m venv .venv-build
call .venv-build\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
python packaging\fetch_deno.py
pyinstaller packaging\chaucer.spec --noconfirm --distpath dist --workpath build\pyi
where iscc >nul 2>nul && iscc packaging\installer.iss
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" packaging\installer.iss
echo.
echo Done. App: dist\Chaucer\Chaucer.exe   Installer (if built): dist\Chaucer-Setup.exe
pause
