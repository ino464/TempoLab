"""Measure how often DeepSeek's coaching passes the verifier.

Coaches every move of a saved analysis (the JSON from "Save analysis" in the
web app) through the real /api/v1/coach pipeline, then prints the pass rate,
attempts and problems per move label. Needs DEEPSEEK_API_KEY and costs one or
two DeepSeek calls per move, so use --limit for a quick check.

From services/analyzer:
    uv run --env-file .env python -m evaluation.coaching path/to/tempolab-analysis.json
    uv run --env-file .env python -m evaluation.coaching game.json --limit 10 --out report.json

Track the numbers when you change the prompt: a lower pass rate or more
retries means the change made the coach less reliable.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.main import app

LABEL_ORDER = ("blunder", "mistake", "good", "great", "brilliant")


@dataclass
class MoveResult:
    ply: int
    move: str
    label: str
    status: int
    passed: bool
    attempts: int
    issues: list[str] = field(default_factory=list)
    citations: int = 0
    games: int = 0
    puzzles: int = 0


def load_moves(path: Path) -> list[dict[str, Any]]:
    """The full move list from a saved analysis file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != "tempolab-analysis":
        raise ValueError(f"{path} is not a TempoLab analysis file")
    return data["result"]["analysis"]


def coach_moves(
    moves: list[dict[str, Any]], client: TestClient | None = None
) -> list[MoveResult]:
    """Coach each move in order, passing earlier citations as recent history."""
    client = client or TestClient(app, raise_server_exceptions=False)
    recent: list[str] = []
    results = []
    for move in moves:
        request = {
            **move,
            "best_move_after": move.get("best_move_after"),
            "principal_variation_after": move.get("principal_variation_after", []),
            "recent_passage_ids": recent[-30:],
        }
        response = client.post("/api/v1/coach", json=request)
        body = response.json() if response.status_code == 200 else {}
        note = body.get("note") or body.get("explanation")
        citations = note["citations"] if note else []
        recent += citations + [p["id"] for p in body.get("puzzles", [])]
        results.append(
            MoveResult(
                ply=move["ply"],
                move=move["move"],
                label=body.get("label", move.get("classification", "?")),
                status=response.status_code,
                passed=note is not None,
                attempts=body.get("attempts", 0),
                issues=[issue["code"] for issue in body.get("issues", [])],
                citations=len(citations),
                games=len(body.get("games", [])),
                puzzles=len(body.get("puzzles", [])),
            )
        )
        print(
            f"ply {move['ply']:>3} {move['move']:<6} {results[-1].label:<9} "
            f"{'pass' if note else 'FAIL'} ({results[-1].attempts} attempt(s))",
            file=sys.stderr,
        )
    return results


def summarize(results: list[MoveResult]) -> dict[str, Any]:
    by_label: dict[str, list[MoveResult]] = defaultdict(list)
    for result in results:
        by_label[result.label].append(result)

    def stats(group: list[MoveResult]) -> dict[str, Any]:
        coached = [r for r in group if r.status == 200]
        passed = [r for r in coached if r.passed]
        return {
            "moves": len(group),
            "errors": len(group) - len(coached),
            "passed": len(passed),
            "pass_rate": round(len(passed) / len(coached), 3) if coached else None,
            "first_try": sum(1 for r in passed if r.attempts == 1),
            "with_citations": sum(1 for r in passed if r.citations),
            "issues": dict(Counter(code for r in group for code in r.issues)),
        }

    labels = sorted(
        by_label,
        key=lambda label: LABEL_ORDER.index(label) if label in LABEL_ORDER else 99,
    )
    return {
        "overall": stats(results),
        "by_label": {label: stats(by_label[label]) for label in labels},
    }


def format_summary(summary: dict[str, Any]) -> str:
    rows = [("all", summary["overall"]), *summary["by_label"].items()]
    lines = [
        f"{'label':<10}{'moves':>6}{'passed':>8}{'rate':>7}{'1st try':>9}{'cited':>7}"
    ]
    for label, row in rows:
        rate = "-" if row["pass_rate"] is None else f"{row['pass_rate']:.0%}"
        lines.append(
            f"{label:<10}{row['moves']:>6}{row['passed']:>8}{rate:>7}"
            f"{row['first_try']:>9}{row['with_citations']:>7}"
        )
    issues = summary["overall"]["issues"]
    if issues:
        lines.append("")
        lines.append("Problems in notes that were withheld (after the retry):")
        lines += [f"  {code}: {count}" for code, count in sorted(issues.items())]
    if summary["overall"]["errors"]:
        lines.append(
            f"\n{summary['overall']['errors']} request(s) failed (HTTP error)."
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("analysis", type=Path, help="saved TempoLab analysis JSON")
    parser.add_argument("--limit", type=int, help="only coach the first N moves")
    parser.add_argument("--out", type=Path, help="also write a JSON report here")
    args = parser.parse_args(argv)

    moves = load_moves(args.analysis)[: args.limit]
    results = coach_moves(moves)
    summary = summarize(results)
    print(format_summary(summary))
    if args.out:
        report = {"summary": summary, "moves": [asdict(r) for r in results]}
        args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if summary["overall"]["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
