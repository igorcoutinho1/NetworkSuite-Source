$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    Write-Host "Verificações offline"
    $previousTrace = $env:SUITE_QA_TRACE
    try {
        $env:SUITE_QA_TRACE = "1"
        python -X faulthandler -u tests/verificar_suite.py .
        if ($LASTEXITCODE -ne 0) { throw "Falha nos testes offline (código $LASTEXITCODE)" }
    }
    finally {
        $env:SUITE_QA_TRACE = $previousTrace
    }

    Write-Host "Testes automatizados"
    python -X faulthandler -u -m unittest discover -s tests -p "test_*.py" -v
    if ($LASTEXITCODE -ne 0) { throw "Falha nos testes automatizados (código $LASTEXITCODE)" }
    Write-Host "Compilando aplicativo"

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
