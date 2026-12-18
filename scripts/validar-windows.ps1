$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    python tests/verificar_suite.py .
    if ($LASTEXITCODE -ne 0) { throw "Falha nos testes offline" }

    python -m unittest discover -s tests -p "test_*.py"
    if ($LASTEXITCODE -ne 0) { throw "Falha nos testes automatizados" }

    pyinstaller --noconfirm --onefile --windowed --icon="assets/icons/app_icon.png" --add-data "assets;assets" --name "NetworkDiagnosticSuite" main.py
    if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar" }

    $exe = (Resolve-Path "dist\NetworkDiagnosticSuite.exe").Path
    $process = Start-Process -FilePath $exe -ArgumentList "--verificar-loopback" -PassThru
    if (-not $process.WaitForExit(60000)) {
        Stop-Process -Id $process.Id -ErrorAction SilentlyContinue
        throw "Tempo esgotado ao iniciar o aplicativo"
    }
    if ($process.ExitCode -ne 0) { throw "O pacote retornou erro ao iniciar" }
    Get-FileHash -Path $exe -Algorithm SHA256
}
finally {
    Pop-Location
}
