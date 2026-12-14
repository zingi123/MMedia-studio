@echo off
rem Release a new version:   publish.bat 1.0.2
rem bumps APP_VERSION -> runs the tests -> (asks) -> commit, push, tag, push tag.  GitHub Actions then builds + publishes the installer.
cd /d "%~dp0"
set VER=%1
if "%VER%"=="" (
  echo Usage: publish.bat 1.0.2
  exit /b 1
)
if /I "%VER:~0,1%"=="v" set VER=%VER:~1%
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat

git rev-parse -q --verify refs/tags/v%VER% >nul 2>&1 && (echo Tag v%VER% already exists. Use a newer version. & goto :err)

echo === 1/3  set version %VER% + run tests ===
python packaging\bump_version.py %VER% || (echo. & echo TESTS FAILED - nothing was committed or pushed. & goto :err)

echo.
set /p OK=Tests passed. Commit, push and publish v%VER% now? [y/N] 
if /I not "%OK%"=="y" (echo Cancelled. The version file was changed but nothing was committed. & goto :err)

echo === 2/3  commit + push ===
git add -A || goto :err
git commit -m "v%VER%" || goto :err
git push || goto :err

echo === 3/3  tag + push tag ===
git tag v%VER% || goto :err
git push origin v%VER% || goto :err

echo.
echo DONE. GitHub is building v%VER% now (a few minutes):
echo   https://github.com/zingi123/MMedia-studio/actions
echo   https://github.com/zingi123/MMedia-studio/releases
pause
exit /b 0
:err
pause
exit /b 1
