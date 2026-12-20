@echo off
setlocal
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $target=Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Hermes.url'; $data='[InternetShortcut]'+[Environment]::NewLine+'URL=https://fluffy-disco-xr9x5v466q99h9qw-8765.app.github.dev/entry'+[Environment]::NewLine; if (!(Test-Path -LiteralPath $target)) { $stream=[IO.File]::Open($target,'CreateNew','Write','None'); try { $bytes=[Text.Encoding]::ASCII.GetBytes($data); $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() } }; if ([IO.File]::ReadAllText($target) -cne $data) { throw 'Desktop shortcut exists with other contents. File preserved.' }; Write-Output 'Hermes shortcut verified.'"
if errorlevel 1 exit /b 1
