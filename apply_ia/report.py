import html
import re
from collections import Counter, defaultdict

from .reviews import Assessment, SENTIMENTS, TOPICS


def _excerpt(text: str) -> str:
    plain = " ".join(text.split())
    if len(plain) > 180:
        plain = plain[:177].rstrip() + "…"
    escaped = html.escape(plain, quote=False)
    return re.sub(r"([\\`*_\[\]~])", r"\\\1", escaped)


def _table(heading: str, groups: dict[str, list[Assessment]]) -> list[str]:
    lines = [
        f"| {heading} | Total | Negativas | Intermedias | Positivas |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name, group in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        totals = Counter(item.sentiment for item in group)
        scores = " | ".join(str(totals[label]) for label in SENTIMENTS)
        lines.append(f"| {name} | {len(group)} | {scores} |")
    return lines


def build_report(assessments: list[Assessment]) -> str:
    active = [item for item in assessments if item.state != "excluir"]
    states = Counter(item.state for item in assessments)
    sentiments = Counter(item.sentiment for item in active)
    percent = 100 * sentiments["negativo"] / len(active) if active else 0
    lines = [
        "# Informe de reseñas",
        "",
        "## Resumen",
        "",
        f"- **{len(active)}** reseñas incluidas y **{states['excluir']}** excluidas.",
        (
            f"- **{sentiments['positivo']}** positivas, **{sentiments['intermedio']}** intermedias "
            f"y **{sentiments['negativo']}** negativas ({percent:.1f} %)."
        ),
        f"- **{states['validada']}** marcadas como validadas y **{states['pendiente']}** pendientes.",
        "",
    ]
    if not active:
        return "\n".join(lines + ["Todas las reseñas quedaron excluidas.", ""])

    by_topic = defaultdict(list)
    by_theme = defaultdict(list)
    for item in active:
        for name in item.topics:
            by_topic[name].append(item)
        for theme in dict.fromkeys(TOPICS[name].theme for name in item.topics):
            by_theme[theme].append(item)

    lines.extend([
        "## Temas y menciones",
        "",
        "Una reseña puede mencionar varios temas. El sentimiento corresponde a la reseña completa.",
        "",
        *_table("Grupo", by_theme),
        "",
        *_table("Tema", by_topic),
        "",
        "## Acciones para revisar",
        "",
    ])
    negative_mentions = {
        topic: [item for item in group if item.sentiment == "negativo"]
        for topic, group in by_topic.items()
        if topic != "Sin tema"
    }
    priorities = sorted(
        (topic for topic, group in negative_mentions.items() if group),
        key=lambda topic: (-len(negative_mentions[topic]), topic),
    )
    if not priorities:
        lines.extend(["No hay reseñas negativas con un tema identificado.", ""])
    for topic in priorities[:3]:
        examples = negative_mentions[topic]
        lines.extend([
            f"### {topic} · Reseñas negativas que lo mencionan ({len(examples)})",
            "",
            TOPICS[topic].recommendation,
            "",
        ])
        for item in sorted(examples, key=lambda item: item.state != "validada")[:2]:
            lines.append(f"- {item.review.id} ({item.state}) · «{_excerpt(item.review.text)}»")
        lines.append("")
    if by_topic["Sin tema"]:
        lines.extend([
            f"Quedan {len(by_topic['Sin tema'])} reseñas sin tema. Revisa si encajan en la clasificación.",
            "",
        ])
    return "\n".join(lines)
