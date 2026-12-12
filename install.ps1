# Install skills from this repo for Claude Code and other agents (Windows PowerShell 5.1+ / pwsh 7).
#   irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1 | iex
#   & ([scriptblock]::Create((irm https://raw.githubusercontent.com/alfredwesterveld/agent-skills/main/install.ps1))) pdf-read
# No arguments = all skills.
# Targets: ~\.agents\skills, plus ~\.claude\skills if ~\.claude exists.
#   $env:SKILLS_DIRS = "dir1;dir2" overrides them.
# $env:REF = "<tag|branch|commit>" installs that version instead of main.
# $env:AGENT_SKILLS_SRC = "C:\path\to\checkout" installs from a local copy instead of GitHub (used by CI).
# The whole body is one script block: a cut-off download runs nothing, and no variables
# or preferences leak into your session when run through iex.
& {
  $ErrorActionPreference = "Stop"
  $ProgressPreference = "SilentlyContinue"   # PS 5.1 downloads are very slow with the progress bar
  $Repo = "alfredwesterveld/agent-skills"
  $Ref = if ($env:REF) { $env:REF } else { "main" }
  if ($env:SKILLS_DIRS) {
    $Dirs = $env:SKILLS_DIRS -split ";" | Where-Object { $_ }
  } else {
    $Dirs = @("$HOME\.agents\skills")
    if (Test-Path "$HOME\.claude") { $Dirs = @("$HOME\.claude\skills") + $Dirs }
  }

  foreach ($n in $args) {
    if ($n -notmatch '^[A-Za-z0-9._-]+$' -or $n -in @(".", "..")) { throw "invalid skill name: $n" }
  }

  $uvLocal = "$HOME\.local\bin\uv.exe"
  if (-not (Get-Command uv -ErrorAction SilentlyContinue) -and -not (Test-Path $uvLocal)) {
    Write-Host "uv not found; installing it (single binary, user-level): https://astral.sh/uv"
    powershell -NoProfile -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  }

  $tmp = Join-Path ([IO.Path]::GetTempPath()) ("agent-skills-" + [guid]::NewGuid())
  New-Item -ItemType Directory $tmp | Out-Null
  try {
    if ($env:AGENT_SKILLS_SRC) {
      $src = Join-Path $env:AGENT_SKILLS_SRC "skills"
    } else {
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
      $zip = Join-Path $tmp "repo.zip"
      Invoke-WebRequest "https://codeload.github.com/$Repo/zip/$Ref" -OutFile $zip -UseBasicParsing
      Expand-Archive $zip -DestinationPath $tmp
      $src = Join-Path (Get-ChildItem $tmp -Directory | Select-Object -First 1).FullName "skills"
    }
    $names = if ($args.Count) { $args } else { (Get-ChildItem $src -Directory).Name }
    foreach ($d in $Dirs) {
      New-Item -ItemType Directory -Force $d | Out-Null
      foreach ($n in $names) {
        if (-not (Test-Path (Join-Path $src $n) -PathType Container)) { throw "unknown skill: $n" }
        $dest = Join-Path $d $n
        if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
        Copy-Item -Recurse (Join-Path $src $n) $dest
        Write-Host "installed $n -> $dest"
      }
    }
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
      Write-Host "note: uv is in $HOME\.local\bin but not on PATH in this window; open a new terminal."
    }
    Write-Host "done. Restart your agent so it picks up new skills."
  } finally { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
} @args
