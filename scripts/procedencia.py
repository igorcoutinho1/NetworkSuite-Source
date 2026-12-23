"""Confere referências e a execução de origem antes de autorizar o fluxo da tag."""

import json
import os
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import release


def api(path):
    return json.loads(release.gh("api", f"repos/{release.SOURCE}/{path}"))


def check(env):
    tag = env["GITHUB_REF_NAME"]
    sha = env["GITHUB_SHA"]
    event = env["GITHUB_EVENT_NAME"]
    if (
        event not in ("push", "workflow_dispatch")
        or env.get("GITHUB_REPOSITORY") != release.SOURCE
        or env.get("GITHUB_REF") != f"refs/tags/{tag}"
        or env.get("GITHUB_REF_PROTECTED") != "true"
        or not re.fullmatch("[0-9a-f]{40}", sha)
    ):
        raise ValueError("A distribuição exige uma tag protegida no repositório de origem.")
    release.validate_tag(tag)
    release.check_channel()
    obj = api(f"git/ref/tags/{tag}")["object"]
    if obj["type"] == "tag":
        obj = api(f"git/tags/{obj['sha']}")["object"]
    if obj["type"] != "commit" or obj["sha"] != sha:
        raise ValueError("A tag não corresponde mais à revisão desta execução.")
    main = api("branches/main")
    if main["protected"] is not True:
        raise ValueError("Proteja a branch principal antes da distribuição.")
    head = main["commit"]["sha"]
    if head != sha and api(f"compare/{sha}...{head}")["status"] != "ahead":
        raise ValueError("A revisão da tag não foi integrada à principal.")
    if event == "workflow_dispatch":
        number = env.get("RUN_ID", "")
        if not re.fullmatch("[1-9][0-9]{0,19}", number):
            raise ValueError("Número de execução inválido.")
        run = api(f"actions/runs/{number}")
        if (
            run["id"] != int(number)
            or run["event"] != "push"
            or run["status"] != "completed"
            or run["conclusion"] != "success"
            or run["path"] != ".github/workflows/build_and_release.yml"
            or run["head_branch"] != tag
            or run["head_sha"] != sha
            or run["repository"]["full_name"] != release.SOURCE
        ):
            raise ValueError("A compilação indicada não corresponde à tag aprovada.")
    print(f"Origem conferida · {tag} · {sha}")


if __name__ == "__main__":
    check(os.environ)
