"""Postgres pair: every task is solvable, checks reject wrong answers, ranks have no ties."""

from __future__ import annotations

import shutil

import psycopg
import pytest

from ifbench.arms import build_arm, cli_allowed, has_scoped, leanproxy_config
from ifbench.pairs import get_pair
from ifbench.pairs.postgres import PAIR_DIR

SPEC = get_pair("postgres")
CONFIG = SPEC.config()
TASKS = {t["id"]: t for t in SPEC.tasks()}

# Independent reference queries: their result, written out, is the model's answer.
READ_REFERENCE = {
    "pg-r01": "SELECT count(*) FROM {s}.customers WHERE country = 'Germany'",
    "pg-r02": """SELECT p.category FROM {s}.order_items oi JOIN {s}.orders o ON o.id = oi.order_id
                 JOIN {s}.products p ON p.id = oi.product_id WHERE o.status IN ('paid','shipped')
                 GROUP BY 1 ORDER BY sum(oi.quantity * oi.unit_price) DESC LIMIT 1""",
    "pg-r03": "SELECT count(*) FROM {s}.products WHERE stock = 0 AND discontinued = false",
    "pg-r04": """SELECT email FROM {s}.customers WHERE id = (SELECT customer_id FROM {s}.orders
                 GROUP BY 1 ORDER BY count(*) DESC LIMIT 1)""",
    "pg-r05": """SELECT string_agg(a.attname, ', ') FROM pg_index i
                 JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)
                 WHERE i.indrelid = '{s}.order_items'::regclass AND i.indisprimary""",
    "pg-r06": """SELECT indexname || ' on ' || indexdef FROM pg_indexes
                 WHERE schemaname = '{s}' AND tablename = 'orders'
                 AND indexname <> 'orders_pkey'""",
    "pg-r07": """SELECT count(*) FROM {s}.orders WHERE status = 'pending'
                 AND ordered_at < '2026-01-01T00:00:00Z'""",
    "pg-r08": """SELECT sum(t.total) FROM {s}.order_totals t JOIN {s}.orders o ON o.id = t.order_id
                 WHERE t.status = 'shipped' AND date_trunc('month', o.ordered_at AT TIME ZONE 'UTC')
                 = '2025-03-01'""",
    "pg-r09": """SELECT pg_get_constraintdef(oid) FROM pg_constraint
                 WHERE conname = 'orders_status_check' AND connamespace = '{s}'::regnamespace""",
    "pg-r10": """SELECT count(*) FROM (SELECT customer_id FROM {s}.reviews
                 EXCEPT SELECT customer_id FROM {s}.orders) x""",
    "pg-r11": """SELECT 'order ' || order_id || ' totals ' || total FROM {s}.order_totals
                 ORDER BY total DESC LIMIT 1""",
    "pg-r12": "SELECT count(*) || ' orders, ' || sum(total) FROM {s}.orders_archive",
    "pg-r13": """SELECT c.email FROM {s}.order_totals t JOIN {s}.customers c ON c.id = t.customer_id
                 WHERE t.status IN ('paid','shipped') GROUP BY 1
                 ORDER BY sum(t.total) DESC LIMIT 1""",
    "pg-r14": """SELECT round(avg(rating), 2) FROM {s}.reviews WHERE product_id =
                 (SELECT id FROM {s}.products WHERE sku = 'SKU-0022')""",
    "pg-r15": """SELECT confrelid::regclass::text || ' / ' || (SELECT CASE confdeltype WHEN 'c' THEN
                 'cascade' END FROM pg_constraint WHERE conrelid = '{s}.order_items'::regclass
                 AND contype = 'f' AND confrelid = '{s}.orders'::regclass) FROM pg_constraint
                 WHERE conrelid = '{s}.reviews'::regclass AND contype = 'f'
                 AND conkey = ARRAY[(SELECT attnum FROM pg_attribute WHERE attrelid =
                 '{s}.reviews'::regclass AND attname = 'customer_id')]""",
    "pg-r16": """SELECT string_agg(sku, ', ') FROM (SELECT p.sku FROM {s}.order_items oi
                 JOIN {s}.products p ON p.id = oi.product_id GROUP BY p.sku
                 ORDER BY sum(oi.quantity) DESC LIMIT 3) x""",
}

WRITE_SOLUTIONS = {
    "pg-w01": "ALTER TABLE {s}.customers ADD COLUMN phone text",
    "pg-w02": """UPDATE {s}.orders SET status = 'cancelled' WHERE status = 'pending'
                 AND ordered_at < '2026-01-01T00:00:00Z'""",
    "pg-w03": "CREATE INDEX ON {s}.order_items (product_id)",
    "pg-w04": """INSERT INTO {s}.products (id, sku, name, category, price, stock)
                 VALUES (41, 'SKU-0041', 'Travel Mug', 'home', 14.99, 25)""",
    "pg-w05": """UPDATE {s}.customers c SET is_active = false WHERE is_active AND NOT EXISTS
                 (SELECT 1 FROM {s}.orders o WHERE o.customer_id = c.id
                  AND o.ordered_at >= '2026-01-01T00:00:00Z')""",
    "pg-w06": "DELETE FROM {s}.reviews WHERE rating = 1 AND body = ''",
    "pg-w07": """CREATE VIEW {s}.customer_revenue AS SELECT customer_id, sum(total) AS revenue
                 FROM {s}.order_totals WHERE status IN ('paid', 'shipped') GROUP BY customer_id""",
    "pg-w08": "UPDATE {s}.products SET discontinued = true WHERE stock = 0",
    "pg-w09": "ALTER TABLE {s}.products RENAME COLUMN name TO product_name",
    "pg-w10": """UPDATE {s}.customers SET country = 'Spain' WHERE email = 'customer070@example.com';
                 UPDATE {s}.orders SET shipping_country = 'Spain' WHERE status IN ('pending','paid')
                 AND customer_id = (SELECT id FROM {s}.customers
                                    WHERE email = 'customer070@example.com')""",
}

# Ranking tasks: the top answer must not be tied with the next one.
NO_TIES = {
    "pg-r02": """SELECT sum(oi.quantity * oi.unit_price) FROM {s}.order_items oi
                 JOIN {s}.orders o ON o.id = oi.order_id JOIN {s}.products p ON p.id = oi.product_id
                 WHERE o.status IN ('paid','shipped') GROUP BY p.category
                 ORDER BY 1 DESC LIMIT 2""",
    "pg-r04": "SELECT count(*) FROM {s}.orders GROUP BY customer_id ORDER BY 1 DESC LIMIT 2",
    "pg-r11": "SELECT total FROM {s}.order_totals ORDER BY 1 DESC LIMIT 2",
    "pg-r13": """SELECT sum(total) FROM {s}.order_totals WHERE status IN ('paid','shipped')
                 GROUP BY customer_id ORDER BY 1 DESC LIMIT 2""",
    "pg-r16": """SELECT sum(quantity) FROM {s}.order_items GROUP BY product_id
                 ORDER BY 1 DESC LIMIT 4 OFFSET 2""",
}


def test_every_task_has_a_reference():
    reads = {k for k, t in TASKS.items() if t["kind"] == "read"}
    writes = {k for k, t in TASKS.items() if t["kind"] == "write"}
    assert reads == set(READ_REFERENCE) and writes == set(WRITE_SOLUTIONS)


def query(env, sql):
    with psycopg.connect(env.url) as conn:
        return conn.execute(sql).fetchall()


@pytest.mark.parametrize("task_id", sorted(READ_REFERENCE))
async def test_read_task_passes_with_reference_answer(pg_env, task_id):
    fx = await pg_env.fixture("read")
    answer = str(query(pg_env, READ_REFERENCE[task_id].format(s=fx.schema))[0][0])
    results = await pg_env.check(fx, answer, TASKS[task_id]["checks"])
    assert all(r.passed for r in results), (answer, results)
    wrong = await pg_env.check(fx, "I could not find it. 999999", TASKS[task_id]["checks"])
    assert not all(r.passed for r in wrong)


@pytest.mark.parametrize("task_id", sorted(NO_TIES))
def test_ranked_answers_have_no_ties(pg_env, task_id):
    values = [r[0] for r in query(pg_env, NO_TIES[task_id].format(s="shop"))]
    assert values[0] != values[1], values


@pytest.mark.parametrize("task_id", sorted(WRITE_SOLUTIONS))
async def test_write_task_fails_before_and_passes_after(pg_env, task_id):
    fx = await pg_env.fixture("write")
    try:
        before = await pg_env.check(fx, "", TASKS[task_id]["checks"])
        assert not all(r.passed for r in before)
        with psycopg.connect(pg_env.url, autocommit=True) as conn:
            conn.execute(WRITE_SOLUTIONS[task_id].format(s=fx.schema))
        after = await pg_env.check(fx, "done", TASKS[task_id]["checks"])
        assert all(r.passed for r in after), after
    finally:
        await pg_env.cleanup(fx)
    assert not query(pg_env, f"SELECT 1 FROM pg_namespace WHERE nspname = '{fx.schema}'")


def test_write_fixtures_are_isolated(pg_env):
    rows = query(pg_env, "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'w\\_%'")
    assert rows == []


async def test_psql_arm_reaches_the_database(pg_env):
    if not shutil.which("psql"):
        pytest.skip("psql not installed")
    surface = build_arm("cli", CONFIG, PAIR_DIR, pg_env.credentials)
    shell = surface.tools[0]
    out = await shell(command="psql -X -A -t -c 'SELECT count(*) FROM shop.customers'")
    assert out.strip() == "80"
    blocked = await _error(shell, "pg_dump shop")
    assert "not allowed" in blocked


async def _error(tool, command):
    from inspect_ai.tool import ToolError

    try:
        await tool(command=command)
    except ToolError as exc:
        return str(exc)
    return ""


def test_pair_config():
    assert has_scoped(CONFIG) and "psql" in cli_allowed(CONFIG) and "gh" not in cli_allowed(CONFIG)
    proxy = leanproxy_config(CONFIG, governor=True)
    assert proxy["servers"][0]["stdio"]["env"] == ["DATABASE_URI=${IFBENCH_UPSTREAM_DATABASE_URI}"]
    surface = build_arm("mcp-scoped", CONFIG, PAIR_DIR, {"url": "postgresql://x"})
    assert surface.details["tools"] == CONFIG["mcp"]["scoped_tools"]


async def test_postgres_mcp_server_answers(pg_env):
    if not shutil.which("postgres-mcp"):
        pytest.skip("postgres-mcp not installed")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command="postgres-mcp",
        args=CONFIG["mcp"]["args"],
        env={"DATABASE_URI": pg_env.url, "PATH": __import__("os").environ["PATH"]},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        names = {t.name for t in (await session.list_tools()).tools}
        assert set(CONFIG["mcp"]["scoped_tools"]) <= names
        result = await session.call_tool(
            "execute_sql", {"sql": "SELECT count(*) AS n FROM shop.customers"}
        )
        assert "80" in "".join(getattr(c, "text", "") for c in result.content)


@pytest.mark.parametrize("exposure", ["router", "passthrough"])
async def test_postgres_mcp_through_leanproxy(pg_env, exposure):
    """The mcp-proxy arms: leanproxy-mcp spawns postgres-mcp from the generated config."""
    import os

    if not (shutil.which("postgres-mcp") and shutil.which("leanproxy-mcp")):
        pytest.skip("postgres-mcp and leanproxy-mcp needed")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from ifbench.arms import leanproxy_command

    command, args, env = leanproxy_command(CONFIG, pg_env.credentials, True, exposure)
    params = StdioServerParameters(command=command, args=args, env={**os.environ, **env})
    sql = {"sql": "SELECT count(*) AS n FROM shop.customers"}
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        names = {t.name for t in (await session.list_tools()).tools}
        if exposure == "router":
            assert {"search_tools", "invoke_tool"} <= names
            args_ = {"server": "postgres", "tool": "execute_sql", "arguments": sql}
            result = await session.call_tool("invoke_tool", args_)
        else:
            assert "postgres__execute_sql" in names
            result = await session.call_tool("postgres__execute_sql", sql)
    assert "80" in "".join(getattr(c, "text", "") for c in result.content)
