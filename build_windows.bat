@echo off
rem Build MediaStudio_Setup_<version>.exe on Windows.   build_windows.bat [lite|full]
cd /d "%~dp0"
set ED=%1
if "%ED%"=="" set ED=lite
if not exist .venv\Scripts\python.exe python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
if /I "%ED%"=="full" (pip install -r requirements.txt pyinstaller) else (pip install -r requirements-lite.txt)
for /f %%v in ('python -c "from normal.version import APP_VERSION; print(APP_VERSION)"') do set VER=%%v
set MS_EDITION=%ED%
python -c "import sys,os;sys.path.insert(0,'.');os.environ.setdefault('MEDIASTUDIO_HOME','.tmp_home');from normal import updater,version;u=updater.manifest_url('.tmp_home') or (open('packaging/update.json').read() and 'packaging/update.json' if os.path.exists('packaging/update.json') else '');print('UPDATE SOURCE:',u or 'NONE -> the update alert will be OFF. Set GITHUB_REPO in normal/version.py or create packaging\\update.json')"
pyinstaller --noconfirm --clean --distpath dist --workpath build packaging\MediaStudio.spec || goto :err
where iscc >nul 2>&1 || (echo Inno Setup 6 is needed: winget install JRSoftware.InnoSetup & goto :err)
iscc packaging\installer.iss /DAppVersion=%VER% /DEdition=%ED% || goto :err
echo.
echo Done: dist\MediaStudio_Setup_%VER%.exe   (upload it, then: python packaging\make_manifest.py ^<exe^> ^<url^> ^> latest.json)
pause
exit /b 0
:err
echo BUILD FAILED
pause
exit /b 1
