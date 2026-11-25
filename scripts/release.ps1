<#
.SYNOPSIS
  Builds a WAT Pro release: program + launcher (+ updater files), signed
  update channels, an install folder, and optionally the MSIX package.

.EXAMPLE
  # test release against the local update server
  python tools/release.py keygen --out release_keys          # once
  .\scripts\release.ps1 -Version 0.1.1 -BaseUrl http://127.0.0.1:8765 -UpdaterBuild ..\updater\build\Release
  python tools/local_update_server.py

.EXAMPLE
  # Microsoft Store package (no updater; updates come from the Store)
  .\scripts\release.ps1 -Version 0.1.1 -Store

.NOTES
  Output (release\):
    app\        program channel      -> <BaseUrl>/app       (updated by the launcher)
    launcher\   launcher channel     -> <BaseUrl>/launcher  (updated by updater.exe)
    updater\    updater channel      -> <BaseUrl>/updater   (updates itself)
    install\    a ready installation: updater.exe, settings.ini, launcher\, app\
  Upload app\, launcher\, updater\ to the server as they are.
  Not run end to end in the development sandbox (Linux): PyInstaller and
  MakeAppx steps need Windows. The Python parts (tools/release.py) are tested.
#>
param(
  [Parameter(Mandatory = $true)][string]$Version,
  [string]$LauncherVersion = $Version,
  [string]$UpdaterVersion = "1.0.0",
  [string]$BaseUrl = "http://127.0.0.1:8765",
  [string]$KeyDir = "release_keys",
  [string]$Out = "release",
  [string]$UpdaterBuild = "",          # folder with updater.exe (+ DLLs) built with this key
  [string]$ProgramSpec = "wat_pro_h264.spec",
  [string]$Notes = "",                 # text file with release notes
  [switch]$Store,
  [switch]$SkipBuild
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = "python"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Write-Json($path, $obj) { $obj | ConvertTo-Json | Set-Content -Path $path -Encoding UTF8 }

# ---------------------------------------------------------------- versions
Step "Versions: program $Version, launcher $LauncherVersion"
(Get-Content src\version.py -Raw) -replace 'VERSION = ".*"', "VERSION = `"$Version`"" | Set-Content src\version.py -NoNewline
(Get-Content launcher\version.py -Raw) -replace 'VERSION = ".*"', "VERSION = `"$LauncherVersion`"" | Set-Content launcher\version.py -NoNewline

# ---------------------------------------------------------------- signing key
$privateKey = Join-Path $KeyDir "release_private.key"
if (-not $Store) {
  if (-not (Test-Path $privateKey)) { throw "$privateKey not found: python tools/release.py keygen --out $KeyDir" }
  $pub = (& $py tools/release.py pubkey --key $privateKey).Trim()
  "PUBLIC_KEY_HEX = `"$pub`"`n" | Set-Content launcher\_release_key.py -Encoding ASCII
  Write-Host "Update key: $pub  (the updater must be built with -DUPDATER_PUBLIC_KEY_HEX=$pub)"
}

# ---------------------------------------------------------------- build
if (-not $SkipBuild) {
  Step "PyInstaller: program ($ProgramSpec)"
  & pyinstaller --noconfirm $ProgramSpec
  if ($LASTEXITCODE) { throw "pyinstaller $ProgramSpec failed" }
  Step "PyInstaller: launcher"
  & pyinstaller --noconfirm launcher.spec
  if ($LASTEXITCODE) { throw "pyinstaller launcher.spec failed" }
}
$programDist = "dist\WAT Pro"
$launcherDist = "dist\launcher"
foreach ($d in @($programDist, $launcherDist)) { if (-not (Test-Path $d)) { throw "$d not found" } }

if (Test-Path $Out) { Remove-Item $Out -Recurse -Force }
New-Item -ItemType Directory $Out | Out-Null

# ---------------------------------------------------------------- channels
$notesArg = @()
if ($Notes) { $notesArg = @("--notes", $Notes) }

Step "Channel: app"
Copy-Item $programDist "$Out\app" -Recurse
# project_api: the launcher only talks to programs that have its project commands
$projectApi = [int]([regex]::Match((Get-Content src\version.py -Raw), 'PROJECT_API\s*=\s*(\d+)').Groups[1].Value)
Write-Json "$Out\app\version.json" @{ version = $Version; project_api = $projectApi }
Copy-Item changelog.txt "$Out\app\changelog.txt"

Step "Channel: launcher"
Copy-Item $launcherDist "$Out\launcher" -Recurse
Write-Json "$Out\launcher\version.json" @{ version = $LauncherVersion }
# default update server baked into the launcher channel (a file outside the
# channel would be removed by the updater's atomic swap)
if (-not $Store) { Write-Json "$Out\launcher\launcher_defaults.json" @{ update_url = $BaseUrl } }

if ($Store) {
  Step "MSIX layout (launcher\ + app\, entry point = launcher)"
  & powershell -ExecutionPolicy Bypass -File scripts\build_msix.ps1 -LauncherDir "$Out\launcher" -AppDir "$Out\app" -Version $Version
  exit $LASTEXITCODE
}

& $py tools/release.py channel --box "$Out\app" --url "$BaseUrl/app" --version $Version --key $privateKey @notesArg
& $py tools/release.py channel --box "$Out\launcher" --url "$BaseUrl/launcher" --version $LauncherVersion --key $privateKey @notesArg

if ($UpdaterBuild) {
  Step "Channel: updater"
  New-Item -ItemType Directory "$Out\updater" | Out-Null
  Copy-Item "$UpdaterBuild\*" "$Out\updater" -Recurse -Exclude "*.pdb","*.lib","*.exp","settings.ini",".cache","keygen.exe","sign_manifest.exe"
  Copy-Item "$Out\updater\updater.exe" "$Out\updater\updater_new.exe" -Force
  & $py tools/release.py channel --box "$Out\updater" --url "$BaseUrl/updater" --version $UpdaterVersion --key $privateKey
}

# ---------------------------------------------------------------- verify + install folder
Step "Verify signatures"
foreach ($c in @("app", "launcher", "updater")) {
  if (Test-Path "$Out\$c\manifest.json") { & $py tools/release.py verify --box "$Out\$c" --pubkey "$KeyDir\release_public.key" }
}

Step "Install folder (what the installer puts on disk)"
$install = "$Out\install"
New-Item -ItemType Directory $install | Out-Null
Copy-Item "$Out\launcher" "$install\launcher" -Recurse
Copy-Item "$Out\app" "$install\app" -Recurse
Get-ChildItem $install -Recurse -Include "manifest.json","manifest.json.sig" | Remove-Item
if ($UpdaterBuild) {
  Get-ChildItem "$Out\updater" -Exclude "manifest.json","manifest.json.sig" | Copy-Item -Destination $install -Recurse
  @"
[Updater]
uri=$BaseUrl/updater
version=$UpdaterVersion

[App]
uri=$BaseUrl/launcher
folder=launcher
executable=launcher\launcher.exe
version=$LauncherVersion
"@ | Set-Content "$install\settings.ini" -Encoding ASCII
}

Write-Host "`nDone: $Out" -ForegroundColor Green
