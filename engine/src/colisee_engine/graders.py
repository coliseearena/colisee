"""Juges automatiques des packs : déterministes, sans modèle.

Chaque juge renvoie {score: 0..1, details: [...]} :
- `tests` : le code de la réponse est exécuté avec des tests (un `assert` par test) dans un bac à
  sable. Score = tests réussis / tests.
- `json` : la réponse doit contenir un JSON valide, conforme au schéma ; `attendu` vérifie des
  valeurs précises (chemin pointé → valeur). Score = moyenne des vérifications.
- `criteres` : liste de vérifications textuelles (contient, absent, exact, regex, longueur, langue).

Bac à sable (code écrit par les modèles !) : conteneur Docker jetable sans réseau, 256 Mo, 1 CPU,
lecture seule, utilisateur sans droits, 10 s max. Sans Docker : sous-processus `python -I` dans un
dossier temporaire avec limites mémoire/CPU (moins isolé, signalé dans le détail).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import uuid
from pathlib import Path

import jsonschema

from colisee_engine.i18n import T

SANDBOX_IMAGE = os.environ.get("COLISEE_SANDBOX_IMAGE", "python:3.12-alpine")
TIMEOUT_S = 10

RUNNER = r"""
import json, sys
src = open("/w/reponse.py" if len(sys.argv) < 2 else sys.argv[1] + "/reponse.py").read()
tests = json.load(open("/w/tests.json" if len(sys.argv) < 2 else sys.argv[1] + "/tests.json"))
ns = {"__name__": "reponse"}
out = []
try:
    exec(compile(src, "reponse.py", "exec"), ns)
except BaseException as e:
    print(json.dumps({"load_error": f"{type(e).__name__}: {e}"[:300]})); sys.exit(0)
for t in tests:
    try:
        exec(compile(t, "test", "exec"), dict(ns)); out.append([True, ""])
    except BaseException as e:
        out.append([False, f"{type(e).__name__}: {e}"[:200]])
print(json.dumps({"results": out}))
"""


# --- extraction ------------------------------------------------------------------------------


def extract_code(text: str, lang: str = "python") -> str:
    """Blocs ```python … ``` (tous, concaténés) ; sinon bloc ``` quelconque ; sinon le texte."""
    blocks = re.findall(rf"```(?:{lang}|py)\s*\n(.*?)```", text, re.S | re.I)
    if not blocks:
        blocks = re.findall(r"```[\w+-]*\s*\n(.*?)```", text, re.S)
    return "\n\n".join(blocks) if blocks else text


def extract_json(text: str):
    """Premier JSON valide trouvé (bloc ```json, puis {…} ou […] le plus large)."""
    candidates = re.findall(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    for opener, closer in (("{", "}"), ("[", "]")):
        i, j = text.find(opener), text.rfind(closer)
        if i != -1 and j > i:
            candidates.append(text[i : j + 1])
    candidates.append(text)
    for c in candidates:
        try:
            return json.loads(c.strip())
        except ValueError:
            continue
    raise ValueError(T("no valid JSON in the answer", "aucun JSON valide dans la réponse"))


def norm(s) -> str:
    s = unicodedata.normalize("NFKC", str(s)).strip().lower()
    return re.sub(r"\s+", " ", s).rstrip(" .!")


# --- bac à sable ----------------------------------------------------------------------------


def sandbox_mode() -> str:
    mode = os.environ.get("COLISEE_SANDBOX", "auto")
    if mode != "auto":
        return mode
    if shutil.which("docker"):
        try:
            r = subprocess.run(["docker", "info"], capture_output=True, timeout=5)
            if r.returncode == 0:
                return "docker"
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "local"


def run_python_tests(code: str, tests: list[str], mode: str | None = None) -> dict:
    mode = mode or sandbox_mode()
    with tempfile.TemporaryDirectory(prefix="colisee-") as d:
        Path(d, "reponse.py").write_text(code, encoding="utf-8")
        Path(d, "tests.json").write_text(json.dumps(tests), encoding="utf-8")
        Path(d, "runner.py").write_text(RUNNER, encoding="utf-8")
        os.chmod(d, 0o755)
        for f in Path(d).iterdir():
            os.chmod(f, 0o644)
        name = f"colisee-sbx-{uuid.uuid4().hex[:10]}"
        if mode == "docker":
            # Au délai, `docker kill` par le nom : tuer la commande `docker run` ne suffit pas,
            # le conteneur continuerait de tourner (et `timeout` en PID 1 ne tue pas l'enfant).
            cmd = [
                "docker", "run", "--rm", "--name", name, "--label", "colisee=sandbox",
                "--network", "none", "--memory", "256m", "--cpus", "1",
                "--pids-limit", "64", "--read-only", "--user", "65534:65534", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "-v", f"{d}:/w:ro",
                SANDBOX_IMAGE, "python", "-I", "/w/runner.py",
            ]  # fmt: skip
            preexec = None
        else:
            cmd = [sys.executable, "-I", f"{d}/runner.py", d]
            preexec = _limits
        try:
            r = subprocess.run(
                cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=d,
                preexec_fn=preexec, env={"PATH": "/usr/bin:/bin"},
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            if mode == "docker":
                subprocess.run(["docker", "kill", name], capture_output=True, timeout=10)
            return {
                "error": T(f"timed out ({TIMEOUT_S} s)", f"délai dépassé ({TIMEOUT_S} s)"),
                "mode": mode,
            }
    if r.returncode < 0 or r.returncode == 137:  # tué par un signal : limite CPU/mémoire
        return {
            "error": T(
                f"timed out or limit reached ({TIMEOUT_S} s, 256-512 MB)",
                f"délai dépassé ou limite atteinte ({TIMEOUT_S} s, 256-512 Mo)",
            ),
            "mode": mode,
        }
    try:
        data = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"error": (r.stderr or r.stdout or "sortie illisible")[-300:], "mode": mode}
    data["mode"] = mode
    return data


def cleanup_sandboxes() -> int:
    """Tue les conteneurs bac à sable orphelins (processus Colisée tué en plein test)."""
    if not shutil.which("docker"):
        return 0
    try:
        r = subprocess.run(
            ["docker", "ps", "-q", "--filter", "label=colisee=sandbox"],
            capture_output=True, text=True, timeout=10,
        )  # fmt: skip
        ids = r.stdout.split()
        if ids:
            subprocess.run(["docker", "kill", *ids], capture_output=True, timeout=20)
        return len(ids)
    except (OSError, subprocess.TimeoutExpired):
        return 0


def _limits() -> None:  # pragma: no cover - exécuté dans le sous-processus
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT_S, TIMEOUT_S))
    resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))


# --- juges -----------------------------------------------------------------------------------


def grade_tests(answer: str, spec: dict) -> dict:
    tests = spec["tests"]
    if isinstance(tests, str):
        tests = [t for t in tests.strip().splitlines() if t.strip()]
    code = extract_code(answer, spec.get("langage", "python"))
    res = run_python_tests(code, tests)
    if "error" in res or "load_error" in res:
        why = res.get("error") or res.get("load_error")
        return {
            "score": 0.0,
            "details": [{"ok": False, "check": T("run", "exécution"), "info": why}],
            "sandbox": res["mode"],
        }
    details = [
        {"ok": ok, "check": t.strip()[:120], "info": info}
        for t, (ok, info) in zip(tests, res["results"], strict=True)
    ]
    return {
        "score": sum(d["ok"] for d in details) / len(details),
        "details": details,
        "sandbox": res["mode"],
    }


def _get(obj, path: str):
    for part in path.split("."):
        obj = obj[int(part)] if isinstance(obj, list) else obj[part]
    return obj


def grade_json(answer: str, spec: dict) -> dict:
    try:
        data = extract_json(answer)
    except ValueError as e:
        return {
            "score": 0.0,
            "details": [{"ok": False, "check": T("valid JSON", "JSON valide"), "info": str(e)}],
        }
    details = [{"ok": True, "check": T("valid JSON", "JSON valide"), "info": ""}]
    if schema := spec.get("schema"):
        try:
            jsonschema.validate(data, schema)
            details.append({"ok": True, "check": T("schema", "schéma"), "info": ""})
        except jsonschema.ValidationError as e:
            details.append({"ok": False, "check": T("schema", "schéma"), "info": e.message[:200]})
    for path, want in (spec.get("attendu") or {}).items():
        try:
            got = _get(data, path)
        except (KeyError, IndexError, TypeError, ValueError):
            details.append(
                {"ok": False, "check": f"{path} = {want!r}", "info": T("missing", "absent")}
            )
            continue
        ok = norm(got) == norm(want) if not isinstance(want, (int, float)) else got == want
        details.append(
            {
                "ok": ok,
                "check": f"{path} = {want!r}",
                "info": "" if ok else T(f"got {got!r}", f"reçu {got!r}"),
            }
        )
    return {"score": sum(d["ok"] for d in details) / len(details), "details": details}


_FR = (
    "le la les de des du un une et est que qui dans pour pas sur avec il elle nous vous ce cette "
    "au aux en ne plus"
)
_EN = "the of and to is in that it for on with as was are this be by not you"
FR_WORDS, EN_WORDS = frozenset(_FR.split()), frozenset(_EN.split())


def _check(text: str, c: dict) -> tuple[bool, str, str]:
    t = norm(text)
    if "contient" in c:
        words = c["contient"] if isinstance(c["contient"], list) else [c["contient"]]
        miss = [w for w in words if norm(w) not in t]
        return (
            not miss,
            T(f"contains {words}", f"contient {words}"),
            (T(f"missing {miss}", f"manque {miss}") if miss else ""),
        )
    if "absent" in c:
        words = c["absent"] if isinstance(c["absent"], list) else [c["absent"]]
        found = [w for w in words if norm(w) in t]
        return (
            not found,
            T(f"without {words}", f"sans {words}"),
            (T(f"found {found}", f"trouvé {found}") if found else ""),
        )
    if "exact" in c:
        allowed = c["exact"] if isinstance(c["exact"], list) else [c["exact"]]
        ok = t in {norm(a) for a in allowed}
        return (
            ok,
            T(f"exactly {allowed}", f"exactement {allowed}"),
            "" if ok else T(f"got “{text.strip()[:80]}”", f"reçu « {text.strip()[:80]} »"),
        )
    if "regex" in c:
        ok = re.search(c["regex"], text, re.I | re.M) is not None
        return ok, T(f"pattern {c['regex']}", f"motif {c['regex']}"), ""
    if "mots_max" in c or "mots_min" in c:
        n = len(re.findall(r"\w+", text))
        lo, hi = c.get("mots_min", 0), c.get("mots_max", 10**9)
        rng = f"{lo}–{hi if hi < 10**9 else '∞'}"
        return lo <= n <= hi, T(f"{rng} words", f"{rng} mots"), T(f"{n} words", f"{n} mots")
    if "langue" in c:
        words = re.findall(r"[a-zàâçéèêëîïôûùüÿœ']+", t)
        fr, en = sum(w in FR_WORDS for w in words), sum(w in EN_WORDS for w in words)
        ok = fr > en if c["langue"] == "fr" else en > fr
        return ok, T(f"language {c['langue']}", f"langue {c['langue']}"), f"fr={fr} en={en}"
    raise ValueError(T(f"unknown criterion: {c}", f"critère inconnu : {c}"))


def grade_criteria(answer: str, spec: dict) -> dict:
    details = []
    for c in spec["criteres"]:
        ok, label, info = _check(answer, c)
        details.append({"ok": ok, "check": label, "info": info})
    return {"score": sum(d["ok"] for d in details) / len(details), "details": details}


GRADERS = {"tests": grade_tests, "json": grade_json, "criteres": grade_criteria}


def grade(answer: str, spec: dict) -> dict:
    return GRADERS[spec["type"]](answer or "", spec)
