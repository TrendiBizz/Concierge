import asyncio
from pathlib import Path

import httpx

from app import main


def test_public_routes_serve_generated_scripts():
    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="https://example.test"
        ) as client:
            for path, name in [
                ("/widget.js", "widget"),
                ("/reviews-widget.js", "reviews-widget"),
                ("/owner/sw.js", "owner-sw"),
            ]:
                response = await client.get(path)
                assert response.status_code == 200
                assert response.content == (Path(main.STATIC_DIR) / f"{name}.min.js").read_bytes()
                assert b"sourceMappingURL" not in response.content

    asyncio.run(check())
