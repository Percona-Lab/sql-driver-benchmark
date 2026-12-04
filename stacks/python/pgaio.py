"""Python asyncio drivers for PostgreSQL (Tier 3, SPEC-PG.md): asyncpg (Cython, own protocol implementation) and psycopg 3's
async API (AsyncConnection, C implementation on libpq), on the default asyncio event loop. Same tests, touch rules and
harness as pg.py; each test is one coroutine run to completion per iteration, so event-loop overhead is measured.

asyncpg: every query is prepared and cached (literal SQL too); results are binary (T3/T4 text: n/a); T3 streamed =
a cursor in a transaction (prefetch 1,000); jsonb arrives as text by default; T6 batch = executemany (pipelined),
copy = copy_records_to_table (binary COPY); no escaping function (sqltext escapes in the application).
psycopg async: as the sync driver in pg.py (auto-prepare after 5 executions, binary=True cursors, stream(),
pipelined executemany, copy with write_row).
"""
import argparse, asyncio, json, os, ssl, sys
import bench

rss_start_kb = bench.status_kb("VmRSS:")
p = argparse.ArgumentParser()
for a, d in (("driver", None), ("test", "T0"), ("variant", ""), ("config", "default"), ("server", "pg18"), ("out", None)):
    p.add_argument("--" + a, default=d)
p.add_argument("--warmup", type=int, default=2); p.add_argument("--iters", type=int, default=5)
p.add_argument("--floor", action="store_true")
A = p.parse_args()
V = A.variant
E = lambda k, d=None: os.environ.get(k) if os.environ.get(k) is not None else d
if A.config != "default":
    print("n/a: async driver options are covered by the explicit variants", file=sys.stderr); sys.exit(3)
if A.floor:
    print("n/a: floor measured in runner.py", file=sys.stderr); sys.exit(3)
from importlib.metadata import version as pkgver

CIPHER_SQL = "SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')"
MULTI_SQL = "INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(f"(${4 * k + 1},${4 * k + 2},${4 * k + 3},${4 * k + 4})" for k in range(1000))


class AsyncPG:
    name = "py-asyncpg"

    def __init__(self):
        import asyncpg
        self.m = asyncpg; self.lib = f"asyncpg {pkgver('asyncpg')}"

    async def connect(self, tls="off", sock=False):
        kw = dict(user=E("DB_USER", "bench"), database=E("DB_NAME", "bench"), port=int(E("DB_PORT", "5432")),
                  host=E("DB_SOCKET", "/var/run/postgresql") if sock else E("DB_HOST", "127.0.0.1"))
        if E("DB_PASS", ""): kw["password"] = E("DB_PASS")
        if tls == "off": kw["ssl"] = False
        elif tls in ("on", "direct"):
            ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE; kw["ssl"] = ctx
            if tls == "direct": kw["direct_tls"] = True; ctx.set_alpn_protocols(["postgresql"])   # direct TLS requires this ALPN protocol
        else:
            kw["ssl"] = ssl.create_default_context(cafile=E("DB_CA"))
        return await self.m.connect(**kw)

    async def close(self, c): await c.close()
    async def q(self, c, sql): await c.execute(sql)
    async def cipher(self, c): return await c.fetchval(CIPHER_SQL)

    async def t2(self, c):
        s = 0
        if V == "literal":
            for i in IDS: s += await c.fetchval(f"SELECT v FROM t_int WHERE id = {i}")
        elif V == "param":
            for i in IDS: s += await c.fetchval("SELECT v FROM t_int WHERE id = $1", i)
        else:
            st = await c.prepare("SELECT v FROM t_int WHERE id = $1")
            for i in IDS: s += await st.fetchval(i)
        return s

    async def t3(self, c):
        if V.startswith("text"): raise bench.NA("asyncpg reads results in binary format only")
        s = 0
        if "streamed" in V:
            async with c.transaction():
                async for r in c.cursor("SELECT v FROM t_int", prefetch=1000): s += r[0]
        else:
            for r in await c.fetch("SELECT v FROM t_int"): s += r[0]
        return s

    async def rows(self, c, sql, binary):
        if not binary: raise bench.NA("asyncpg reads results in binary format only")
        return await c.fetch(sql)

    async def docs(self, c, sql): return [r[0] for r in await c.fetch(sql)]

    async def t6(self, c):
        for st in range(1, 1000001, 1000):
            if V == "sqltext":
                await c.execute("INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(
                    f"({i},{i * 3},'{rowb(i).replace(chr(39), chr(39) * 2)}',{i * 0.5!r})" for i in range(st, st + 1000)))
            elif V == "multiparam":
                params = []
                for i in range(st, st + 1000): params += (i, i * 3, rowb(i), i * 0.5)
                await c.execute(MULTI_SQL, *params)
            elif V == "batch":
                await c.executemany("INSERT INTO t_bulk (id,a,b,c) VALUES ($1,$2,$3,$4)", [(i, i * 3, rowb(i), i * 0.5) for i in range(st, st + 1000)])
            else:
                await c.copy_records_to_table("t_bulk", records=[(i, i * 3, rowb(i), i * 0.5) for i in range(st, st + 1000)], columns=["id", "a", "b", "c"])

    async def check6(self, c): return ":".join(str(int(x)) for x in await c.fetchrow("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk"))


class PsycopgAsync:
    name = "py-psycopg-async"

    def __init__(self):
        import psycopg, psycopg.types.string
        self.m, self.text_loader, self.esc = psycopg, psycopg.types.string.TextLoader, None
        v = psycopg.pq.version()
        self.lib = f"psycopg {psycopg.__version__} ({psycopg.pq.__impl__}, async) / libpq {v // 10000}.{v % 100}"

    async def connect(self, tls="off", sock=False):
        kw = dict(user=E("DB_USER", "bench"), dbname=E("DB_NAME", "bench"), port=E("DB_PORT", "5432"),
                  host=E("DB_SOCKET") if sock else E("DB_HOST", "127.0.0.1"),
                  sslmode={"off": "disable", "on": "require", "direct": "require", "verify": "verify-full"}[tls])
        if E("DB_PASS", ""): kw["password"] = E("DB_PASS")
        if tls == "verify": kw["sslrootcert"] = E("DB_CA")
        if tls == "direct": kw["sslnegotiation"] = "direct"
        c = await self.m.AsyncConnection.connect(autocommit=True, **kw)
        if A.test == "T5": c.adapters.register_loader("jsonb", self.text_loader)
        return c

    async def close(self, c): await c.close()
    async def q(self, c, sql): await c.execute(sql)

    async def cipher(self, c):
        cur = await c.execute(CIPHER_SQL); return (await cur.fetchone())[0]

    async def t2(self, c):
        s = 0; cur = c.cursor()
        for i in IDS:
            if V == "literal": await cur.execute(f"SELECT v FROM t_int WHERE id = {i}")
            elif V == "param": await cur.execute("SELECT v FROM t_int WHERE id = %s", (i,))
            else: await cur.execute("SELECT v FROM t_int WHERE id = %s", (i,), prepare=True)
            s += (await cur.fetchone())[0]
        return s

    async def t3(self, c):
        cur = c.cursor(binary=V.startswith("binary")); s = 0
        if "streamed" in V:
            async for (v,) in cur.stream("SELECT v FROM t_int"): s += v
        else:
            await cur.execute("SELECT v FROM t_int")
            for (v,) in await cur.fetchall(): s += v
        return s

    async def rows(self, c, sql, binary):
        cur = c.cursor(binary=binary); await cur.execute(sql); return await cur.fetchall()

    async def docs(self, c, sql):
        cur = await c.execute(sql); return [r[0] for r in await cur.fetchall()]

    async def t6(self, c):
        cur = c.cursor()
        if self.esc is None: self.esc = self.m.pq.Escaping(c.pgconn)
        for st in range(1, 1000001, 1000):
            if V == "sqltext":
                await cur.execute("INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(
                    f"({i},{i * 3},'{self.esc.escape_string(rowb(i).encode()).decode()}',{i * 0.5!r})" for i in range(st, st + 1000)))
            elif V == "multiparam":
                params = []
                for i in range(st, st + 1000): params += (i, i * 3, rowb(i), i * 0.5)
                await cur.execute("INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(["(%s,%s,%s,%s)"] * 1000), params)
            elif V == "batch":
                await cur.executemany("INSERT INTO t_bulk (id,a,b,c) VALUES (%s,%s,%s,%s)", [(i, i * 3, rowb(i), i * 0.5) for i in range(st, st + 1000)])
            else:
                async with cur.copy("COPY t_bulk (id,a,b,c) FROM STDIN") as cp:
                    for i in range(st, st + 1000): await cp.write_row((i, i * 3, rowb(i), i * 0.5))

    async def check6(self, c):
        cur = await c.execute("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk"); return ":".join(str(int(x)) for x in await cur.fetchone())


D = {"asyncpg": AsyncPG, "psycopg": PsycopgAsync}[A.driver]()
ops = 0


def rowb(i): return ("o'k-" if i % 10 == 0 else "name-") + str(i)
def t1mode(): return "verify" if V.startswith("tls-verify") else "direct" if V == "tls-direct" else "on" if V.startswith("tls") else "off"


def touch_rows(rows):   # identical to pg.py (records indexed by position)
    nn = isum = slen = n = 0
    for row in rows:
        n += 1
        for k in range(1, len(row)):
            v = row[k]
            if v is None: continue
            nn += 1
            t = type(v)
            if t is int: isum += v
            elif t is str: slen += len(v)
    return nn + isum + slen, n


def touch_docs(vals):
    c = b = 0
    for v in vals:
        n = len(v); b += n
        c += n + (sum(map(ord, v[0::64])) if type(v) is str else sum(v[0::64]))
    return c, b


async def step(c):
    global ops
    t = A.test
    if t == "T1":
        n = 5000 if t1mode() == "off" and E("DB_USER") == "bench_trust" else 2000
        for _ in range(n): await D.close(await D.connect(t1mode(), V == "socket"))
        ops = n; return n
    if t == "T2": ops = len(IDS); return await D.t2(c)
    if t == "T3": ops = 1000000; return await D.t3(c)
    if t == "T4":
        ck, n = touch_rows(await D.rows(c, "SELECT * FROM t_wide_int" if V.startswith("int") else "SELECT * FROM t_wide_mix", V.endswith("binary")))
        ops = n * 100; return ck
    if t == "T5":
        cls, col = V.split("-", 1); parse = col.endswith("-parse")
        sql = f"SELECT {col.removesuffix('-parse')} FROM t_blob WHERE size_class = '{cls}' ORDER BY id"
        ck = tot = 0
        for _ in range(20):
            vals = await D.docs(c, sql); ck, b = touch_docs(vals); tot += b
            if parse:
                for v in vals: json.loads(v)
        ops = tot // 1024; return ck
    await D.t6(c); ops = 1000; return ""


async def amain():
    global IDS
    meta = dict(stack=D.name, lib=D.lib, test=A.test, variant=V, config=A.config, server=A.server, python=sys.version.split()[0])
    tls = "on" if E("DB_TLS", "off") == "on" else "off"
    if A.test == "T0":
        bench.perf_open(); it = bench.Iter(); it.begin()
        c = await D.connect(tls); await D.q(c, "SELECT 1")
        r = it.end(1); meta.update(tls=await D.cipher(c), ops_per_iter=1, warmup=0, rss_start_kb=rss_start_kb)
        bench.write(A.out, meta, [r]); return
    c = None
    if A.test == "T1":
        c2 = await D.connect(t1mode(), V == "socket"); meta["tls"] = await D.cipher(c2); await D.close(c2)
    else:
        c = await D.connect(tls); meta["tls"] = await D.cipher(c)
    if A.test == "T2":
        with open(os.path.join(E("DATA_DIR", "/root/bench/data"), "ids_200k.txt")) as f: IDS = [int(x) for x in f]
    meta["rss_baseline_kb"] = bench.status_kb("VmRSS:")
    bench.perf_open(); iters = []
    for i in range(A.warmup + A.iters):
        if A.test == "T6": await D.q(c, "TRUNCATE TABLE t_bulk")
        if i < A.warmup:
            await step(c); continue
        it = bench.Iter(); it.begin(); ck = await step(c); r = it.end(ck)
        if A.test == "T6": r["checksum"] = await D.check6(c)
        iters.append(r)
    meta.update(ops_per_iter=ops, warmup=A.warmup)
    bench.write(A.out, meta, iters)
    if c: await D.close(c)


try:
    asyncio.run(amain())
except bench.NA as e:
    print(f"n/a: {e}", file=sys.stderr); sys.exit(3)
