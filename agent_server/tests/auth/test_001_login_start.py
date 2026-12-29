# Request 1: the Login click reaches the agent server.
from urllib.parse import parse_qs, urlsplit


def start(client):
    reply = client.post("/login/start")
    assert reply.status_code == 200
    url = urlsplit(reply.json()["authorize_url"])
    return reply, url, {name: values[0] for name, values in parse_qs(url.query).items()}


def test_reply_sends_the_browser_to_leash(client):
    _, url, query = start(client)

    assert f"{url.scheme}://{url.netloc}{url.path}" == "http://leash.test/authorize"
    assert query.keys() == {"app_id", "return_url", "state"}
    assert query["app_id"] == "agent-app"
    assert query["return_url"] == "http://agent.test/callback"


def test_cookie_is_locked_down(client):
    reply, _, _ = start(client)
    cookie = reply.headers["set-cookie"].lower()

    assert cookie.startswith("p9=")
    for flag in ("httponly", "secure", "samesite=lax", "path=/callback", "max-age=600"):
        assert flag in cookie


def test_the_browser_is_remembered(conn, client):
    reply, _, query = start(client)

    row = conn.execute("SELECT id, state FROM pre_logins").fetchone()
    assert str(row["id"]) == reply.cookies["P9"]  # the column is a uuid, the cookie is text
    assert row["state"] == query["state"]
    assert reply.cookies["P9"] != row["state"]  # the URL is visible; the cookie value must not be in it


def test_every_login_gets_new_values(client):
    first, _, first_query = start(client)
    second, _, second_query = start(client)

    assert first_query["state"] != second_query["state"]
    assert first.cookies["P9"] != second.cookies["P9"]
