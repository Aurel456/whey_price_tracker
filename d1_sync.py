"""Synchronise les prix dans D1. Local par défaut."""
import argparse
import json
import os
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
    # Wrangler peut mêler la progression de l’import à la sortie JSON.
    # Pour un fichier, sync() contrôle systématiquement les écritures par relecture.
    if "--file" in args:
        return None
    return json.loads(proc.stdout)


def remote_config(folder, databases, production=False):
    name = "vrai-prix-prod" if production else "vrai-prix-dev"
    matches = [item["uuid"] for item in databases if item["name"] == name]
    if len(matches) != 1 or not UUID(matches[0]).int:
        raise ValueError(f"Base unique {name} requise")
    template = CONFIG.with_name("deploy.toml") if production else CONFIG
    content = template.read_text(encoding="utf-8").replace("workers_dev = false", "workers_dev = true")
    config = folder / "remote.toml"
    config.write_text(content.replace(str(UUID(int=0)), str(UUID(matches[0]))), encoding="utf-8")
    return config


def prepare_remote(production):
    if production and os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise RuntimeError("Production réservée à main")
    databases = run("list")
    if production and not any(item["name"] == "vrai-prix-prod" for item in databases):
        subprocess.run(["wrangler", "d1", "create", "vrai-prix-prod", "--location", "weur", "--no-update-config"],
                       check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        databases = run("list")
    return remote_config(CONFIG.parent, databases, production)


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
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--remote-prod", action="store_true")
    target.add_argument("--remote-dev", action="store_true", help="Base distante vrai-prix-dev uniquement")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        remote = args.remote_dev or args.remote_prod
        config = prepare_remote(args.remote_prod) if remote else CONFIG

        def execute(*options):
            result = run("execute", "DB", "--config", str(config),
                         "--remote" if remote else "--local", *options)
            if "--file" in options:
                return
            if not result or not all(item.get("success") for item in result):
                raise RuntimeError("Échec d’une requête D1")
            return result

        source = Path("cloudflare-dist" if args.remote_prod else "docs")
        sync(source / "api/v1", folder, execute)


if __name__ == "__main__":
    main()
