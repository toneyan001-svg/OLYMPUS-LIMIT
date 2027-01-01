# SPDX-License-Identifier: MPL-2.0
param(
    [string]$Python="python",
    [string]$SigningThumbprint="",
    [uri]$TimestampServer
)
$ErrorActionPreference="Stop"
Push-Location $PSScriptRoot
try {
    if ($SigningThumbprint -or $TimestampServer) {
        if ($SigningThumbprint -notmatch '^[A-Fa-f0-9]{40}$' -or -not $TimestampServer -or
            -not $TimestampServer.IsAbsoluteUri -or $TimestampServer.Scheme -notin @('https','http')) {
            throw "Provide the certificate thumbprint and a trusted timestamp URL together"
        }
        $now=Get-Date
        $certs=@(Get-ChildItem -Path Cert:\CurrentUser\My -CodeSigningCert | Where-Object {
            $_.Thumbprint -eq $SigningThumbprint -and $_.HasPrivateKey -and $_.NotBefore -le $now -and $_.NotAfter -gt $now
        })
        if ($certs.Count -ne 1) { throw "No unique valid signing identity available" }
    }
    & $Python -m unittest discover -s tests -p "test_*.py"
    if ($LASTEXITCODE -ne 0) { throw "Tests failed" }
    & $Python -m PyInstaller --clean --noconfirm --onefile --windowed --noupx --name OLYMPUS-LIMIT --version-file version.txt --add-data "static;static" --add-data "notices;notices" --add-data "LICENSE;notices" --icon static/mark.ico limit.py
    if ($LASTEXITCODE -ne 0) { throw "Build failed" }
    if ($SigningThumbprint) {
        $exe=(Resolve-Path -LiteralPath .\dist\OLYMPUS-LIMIT.exe).Path
        $null=Set-AuthenticodeSignature -LiteralPath $exe -Certificate $certs[0] -HashAlgorithm SHA256 -TimestampServer $TimestampServer.AbsoluteUri
        $sig=Get-AuthenticodeSignature -LiteralPath $exe
        if ($sig.Status -ne 'Valid' -or -not $sig.TimeStamperCertificate -or $sig.SignerCertificate.Thumbprint -ne $SigningThumbprint) {
            throw "Signature, publisher or timestamp validation failed"
        }
    }
    $test=Start-Process -FilePath (Resolve-Path -LiteralPath .\dist\OLYMPUS-LIMIT.exe).Path -ArgumentList "--self-test" -WindowStyle Hidden -Wait -PassThru
    if ($test.ExitCode -ne 0) { throw "Packaged self-test failed" }
    & $Python tools\package_windows.py
    if ($LASTEXITCODE -ne 0) { throw "Distribution verification failed" }
    Get-FileHash -LiteralPath .\dist\OLYMPUS-LIMIT.exe,.\dist\OLYMPUS-LIMIT-Windows-x64.zip -Algorithm SHA256
} finally { Pop-Location }
