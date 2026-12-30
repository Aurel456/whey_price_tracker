"""Synchronise uniquement le miroir de développement. Local par défaut."""
import argparse
import json
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID

from d1_export import export, SCHEMA

CONFIG = SCHEMA.with_name("wrangler.toml")
QUERY = ("SELECT site, day, etag, rows_count, length(CAST(body AS BLOB)) AS bytes "
         "FROM vp_documents ORDER BY site, day")


def run(*args):
    proc = subprocess.run(["wrangler", "d1", *args, "--json"], text=True, capture_output=True)
    if proc.returncode:
        # Ne jamais journaliser la sortie brute (SQL, URL signées, jetons).
        raw = proc.stdout + proc.stderr
        codes = re.findall(r'(?i)\b(?:code|status)["\s:=]+(\d{3,6})\b', raw)
        markers = ("authentication", "permission", "unauthorized", "forbidden",
                   "not found", "no such table", "syntax error", "too large",
                   "too long", "constraint failed", "SQLITE_ERROR", "D1_ERROR",
                   "upload", "timeout", "fetch failed", "configuration", "rate limit",
                   "invalid", "not authorized", "not supported", "outside",
                   "not allowed", "could not resolve", "no such file", "expired")
        hints = [m for m in markers if m.lower() in raw.lower()]
        step = "import SQL" if "--file" in args else args[0]
        raise RuntimeError(f"Wrangler D1 {step} ({proc.returncode}) · "
                           + ", ".join(codes + hints))
    return json.loads(proc.stdout)


def dev_config(folder, databases):
    matches = [item["uuid"] for item in databases if item["name"] == "vrai-prix-dev"]
    if len(matches) != 1 or not UUID(matches[0]).int:
        raise ValueError("Base unique vrai-prix-dev requise")
    template = CONFIG.read_text(encoding="utf-8").replace('main = "worker.mjs"', '')
    config = folder / "wrangler.toml"
    config.write_text(template.replace(str(UUID(int=0)), str(UUID(matches[0]))), encoding="utf-8")
    return config


def sync(source, folder, execute):
    # Préparer le schéma même si la base est vide.
    # Les deux petites instructions DDL passent par l’API query, sans upload.
    schema = SCHEMA.read_text(encoding="utf-8")
    execute("--command", "\n".join(line for line in schema.splitlines()
                                   if not line.lstrip().startswith("--")))

    def manifest():
        result = execute("--command", QUERY)
        return {(r["site"], r["day"]): (r["etag"], r["rows_count"], r["bytes"])
                for r in result[0]["results"]}

    existing = manifest()
    expected = {}
    sql = folder / "delta.sql"
    export(source, sql, existing=existing, manifest=expected)
    extra = existing.keys() - expected.keys()
    if extra:
        raise ValueError(f"{len(extra)} documents absents du build, synchronisation suspendue")
    changes = sum(existing.get(k) != v for k, v in expected.items())
    if changes:
        execute("--file", str(sql))
        if manifest() != expected:
            raise RuntimeError("Écart après import D1")
    print(f"{changes} documents modifiés sur {len(expected)}")
    total = sum(v[1] for k, v in expected.items() if k[0] != "_api")
    print(f"{total} relevés historiques, {expected[('_api', 'current')][1]} produits")
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remote-dev", action="store_true", help="Base distante vrai-prix-dev uniquement")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        config = dev_config(folder, run("list")) if args.remote_dev else CONFIG

        def execute(*options):
            result = run("execute", "DB", "--config", str(config),
                         "--remote" if args.remote_dev else "--local", *options)
            if not result or not all(item.get("success") for item in result):
                raise RuntimeError("Échec d’une requête D1")
            return result

        sync(Path("docs/api/v1"), folder, execute)


if __name__ == "__main__":
    main()
