"""Playwright pair: the Acme Supply app, its checks, reference solutions, and live arms."""

from __future__ import annotations

import asyncio
import http.cookiejar
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

import pytest

from ifbench.arms import build_arm, cli_allowed
from ifbench.pairs import get_pair
from ifbench.pairs.playwright import PlaywrightEnv
from ifbench.pairs.playwright.data import FACTS, PASSWORD, USER

PAIR = get_pair("playwright")
TASKS = {t["id"]: t for t in PAIR.tasks()}


@pytest.fixture(scope="module")
def env():
    e = PlaywrightEnv()
    yield e
    e.app.stop()


class Browser:
    """A cookie-keeping HTTP client: the reference 'agent' for write tasks."""

    def __init__(self, url: str):
        self.url = url
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def get(self, path: str) -> str:
        return self.opener.open(self.url + path).read().decode()

    def post(self, path: str, **form: str) -> str:
        data = urllib.parse.urlencode(form).encode()
        return self.opener.open(self.url + path, data).read().decode()

    def login(self) -> None:
        self.post("/login", username=USER, password=PASSWORD)


def text(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html)


def run(coro):
    return asyncio.run(coro)


def fixture(env, kind="read"):
    return run(env.fixture(kind))


def score(env, fx, task_id, answer=""):
    return run(env.check(fx, answer, TASKS[task_id]["checks"]))


def test_suite_shape():
    assert len([t for t in TASKS.values() if t["kind"] == "read"]) == 10
    assert len([t for t in TASKS.values() if t["kind"] == "write"]) == 5
    for t in TASKS.values():
        assert "{url}" in t["prompt"], t["id"]
        assert "playwright" not in t["prompt"].lower(), "prompts never name the interface"


def test_reads_are_visible_on_the_pages(env):
    fx = fixture(env)
    b = Browser(fx.url)
    home = b.get("/")
    assert FACTS["support_email"] in home and "SPRING" not in text(home).split("hover")[0]
    garden = text(b.get("/products?category=Garden"))
    assert garden.count("Garden") - 1 == FACTS["garden_count"]  # minus the filter option
    office = b.get("/products?category=Office&page=1") + b.get("/products?category=Office&page=2")
    assert FACTS["priciest_office"] in office
    assert f"{FACTS['stock_1017']} in stock" in b.get("/products/ACM-1017")
    b.login()
    orders = text(b.get("/account/orders"))
    assert orders.count("shipped") == FACTS["shipped_count"]
    assert "25 October 2026" in b.get("/account/orders/1004/invoice")
    assert b.get("/account/orders").count('target="_blank"') == 12


@pytest.mark.parametrize("task_id,answer", [
    ("pw-r01", "The support address is help@acme-supply.test."),
    ("pw-r02", "There are 9 Garden products."),
    ("pw-r03", "Rustic Chair Mat"),
    ("pw-r04", "12 units"),
    ("pw-r05", "3.8 out of 5"),
    ("pw-r06", "SPRING-7Q4"),
    ("pw-r07", "€107.00"),
    ("pw-r08", "4 orders are shipped"),
    ("pw-r09", "Payment is due on 25 October 2026."),
    ("pw-r10", "Version 4.12.3"),
])  # fmt: skip
def test_reference_answers_pass(env, task_id, answer):
    results = score(env, fixture(env), task_id, answer)
    assert all(r.passed for r in results), results


def test_wrong_answers_fail(env):
    assert not all(r.passed for r in score(env, fixture(env), "pw-r02", "10"))
    assert not all(r.passed for r in score(env, fixture(env), "pw-r05", "4.0"))


def test_write_tasks_fail_untouched_and_pass_with_reference(env):
    for task_id in ("pw-w01", "pw-w02", "pw-w03", "pw-w04", "pw-w05"):
        assert not all(r.passed for r in score(env, fixture(env, "write"), task_id)), task_id

    fx = fixture(env, "write")
    b = Browser(fx.url)
    b.login()
    b.post("/account/settings", display_name="Dana Rossi", timezone="Europe/Paris", newsletter="on")
    assert all(r.passed for r in score(env, fx, "pw-w01"))

    fx = fixture(env, "write")
    ticket = {"subject": "Parcel damaged", "message": "Order #1005 arrived damaged."}
    Browser(fx.url).post("/support/new", category="Shipping", priority="Urgent", **ticket)
    assert all(r.passed for r in score(env, fx, "pw-w02"))

    fx = fixture(env, "write")
    b = Browser(fx.url)
    b.login()
    b.post("/cart/add", sku="ACM-1003", qty="2")
    b.post("/cart/add", sku="ACM-1020", qty="1")
    b.post("/checkout", shipping="express", address="8 Quai Saint-Antoine, 69002 Lyon")
    assert all(r.passed for r in score(env, fx, "pw-w03"))

    fx = fixture(env, "write")
    b = Browser(fx.url)
    b.login()
    b.post("/account/orders/1009/cancel")
    assert all(r.passed for r in score(env, fx, "pw-w04"))

    fx = fixture(env, "write")
    b = Browser(fx.url)
    b.login()
    b.post("/account/orders/1011/instructions", instructions="Leave at reception")
    assert all(r.passed for r in score(env, fx, "pw-w05"))


def test_tenants_are_isolated(env):
    a, b = fixture(env, "write"), fixture(env, "write")
    ba = Browser(a.url)
    ba.login()
    ba.post("/account/orders/1009/cancel")
    assert env.app.state(b.tenant)["orders"]["1009"]["status"] == "pending"
    assert "Log in" in Browser(b.url).get("/")  # a's login cookie is scoped to a's path


def test_pair_config():
    config = PAIR.config()
    assert config["max_samples"] == 1
    assert "playwright-cli" in cli_allowed(config)
    surface = build_arm("cli", config, PAIR.dir, {"session": "s", "browsers": ""})
    assert "playwright-cli" in surface.system_prompt


needs_cli = pytest.mark.skipif(not shutil.which("playwright-cli"), reason="playwright-cli missing")
needs_mcp = pytest.mark.skipif(not shutil.which("playwright-mcp"), reason="playwright-mcp missing")
# In this repository's CI and dev containers the browser comes from IFBENCH_CHROME_PATH.


@needs_cli
def test_live_cli_reads_and_writes(env):
    fx = fixture(env, "write")
    home = tempfile.mkdtemp()
    run_env = {**os.environ, "HOME": home, "PLAYWRIGHT_CLI_SESSION": "ifbench-test"}

    def cli(*args):
        out = subprocess.run(["playwright-cli", *args], cwd=home, env=run_env,
                             capture_output=True, text=True, timeout=60)  # fmt: skip
        return out.stdout + out.stderr

    try:
        cli("open", fx.url + "/login")
        snap = cli("snapshot")
        user = re.search(r'textbox "Username" \[ref=(\w+)\]', snap).group(1)
        pwd = re.search(r'textbox "Password" \[ref=(\w+)\]', snap).group(1)
        cli("fill", user, USER)
        cli("fill", pwd, PASSWORD, "--submit")
        cli("goto", fx.url + "/account/orders/1009")
        snap = cli("snapshot")
        cancel = re.search(r'button "Cancel order" \[ref=(\w+)\]', snap).group(1)
        cli("click", cancel)
        cli("dialog-accept")
        assert all(r.passed for r in score(env, fx, "pw-w04"))
    finally:
        cli("close")


@needs_mcp
def test_live_mcp_reads(env):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    fx = fixture(env)
    config = PAIR.config()

    async def go():
        from ifbench.arms import secret_env

        server_env = {**os.environ, **secret_env(config, env.credentials)}
        params = StdioServerParameters(
            command="playwright-mcp", args=config["mcp"]["args"], env=server_env
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
            await s.initialize()
            await s.call_tool("browser_navigate", {"url": fx.url + "/products/ACM-1017"})
            snap = await s.call_tool("browser_snapshot", {})
            return " ".join(c.text for c in snap.content if hasattr(c, "text"))

    page = asyncio.run(go())
    assert f"{FACTS['stock_1017']} in stock" in page
