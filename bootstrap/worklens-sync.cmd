@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "NoDefaultCurrentDirectoryInExePath=1"
set "ERRORLEVEL="
set "SYS32=%SystemRoot%\System32"
set "PS_EXE=%SYS32%\WindowsPowerShell\v1.0\powershell.exe"

rem ============================================================================
rem worklens single-file Windows bootstrapper & CLI (no admin rights)
rem
rem Usage:
rem   Downloaded first run (outside %USERPROFILE%\.local\bin\worklens-sync.cmd):
rem     worklens-sync.cmd                           Bootstrap toolchain & install worklens-sync on PATH (CWD untouched)
rem     worklens-sync.cmd install                   Bootstrap & install/update in current folder
rem     worklens-sync.cmd C:\Path\To\Project        Bootstrap & install/update in target folder
rem
rem   Once installed on PATH (open a new terminal):
rem     worklens-sync                               Install/update in current folder (latest v* release tag)
rem     worklens-sync C:\Path\To\Project            Install/update in target folder
rem     worklens-sync --mode local                  Install locally via .git/info/exclude
rem     worklens-sync --mode local --local-rules agents|none
rem     worklens-sync --ref main                    Sync from main branch instead of latest release tag
rem     worklens-sync --from-bmad                   Migrate an existing BMad repo without interactive prompt
rem     worklens-sync bootstrap                     Refresh toolchain, cache, and worklens-sync (CWD untouched)
rem     worklens-sync update-all                    Update all registered projects
rem     worklens-sync doctor [target]               Check toolchain and project setup
rem     worklens-sync uninstall [target]            Remove worklens-managed files
rem
rem Environment overrides (optional, e.g. for mirrors or local testing):
rem   WORKLENS_REPO_URL         Git URL of the worklens repository
rem   WORKLENS_REF              Explicit tag or branch to sync (default: latest v* release tag)
rem   WORKLENS_LOCAL_REPO       Use an existing local worklens folder (skip git clone/fetch)
rem   WORKLENS_CACHE_ROOT       Local cache dir (default: %USERPROFILE%\.worklens)
rem   WORKLENS_BIN_DIR          Install dir for worklens-sync.cmd & uv (default: %USERPROFILE%\.local\bin)
rem   WORKLENS_PORTABLE_GIT_DIR Install dir for PortableGit (default: %USERPROFILE%\.local\PortableGit)
rem   WORKLENS_SKIP_USER_PATH   Set to 1 to skip modifying persistent User PATH
rem   WORKLENS_UV_VERSION       Pinned uv version
rem   WORKLENS_UV_URL           Direct download URL for uv zip
rem   WORKLENS_UV_SHA256        Expected SHA-256 hex digest for uv zip
rem   WORKLENS_GIT_TAG          Pinned Git for Windows release tag
rem   WORKLENS_GIT_FILE_VER     Pinned PortableGit file version
rem   WORKLENS_GIT_URL          Direct download URL for PortableGit .7z.exe
rem   WORKLENS_GIT_SHA256       Expected SHA-256 hex digest for PortableGit .7z.exe
rem   WORKLENS_PYTHON_VERSION   Pinned Python version for uv (default: 3.12)
rem   WORKLENS_OFFLINE          Set to 1 to skip git fetch when offline
rem ============================================================================

set "CALLER_CWD=%CD%"
if "%CALLER_CWD:~-1%"=="\" set "CALLER_CWD=%CALLER_CWD%."
set "INVOKED_SCRIPT=%~f0"

set "WORKLENS_UV_VER_CUSTOM=0"
if defined WORKLENS_UV_VERSION set "WORKLENS_UV_VER_CUSTOM=1"
set "WORKLENS_GIT_VER_CUSTOM=0"
if defined WORKLENS_GIT_TAG set "WORKLENS_GIT_VER_CUSTOM=1"
if defined WORKLENS_GIT_FILE_VER set "WORKLENS_GIT_VER_CUSTOM=1"

if not defined WORKLENS_REPO_URL set "WORKLENS_REPO_URL=https://github.com/ValtorX/worklens.git"
if not defined WORKLENS_UV_VERSION set "WORKLENS_UV_VERSION=0.12.7"
if "%WORKLENS_UV_VER_CUSTOM%"=="0" if not defined WORKLENS_UV_URL if not defined WORKLENS_UV_SHA256 set "WORKLENS_UV_SHA256=bf1518af459a3915511a11fdc6e2f43ef9a2afa138b9d498eeb9642fe9d85218"
if not defined WORKLENS_PYTHON_VERSION set "WORKLENS_PYTHON_VERSION=3.12"
if not defined WORKLENS_GIT_TAG set "WORKLENS_GIT_TAG=v2.52.0.windows.1"
if not defined WORKLENS_GIT_FILE_VER set "WORKLENS_GIT_FILE_VER=2.52.0"
if "%WORKLENS_GIT_VER_CUSTOM%"=="0" if not defined WORKLENS_GIT_URL if not defined WORKLENS_GIT_SHA256 set "WORKLENS_GIT_SHA256=1dc4046dcfb138f62aa04a46b5529adc8abed5033b2af29bb60b66872a836cf8"
if not defined WORKLENS_CACHE_ROOT set "WORKLENS_CACHE_ROOT=%USERPROFILE%\.worklens"
if not defined WORKLENS_BIN_DIR set "WORKLENS_BIN_DIR=%USERPROFILE%\.local\bin"
if not defined WORKLENS_PORTABLE_GIT_DIR set "WORKLENS_PORTABLE_GIT_DIR=%USERPROFILE%\.local\PortableGit"
if not defined UV_SYSTEM_CERTS set "UV_SYSTEM_CERTS=true"

call :normalize_abs_dir WORKLENS_BIN_DIR "%USERPROFILE%\.local\bin"
if errorlevel 1 exit /b 2
call :trim_trailing_slashes WORKLENS_CACHE_ROOT
call :normalize_abs_dir WORKLENS_PORTABLE_GIT_DIR "%USERPROFILE%\.local\PortableGit"
if errorlevel 1 exit /b 2

set "WL_RUN_ID=%RANDOM%-%RANDOM%"
set "UV_BIN_DIR=%WORKLENS_BIN_DIR%"
set "UV_BIN_SLASH=%UV_BIN_DIR%\"
if "%UV_BIN_DIR:~-1%"=="\" set "UV_BIN_SLASH=%UV_BIN_DIR%"
call :canonicalize_dir "%WORKLENS_PORTABLE_GIT_DIR%" PORTABLE_GIT_DIR
set "REPO_DIR=%WORKLENS_CACHE_ROOT%\repo"

rem Parse --offline, --no-shim, --help/-h, and --ref safely via shift loop
set "OFFLINE_MODE=0"
set "NO_SHIM=0"
set "HELP_MODE=0"
set "EXPECT_REF=0"
if "%WORKLENS_OFFLINE%"=="1" set "OFFLINE_MODE=1"
call :parse_flags %*

rem Fast-path for --help / -h without downloading, cloning, or mutating User PATH
if "%HELP_MODE%"=="1" goto :help_fast_path

if not exist "%WORKLENS_CACHE_ROOT%" mkdir "%WORKLENS_CACHE_ROOT%" >nul 2>&1

rem ----------------------------------------------------------------------------
rem 1. Ensure uv is installed (no admin rights required)
rem ----------------------------------------------------------------------------
call :find_on_path uv.exe "%UV_BIN_SLASH%" UV_EXE
if not defined UV_EXE if exist "%UV_BIN_DIR%\uv.exe" set "UV_EXE=%UV_BIN_DIR%\uv.exe"
if defined UV_EXE goto :uv_ready

if "%OFFLINE_MODE%"=="1" (
    echo [worklens] ERROR: uv is not installed and --offline was specified.
    echo [worklens] Connect to the network and re-run worklens-sync to download uv.
    exit /b 1
)

echo [worklens] Installing uv %WORKLENS_UV_VERSION% to "%UV_BIN_DIR%" (no admin required)...
if not exist "%UV_BIN_DIR%" mkdir "%UV_BIN_DIR%" >nul 2>&1

if not defined WORKLENS_UV_URL set "WORKLENS_UV_URL=https://github.com/astral-sh/uv/releases/download/%WORKLENS_UV_VERSION%/uv-x86_64-pc-windows-msvc.zip"
set "UV_ZIP=%WORKLENS_CACHE_ROOT%\uv-%WORKLENS_UV_VERSION%-%WL_RUN_ID%.zip"
set "UV_STAGE=%WORKLENS_CACHE_ROOT%\uv-stage-%WL_RUN_ID%"

"%SYS32%\curl.exe" -fsSL --retry 3 --retry-delay 2 -o "%UV_ZIP%" "%WORKLENS_UV_URL%"
if errorlevel 1 (
    echo [worklens] ERROR: Failed to download uv from "%WORKLENS_UV_URL%".
    echo [worklens] Check your network/proxy settings or set WORKLENS_UV_URL to an internal mirror, then re-run worklens-sync.
    del /q "%UV_ZIP%" >nul 2>&1
    exit /b 1
)

if not defined WORKLENS_UV_SHA256 (
    echo [worklens] Warning: WORKLENS_UV_URL or WORKLENS_UV_VERSION overridden without WORKLENS_UV_SHA256; skipping SHA-256 check.
    goto :uv_sha_done
)
call :verify_sha256 "%UV_ZIP%" "%WORKLENS_UV_SHA256%"
if errorlevel 1 (
    del /q "%UV_ZIP%" >nul 2>&1
    exit /b 1
)
:uv_sha_done

if exist "%UV_STAGE%" rmdir /s /q "%UV_STAGE%" >nul 2>&1
mkdir "%UV_STAGE%" >nul 2>&1
"%SYS32%\tar.exe" -xf "%UV_ZIP%" -C "%UV_STAGE%"
if errorlevel 1 (
    echo [worklens] ERROR: Failed to extract uv archive "%UV_ZIP%".
    echo [worklens] Re-run worklens-sync or check WORKLENS_UV_URL.
    rmdir /s /q "%UV_STAGE%" >nul 2>&1
    del /q "%UV_ZIP%" >nul 2>&1
    exit /b 1
)

set "UV_COPY_DST=%UV_BIN_DIR%\"
if "%UV_BIN_DIR:~-1%"=="\" set "UV_COPY_DST=%UV_BIN_DIR%"
for /r "%UV_STAGE%" %%F in (uv.exe uvx.exe uvw.exe) do (
    if exist "%%F" copy /y "%%F" "%UV_COPY_DST%" >nul
)
rmdir /s /q "%UV_STAGE%" >nul 2>&1
del /q "%UV_ZIP%" >nul 2>&1

if not exist "%UV_BIN_DIR%\uv.exe" (
    echo [worklens] ERROR: uv.exe was not found after extraction.
    echo [worklens] Re-run worklens-sync or check WORKLENS_UV_URL.
    exit /b 1
)

set "UV_EXE=%UV_BIN_DIR%\uv.exe"

:uv_ready
rem Always ensure %UV_BIN_DIR% (where worklens-sync.cmd shim lives) is on User PATH
call :add_user_path "%UV_BIN_DIR%"
set "PATH=%UV_BIN_DIR%;%PATH%"

rem ----------------------------------------------------------------------------
rem 2. Ensure git is installed (no admin rights; PortableGit in %USERPROFILE%\.local\PortableGit)
rem ----------------------------------------------------------------------------
call :find_on_path git.exe "%PORTABLE_GIT_DIR%\cmd\" WL_GIT_EXE
if defined WL_GIT_EXE goto :git_ready

if exist "%PORTABLE_GIT_DIR%\cmd\git.exe" (
    set "WL_GIT_EXE=%PORTABLE_GIT_DIR%\cmd\git.exe"
    set "PATH=%PORTABLE_GIT_DIR%\cmd;%PATH%"
    call :add_user_path "%PORTABLE_GIT_DIR%\cmd"
    goto :git_ready
)

if "%OFFLINE_MODE%"=="1" (
    echo [worklens] ERROR: git is not installed and --offline was specified.
    echo [worklens] Connect to the network and re-run worklens-sync to download PortableGit.
    exit /b 1
)

call :check_pgit_dest_safe "%PORTABLE_GIT_DIR%"
if errorlevel 1 exit /b 1

echo [worklens] Git not found. Installing PortableGit %WORKLENS_GIT_FILE_VER% to "%PORTABLE_GIT_DIR%" (no admin required)...
if not defined WORKLENS_GIT_URL set "WORKLENS_GIT_URL=https://github.com/git-for-windows/git/releases/download/%WORKLENS_GIT_TAG%/PortableGit-%WORKLENS_GIT_FILE_VER%-64-bit.7z.exe"
set "PORTABLE_GIT_STAGE=%WORKLENS_CACHE_ROOT%\PortableGit-stage-%WL_RUN_ID%"
set "PORTABLE_GIT_SFX=%PORTABLE_GIT_STAGE%\PortableGit-%WORKLENS_GIT_FILE_VER%-64-bit.7z.exe"
if exist "%PORTABLE_GIT_STAGE%" rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1
mkdir "%PORTABLE_GIT_STAGE%" >nul 2>&1
if not exist "%PORTABLE_GIT_STAGE%\." (
    echo [worklens] ERROR: Failed to create PortableGit staging directory "%PORTABLE_GIT_STAGE%".
    exit /b 1
)

"%SYS32%\curl.exe" -fsSL --retry 3 --retry-delay 2 -o "%PORTABLE_GIT_SFX%" "%WORKLENS_GIT_URL%"
if errorlevel 1 (
    echo [worklens] ERROR: Failed to download PortableGit from "%WORKLENS_GIT_URL%".
    echo [worklens] Check your network/proxy settings or set WORKLENS_GIT_URL to an internal mirror, then re-run worklens-sync.
    rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1
    exit /b 1
)

if not defined WORKLENS_GIT_SHA256 (
    echo [worklens] Warning: WORKLENS_GIT_URL or WORKLENS_GIT_TAG/WORKLENS_GIT_FILE_VER overridden without WORKLENS_GIT_SHA256; skipping SHA-256 check.
    goto :git_sha_done
)
call :verify_sha256 "%PORTABLE_GIT_SFX%" "%WORKLENS_GIT_SHA256%"
if errorlevel 1 (
    rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1
    exit /b 1
)
:git_sha_done

if exist "%PORTABLE_GIT_DIR%" (
    rmdir /s /q "%PORTABLE_GIT_DIR%" >nul 2>&1
    if exist "%PORTABLE_GIT_DIR%" if not exist "%PORTABLE_GIT_DIR%\." del /f /q "%PORTABLE_GIT_DIR%" >nul 2>&1
)
if exist "%PORTABLE_GIT_DIR%" (
    echo [worklens] ERROR: Failed to clear existing "%PORTABLE_GIT_DIR%" before extraction.
    echo [worklens] Close any process using "%PORTABLE_GIT_DIR%" and re-run worklens-sync.
    rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1
    exit /b 1
)
mkdir "%PORTABLE_GIT_DIR%" >nul 2>&1
if not exist "%PORTABLE_GIT_DIR%\." (
    echo [worklens] ERROR: Failed to create PortableGit directory "%PORTABLE_GIT_DIR%".
    rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1
    exit /b 1
)
"%PORTABLE_GIT_SFX%" -y "-o%PORTABLE_GIT_DIR%"
if not "%ERRORLEVEL%"=="0" (
    echo [worklens] ERROR: Failed to extract PortableGit to "%PORTABLE_GIT_DIR%".
    rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1
    rmdir /s /q "%PORTABLE_GIT_DIR%" >nul 2>&1
    exit /b 1
)
rmdir /s /q "%PORTABLE_GIT_STAGE%" >nul 2>&1

if not exist "%PORTABLE_GIT_DIR%\cmd\git.exe" (
    echo [worklens] ERROR: git.exe was not found in "%PORTABLE_GIT_DIR%\cmd" after extraction.
    rmdir /s /q "%PORTABLE_GIT_DIR%" >nul 2>&1
    exit /b 1
)
>"%PORTABLE_GIT_DIR%\.worklens-portablegit" echo managed-by-worklens-sync

set "WL_GIT_EXE=%PORTABLE_GIT_DIR%\cmd\git.exe"
set "PATH=%PORTABLE_GIT_DIR%\cmd;%PATH%"
call :add_user_path "%PORTABLE_GIT_DIR%\cmd"
echo [worklens] PortableGit installed to "%PORTABLE_GIT_DIR%".

:git_ready

rem ----------------------------------------------------------------------------
rem 3. Fetch or update worklens repository (defaults to latest v* release tag)
rem ----------------------------------------------------------------------------
if defined WORKLENS_LOCAL_REPO (
    set "REPO_DIR=%WORKLENS_LOCAL_REPO%"
    goto :repo_ready
)

if exist "%REPO_DIR%\.git" goto :repo_update

if "%OFFLINE_MODE%"=="1" (
    echo [worklens] ERROR: worklens cache not found at "%REPO_DIR%" and --offline was specified.
    echo [worklens] Connect to the network and re-run worklens-sync to clone worklens.
    exit /b 1
)
if exist "%REPO_DIR%" (
    echo [worklens] ERROR: "%REPO_DIR%" exists without a valid Git repository.
    echo [worklens] Delete "%REPO_DIR%" and re-run worklens-sync for a clean refresh.
    exit /b 1
)

echo [worklens] Cloning worklens into "%REPO_DIR%"...
"%WL_GIT_EXE%" -c core.longpaths=true clone "%WORKLENS_REPO_URL%" "%REPO_DIR%"
if errorlevel 1 (
    echo [worklens] ERROR: Failed to clone "%WORKLENS_REPO_URL%".
    exit /b 1
)
goto :repo_checkout

:repo_update
if "%OFFLINE_MODE%"=="1" (
    echo [worklens] Offline mode: using cached worklens at "%REPO_DIR%".
    if defined WORKLENS_REF goto :checkout_explicit_ref
    goto :repo_ready
)

echo [worklens] Updating worklens cache...
set "CUR_ORIGIN="
for /f "delims=" %%U in ('""%%WL_GIT_EXE%%" -C "%%REPO_DIR%%" remote get-url origin" 2^>nul') do (
    if not defined CUR_ORIGIN set "CUR_ORIGIN=%%U"
)
if /I "%CUR_ORIGIN%"=="%WORKLENS_REPO_URL%" goto :origin_ready
echo [worklens] Updating cached origin URL to "%WORKLENS_REPO_URL%"...
"%WL_GIT_EXE%" -C "%REPO_DIR%" remote set-url origin "%WORKLENS_REPO_URL%"
if errorlevel 1 (
    echo [worklens] ERROR: Failed to update origin URL in "%REPO_DIR%".
    exit /b 1
)
:origin_ready
"%WL_GIT_EXE%" -C "%REPO_DIR%" -c core.longpaths=true fetch --force --prune --prune-tags --tags origin
if errorlevel 1 (
    echo [worklens] ERROR: Failed to fetch updates from "%WORKLENS_REPO_URL%".
    echo [worklens] Re-run worklens-sync with --offline to use the cached copy.
    exit /b 1
)

:repo_checkout
if defined WORKLENS_REF goto :checkout_explicit_ref

set "LATEST_TAG="
set "WL_TAG_PS=$ErrorActionPreference='SilentlyContinue'; foreach ($t in (& $env:WL_GIT_EXE -C $env:REPO_DIR -c versionsort.suffix=- tag -l 'v[0-9]*.[0-9]*.[0-9]*' --sort=-v:refname)) { if ($t -match '^v[0-9]+\.[0-9]+\.[0-9]+(\+[0-9A-Za-z.-]+)?$') { Write-Output $t; break } }"
for /f "usebackq delims=" %%T in (`"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command iex $env:WL_TAG_PS`) do (
    if not defined LATEST_TAG set "LATEST_TAG=%%T"
)
set "WL_TAG_PS="
if not defined LATEST_TAG goto :checkout_main_fallback

call :validate_git_ref LATEST_TAG
if errorlevel 1 exit /b 1
setlocal EnableDelayedExpansion
echo [worklens] Using release tag !LATEST_TAG!...
"!WL_GIT_EXE!" -C "!REPO_DIR!" -c core.longpaths=true checkout --quiet --detach "!LATEST_TAG!"
if errorlevel 1 (
    endlocal
    echo [worklens] ERROR: Failed to check out latest release tag.
    exit /b 1
)
endlocal
goto :repo_ready

:checkout_main_fallback
echo [worklens] Note: No v* release tags found yet; syncing from origin/main.
"%WL_GIT_EXE%" -C "%REPO_DIR%" -c core.longpaths=true checkout --quiet -B main origin/main
if errorlevel 1 (
    echo [worklens] ERROR: Failed to check out origin/main.
    exit /b 1
)
goto :repo_ready

:checkout_explicit_ref
call :validate_git_ref WORKLENS_REF
if errorlevel 1 exit /b 2
"%WL_GIT_EXE%" -C "%REPO_DIR%" rev-parse --verify --quiet "refs/remotes/origin/%WORKLENS_REF%" >nul 2>&1
if not errorlevel 1 (
    setlocal EnableDelayedExpansion
    echo [worklens] Using branch !WORKLENS_REF!...
    "!WL_GIT_EXE!" -C "!REPO_DIR!" -c core.longpaths=true checkout --quiet -B "!WORKLENS_REF!" "origin/!WORKLENS_REF!"
    if errorlevel 1 (
        endlocal
        echo [worklens] ERROR: Failed to check out requested branch.
        exit /b 1
    )
    endlocal
    goto :repo_ready
)
setlocal EnableDelayedExpansion
echo [worklens] Using ref !WORKLENS_REF!...
"!WL_GIT_EXE!" -C "!REPO_DIR!" -c core.longpaths=true checkout --quiet --detach "!WORKLENS_REF!"
if errorlevel 1 (
    endlocal
    echo [worklens] ERROR: Failed to check out requested ref.
    exit /b 1
)
endlocal

:repo_ready
call :trim_trailing_slashes REPO_DIR
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR%."

set "INSTALL_SCRIPT=%REPO_DIR%\installer\install.py"
if not exist "%INSTALL_SCRIPT%" (
    echo [worklens] ERROR: Installer script not found at "%INSTALL_SCRIPT%".
    echo [worklens] Delete "%REPO_DIR%" and re-run worklens-sync for a clean refresh.
    exit /b 1
)

rem ----------------------------------------------------------------------------
rem 4. Ensure Python %WORKLENS_PYTHON_VERSION% is available via uv
rem ----------------------------------------------------------------------------
"%UV_EXE%" python find --no-project "%WORKLENS_PYTHON_VERSION%" >nul 2>&1
if not errorlevel 1 goto :python_ready
if "%OFFLINE_MODE%"=="1" (
    echo [worklens] ERROR: Python %WORKLENS_PYTHON_VERSION% is not available locally and --offline was specified.
    exit /b 1
)
echo [worklens] Provisioning Python %WORKLENS_PYTHON_VERSION% via uv...
"%UV_EXE%" python install "%WORKLENS_PYTHON_VERSION%"
if errorlevel 1 (
    echo [worklens] ERROR: Failed to provision Python %WORKLENS_PYTHON_VERSION% via uv.
    exit /b 1
)

:python_ready

rem ----------------------------------------------------------------------------
rem 5. Hand off to Python installer via uv (self-update safe parenthesized block)
rem    Unquoted `set WL_ARGS=%*` preserves caller quotes without quote inversion.
rem ----------------------------------------------------------------------------
:handoff
set WL_ARGS=%*
set "UV_OFFLINE_ARG="
if "%OFFLINE_MODE%"=="1" set "UV_OFFLINE_ARG=--offline"
setlocal EnableDelayedExpansion
(
    "!UV_EXE!" run --no-project !UV_OFFLINE_ARG! --python "!WORKLENS_PYTHON_VERSION!" "!INSTALL_SCRIPT!" --template-root "!REPO_DIR!" --caller-cwd "!CALLER_CWD!" --invoked-script "!INVOKED_SCRIPT!" !WL_ARGS!
    exit /b !ERRORLEVEL!
)

rem ----------------------------------------------------------------------------
rem Fast-path for --help / -h (avoids network/downloads/PATH mutations)
rem ----------------------------------------------------------------------------
:help_fast_path
set "OFFLINE_MODE=1"
if defined WORKLENS_LOCAL_REPO set "REPO_DIR=%WORKLENS_LOCAL_REPO%"
call :trim_trailing_slashes REPO_DIR
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR%."
set "INSTALL_SCRIPT=%REPO_DIR%\installer\install.py"
call :find_on_path uv.exe "%UV_BIN_SLASH%" UV_EXE
if not defined UV_EXE if exist "%UV_BIN_DIR%\uv.exe" set "UV_EXE=%UV_BIN_DIR%\uv.exe"
if not defined UV_EXE goto :print_help_fallback
if not exist "%INSTALL_SCRIPT%" goto :print_help_fallback
"%UV_EXE%" python find --no-project "%WORKLENS_PYTHON_VERSION%" >nul 2>&1
if errorlevel 1 goto :print_help_fallback
goto :handoff

:print_help_fallback
echo usage: worklens-sync [-h] [--mode {committed,local}] [--local-rules {agents,none}]
echo                      [--ref REF] [--from-bmad] [--no-migrate-bmad] [--force]
echo                      [--non-interactive] [--no-shim] [--offline]
echo                      [bootstrap^|install^|update-all^|doctor^|uninstall] [target-dir]
echo.
echo Install or update worklens skills and shared AGENTS.md rules.
echo.
echo First run (downloaded worklens-sync.cmd):
echo   worklens-sync.cmd                          Bootstrap toolchain and install worklens-sync on PATH
echo   worklens-sync.cmd C:\Path\To\Project       Bootstrap and install into target folder
echo.
echo Once installed on PATH:
echo   worklens-sync                              Install or update current folder (latest v* release tag)
echo   worklens-sync --ref main                   Sync from main branch instead of latest release tag
echo   worklens-sync bootstrap                    Refresh toolchain, cache, and worklens-sync
echo   worklens-sync update-all                   Update all registered projects
echo   worklens-sync doctor [target]              Check toolchain and project setup
echo   worklens-sync uninstall [target]           Remove worklens-managed files
exit /b 0

rem ----------------------------------------------------------------------------
rem Helper: Normalize & validate an absolute directory env var
rem ----------------------------------------------------------------------------
:normalize_abs_dir
set "NAD_VAR=%~1"
set "NAD_DEF=%~2"
setlocal EnableDelayedExpansion
set "NAD_VAL=!%NAD_VAR%!"
set "NAD_CLEAN="
for /f "tokens=* delims= 	" %%D in ("!NAD_VAL!") do set "NAD_CLEAN=%%D"
set "NAD_VAL=!NAD_CLEAN!"
:nad_trim_space
if not defined NAD_VAL (
    set "NAD_VAL=!NAD_DEF!"
    goto :nad_trim_slash
)
if "!NAD_VAL:~-1!"==" " (
    set "NAD_VAL=!NAD_VAL:~0,-1!"
    goto :nad_trim_space
)
:nad_trim_slash
if "!NAD_VAL:~-1!"=="\" if not "!NAD_VAL!"=="\" if not "!NAD_VAL:~-2!"==":\" (
    set "NAD_VAL=!NAD_VAL:~0,-1!"
    goto :nad_trim_slash
)
set "NAD_ABS=0"
if "!NAD_VAL:~0,2!"=="\\" set "NAD_ABS=1"
if "!NAD_VAL:~1,2!"==":\" call :check_drive_letter_var "!NAD_VAL:~0,1!" NAD_ABS
if "!NAD_VAL:~1,2!"==":/" call :check_drive_letter_var "!NAD_VAL:~0,1!" NAD_ABS
if "!NAD_ABS!"=="1" (
    for /f "delims=" %%V in ("!NAD_VAL!") do endlocal & set "%NAD_VAR%=%%V" & exit /b 0
)
echo [worklens] ERROR: %NAD_VAR% must be an absolute path (got "!NAD_VAL!"). 1>&2
endlocal & exit /b 1

:trim_trailing_slashes
set "TTS_VAR=%~1"
setlocal EnableDelayedExpansion
set "TTS_VAL=!%TTS_VAR%!"
:tts_loop
if "!TTS_VAL:~-1!"=="\" if not "!TTS_VAL!"=="\" if not "!TTS_VAL:~-2!"==":\" (
    set "TTS_VAL=!TTS_VAL:~0,-1!"
    goto :tts_loop
)
for /f "delims=" %%V in ("!TTS_VAL!") do endlocal & set "%TTS_VAR%=%%V" & goto :eof
endlocal & goto :eof

rem ----------------------------------------------------------------------------
rem Helper: Validate git ref/tag name against safe allowlist (blocks injection & leading -)
rem ----------------------------------------------------------------------------
:validate_git_ref
set "VGR_VAR=%~1"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command ^
  "$v = [Environment]::GetEnvironmentVariable($env:VGR_VAR);" ^
  "if (-not $v -or $v.StartsWith('-') -or $v -notmatch '^[0-9A-Za-z._/+-]+$' -or $v.Contains('..')) {" ^
  "  Write-Error \"Invalid git ref/tag name: $v\"; exit 1" ^
  "}"
if errorlevel 1 (
    echo [worklens] ERROR: Unsafe or invalid git ref/tag name in %VGR_VAR%. 1>&2
    exit /b 1
)
exit /b 0

rem ----------------------------------------------------------------------------
rem Helper: Find an executable on PATH only (never CWD unless it is the managed dir)
rem ----------------------------------------------------------------------------
:find_on_path
set "FOP_EXE=%~1"
set "FOP_MANAGED=%~2"
set "FOP_OUT=%~3"
set "%FOP_OUT%="
set "FOP_CWD=%CD%"
if not "%FOP_CWD:~-1%"=="\" set "FOP_CWD=%FOP_CWD%\"
for %%D in ("%CD%") do set "FOP_CWD_S=%%~sfD"
if not "%FOP_CWD_S:~-1%"=="\" set "FOP_CWD_S=%FOP_CWD_S%\"
set "FOP_MANAGED_S=%FOP_MANAGED%"
if exist "%FOP_MANAGED%" for %%D in ("%FOP_MANAGED%") do set "FOP_MANAGED_S=%%~sfD"
if not "%FOP_MANAGED_S:~-1%"=="\" set "FOP_MANAGED_S=%FOP_MANAGED_S%\"
for /f "delims=" %%I in ('""%SYS32%\where.exe" "$PATH:%FOP_EXE%"" 2^>nul') do call :find_on_path_check "%%I" "%%~dpI" "%%~sdpI"
goto :eof

:find_on_path_check
if defined %FOP_OUT% goto :eof
if /I "%~2"=="%FOP_MANAGED%" goto :find_on_path_accept
if /I "%~3"=="%FOP_MANAGED_S%" goto :find_on_path_accept
if /I "%~2"=="%FOP_CWD%" goto :eof
if /I "%~3"=="%FOP_CWD_S%" goto :eof
:find_on_path_accept
set "%FOP_OUT%=%~1"
goto :eof

:check_drive_letter_var
for %%L in (A B C D E F G H I J K L M N O P Q R S T U V W X Y Z) do (
    if /I "%~1"=="%%L" set "%~2=1"
)
goto :eof

:canonicalize_dir
set "CD_VAL=%~1"
for %%P in ("%~1") do set "CD_VAL=%%~fP"
call :trim_trailing_slashes CD_VAL
set "%~2=%CD_VAL%"
goto :eof

:check_pgit_dest_safe
set "CPDS_DIR=%~1"
if not exist "%CPDS_DIR%" exit /b 0
if not exist "%CPDS_DIR%\." goto :check_pgit_dest_unsafe
if exist "%CPDS_DIR%\.worklens-portablegit" exit /b 0
if exist "%CPDS_DIR%\.bmad-portablegit" exit /b 0
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command ^
  "try { $items = @([System.IO.Directory]::EnumerateFileSystemEntries($env:CPDS_DIR)); if ($items.Count -eq 0) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 exit /b 0
:check_pgit_dest_unsafe
echo [worklens] ERROR: "%CPDS_DIR%" already exists and contains unmanaged files. 1>&2
echo [worklens] Choose an absent or dedicated directory for WORKLENS_PORTABLE_GIT_DIR and re-run worklens-sync. 1>&2
exit /b 1

:parse_flags
if "%~1"=="" goto :eof
if "%~1"=="--" goto :eof
if "%EXPECT_REF%"=="1" (
    set "WORKLENS_REF=%~1"
    set "EXPECT_REF=0"
    shift
    goto :parse_flags
)
if /I "%~1"=="--offline" set "OFFLINE_MODE=1"
if /I "%~1"=="--no-shim" set "NO_SHIM=1"
if /I "%~1"=="--help" set "HELP_MODE=1"
if /I "%~1"=="-h" set "HELP_MODE=1"
if /I "%~1"=="--ref" set "EXPECT_REF=1"
set "PF_ARG=%~1"
if /I "%PF_ARG:~0,6%"=="--ref=" set "WORKLENS_REF=%PF_ARG:~6%"
shift
goto :parse_flags

:verify_sha256
set "VERIFY_FILE=%~1"
set "VERIFY_EXPECTED=%~2"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = [System.IO.File]::OpenRead($env:VERIFY_FILE);" ^
  "try { $h = [System.Security.Cryptography.SHA256]::Create(); try { $actual = [System.BitConverter]::ToString($h.ComputeHash($s)).Replace('-','') } finally { $h.Dispose() } } finally { $s.Dispose() };" ^
  "if (-not $actual.Equals($env:VERIFY_EXPECTED, [System.StringComparison]::OrdinalIgnoreCase)) {" ^
  "  Write-Error \"SHA-256 mismatch for $($env:VERIFY_FILE): expected $($env:VERIFY_EXPECTED), got $actual\";" ^
  "  exit 1" ^
  "}"
if errorlevel 1 (
    echo [worklens] ERROR: SHA-256 verification failed for "%VERIFY_FILE%". Check your network/proxy or mirror settings and re-run worklens-sync.
    exit /b 1
)
exit /b 0

:add_user_path
if "%NO_SHIM%"=="1" exit /b 0
if "%WORKLENS_SKIP_USER_PATH%"=="1" exit /b 0
set "NEW_PATH_ENTRY=%~1"
"%PS_EXE%" -NoProfile -ExecutionPolicy Bypass -Command ^
  "$norm = { param($p) $t = $p.TrimEnd('\'); if ($t -match '^[A-Za-z]:$') { $t + '\' } else { $t } };" ^
  "$entry = & $norm $env:NEW_PATH_ENTRY;" ^
  "$cur = [Environment]::GetEnvironmentVariable('Path', 'User');" ^
  "$parts = @(if ($cur) { $cur -split ';' | Where-Object { $_ -ne '' } });" ^
  "$exists = $parts | Where-Object { (& $norm $_).Equals($entry, [System.StringComparison]::OrdinalIgnoreCase) };" ^
  "if (-not $exists) { [Environment]::SetEnvironmentVariable('Path', (($parts + $entry) -join ';'), 'User') }"
if errorlevel 1 (
    echo [worklens] Warning: could not update persistent User PATH for "%NEW_PATH_ENTRY%". 1>&2
)
exit /b 0
