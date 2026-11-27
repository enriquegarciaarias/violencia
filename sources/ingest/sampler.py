"""Muestreo estratificado y reproducible de los posts."""
from __future__ import annotations

import random
from collections import defaultdict
from typing import Iterable


def stratified_sample(
    posts: Iterable[dict],
    strata: dict[str, int],
    *,
    seed: int,
) -> tuple[list[dict], dict]:
    """Selecciona ``strata[grupo]`` posts por grupo, sin reemplazo.

    Solo entran en el sorteo los posts con ``qc.ok = True``. Si un estrato no
    tiene suficientes candidatos se lanza ``ValueError`` en lugar de reducir la
    muestra en silencio.

    La selección es determinista para una misma semilla y el mismo conjunto de
    candidatos: se ordenan por ``post_id`` antes de muestrear y se ordena el
    resultado final por ``post_id``.

    Returns:
        ``(seleccionados, informe)`` donde ``informe`` contiene, por grupo,
        ``requested``, ``available`` y ``selected``.
    """
    rng = random.Random(seed)
    pool = [post for post in posts if post.get("qc", {}).get("ok")]

    by_group: dict[str, list[dict]] = defaultdict(list)
    for post in pool:
        by_group[post["category_group"]].append(post)

    selected: list[dict] = []
    report: dict[str, dict] = {}

    for group, requested in strata.items():
        candidates = sorted(by_group.get(group, []), key=lambda p: p["post_id"])
        available = len(candidates)
        report[group] = {
            "requested": int(requested),
            "available": available,
            "selected": 0,
        }
        if available < requested:
            raise ValueError(
                f"Estrato '{group}': se piden {requested} posts pero solo hay "
                f"{available} candidatos válidos."
            )
        chosen = rng.sample(candidates, int(requested))
        chosen.sort(key=lambda p: p["post_id"])
        selected.extend(chosen)
        report[group]["selected"] = len(chosen)

    selected.sort(key=lambda p: p["post_id"])
    return selected, report


__all__ = ["stratified_sample"]
