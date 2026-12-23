#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export QT_QPA_PLATFORM=offscreen
python -m pip check
python tests/verificar_suite.py .
python -m unittest discover -s tests -p 'test_*.py'
python -I -X utf8 scripts/avisos.py
pyinstaller --clean --noconfirm --onefile --windowed --additional-hooks-dir scripts/hooks --exclude-module PIL --add-data "assets:assets" --add-data "build/avisos.json:assets" --name NetworkDiagnosticSuite main.py
pin=$(cat tests/sha256_chave_publica.txt)
[[ "$pin" =~ ^[0-9a-f]{64}$ ]]
cd dist
timeout 45 ./NetworkDiagnosticSuite --verificar-loopback --sha256-chave "$pin"
echo "SHA-256 da chave no binário Linux · $pin"
sha256sum NetworkDiagnosticSuite > SHA256SUMS
tar -czf NetworkDiagnosticSuite-Linux-x86_64.tar.gz NetworkDiagnosticSuite SHA256SUMS
python -I -X utf8 ../scripts/validar_atualizacao.py NetworkDiagnosticSuite-Linux-x86_64.tar.gz
