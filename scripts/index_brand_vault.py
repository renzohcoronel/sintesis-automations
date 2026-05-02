"""Indexa el Brand Vault de un cliente.

Uso:
    uv run python -m scripts.index_brand_vault --client nike
    uv run python -m scripts.index_brand_vault --client nike --source brand_vaults/nike.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.knowledge.vault_indexer import index_brand_vault


def main() -> int:
    parser = argparse.ArgumentParser(description="Indexa el Brand Vault de un cliente en LanceDB")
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

    chunks = index_brand_vault(args.client, source)
    print(f"Indexados {chunks} chunks del Brand Vault '{args.client}' desde {source}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
