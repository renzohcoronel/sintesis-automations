"""Paginador offset+limit para listados de la UI administrativa.

Único punto de verdad para el cálculo de offset/pages/has_prev/has_next y para
el clamping defensivo de `page` y `per_page`. Los handlers leen los query
params crudos, llaman a `Paginator.build(...)` y pasan el resultado al
template; el partial `_components/pager.html` consume la misma instancia.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from urllib.parse import urlencode

from app.core.constants import ALLOWED_PER_PAGE, DEFAULT_PER_PAGE, MAX_PER_PAGE


@dataclass(frozen=True)
class Paginator:
    """Estado de paginación inmutable para una request."""

    page: int
    per_page: int
    total: int

    @classmethod
    def build(
        cls,
        *,
        page: int | None,
        per_page: int | None,
        total: int,
        default_per_page: int = DEFAULT_PER_PAGE,
    ) -> Paginator:
        """Construye un `Paginator` clampeando inputs del usuario.

        - `per_page` se acepta solo si está en `ALLOWED_PER_PAGE`; sino se
          cae al `default_per_page` del handler. Esto evita que un user
          escriba `?per_page=99999` y reviente la query.
        - `page` se clampea al rango `[1, pages]`. `pages` es siempre >= 1
          aún con `total == 0` (para que la UI muestre "Página 1 de 1" en
          vez de "Página 1 de 0").
        """
        chosen_per_page = (
            per_page if per_page in ALLOWED_PER_PAGE else default_per_page
        )
        chosen_per_page = max(1, min(chosen_per_page, MAX_PER_PAGE))

        total_pages = max(1, ceil(total / chosen_per_page)) if total > 0 else 1
        chosen_page = max(1, min(page or 1, total_pages))

        return cls(page=chosen_page, per_page=chosen_per_page, total=total)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.per_page

    @property
    def limit(self) -> int:
        return self.per_page

    @property
    def pages(self) -> int:
        if self.total <= 0:
            return 1
        return max(1, ceil(self.total / self.per_page))

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def is_empty(self) -> bool:
        return self.total == 0

    @property
    def is_single_page(self) -> bool:
        """True si toda la data cabe en la página actual.

        El partial usa esto para esconder el pager (no se muestra el cuadro
        cuando hay 1 sola página y el `per_page` es el default — pero se
        sigue mostrando el selector si el operador lo cambió manualmente,
        sino quedaría atrapado sin forma de volver al default).
        """
        return self.pages <= 1


def build_query_string(
    *,
    base_params: dict[str, str] | None = None,
    page: int | None = None,
    per_page: int | None = None,
) -> str:
    """Arma `?k=v&k=v` preservando filtros futuros (`base_params`).

    `page`/`per_page` siempre tienen precedencia sobre lo que venga en
    `base_params`. Si `page` o `per_page` son None, no se incluyen — útil
    para construir la URL del selector de per_page (que queda apuntando a
    page 1 sin per_page explícito).
    """
    params: dict[str, str] = dict(base_params or {})
    params.pop("page", None)
    params.pop("per_page", None)
    if page is not None:
        params["page"] = str(page)
    if per_page is not None:
        params["per_page"] = str(per_page)
    if not params:
        return ""
    return "?" + urlencode(params)
