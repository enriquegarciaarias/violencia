"""Estadística descriptiva e inferencial para EVAL.

El proyecto evita depender de ``scipy`` para que EVAL pueda ejecutarse en el
entorno mínimo del pipeline. Las funciones de este módulo implementan:

- descriptivos básicos y mediana;
- intervalos de confianza por bootstrap percentil;
- test de Wilcoxon de rangos con signo (aproximación normal con corrección de
  empates);
- test exacto de McNemar para proporciones pareadas;
- kappa de Cohen (lineal/cuadrática) y correlación de Pearson.

Todas las funciones ignoran valores ``None`` o no finitos y son deterministas
cuando reciben una semilla.
"""
from __future__ import annotations

import math
import random
from collections import Counter
from typing import Any, Iterable, Optional, Sequence


def _finite_values(values: Iterable[Any]) -> list[float]:
    """Convierte a float y descarta ``None``, NaN e infinitos."""
    out: list[float] = []
    for value in values:
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            out.append(number)
    return out


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    """Percentil con interpolación lineal; ``sorted_values`` debe estar ordenado."""
    if not sorted_values:
        raise ValueError("no se puede calcular un percentil de una lista vacía.")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    position = q * (len(sorted_values) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(sorted_values[lower])
    fraction = position - lower
    return float(
        sorted_values[lower] * (1.0 - fraction)
        + sorted_values[upper] * fraction
    )


def median(values: Iterable[Any]) -> Optional[float]:
    """Mediana de los valores finitos, o ``None`` si no hay datos."""
    vals = sorted(_finite_values(values))
    if not vals:
        return None
    return _percentile(vals, 0.5)


def mean(values: Iterable[Any]) -> Optional[float]:
    """Media aritmética de los valores finitos, o ``None`` si no hay datos."""
    vals = _finite_values(values)
    if not vals:
        return None
    return sum(vals) / len(vals)


def stdev(values: Iterable[Any]) -> Optional[float]:
    """Desviación típica muestral (n-1), o ``None`` si hay menos de 2 datos."""
    vals = _finite_values(values)
    if len(vals) < 2:
        return None
    avg = sum(vals) / len(vals)
    variance = sum((value - avg) ** 2 for value in vals) / (len(vals) - 1)
    return math.sqrt(variance)


def describe(values: Iterable[Any]) -> dict[str, Any]:
    """Resumen descriptivo de una serie de valores."""
    vals = _finite_values(values)
    if not vals:
        return {
            "n": 0,
            "mean": None,
            "sd": None,
            "median": None,
            "min": None,
            "max": None,
        }
    return {
        "n": len(vals),
        "mean": round(sum(vals) / len(vals), 6),
        "sd": round(stdev(vals), 6) if stdev(vals) is not None else None,
        "median": round(median(vals), 6),
        "min": round(min(vals), 6),
        "max": round(max(vals), 6),
    }


def bootstrap_ci(
    values: Iterable[Any],
    *,
    samples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> dict[str, Any]:
    """Intervalo de confianza percentil para la media por bootstrap."""
    vals = _finite_values(values)
    if not vals:
        return {
            "n": 0,
            "mean": None,
            "lower": None,
            "upper": None,
            "samples": int(samples),
            "confidence": float(confidence),
        }
    if samples <= 0:
        raise ValueError("bootstrap_samples debe ser > 0.")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence_level debe estar entre 0 y 1.")

    rng = random.Random(int(seed))
    size = len(vals)
    estimates = [
        sum(vals[rng.randrange(size)] for _ in range(size)) / size
        for _ in range(int(samples))
    ]
    estimates.sort()
    alpha = (1.0 - confidence) / 2.0
    return {
        "n": size,
        "mean": round(sum(vals) / size, 6),
        "lower": round(_percentile(estimates, alpha), 6),
        "upper": round(_percentile(estimates, 1.0 - alpha), 6),
        "samples": int(samples),
        "confidence": float(confidence),
        "method": "percentile_bootstrap",
    }


def _average_ranks(values: Sequence[float]) -> list[float]:
    """Rangos promedio (1-based) con manejo de empates."""
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position + 1
        while end < len(order) and values[order[end]] == values[order[position]]:
            end += 1
        average = (position + 1 + end) / 2.0
        for index in order[position:end]:
            ranks[index] = average
        position = end
    return ranks


def _normal_sf(z: float) -> float:
    """Cola superior de la normal estándar."""
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def wilcoxon_signed_rank(
    a: Iterable[Any],
    b: Iterable[Any],
) -> dict[str, Any]:
    """Test de Wilcoxon de rangos con signo para muestras pareadas ``b - a``.

    Usa aproximación normal con corrección de continuidad y de empates. Es
    adecuado para las 60 observaciones del experimento; con muestras muy
    pequeñas el valor p es orientativo.
    """
    pairs = [
        (float(x), float(y))
        for x, y in zip(a, b)
        if x is not None and y is not None
    ]
    diffs = [x - y for x, y in pairs]
    nonzero = [value for value in diffs if abs(value) > 1e-12]
    n = len(nonzero)
    if n == 0:
        return {
            "n": 0,
            "w_plus": 0.0,
            "w_minus": 0.0,
            "statistic": 0.0,
            "z": 0.0,
            "p_value": 1.0,
            "method": "normal_approximation_tie_correction",
        }

    ranks = _average_ranks([abs(value) for value in nonzero])
    w_plus = sum(rank for rank, value in zip(ranks, nonzero) if value > 0)
    w_minus = sum(rank for rank, value in zip(ranks, nonzero) if value < 0)
    statistic = min(w_plus, w_minus)

    expected = n * (n + 1) / 4.0
    tie_counts = Counter(round(abs(value), 12) for value in nonzero)
    tie_term = sum(count ** 3 - count for count in tie_counts.values() if count > 1)
    variance = n * (n + 1) * (2 * n + 1) / 24.0 - tie_term / 48.0
    if variance <= 0:
        z = 0.0
        p_value = 1.0
    else:
        # Corrección de continuidad hacia la media.
        z = (statistic - expected + 0.5) / math.sqrt(variance)
        p_value = min(1.0, 2.0 * _normal_sf(abs(z)))

    return {
        "n": n,
        "w_plus": round(w_plus, 6),
        "w_minus": round(w_minus, 6),
        "statistic": round(statistic, 6),
        "z": round(z, 6),
        "p_value": round(p_value, 6),
        "method": "normal_approximation_tie_correction",
    }


def mcnemar_test(
    a: Iterable[Any],
    b: Iterable[Any],
) -> dict[str, Any]:
    """Test exacto de McNemar para dos variables binarias pareadas.

    ``a`` y ``b`` son valores 0/1 (o booleanos). Los pares incompletos se
    descartan. ``b01`` cuenta los casos que pasan de 0 en A a 1 en B;
    ``b10``, lo contrario.
    """
    b01 = b10 = total = 0
    for x, y in zip(a, b):
        if x is None or y is None:
            continue
        xb = bool(int(float(x))) if not isinstance(x, bool) else x
        yb = bool(int(float(y))) if not isinstance(y, bool) else y
        total += 1
        if not xb and yb:
            b01 += 1
        elif xb and not yb:
            b10 += 1
    discordant = b01 + b10
    if discordant == 0:
        p_value = 1.0
    else:
        tail = min(b01, b10)
        probability = sum(
            math.comb(discordant, k) for k in range(tail + 1)
        ) / (2 ** discordant)
        p_value = min(1.0, 2.0 * probability)
    return {
        "n_pairs": total,
        "b01": b01,
        "b10": b10,
        "discordant": discordant,
        "p_value": round(p_value, 6),
    }


def cohen_kappa(
    rater_a: Iterable[Any],
    rater_b: Iterable[Any],
    *,
    weights: str = "unweighted",
) -> Optional[float]:
    """Kappa de Cohen para dos evaluadores.

    ``weights='quadratic'`` aplica ponderación cuadrática sobre las etiquetas
    ordenadas (útil para pertinencia 0/1/2). ``unweighted`` es la versión
    clásica para categorías nominales.
    """
    pairs = [
        (x, y)
        for x, y in zip(rater_a, rater_b)
        if x is not None and y is not None
    ]
    if not pairs:
        return None
    labels = sorted({value for pair in pairs for value in pair})
    if len(labels) < 2:
        return 1.0
    index = {label: position for position, label in enumerate(labels)}
    size = len(labels)
    matrix = [[0 for _ in range(size)] for _ in range(size)]
    for x, y in pairs:
        matrix[index[x]][index[y]] += 1
    total = len(pairs)
    row_totals = [sum(row) for row in matrix]
    col_totals = [
        sum(matrix[row][col] for row in range(size))
        for col in range(size)
    ]

    def weight(i: int, j: int) -> float:
        if weights == "quadratic":
            return 1.0 - ((i - j) / (size - 1)) ** 2
        if weights == "unweighted":
            return 1.0 if i == j else 0.0
        raise ValueError("weights debe ser 'unweighted' o 'quadratic'.")

    observed = sum(
        weight(i, j) * matrix[i][j]
        for i in range(size)
        for j in range(size)
    ) / total
    expected = sum(
        weight(i, j) * row_totals[i] * col_totals[j]
        for i in range(size)
        for j in range(size)
    ) / (total * total)
    if expected >= 1.0:
        return 1.0
    return round((observed - expected) / (1.0 - expected), 6)


def pearson_r(x: Iterable[Any], y: Iterable[Any]) -> Optional[float]:
    """Correlación de Pearson entre pares completos, o ``None``."""
    pairs = [
        (float(a), float(b))
        for a, b in zip(x, y)
        if a is not None and b is not None
    ]
    if len(pairs) < 2:
        return None
    xs = [pair[0] for pair in pairs]
    ys = [pair[1] for pair in pairs]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    numerator = sum((a - mean_x) * (b - mean_y) for a, b in pairs)
    denominator = math.sqrt(
        sum((a - mean_x) ** 2 for a in xs)
        * sum((b - mean_y) ** 2 for b in ys)
    )
    if denominator == 0:
        return None
    return round(numerator / denominator, 6)


def mean_absolute_difference(x: Iterable[Any], y: Iterable[Any]) -> Optional[float]:
    """Diferencia absoluta media entre pares completos, o ``None``."""
    diffs = [
        abs(float(a) - float(b))
        for a, b in zip(x, y)
        if a is not None and b is not None
    ]
    if not diffs:
        return None
    return round(sum(diffs) / len(diffs), 6)


__all__ = [
    "bootstrap_ci",
    "cohen_kappa",
    "describe",
    "mcnemar_test",
    "mean",
    "mean_absolute_difference",
    "median",
    "pearson_r",
    "stdev",
    "wilcoxon_signed_rank",
]
