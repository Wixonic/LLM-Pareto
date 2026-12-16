"""Interactive OpenRouter matching with suggestions and tab completion."""

from __future__ import annotations

import difflib
from contextlib import contextmanager

from .matching import _or_norm, _or_norm_name

QUIT = object()


def candidate_models(models) -> list[dict]:
    """OpenRouter models eligible for manual matching (no :free/:batch...)."""
    if not isinstance(models, list):
        return []
    return [
        m for m in models
        if isinstance(m, dict) and m.get("id") and ":" not in str(m["id"])
    ]


def _score_pair(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    score = difflib.SequenceMatcher(None, a, b).ratio()
    if a in b or b in a:
        short, long_ = sorted((len(a), len(b)))
        score = max(score, 0.72 + 0.24 * short / long_)
    ta = set(a.split("-"))
    tb = set(b.split("-"))
    if ta and tb:
        overlap = len(ta & tb) / len(ta | tb)
        score = max(score, 0.65 * overlap)
    return score


def _score_row(row: dict, model: dict) -> float:
    qid = _or_norm(row.get("id") or "")
    qname = _or_norm_name(row.get("name") or "")
    mid = str(model.get("id") or "")
    slug = mid.split("/", 1)[1] if "/" in mid else mid
    mname = _or_norm_name(model.get("name") or "")
    return max(
        _score_pair(qid, _or_norm(mid)),
        _score_pair(qid, _or_norm(slug)),
        _score_pair(qname, mname),
    )


def rank_models(row: dict, models: list[dict],
                limit: int = 8) -> list[dict]:
    """Best OpenRouter suggestions for a QuelleIA row."""
    ranked = sorted(
        ((_score_row(row, m), str(m.get("id") or ""), m) for m in models),
        key=lambda item: (-item[0], item[1]),
    )
    return [item[2] for item in ranked[:limit]]


def _score_query(query: str, model: dict) -> float:
    q = _or_norm(query)
    qname = _or_norm_name(query)
    mid = str(model.get("id") or "")
    slug = mid.split("/", 1)[1] if "/" in mid else mid
    mname = _or_norm_name(model.get("name") or "")
    return max(
        _score_pair(q, _or_norm(mid)),
        _score_pair(q, _or_norm(slug)),
        _score_pair(qname, mname),
    )


def filter_models(query: str, models: list[dict], row: dict | None = None,
                  limit: int = 8, min_score: float = 0.4) -> list[dict]:
    """Filter OpenRouter models as the user types a query."""
    if not _or_norm(query):
        return []
    ranked = []
    for m in models:
        qscore = _score_query(query, m)
        if qscore < min_score:
            continue
        score = qscore
        if row is not None:
            score = 0.65 * qscore + 0.35 * _score_row(row, m)
        mid = str(m.get("id") or "")
        ranked.append((score, mid, m))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in ranked[:limit]]


@contextmanager
def _tab_completion(model_ids: list[str]):
    try:
        import readline
    except ImportError:
        yield
        return

    class _Completer:
        def __init__(self, ids):
            self.ids = ids
            self.matches: list[str] = []

        def complete(self, text, state):
            if state == 0:
                q = _or_norm(text)
                if not q:
                    self.matches = []
                else:
                    normalized = [
                        (mid, _or_norm(mid)) for mid in self.ids
                    ]
                    normalized.sort(key=lambda item: (
                        0 if item[1].split("/", 1)[-1].startswith(q) else 1,
                        item[0],
                    ))
                    self.matches = [
                        mid for mid, nid in normalized if q in nid
                    ][:200]
            try:
                return self.matches[state]
            except IndexError:
                return None

    old_completer = readline.get_completer()
    old_delims = readline.get_completer_delims()
    readline.set_completer(_Completer(model_ids).complete)
    readline.set_completer_delims("")
    try:
        readline.parse_and_bind("tab: complete")
    except Exception:
        pass
    try:
        yield
    finally:
        readline.set_completer(old_completer)
        readline.set_completer_delims(old_delims)


def _show_suggestions(suggestions: list[dict]) -> None:
    if not suggestions:
        print("  No suggestions.")
        return
    for i, model in enumerate(suggestions, 1):
        mid = str(model.get("id") or "")
        name = str(model.get("name") or "").strip()
        label = f" — {name}" if name and name != mid else ""
        print(f"  {i:2d}. {mid}{label}")


def prompt_openrouter_match(row: dict, models: list[dict]) -> str | None:
    """Ask the user to pick an OpenRouter id, filter, skip or quit.

    Returns the chosen OpenRouter id, None to skip this model, or QUIT to stop
    prompting for the remaining models.
    """
    qid = str(row.get("id") or "")
    name = str(row.get("name") or "")
    editor = str(row.get("editor") or "")
    header = f"{name} ({qid})"
    if editor:
        header += f" — {editor}"
    print(f"\n! No OpenRouter match for {header}")

    current = rank_models(row, models)
    valid_ids = {str(m.get("id") or "") for m in models}
    model_ids = sorted(valid_ids)
    with _tab_completion(model_ids):
        while True:
            print("Suggestions:")
            _show_suggestions(current)
            print("Number = select • text = filter • exact id = select • "
                  "Tab = complete • s/Enter = skip • q = quit")
            try:
                raw = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return None
            if raw.lower() in ("q", "quit"):
                return QUIT
            if raw == "" or raw.lower() in ("s", "skip"):
                return None
            if raw.isdigit():
                index = int(raw)
                if 1 <= index <= len(current):
                    chosen = str(current[index - 1].get("id") or "")
                    print(f"  Selected: {chosen}")
                    return chosen
                print(f"! Choose a number between 1 and {len(current)}.")
                continue
            if raw in valid_ids:
                print(f"  Selected: {raw}")
                return raw
            filtered = filter_models(raw, models, row=row)
            if filtered:
                current = filtered
                print(f"Filter: {raw!r}")
            else:
                print(f"! No OpenRouter model matches {raw!r}.")
