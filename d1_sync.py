"""Synchronise uniquement le miroir de développement. Local par défaut."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import UUID

from d1_export import export, SCHEMA

CONFIG = SCHEMA.with_name("wrangler.toml")
QUERY = ("SELECT site, day, etag, rows_count, length(CAST(body AS BLOB)) AS bytes "
         "FROM vp_documents ORDER BY site, day")


def run(*args):
    return json.loads(subprocess.check_output(["wrangler", "d1", *args, "--json"], text=True))


def dev_config(folder, databases):
    matches = [item["uuid"] for item in databases if item["name"] == "vrai-prix-dev"]
    if len(matches) != 1 or not UUID(matches[0]).int:
        raise ValueError("Base unique vrai-prix-dev requise")
    template = CONFIG.read_text(encoding="utf-8")
    config = folder / "wrangler.toml"
    config.write_text(template.replace(str(UUID(int=0)), str(UUID(matches[0]))), encoding="utf-8")
    return config


def sync(source, folder, execute):
    # Préparer le schéma même si la base est vide.
    execute("--file", str(SCHEMA))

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
