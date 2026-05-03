"""Indexa el Brand Vault de un cliente.

Lee el `.md` desde disco, lo upsertea en la tabla `brand_vaults` (source-of-truth)
y reindexa LanceDB desde el contenido recién persistido.

Uso:
    uv run python -m scripts.index_brand_vault --client nike
    uv run python -m scripts.index_brand_vault --client nike --source brand_vaults/nike.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.db.repositories import brand_vault_repo, client_repo
from app.db.session import SessionLocal
from app.knowledge.vault_indexer import index_brand_vault


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Upsert + indexa el Brand Vault de un cliente."
    )
    parser.add_argument("--client", required=True, help="slug del cliente (ej: nike)")
    parser.add_argument(
        "--source",
        default=None,
        help="Ruta al .md (default: brand_vaults/{client}.md)",
    )
    args = parser.parse_args()

    source = Path(args.source) if args.source else Path(f"brand_vaults/{args.client}.md")
    if not source.exists():
        print(f"ERROR: archivo {source} no existe", file=sys.stderr)
        return 1

    content = source.read_text(encoding="utf-8")

    db = SessionLocal()
    try:
        client = client_repo.get_by_slug(db, args.client)
        if client is None:
            print(
                f"ERROR: cliente '{args.client}' no existe en DB. "
                "Creá el cliente primero (POST /api/clients/ o seed_dev_data).",
                file=sys.stderr,
            )
            return 1
        brand_vault_repo.upsert(db, client_id=client.id, content=content)
    finally:
        db.close()

    chunks = index_brand_vault(args.client, content)
    print(
        f"Brand Vault '{args.client}' upsertado en DB e indexado "
        f"({chunks} chunks en LanceDB) desde {source}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
