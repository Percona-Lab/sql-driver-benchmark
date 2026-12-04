#!/usr/bin/env python3
"""Python runner for PostgreSQL (SPEC-PG.md): psycopg2, psycopg 3 (C implementation on libpq, or pure Python with
PSYCOPG_IMPL=python on the same libpq), pg8000 (pure Python protocol). Same CLI, touch rules and harness as runner.py.

Driver notes kept in the variants:
- T2 param: psycopg2 interpolates on the client (simple query protocol); psycopg 3 binds on the server and
  prepares a statement automatically after 5 executions (prepare_threshold); pg8000 prepares and caches every
  statement, so its "prepared" variant is the same as "param" (n/a).
- T3/T4 binary: psycopg 3 only (binary=True cursors); psycopg2 and pg8000 read text.
- T3 streamed: psycopg2 named (server-side) cursor, 2,000 rows per FETCH (itersize default); psycopg 3
  cursor.stream(): single-row mode (tuned: size=1000, chunked rows mode); pg8000 has no streaming (n/a).
- T5 doc: drivers parse jsonb into Python objects by default. The touch rule needs the text, so T5 registers the
  driver's text loader for jsonb; the -parse variant then parses with json.loads, as runner.py does for MySQL (the
  drivers' own jsonb parsing also calls json.loads).
- T6 batch: executemany (psycopg 3: pipeline mode; psycopg2 and pg8000: one execute per row);
  psycopg2 tuned: psycopg2.extras.execute_values (multi-row VALUES, page_size=1000). copy: the driver's COPY API.
"""
import argparse, io, os, sys

rss_start_kb = None
with open("/proc/self/status") as _f:  # before any driver import (T0)
    for _l in _f:
        if _l.startswith("VmRSS:"):
            rss_start_kb = int(_l.split()[1])

import bench

E = lambda k, d=None: os.environ.get(k) if os.environ.get(k) is not None else d
ap = argparse.ArgumentParser()
for a, d in (("driver", None), ("test", "T0"), ("variant", ""), ("config", "default"), ("server", "pg18"), ("out", None)):
    ap.add_argument("--" + a, default=d)
ap.add_argument("--warmup", type=int, default=2)
ap.add_argument("--iters", type=int, default=5)
ap.add_argument("--floor", action="store_true")
A = ap.parse_args()
V = A.variant
TUNED = A.config == "tuned"


def conninfo(tls, sock):
    kw = dict(user=E("DB_USER", "bench"), dbname=E("DB_NAME", "bench"),
              host=E("DB_SOCKET") if sock else E("DB_HOST", "127.0.0.1"), port=E("DB_PORT", "5432"),
              sslmode={"off": "disable", "on": "require", "direct": "require", "verify": "verify-full"}[tls])
    if E("DB_PASS", ""): kw["password"] = E("DB_PASS")
    if tls == "verify": kw["sslrootcert"] = E("DB_CA")
    if tls == "direct": kw["sslnegotiation"] = "direct"
    return kw


class Psycopg2:
    name, binary, prepared = "py-psycopg2", False, False

    def __init__(self):
        import psycopg2, psycopg2.extensions, psycopg2.extras
        self.m, self.ext, self.extras = psycopg2, psycopg2.extensions, psycopg2.extras
        v = psycopg2.extensions.libpq_version()
        self.lib = f"psycopg2 {psycopg2.__version__.split()[0]} / libpq {v // 10000}.{v % 100}"

    def connect(self, tls="off", sock=False):
        c = self.m.connect(**conninfo(tls, sock)); c.autocommit = True
        if A.test == "T5":   # jsonb as text (see module doc)
            self.extras.register_default_jsonb(c, loads=lambda s: s)
        return c

    def cursor(self, c, streamed=False, binary=False):
        if binary: raise bench.NA("psycopg2 reads results in text format only")
        if streamed:
            c.autocommit = False   # a named cursor lives in a transaction
            return c.cursor(name="s")
        return c.cursor()

    def done(self, c, streamed):
        if streamed: c.commit(); c.autocommit = True

    def escape(self, c, s): return self.ext.QuotedString(s).getquoted().decode()

    def batch(self, c, cur, sql, rows):
        if TUNED: self.extras.execute_values(cur, "INSERT INTO t_bulk (id,a,b,c) VALUES %s", rows, page_size=1000)
        else: cur.executemany(sql, rows)

    def copy(self, c, cur, text): cur.copy_expert("COPY t_bulk (id,a,b,c) FROM STDIN", io.StringIO(text))


class Psycopg3:
    binary, prepared = True, True

    def __init__(self, pure):
        if pure: os.environ["PSYCOPG_IMPL"] = "python"
        import psycopg, psycopg.types.string
        self.m, self.text_loader, self.esc = psycopg, psycopg.types.string.TextLoader, {}
        impl = psycopg.pq.__impl__
        if impl != ("python" if pure else "c"): raise SystemExit(f"psycopg implementation is {impl}")
        self.name = "py-psycopg-pure" if pure else "py-psycopg"
        v = psycopg.pq.version()
        self.lib = f"psycopg {psycopg.__version__} ({impl}) / libpq {v // 10000}.{v % 100}"

    def connect(self, tls="off", sock=False):
        c = self.m.connect(autocommit=True, **conninfo(tls, sock))
        if A.test == "T5":
            c.adapters.register_loader("jsonb", self.text_loader)
        return c

    def cursor(self, c, streamed=False, binary=False):
        return c.cursor(binary=binary)

    def done(self, c, streamed): pass

    def escape(self, c, s):   # libpq's PQescapeStringConn through psycopg.pq
        e = self.esc.get(id(c)) or self.esc.setdefault(id(c), self.m.pq.Escaping(c.pgconn))
        return "'" + e.escape_string(s.encode()).decode() + "'"

    def batch(self, c, cur, sql, rows): cur.executemany(sql, rows)

    def copy(self, c, cur, rows):
        with cur.copy("COPY t_bulk (id,a,b,c) FROM STDIN") as cp:
            for r in rows: cp.write_row(r)


class PG8000:
    name, binary, prepared = "py-pg8000", False, False

    def __init__(self):
        import pg8000.dbapi, ssl
        from importlib.metadata import version
        self.m, self.ssl = pg8000.dbapi, ssl
        self.lib = f"pg8000 {version('pg8000')}"

    def connect(self, tls="off", sock=False):
        if tls == "direct": raise bench.NA("pg8000 has no direct TLS negotiation")
        kw = dict(user=E("DB_USER", "bench"), database=E("DB_NAME", "bench"), password=E("DB_PASS") or None)
        if sock: kw["unix_sock"] = os.path.join(E("DB_SOCKET"), f".s.PGSQL.{E('DB_PORT', '5432')}")
        else: kw.update(host=E("DB_HOST", "127.0.0.1"), port=int(E("DB_PORT", "5432")))
        if tls == "on":
            ctx = self.ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = self.ssl.CERT_NONE
            kw["ssl_context"] = ctx
        elif tls == "verify":
            kw["ssl_context"] = self.ssl.create_default_context(cafile=E("DB_CA"))
        else:
            kw["ssl_context"] = False
        c = self.m.connect(**kw); c.autocommit = True
        if A.test == "T5":
            c.register_in_adapter(3802, lambda s: s)   # jsonb as text
        return c

    def cursor(self, c, streamed=False, binary=False):
        if binary: raise bench.NA("pg8000 reads results in text format only")
        if streamed: raise bench.NA("pg8000 reads the whole result before returning rows")
        return c.cursor()

    def done(self, c, streamed): pass

    def escape(self, c, s): return "'" + s.replace("'", "''") + "'"   # no escaping function: the application escapes

    def batch(self, c, cur, sql, rows): cur.executemany(sql, rows)

    def copy(self, c, cur, text): cur.execute("COPY t_bulk (id,a,b,c) FROM STDIN", stream=io.BytesIO(text.encode()))


ADAPTERS = {"psycopg2": Psycopg2, "psycopg": lambda: Psycopg3(False), "psycopg-pure": lambda: Psycopg3(True), "pg8000": PG8000}


def na(m):
    print(f"n/a: {m}", file=sys.stderr); sys.exit(3)


if TUNED and not ((A.driver == "psycopg2" and A.test == "T6" and V == "batch")
                  or (A.driver.startswith("psycopg") and A.driver != "psycopg2" and A.test == "T3" and "streamed" in V)):
    na("Python driver options are covered by the explicit variants (tuned: psycopg2 execute_values, psycopg 3 chunked streaming)")
D = ADAPTERS[A.driver]()
TLS = E("DB_TLS", "off")
ops = 0


def cipher(c):
    cur = c.cursor(); cur.execute("SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')")
    r = cur.fetchone()[0]; cur.close(); return r


def q(c, sql):
    cur = c.cursor(); cur.execute(sql); cur.close()


def t1_tls():
    return "verify" if V.startswith("tls-verify") else "direct" if V == "tls-direct" else "on" if V.startswith("tls") else "off"


def t1(_c):
    global ops
    tls = t1_tls(); n = 5000 if tls == "off" and E("DB_USER") == "bench_trust" else 2000   # SCRAM costs ~2 ms
    for _ in range(n): D.connect(tls, V == "socket").close()
    ops = n; return n


def t2(c):
    global ops
    s = 0; sql = "SELECT v FROM t_int WHERE id = %s"
    cur = c.cursor()
    if V == "literal":
        for i in IDS:
            cur.execute(f"SELECT v FROM t_int WHERE id = {i}"); s += cur.fetchone()[0]
    elif V == "param":
        for i in IDS:
            cur.execute(sql, (i,)); s += cur.fetchone()[0]
    else:
        if not D.prepared: raise bench.NA(f"{A.driver}: no prepared-statement API" + (" (every statement is prepared and cached: see param)" if A.driver == "pg8000" else ""))
        for i in IDS:
            cur.execute(sql, (i,), prepare=True); s += cur.fetchone()[0]
    cur.close(); ops = len(IDS); return s


def t3(c):
    global ops
    streamed = "streamed" in V
    cur = D.cursor(c, streamed=streamed, binary=V.startswith("binary"))
    s = 0
    if streamed and isinstance(D, Psycopg3):
        for (v,) in (cur.stream("SELECT v FROM t_int", size=1000) if TUNED else cur.stream("SELECT v FROM t_int")): s += v
    else:
        cur.execute("SELECT v FROM t_int")
        for (v,) in cur: s += v
    cur.close(); D.done(c, streamed)
    ops = 1000000; return s


def touch_rows(rows):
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


def t4(c):
    global ops
    cur = D.cursor(c, binary=V.endswith("binary"))
    cur.execute("SELECT * FROM t_wide_int" if V.startswith("int") else "SELECT * FROM t_wide_mix")
    ck, n = touch_rows(cur); cur.close()
    ops = n * 100; return ck


def touch_docs(vals):   # same as runner.py; bytea arrives as bytes (psycopg 3, pg8000) or memoryview (psycopg2)
    c = b = 0
    for v in vals:
        if type(v) is memoryview: v = v.cast("B")   # psycopg2: bytea as a memoryview of chars; same buffer, byte view
        n = len(v); b += n
        c += n + (sum(map(ord, v[0::64])) if type(v) is str else sum(v[0::64]))
    return c, b


def t5_parts():
    cls, col = V.split("-", 1); parse = col.endswith("-parse")
    return f"SELECT {col.removesuffix('-parse')} FROM t_blob WHERE size_class = '{cls}' ORDER BY id", parse


def t5(c):
    global ops
    import json
    sql, parse = t5_parts(); ck = tot = 0
    for _ in range(20):
        cur = c.cursor(); cur.execute(sql)
        vals = [r[0] for r in cur]; cur.close()
        ck, b = touch_docs(vals); tot += b
        if parse:
            for v in vals: json.loads(v)
    ops = tot // 1024; return ck


def rowb(i): return ("o'k-" if i % 10 == 0 else "name-") + str(i)


def t6(c):
    global ops
    cur = c.cursor()
    if V == "sqltext":
        for start in range(1, 1000001, 1000):
            cur.execute("INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(
                f"({i},{i * 3},{D.escape(c, rowb(i))},{i * 0.5!r})" for i in range(start, start + 1000)))
    elif V == "multiparam":
        sql = "INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(["(%s,%s,%s,%s)"] * 1000)
        for start in range(1, 1000001, 1000):
            params = []
            for i in range(start, start + 1000): params += (i, i * 3, rowb(i), i * 0.5)
            cur.execute(sql, params)
    elif V == "batch":
        sql = "INSERT INTO t_bulk (id,a,b,c) VALUES (%s,%s,%s,%s)"
        for start in range(1, 1000001, 1000):
            D.batch(c, cur, sql, [(i, i * 3, rowb(i), i * 0.5) for i in range(start, start + 1000)])
    else:   # copy, 1,000 rows per COPY
        for start in range(1, 1000001, 1000):
            if isinstance(D, Psycopg3):
                D.copy(c, cur, [(i, i * 3, rowb(i), i * 0.5) for i in range(start, start + 1000)])
            else:
                D.copy(c, cur, "".join(f"{i}\t{i * 3}\t{rowb(i)}\t{i * 0.5!r}\n" for i in range(start, start + 1000)))
    cur.close(); ops = 1000; return ""


def main():
    global IDS
    meta = dict(stack=D.name, lib=D.lib, test=A.test, variant=V, config=A.config, server=A.server, python=sys.version.split()[0])
    if A.test == "T0":
        bench.perf_open(); it = bench.Iter(); it.begin()
        c = D.connect(TLS); q(c, "SELECT 1")
        r = it.end(1); meta.update(tls=cipher(c), ops_per_iter=1, warmup=0, rss_start_kb=rss_start_kb)
        bench.write(A.out, meta, [r]); return
    if A.floor: raise bench.NA("floor measured in runner.py (same language loop)")
    if A.test == "T1":
        c2 = D.connect(t1_tls(), V == "socket"); meta["tls"] = cipher(c2); c2.close(); c = None
    else:
        c = D.connect(TLS); meta["tls"] = cipher(c)
    if A.test == "T2":
        with open(os.path.join(E("DATA_DIR", "/root/bench/data"), "ids_200k.txt")) as f: IDS = [int(x) for x in f]
    meta["rss_baseline_kb"] = bench.status_kb("VmRSS:")
    fn = {"T1": t1, "T2": t2, "T3": t3, "T4": t4, "T5": t5, "T6": t6}[A.test]
    bench.perf_open(); iters = []
    for i in range(A.warmup + A.iters):
        if A.test == "T6": q(c, "TRUNCATE TABLE t_bulk")
        if i < A.warmup:
            fn(c); continue
        it = bench.Iter(); it.begin(); ck = fn(c); r = it.end(ck)
        if A.test == "T6":
            cur = c.cursor(); cur.execute("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk")
            r["checksum"] = ":".join(str(int(x)) for x in cur.fetchone()); cur.close()
        iters.append(r)
    meta.update(ops_per_iter=ops, warmup=A.warmup)
    bench.write(A.out, meta, iters)
    if c: c.close()


try:
    main()
except bench.NA as e:
    na(e)
