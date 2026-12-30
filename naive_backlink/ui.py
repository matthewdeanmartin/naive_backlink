"""Human-readable verification reports."""

from typing import IO

from naive_backlink.models import Result
from naive_backlink.scoring import contributions


def render_result(result: Result, *, file: IO[str], explain: bool = False) -> None:
    """Display actual paths, including intermediate profiles on indirect links."""
    print(f"Verifying backlinks for: {result.origin_url}...", file=file)
    print(f"\nScore: {result.score} ({result.label})", file=file)
    for page in result.pages:
        if page.surface in ("PyPI JSON", "GitHub profile"):
            print(f"{page.surface}  ·  {page.url}  ({page.links} links)", file=file)
    if result.evidence:
        print("\n--- Evidence Found ---", file=file)
        for ev, credit in contributions(result.evidence):
            points = f"  (+{credit})" if explain else ""
            print(
                f"- [{(ev.classification or '').upper():<8}] on: {ev.target.url}{points}",
                file=file,
            )
        if explain:
            print(
                "Strong +85 once, weak +25 twice, indirect +2 five times. Total capped at 100.",
                file=file,
            )
        print("\n--- Link Graph ---", file=file)
        print(result.evidence[0].source.url, file=file)
        for ev in result.evidence:
            trail = " -> ".join(ev.path[1:]) or ev.target.url
            kind = "indirect" if ev.classification == "indirect" else "direct"
            print(f"  -> {trail}  [{kind}]", file=file)
    elif not result.errors:
        print("No backlinks found.", file=file)
    if result.errors:
        print("\n--- Errors Encountered ---", file=file)
        for error in result.errors:
            print(f"- {error}", file=file)
