"""Python asyncio drivers (Tier 3): aiomysql (pure Python, on PyMySQL) and asyncmy (Cython), on the default asyncio
event loop. Same tests, touch rules and harness as runner.py; each test is one coroutine run to completion per iteration,
so event-loop overhead is part of the measured cost.
"""
import argparse, asyncio, inspect, json, os, ssl, sys
import bench

rss_start_kb = bench.status_kb("VmRSS:")
p = argparse.ArgumentParser()
for a, d in (("driver", None), ("test", "T0"), ("variant", ""), ("config", "default"), ("server", "ps"), ("out", None)):
    p.add_argument("--" + a, default=d)
p.add_argument("--warmup", type=int, default=2); p.add_argument("--iters", type=int, default=5)
p.add_argument("--floor", action="store_true")
A = p.parse_args()
V = A.variant
E = lambda k, d=None: os.environ.get(k) or d
if A.config != "default":
    print("n/a: async driver options are covered by the explicit variants", file=sys.stderr); sys.exit(3)
if A.floor:
    print("n/a: floor measured in runner.py", file=sys.stderr); sys.exit(3)


from importlib.metadata import version as pkgver


class Drv:
    def __init__(self, name):
        if name == "aiomysql":
            import aiomysql as m
            self.name, self.lib = "py-aiomysql", f"aiomysql {pkgver('aiomysql')} (PyMySQL {pkgver('pymysql')})"
        else:
            import asyncmy as m
            self.name, self.lib = "py-asyncmy", f"asyncmy {pkgver('asyncmy')}"
        self.m = m
        self.ss = m.cursors.SSCursor if name == "aiomysql" else __import__("asyncmy.cursors", fromlist=["SSCursor"]).SSCursor

    async def connect(self, tls="off", sock=False):
        kw = dict(user=E("DB_USER", "bench"), password=E("DB_PASS", "bench"), db=E("DB_NAME", "bench"))
        if sock:
            kw["unix_socket"] = E("DB_SOCKET")
        else:
            kw.update(host=E("DB_HOST", "127.0.0.1"), port=int(E("DB_PORT", "3306")))
        if tls == "on":
            ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE; kw["ssl"] = ctx
        elif tls == "verify":
            kw["ssl"] = ssl.create_default_context(cafile=E("DB_CA"))
        return await self.m.connect(**kw)

    async def close(self, c):
        await c.ensure_closed()   # sends COM_QUIT and closes the transport


D = Drv(A.driver)
TLS = E("DB_TLS", "off")
ops = 0


async def cursor(c, cls=None):
    r = c.cursor(cls) if cls else c.cursor()
    return await r if inspect.isawaitable(r) else r   # aiomysql: awaitable; asyncmy: the cursor itself


async def fetchall(c, sql, args=None, streamed=False):
    cur = await cursor(c, D.ss if streamed else None)
    await cur.execute(sql, args)
    return cur


async def cipher(c):
    cur = await fetchall(c, "SHOW SESSION STATUS LIKE 'Ssl_cipher'")
    r = await cur.fetchall(); await cur.close()
    return r[0][1] if r and r[0][1] else "none"


async def q(c, sql):
    cur = await fetchall(c, sql)
    try: await cur.fetchall()
    except Exception: pass
    await cur.close()


async def t1(_c):
    global ops
    tls = "verify" if V.startswith("tls-verify") else "on" if V.startswith("tls") else "off"
    n = 2000 if tls != "off" else 5000
    for _ in range(n):
        await D.close(await D.connect(tls, V == "socket"))
    ops = n; return n


async def t2(c):
    global ops
    s = 0; cur = await cursor(c)
    if V == "literal":
        for i in IDS:
            await cur.execute(f"SELECT v FROM t_int WHERE id = {i}"); s += (await cur.fetchone())[0]
    elif V == "param":
        for i in IDS:
            await cur.execute("SELECT v FROM t_int WHERE id = %s", (i,)); s += (await cur.fetchone())[0]
    else:
        raise bench.NA(f"{A.driver} has no server-side prepared statements")
    await cur.close(); ops = len(IDS); return s


async def t3(c):
    global ops
    if V.startswith("binary"): raise bench.NA(f"{A.driver} has no binary protocol")
    streamed = "streamed" in V
    cur = await fetchall(c, "SELECT v FROM t_int", streamed=streamed)
    s = 0
    if streamed:
        while True:
            rows = await cur.fetchmany(1000)
            if not rows: break
            for (v,) in rows: s += v
    else:
        for (v,) in await cur.fetchall(): s += v
    await cur.close(); ops = 1000000; return s


def touch_rows(rows):   # identical to runner.py
    nn = isum = slen = n = 0
    for row in rows:
        n += 1
        for v in row[1:]:
            if v is None: continue
            nn += 1
            t = type(v)
            if t is int: isum += v
            elif t is str: slen += len(v)
    return nn + isum + slen, n


async def t4(c):
    global ops
    if V.endswith("binary"): raise bench.NA(f"{A.driver} has no binary protocol")
    cur = await fetchall(c, "SELECT * FROM t_wide_int" if V.startswith("int") else "SELECT * FROM t_wide_mix")
    ck, n = touch_rows(await cur.fetchall()); await cur.close(); ops = n * 100; return ck


def touch_docs(vals):   # identical to runner.py
    c = b = 0
    for v in vals:
        n = len(v); b += n
        c += n + (sum(v[0::64]) if type(v) is bytes else sum(map(ord, v[0::64])))
    return c, b


async def t5(c):
    global ops
    cls, col = V.split("-", 1); parse = col.endswith("-parse")
    sql = f"SELECT {col.removesuffix('-parse')} FROM t_blob WHERE size_class = '{cls}' ORDER BY id"
    ck = tot = 0
    for _ in range(20):
        cur = await fetchall(c, sql); vals = [r[0] for r in await cur.fetchall()]; await cur.close()
        ck, b = touch_docs(vals); tot += b
        if parse:
            for v in vals: json.loads(v)
    ops = tot // 1024; return ck


def rowb(i): return ("o'k-" if i % 10 == 0 else "name-") + str(i)


async def t6(c):
    global ops
    cur = await cursor(c)
    if V == "sqltext":
        for st in range(1, 1000001, 1000):
            vals = ",".join(f"({i},{i * 3},{c.escape(rowb(i))},{i * 0.5!r})" for i in range(st, st + 1000))
            await cur.execute("INSERT INTO t_bulk (id,a,b,c) VALUES " + vals)
    elif V == "multiparam":
        sql = "INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(["(%s,%s,%s,%s)"] * 1000)
        for st in range(1, 1000001, 1000):
            params = []
            for i in range(st, st + 1000): params += (i, i * 3, rowb(i), i * 0.5)
            await cur.execute(sql, params)
    else:   # executemany: multi-row rewrite as in PyMySQL
        for st in range(1, 1000001, 1000):
            await cur.executemany("INSERT INTO t_bulk (id,a,b,c) VALUES (%s,%s,%s,%s)", [(i, i * 3, rowb(i), i * 0.5) for i in range(st, st + 1000)])
    await cur.close(); ops = 1000; return ""


async def amain():
    global IDS
    meta = dict(stack=D.name, lib=D.lib, test=A.test, variant=V, config=A.config, server=A.server, python=sys.version.split()[0])
    if A.test == "T0":
        bench.perf_open(); it = bench.Iter(); it.begin()
        c = await D.connect(TLS); await q(c, "SELECT 1")
        r = it.end(1); meta.update(tls=await cipher(c), ops_per_iter=1, warmup=0, rss_start_kb=rss_start_kb)
        bench.write(A.out, meta, [r]); return
    if A.test == "T1" and "resume" in V:
        raise bench.NA("asyncio drivers expose no TLS session resumption")
    if A.test == "T1":
        tls = "verify" if V.startswith("tls-verify") else "on" if V.startswith("tls") else "off"
        c2 = await D.connect(tls, V == "socket"); meta["tls"] = await cipher(c2); await D.close(c2)
        c = await D.connect("off")
    else:
        c = await D.connect(TLS); meta["tls"] = await cipher(c)
    if A.test == "T2":
        with open(os.path.join(E("DATA_DIR", "/root/bench/data"), "ids_200k.txt")) as f:
            IDS = [int(x) for x in f]
    await c.autocommit(True)
    meta["rss_baseline_kb"] = bench.status_kb("VmRSS:")
    fn = {"T1": t1, "T2": t2, "T3": t3, "T4": t4, "T5": t5, "T6": t6}[A.test]
    bench.perf_open(); iters = []
    for i in range(A.warmup + A.iters):
        if A.test == "T6": await q(c, "TRUNCATE TABLE t_bulk")
        if i < A.warmup:
            await fn(c); continue
        it = bench.Iter(); it.begin(); ck = await fn(c); r = it.end(ck)
        if A.test == "T6":
            cur = await fetchall(c, "SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk")
            r["checksum"] = ":".join(str(int(x)) for x in await cur.fetchone()); await cur.close()
        iters.append(r)
    meta.update(ops_per_iter=ops, warmup=A.warmup)
    bench.write(A.out, meta, iters)
    await D.close(c)


try:
    asyncio.run(amain())
except bench.NA as e:
    print(f"n/a: {e}", file=sys.stderr); sys.exit(3)
