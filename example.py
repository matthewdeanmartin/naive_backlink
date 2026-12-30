"""Look for profiles that link back to Hynek. Bring your own skepticism."""

import asyncio

from naive_backlink import crawl_and_score


async def main() -> None:
    result = await crawl_and_score("github.com/hynek", max_hops=2)
    print(f"{result.origin_url} scored {result.score} ({result.label})")
    for record in result.evidence:
        print(f"[{record.classification}] {' -> '.join(record.path)}")
    for error in result.errors:
        print(f"Could not check {error}")


if __name__ == "__main__":
    asyncio.run(main())
