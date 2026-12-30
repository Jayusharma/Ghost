# The page an invite link opens.
import re

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


async def get(path):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        return await http.get(path)


@pytest.mark.parametrize("path", ["/register", "/register.js", "/register.css"])
async def test_only_our_own_scripts_may_run(path):
    reply = await get(path)

    assert reply.status_code == 200
    policy = reply.headers["Content-Security-Policy"]
    assert "script-src 'self'" in policy and "unsafe" not in policy
    assert reply.headers["Referrer-Policy"] == "no-referrer"


async def test_the_page_has_no_inline_script():
    page = (await get("/register")).text

    assert re.findall(r"<script[^>]*>(.*?)</script>", page, re.S) == [""]
