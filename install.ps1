# Install skills from this repo for Claude Code and other agents (Windows PowerShell 5+ / pwsh).
#   irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1 | iex
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1))) pdf-read
# No arguments = all skills. $env:SKILLS_DIRS = "dir1;dir2" overrides the targets.
$ErrorActionPreference = "Stop"
$Repo = "alfredwesterveld/agent-skills"
$Dirs = if ($env:SKILLS_DIRS) { $env:SKILLS_DIRS -split ";" } else { @("$HOME\.claude\skills", "$HOME\.agents\skills") }

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Write-Host "uv not found; installing it (single binary, user-level): https://astral.sh/uv"
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("agent-skills-" + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null
try {
  $zip = Join-Path $tmp "repo.zip"
  Invoke-WebRequest "https://codeload.github.com/$Repo/zip/refs/heads/main" -OutFile $zip -UseBasicParsing
  Expand-Archive $zip -DestinationPath $tmp
  $src = Join-Path (Get-ChildItem $tmp -Directory | Select-Object -First 1).FullName "skills"
  $names = if ($args.Count) { $args } else { (Get-ChildItem $src -Directory).Name }
  foreach ($d in $Dirs) {
    New-Item -ItemType Directory -Force $d | Out-Null
    foreach ($n in $names) {
      if (-not (Test-Path (Join-Path $src $n))) { throw "unknown skill: $n" }
      $dest = Join-Path $d $n
      if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
      Copy-Item -Recurse (Join-Path $src $n) $dest
      Write-Host "installed $n -> $dest"
    }
  }
  Write-Host "done. Restart your agent so it picks up new skills. (Open a new terminal if uv was just installed.)"
} finally { Remove-Item -Recurse -Force $tmp }
