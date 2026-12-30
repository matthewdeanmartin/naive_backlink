"""Opt-in Chromium smoke test against a local, JavaScript-only pair of pages."""

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from naive_backlink import crawl_and_score
from naive_backlink.config import load_config
from naive_backlink.playwright_crawler import Crawler


class Handler(BaseHTTPRequestHandler):
    """Simulate a moved profile which requires JavaScript to reveal its link."""

    def do_GET(self):
        if self.path == "/old":
            self.send_response(302)
            self.send_header("Location", "/profile")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        port = self.server.server_port
        if self.path == "/profile":
            target = f"http://127.0.0.1:{port}/"
        else:
            target = f"http://localhost:{port}/old"
        self.wfile.write(
            f"""<script>document.write('<a rel="me" href="{target}">me</a>')</script>""".encode()
        )


async def check(port):
    url = f"http://127.0.0.1:{port}/"
    result = await crawl_and_score(
        url, use_playwright_as_fallback=True, cache_enabled=False
    )
    if (
        result.score != 85
        or result.errors
        or result.evidence[0].target.url != f"http://localhost:{port}/profile"
    ):
        raise RuntimeError(result)
    config = load_config()
    config["max_redirects"] = 0
    async with Crawler(url, config) as crawler:
        await crawler.crawl()
        if crawler.evidence or not any(
            "Redirect limit" in msg for msg in crawler.errors
        ):
            raise RuntimeError(crawler.get_results())


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            asyncio.run(check(server.server_port))
        finally:
            server.shutdown()
            thread.join()
    print("Chromium rendered the backlink and honored the redirect cap.")
