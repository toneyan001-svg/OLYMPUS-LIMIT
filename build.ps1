param([string]$Python="python")
$ErrorActionPreference="Stop"
Push-Location $PSScriptRoot
try {
    & $Python -m unittest discover -s tests -p "test_*.py"
    if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
    & $Python -m PyInstaller --clean --noconfirm --onefile --windowed --noupx --name OLYMPUS-LIMIT --version-file version.txt --add-data "static;static" --add-data "notices;notices" --icon static/mark.ico limit.py
    if ($LASTEXITCODE -ne 0) { throw "Build failed" }
    $test=Start-Process -FilePath (Resolve-Path -LiteralPath .\dist\OLYMPUS-LIMIT.exe).Path -ArgumentList "--self-test" -WindowStyle Hidden -Wait -PassThru
    if ($test.ExitCode -ne 0) { throw "Packaged self-test failed" }
    Get-FileHash -LiteralPath .\dist\OLYMPUS-LIMIT.exe -Algorithm SHA256
} finally { Pop-Location }
