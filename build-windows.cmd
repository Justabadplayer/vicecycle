@echo off
setlocal
cd /d "%~dp0"
set "VPY=.build-venv\Scripts\python.exe"
if not exist "%VPY%" (
  python -c "import sys,struct;assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" >nul 2>&1
  if errorlevel 1 (
    py -3.12 -c "import struct;assert struct.calcsize('P')==8" || exit /b 1
    py -3.12 -m venv .build-venv || exit /b 1
  ) else (
    python -m venv .build-venv || exit /b 1
  )
)
"%VPY%" -c "import sys,struct,tkinter;assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" || exit /b 1
"%VPY%" -m pip install --only-binary=:all: -r requirements-build.txt || exit /b 1
"%VPY%" -m pip check || exit /b 1
"%VPY%" -m unittest discover -s tests -v || exit /b 1
"%VPY%" -m PyInstaller --noconfirm --clean --onedir --windowed --name ViceCycle --collect-all bleak --collect-submodules winrt --collect-binaries winrt --copy-metadata bleak run.py || exit /b 1
copy /Y README.md dist\ViceCycle\README.md >nul || exit /b 1
copy /Y TROUBLESHOOTING.md dist\ViceCycle\TROUBLESHOOTING.md >nul || exit /b 1
copy /Y VALIDATION.md dist\ViceCycle\VALIDATION.md >nul || exit /b 1
copy /Y THIRD_PARTY_NOTICES.md dist\ViceCycle\THIRD_PARTY_NOTICES.md >nul || exit /b 1
"%VPY%" scripts\collect_licenses.py dist\ViceCycle\licenses || exit /b 1
if exist self-test.log del self-test.log
start "" /wait "dist\ViceCycle\ViceCycle.exe" --self-test
if errorlevel 1 (
  echo Packaged application smoke test failed.
  if exist self-test.log type self-test.log
  exit /b 1
)
echo Build complete: dist\ViceCycle\ViceCycle.exe
endlocal
