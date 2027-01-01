# Skill or Skip
# Copyright (c) 2026 Kirk Clarke
# https://github.com/kclarkedesign/skill-or-skip | https://www.youtube.com/@kirkclarkebuilds
# SPDX-License-Identifier: MIT
#
# skill-or-skip on Windows: scan, run, grade and report in one go, using your own plan sign-ins.
# Usage (from PowerShell):
#   powershell -ExecutionPolicy Bypass -File .\run-test.ps1 -Skill <skill folder> -Tests <tests.json> [options]
#   -Skill path          skill folder to test (a fresh clone, or a copy with a COMMIT.txt next to it)
#   -Tests file          tests file (start from examples\)
#   -Name first          folder name prefix under runs\ (default: the skill folder's name)
#   -Models a,b,c        provider:model list (default: Haiku, Sonnet, Opus and your Codex default)
#   -Repeats 2           runs per prompt, model and mode
#   -NoForced            skip the third Claude arm (skill called by name); it runs by default
#   -Judge provider:model  blind judge (default: your Codex default, else Sonnet)
# Works from this repo (scripts\ next to it) or a lab folder that keeps the skill in skill\scripts\.
# Nothing is installed into your real skills folder.

param(
    [Parameter(Mandatory = $true)][string]$Skill,
    [Parameter(Mandatory = $true)][string]$Tests,
    [string]$Name = "",
    [string[]]$Models = @("claude-code:haiku", "claude-code:sonnet", "claude-code:opus", "codex:default"),
    [int]$Repeats = 2,
    [switch]$NoForced,
    [string]$Judge = "codex:default"
)

$ErrorActionPreference = "Stop"
$Skill = (Resolve-Path $Skill).Path
$Tests = (Resolve-Path $Tests).Path
if (-not $Name) { $Name = Split-Path $Skill -Leaf }
$scripts = @("$PSScriptRoot\scripts", "$PSScriptRoot\skill\scripts") | Where-Object { Test-Path "$_\scan.py" } | Select-Object -First 1
if (-not $scripts) { throw "Can't find scan.py in scripts\ or skill\scripts\ next to this file." }

Set-Location $PSScriptRoot
# "powershell -File" passes "a,b,c" as one string, so split it here.
$Models = @($Models | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
New-Item -ItemType Directory -Force -Path runs | Out-Null
$out = "runs\$Name-" + (Get-Date -Format "yyyyMMdd-HHmm")
Start-Transcript -Path "$out.log" | Out-Null

try {
    # Full paths, so nothing here can resolve to a PowerShell function or alias by mistake.
    $pyLauncher = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $python = Get-Command python -CommandType Application -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notlike "*WindowsApps*" } | Select-Object -First 1
    if ($pyLauncher) { $pyExe = $pyLauncher.Source; $pyArgs = @("-3") }
    elseif ($python) { $pyExe = $python.Source; $pyArgs = @() }
    else { throw "Python 3 isn't installed. Install it with: winget install Python.Python.3.12" }

    # Drop models whose CLI isn't installed, and say so.
    $cli = @{ "claude-code" = "claude"; "codex" = "codex"; "gemini-cli" = "gemini"; "copilot" = "copilot"; "opencode" = "opencode"; "cmd" = $null }
    $keep = @()
    foreach ($m in $Models) {
        $binary = $cli[$m.Split(":")[0]]
        if ($binary -and -not (Get-Command $binary -ErrorAction SilentlyContinue)) { Write-Host "$binary not found: skipping $m" -ForegroundColor Yellow }
        else { $keep += $m }
    }
    if ($keep.Count -eq 0) { throw "None of the requested models' CLIs are installed." }
    # An API or dry-run judge has no CLI to look for (Get-Command refuses a null name); the Python side checks its key.
    $judgeBinary = $cli[$Judge.Split(":")[0]]
    if ($judgeBinary -and -not (Get-Command $judgeBinary -ErrorAction SilentlyContinue)) { $Judge = "claude-code:sonnet" }

    Write-Host "`n== 1. Safety scan (also shows the license) ==" -ForegroundColor Cyan
    & $pyExe @pyArgs "$scripts\scan.py" $Skill --json "$out-scan.json"
    if ($LASTEXITCODE -eq 3) { throw "Scan came back RED. Stopping so you can read it." }
    if ($LASTEXITCODE -ne 0) { throw "The scan itself failed (exit $LASTEXITCODE). See the error above." }
    if (-not (Test-Path "$Skill\.git") -and -not (Test-Path "$Skill\COMMIT.txt") -and -not (Test-Path "$Skill\..\COMMIT.txt")) {
        Write-Host "No .git or COMMIT.txt: the report won't say which version was tested." -ForegroundColor Yellow
    }

    Write-Host "`n== 2. Runs: $($keep -join ', ') x $Repeats ==" -ForegroundColor Cyan
    $runArgs = @("--skill", $Skill, "--tests", $Tests, "--models") + $keep + @("--repeats", "$Repeats", "--out", $out)
    if ($NoForced) { $runArgs += "--no-forced" }
    & $pyExe @pyArgs "$scripts\run.py" @runArgs
    if ($LASTEXITCODE -ne 0) { throw "Every run failed. See the errors above." }

    Write-Host "`n== 3. Grading (judge: $Judge) ==" -ForegroundColor Cyan
    & $pyExe @pyArgs "$scripts\grade.py" $out --judge $Judge

    Write-Host "`n== 4. Report ==" -ForegroundColor Cyan
    & $pyExe @pyArgs "$scripts\report.py" $out
    Start-Process "$out\report.html"
    Write-Host "`nDone. Results are in $PSScriptRoot\$out" -ForegroundColor Green
}
finally {
    Stop-Transcript | Out-Null
}
