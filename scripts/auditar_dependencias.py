"""Confronta os pacotes do ambiente de compilação com as versões fixadas e os avisos do PyPI."""

import argparse
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import distribution
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def inventory():
    for source in ("requirements.txt", "constraints.txt"):
        for line in (ROOT / source).read_text(encoding="utf-8").splitlines():
            if not line or line.startswith(("#", "-c ")):
                continue
            if sys.platform != "win32" and "win32" in line:
                continue
            name, version = line.split(";")[0].strip().split("==")
            if not re.fullmatch(r"[\w.-]+", name) or not re.fullmatch(r"[\d.]+", version):
                raise ValueError("Versão não fixada")
            package = distribution(name)
            if package.version != version:
                raise ValueError(f"{name} · versão instalada {package.version} · esperada {version}")
            meta = package.metadata
            classifiers = [
                c.split(" :: ")[-1]
                for c in meta.get_all("Classifier", [])
                if c.startswith("License :: ")
            ]
            license_id = (
                meta.get("License-Expression")
                or meta.get("License")
                or " / ".join(classifiers)
                or "Revisão manual"
            )
            yield name, version, license_id.splitlines()[0][:110]


def notices(package):
    name, version, license_id = package
    for attempt in range(3):
        try:
            with urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=10) as response:
                data = json.loads(response.read(4 * 1024 * 1024))
            if data["info"]["version"] != version or not isinstance(data["vulnerabilities"], list):
                raise ValueError
            active = [item["id"] for item in data["vulnerabilities"] if not item.get("withdrawn")]
            if data["info"].get("yanked"):
                active.append("versão retirada")
            return ", ".join(active)
        except (URLError, OSError, KeyError, TypeError, ValueError):
            if attempt == 2:
                return "consulta inconclusiva"
            time.sleep(1 + attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--consultar", action="store_true", help="Consultar o PyPI para cada nome e versão."
    )
    args = parser.parse_args()
    packages = list(inventory())
    print("Pacote | Versão | Licença declarada | Avisos do PyPI")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(notices, packages) if args.consultar else ["sem consulta"] * len(packages)
        issues = 0
        for package, status in zip(packages, results, strict=True):
            print(*package, status or "nenhum informado", sep=" | ")
            issues += int(bool(status) and args.consultar)
    print(f"Inventário · {len(packages)} pacotes · {issues} consultas com pendência")
    return int(bool(issues))


if __name__ == "__main__":
    sys.exit(main())
