# distribuer.ps1 - prepare dist/MareeMortelle.zip : l'exe, assets/ et les licences.
# Usage, depuis la racine du projet : powershell -ExecutionPolicy Bypass -File tools/distribuer.ps1
$ErrorActionPreference = "Stop"
$dir = "dist/MareeMortelle"
$zip = "dist/MareeMortelle.zip"

blood build zombies.main --release -o build/mareemortelle.exe
if ($LASTEXITCODE -ne 0) { throw "la compilation a echoue" }

if (Test-Path dist) { Remove-Item -Recurse -Force dist }
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item build/mareemortelle.exe $dir
Copy-Item -Recurse assets "$dir/assets"
foreach ($f in "LICENSE", "vendor/LICENSE", "vendor/THIRD-PARTY-NOTICES.md") {
  if (Test-Path $f) { Copy-Item $f (Join-Path $dir ($f -replace "/", "-")) }
}

Compress-Archive -Path $dir -DestinationPath $zip
"{0} : {1:N0} Mo" -f $zip, ((Get-Item $zip).Length / 1MB)
