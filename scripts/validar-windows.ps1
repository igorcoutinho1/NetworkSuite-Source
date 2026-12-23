$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    Write-Host "Dependências"
    python -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Dependências incompatíveis" }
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
    python -I scripts/icone_windows.py
    if ($LASTEXITCODE -ne 0) { throw "Falha na geração do ícone Windows" }

    python -I -X utf8 scripts/avisos.py
    if ($LASTEXITCODE -ne 0) { throw "Falha na coleta de avisos" }
    pyinstaller --noconfirm --onefile --windowed --additional-hooks-dir scripts/hooks --exclude-module PIL --icon="build/app_icon.ico" --add-data "assets;assets" --add-data "build/avisos.json;assets" --name "NetworkDiagnosticSuite" --version-file version.txt main.py
    if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar" }

    $exe = (Resolve-Path "dist\NetworkDiagnosticSuite.exe").Path
    $expected = (python -c "from constants import APP_VERSION; print(APP_VERSION)")
    if ($LASTEXITCODE -ne 0 -or (Get-Item $exe).VersionInfo.ProductVersion -ne $expected) {
        throw "A versão do executável diverge de APP_VERSION"
    }
    $pin = (Get-Content -Raw -Path tests/sha256_chave_publica.txt).Trim()
    if ($pin -cnotmatch '^[0-9a-f]{64}$') { throw "Impressão digital de referência inválida" }
    $process = Start-Process -FilePath $exe -ArgumentList @("--verificar-loopback", "--sha256-chave", $pin) -PassThru
    if (-not $process.WaitForExit(60000)) {
        Stop-Process -Id $process.Id -ErrorAction SilentlyContinue
        throw "Tempo esgotado ao iniciar o aplicativo"
    }
    if ($process.ExitCode -ne 0) { throw "O pacote retornou erro ao iniciar" }
    Write-Host "SHA-256 da chave no binário Windows · $pin"
    python -I -X utf8 scripts/validar_atualizacao.py $exe
    if ($LASTEXITCODE -ne 0) { throw "Falha no ensaio HTTPS do atualizador" }
    Get-FileHash -Path $exe -Algorithm SHA256
}
finally {
    Pop-Location
}
