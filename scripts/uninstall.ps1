# Removes what Install.bat added: the Desktop shortcut, the Python environment, and (optionally) the downloaded models.
# It does NOT uninstall Python or Ollama, since other programs may use them.
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "This will:"
Write-Host "  - close Local Dictation if it is running"
Write-Host "  - remove the Local Dictation shortcut from your Desktop"
Write-Host "  - delete the Python environment (.venv) in:  $Root"
Write-Host "It keeps Python, Ollama, your settings and your dictionary."
Write-Host "The speech model is asked about separately, afterwards."
Write-Host ""
$ok = Read-Host "Continue? [y/N]"
if ("$ok".Trim() -notmatch '^(y|yes)$') {
    Write-Host "Cancelled. Nothing was changed."
    exit 0
}

# Only programs started from THIS folder (literal, case-insensitive prefix match; brackets etc. are safe).
$prefix = $Root.TrimEnd('\') + '\'
Get-Process pythonw -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) } |
    Stop-Process -Force -ErrorAction SilentlyContinue

# Deletes a file or folder; a just-closed app may need a few seconds to let go of its files.
# Returns $true only if it is really gone.
function Remove-Thing($path) {
    for ($i = 0; $i -lt 8; $i++) {
        Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $path)) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}
$stuck = $false

$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Local Dictation.lnk'
if (Test-Path -LiteralPath $lnk) {
    if (Remove-Thing $lnk) { Write-Host "Removed Desktop shortcut" } else { $stuck = $true; Write-Host "Could not remove the Desktop shortcut (in use)." }
}

if (Test-Path -LiteralPath "$Root\.venv") {
    if (Remove-Thing "$Root\.venv") { Write-Host "Removed Python environment" } else { $stuck = $true; Write-Host "Could not remove all of the Python environment: some files are in use." }
}

$a = Read-Host "Also delete the downloaded speech model (about 1.6 GB)? [y/N]"
if ($a -match '^[Yy]') {
    if (Test-Path -LiteralPath "$Root\whisper-models") {
        if (Remove-Thing "$Root\whisper-models") { Write-Host "Removed speech models" } else { $stuck = $true; Write-Host "Could not remove all speech models: some files are in use." }
    }
}
Write-Host ""
Write-Host "To also remove the text-cleanup model, run:  ollama rm <model name>   (see 'ollama list')"
if ($stuck) {
    Write-Host "Some files are still in use. Restart your PC, then run Uninstall.bat again."
} else {
    Write-Host "You can now delete this folder."
}
