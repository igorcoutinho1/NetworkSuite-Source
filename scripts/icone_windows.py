"""Empacota o PNG original da aplicação como recurso ICO para o PyInstaller."""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

ROOT = Path(__file__).resolve().parents[1]
SIZES = (16, 24, 32, 48, 64, 128, 256)


def create_icon(source, target):
    image = QImage(str(source))
    if image.isNull() or image.width() != image.height() or image.width() < max(SIZES):
        raise ValueError("Confira o ícone PNG da aplicação.")
    header = bytearray(struct.pack("<HHH", 0, 1, len(SIZES)))
    offset = 6 + 16 * len(SIZES)
    pixels = bytearray()
    for size in SIZES:
        scaled = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        buffer = QBuffer()
        if not buffer.open(QIODevice.WriteOnly) or not scaled.save(buffer, "PNG"):
            raise OSError("Não foi possível converter o ícone com o Qt.")
        data = bytes(buffer.data())
        # Uma dimensão de 256 px é codificada como zero no diretório ICO.
        edge = size % 256
        header.extend(struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(data), offset + len(pixels)))
        pixels.extend(data)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(header + pixels)


if __name__ == "__main__":
    create_icon(ROOT / "assets/icons/app_icon.png", ROOT / "build/app_icon.ico")
