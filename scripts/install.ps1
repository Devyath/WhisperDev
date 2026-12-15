# Local Dictation installer. Double-click Install.bat to run this.
# Safe to run again: it only does the steps that are still needed.
param([switch]$Update)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Step($n, $total, $msg) { Write-Host ""; Write-Host "[$n/$total] $msg" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "      $msg" -ForegroundColor Green }
function Info($msg) { Write-Host "      $msg" }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Have-Winget { return [bool](Get-Command winget -ErrorAction SilentlyContinue) }

function Find-Python {
    # Returns the full path of a Python 3.10-3.12, or $null
    # Native stderr (e.g. 'No suitable Python runtime') must not abort the script under 'Stop' in PS 5.1.
    $ErrorActionPreference = 'Continue'
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '3.12', '3.11', '3.10') {
            $p = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $p) { $candidates += $p.Trim() }
        }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    foreach ($v in '312', '311', '310') {
        $candidates += "$env:LOCALAPPDATA\Programs\Python\Python$v\python.exe"
        $candidates += "$env:ProgramFiles\Python$v\python.exe"
    }
    foreach ($c in $candidates) {
        if (-not (Test-Path $c)) { continue }
        $ver = & $c -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($ver -in '3.10', '3.11', '3.12') { return $c }
    }
    return $null
}

function Find-Ollama {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $p = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
    if (Test-Path $p) { return $p }
    return $null
}

function Ollama-Running {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; return $true } catch { return $false }
}

try {
    Write-Host ""
    Write-Host "  Local Dictation - $(if ($Update) {'update'} else {'installer'})" -ForegroundColor White
    Write-Host "  Everything runs on your PC. Nothing you say is sent anywhere." -ForegroundColor DarkGray
    $total = 6

    # ---------------------------------------------------------------- 1 Python
    Step 1 $total "Checking Python"
    $python = Find-Python
    if (-not $python) {
        if (-not (Have-Winget)) {
            throw "Python 3.10-3.12 was not found and 'winget' is not available. Install Python 3.12 from https://www.python.org/downloads/release/python-31210/ (tick 'Add python.exe to PATH'), then run Install.bat again."
        }
        Info "Python not found - installing Python 3.12 (this takes a minute)..."
        winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements
        Refresh-Path
        $python = Find-Python
        if (-not $python) { throw "Python was installed but could not be located. Close this window and run Install.bat again." }
    }
    Ok "Using $python"

    # ---------------------------------------------------------------- 2 Hardware
    Step 2 $total "Choosing models for your hardware"
    $vramMb = 0
    $nvidia = $false
    $oldGpu = $false
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
        try {
            $out = & nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) { $nvidia = $true; $vramMb = [int](($out | Select-Object -First 1).Trim()) }
            # GPU speech needs compute capability 7.0+ (GTX 16xx / RTX 20xx or newer). Older drivers may not report it.
            $cc = & nvidia-smi --query-gpu=compute_cap --format=csv,noheader,nounits 2>$null
            if ($LASTEXITCODE -eq 0 -and $cc) {
                $ccVal = 0.0
                if ([double]::TryParse(($cc | Select-Object -First 1).Trim(), [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$ccVal) -and $ccVal -lt 7.0) { $oldGpu = $true }
            }
        } catch { }
    }
    $settingsPath = Join-Path $Root 'settings.json'
    $settings = @{}
    if (Test-Path $settingsPath) {
        try { (Get-Content $settingsPath -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $settings[$_.Name] = $_.Value } } catch { }
    }
    if ($nvidia -and $oldGpu) {
        $tier = "older NVIDIA GPU (GTX 10-series or earlier) - speech runs on CPU"
        $whisper = 'small'; $cleanup = 'light'; $nvidia = $false
    } elseif ($nvidia -and $vramMb -ge 6000) {
        $tier = "NVIDIA GPU with $([math]::Round($vramMb/1024)) GB - best quality"
        $whisper = 'large-v3-turbo'; $cleanup = 'full'
    } elseif ($nvidia) {
        $tier = "NVIDIA GPU with $([math]::Round($vramMb/1024)) GB - lighter models"
        $whisper = 'small'; $cleanup = 'light'
    } else {
        $tier = "no NVIDIA GPU found - runs on CPU (slower, still private)"
        $whisper = 'small'; $cleanup = 'light'
    }
    Ok $tier
    # Keep any model the user chose by hand; only fill in what is missing.
    if (-not $settings.ContainsKey('whisper_model') -or -not $settings.ContainsKey('cleanup')) {
        if (-not $settings.ContainsKey('whisper_model')) { $settings['whisper_model'] = $whisper }
        if (-not $settings.ContainsKey('cleanup')) { $settings['cleanup'] = $cleanup }
        $settings | ConvertTo-Json | Set-Content -Path $settingsPath -Encoding UTF8
    }
    Info "Speech model: $($settings['whisper_model']) | text cleanup: $($settings['cleanup'])"

    # ---------------------------------------------------------------- 3 Ollama
    Step 3 $total "Checking Ollama (runs the AI text-cleanup model)"
    # Only 'full' cleanup uses Ollama. The saved setting wins over the hardware default (set in step 2).
    $level = [string]$settings['cleanup']
    if ($level -notin 'off', 'light', 'full') { $level = 'full' }
    if ($level -ne 'full') {
        Ok "Not needed on this PC (cleanup is '$level'), skipping."
    } else {
    $ollama = Find-Ollama
    if (-not $ollama) {
        if (-not (Have-Winget)) {
            throw "Ollama was not found and 'winget' is not available. Install it from https://ollama.com/download, then run Install.bat again."
        }
        Info "Ollama not found - installing..."
        winget install --id Ollama.Ollama -e --silent --accept-package-agreements --accept-source-agreements
        Refresh-Path
        $ollama = Find-Ollama
        if (-not $ollama) { throw "Ollama was installed but could not be located. Close this window and run Install.bat again." }
    }
    if (-not (Ollama-Running)) {
        Info "Starting Ollama..."
        Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden
        $up = $false
        for ($i = 0; $i -lt 30; $i++) { Start-Sleep -Seconds 1; if (Ollama-Running) { $up = $true; break } }
        if (-not $up) { throw "Ollama did not start. Open the Ollama app from the Start menu, then run Install.bat again." }
    }
    Ok "Ollama is running"
    }

    # ---------------------------------------------------------------- 4 Python packages
    Step 4 $total "Installing Python packages (first time takes a few minutes)"
    $venvPy = Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path $venvPy)) {
        & $python -m venv (Join-Path $Root '.venv')
        if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment." }
    }
    & $venvPy -m pip install --upgrade pip --quiet
    & $venvPy -m pip install -r (Join-Path $Root 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw "Installing packages failed. Check your internet connection and run Install.bat again." }
    if ($nvidia) {
        Info "Adding NVIDIA CUDA libraries (large download, once only)..."
        & $venvPy -m pip install -r (Join-Path $Root 'requirements-gpu.txt')
        if ($LASTEXITCODE -ne 0) { Write-Host "      CUDA libraries failed to install; Whisper will fall back to CPU." -ForegroundColor Yellow }
    }
    Ok "Packages installed"

    # ---------------------------------------------------------------- 5 Models
    Step 5 $total "Downloading models (one-time, this is the big download)"
    & $venvPy (Join-Path $Root 'setup_models.py')
    if ($LASTEXITCODE -ne 0) { throw "Model download failed. Check your internet connection and run Install.bat again - it resumes where it stopped." }
    Ok "Models ready"

    # ---------------------------------------------------------------- 6 Shortcut
    Step 6 $total "Creating Desktop shortcut"
    if (-not (Test-Path (Join-Path $Root 'dictionary.txt'))) { Copy-Item (Join-Path $Root 'dictionary.example.txt') (Join-Path $Root 'dictionary.txt') }
    $desktop = [Environment]::GetFolderPath('Desktop')
    $lnkPath = Join-Path $desktop 'Local Dictation.lnk'
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut($lnkPath)
    $lnk.TargetPath = Join-Path $Root '.venv\Scripts\pythonw.exe'
    $lnk.Arguments = 'dictate.py'
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = (Join-Path $Root 'dictation.ico')
    $lnk.Description = 'Local voice dictation'
    $lnk.Save()
    Ok "Shortcut: $lnkPath"

    Write-Host ""
    Write-Host "  Done! How to use it:" -ForegroundColor Green
    Write-Host "    - Next time, start it from the Desktop shortcut 'Local Dictation' (it lives in the system tray)."
    Write-Host "    - HOLD the Right Alt key and talk, then let go: your words are typed where the cursor is."
    Write-Host "    - DOUBLE-TAP Right Alt for hands-free; tap once more to stop."
    Write-Host "    - Change the key: right-click the tray icon, or double-click change_hotkey.bat."
    Write-Host ""
    if (-not $Update) {
        Start-Process -FilePath (Join-Path $Root '.venv\Scripts\pythonw.exe') -ArgumentList 'dictate.py' -WorkingDirectory $Root
        Write-Host "  Started - look for the icon in the system tray (bottom right)." -ForegroundColor Green
    }
}
catch {
    Write-Host ""
    Write-Host "  Something went wrong:" -ForegroundColor Red
    Write-Host "  $($_.Exception.Message)" -ForegroundColor Red
    Write-Host ""
    Write-Host "  It is safe to run Install.bat again. If it keeps failing, please open an issue:" -ForegroundColor Yellow
    Write-Host "  (see the Issues tab of this project on GitHub) and paste the message above." -ForegroundColor Yellow
}
