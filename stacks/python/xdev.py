"""MySQL X Protocol from Python (Tier 3): mysqlx (X DevAPI, mysqlx-connector-python), Percona Server only (MariaDB has no
X Protocol). Same tests, touch rules and harness as runner.py.

Variants: T2 literal = SQL text per query; param = session.sql(...).bind() (the X DevAPI prepares a statement on the server
when it is executed again). T3/T4 buffered = fetch_all(); streamed = fetch_one() per row. T6 multiparam = one SQL INSERT
with 4,000 bound values; batch = CRUD table.insert().values() (one Insert message per 1,000 rows); sqltext needs an
escaping function, which the X DevAPI does not have.
"""
import argparse, json, os, sys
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


def na(m):
    print(f"n/a: {m}", file=sys.stderr); sys.exit(3)


if A.server != "ps": na("MariaDB has no X Protocol")
if A.config != "default": na("X DevAPI options are covered by the explicit variants")
if A.floor: na("floor measured in runner.py")
import mysqlx

from importlib.metadata import version as _v
LIB = "mysqlx-connector-python " + _v("mysqlx-connector-python")
XPORT = int(E("DB_XPORT", "33060"))


def connect(tls="off", sock=False):
    o = {"user": E("DB_USER", "bench"), "password": E("DB_PASS", "bench"), "schema": E("DB_NAME", "bench")}
    if sock:
        o["socket"] = E("DB_XSOCKET", "/var/run/mysqld/mysqlx.sock")
    else:
        o.update(host=E("DB_HOST", "127.0.0.1"), port=XPORT)
    o["ssl-mode"] = {"off": "disabled", "on": "required", "verify": "verify_identity"}[tls]
    o["compression"] = "disabled"   # the default (zstd preferred) fails to read server frames: "Already at the end of a Zstandard frame"
    if tls == "verify": o["ssl-ca"] = E("DB_CA")
    return mysqlx.get_session(o)


def rows(s, sql, *binds):
    st = s.sql(sql)
    if binds: st = st.bind(*binds)
    return st.execute()


def cipher(s):
    r = rows(s, "SHOW SESSION STATUS LIKE 'Mysqlx_ssl_cipher'").fetch_all()   # X sessions report TLS here, not in Ssl_cipher
    return r[0][1] if r and r[0][1] else "none"


ops = 0


def t1(_s):
    global ops
    tls = "verify" if V.startswith("tls-verify") else "on" if V.startswith("tls") else "off"
    n = 2000 if tls != "off" else 5000
    for _ in range(n): connect(tls, V == "socket").close()
    ops = n; return n


def t2(s):
    global ops
    t = 0
    if V == "literal":
        for i in IDS: t += rows(s, f"SELECT v FROM t_int WHERE id = {i}").fetch_one()[0]
    elif V == "param":
        st = s.sql("SELECT v FROM t_int WHERE id = ?")
        for i in IDS: t += st.bind(i).execute().fetch_one()[0]
    else:
        na("X DevAPI prepares statements itself (variant: param)")
    ops = len(IDS); return t


def each(res, streamed):
    if not streamed:
        yield from res.fetch_all()
        return
    while True:
        r = res.fetch_one()
        if r is None: return
        yield r


def t3(s):
    global ops
    if V.startswith("binary"): na("X Protocol has one row encoding (protobuf)")
    t = 0
    for r in each(rows(s, "SELECT v FROM t_int"), "streamed" in V): t += r[0]
    ops = 1000000; return t


def touch_rows(rs, ncols):   # identical to runner.py (Row objects are indexed by position and have no len())
    nn = isum = slen = n = 0
    for row in rs:
        n += 1
        for k in range(1, ncols):
            v = row[k]
            if v is None: continue
            nn += 1
            tp = type(v)
            if tp is int: isum += v
            elif tp is str: slen += len(v)
    return nn + isum + slen, n


def t4(s):
    global ops
    if V.endswith("binary"): na("X Protocol has one row encoding (protobuf)")
    res = rows(s, "SELECT * FROM t_wide_int" if V.startswith("int") else "SELECT * FROM t_wide_mix")
    ck, n = touch_rows(res.fetch_all(), len(res.get_columns()))
    ops = n * 100; return ck


def touch_docs(vals):   # identical to runner.py
    c = b = 0
    for v in vals:
        n = len(v); b += n
        c += n + (sum(v[0::64]) if type(v) is bytes else sum(map(ord, v[0::64])))
    return c, b


def t5(s):
    global ops
    cls, col = V.split("-", 1); parse = col.endswith("-parse")
    sql = f"SELECT {col.removesuffix('-parse')} FROM t_blob WHERE size_class = '{cls}' ORDER BY id"
    ck = tot = 0
    for _ in range(20):
        vals = [r[0] for r in rows(s, sql).fetch_all()]
        vals = [v if isinstance(v, (str, bytes)) else json.dumps(v) for v in vals]
        ck, b = touch_docs(vals); tot += b
        if parse:
            for v in vals: json.loads(v)
    ops = tot // 1024; return ck


def rowb(i): return ("o'k-" if i % 10 == 0 else "name-") + str(i)


def t6(s):
    global ops
    if V == "sqltext":   # the X DevAPI has no escaping function: the application escapes (as the Rust, JDBC and ODBC runners do)
        esc = lambda v: v.replace("\\", "\\\\").replace("'", "\\'")
        for b0 in range(1, 1000001, 1000):
            rows(s, "INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(f"({i},{i * 3},'{esc(rowb(i))}',{i * 0.5!r})" for i in range(b0, b0 + 1000)))
        ops = 1000; return ""
    if V == "multiparam":
        na("mysqlx-connector-python 26.10 cannot bind a Python float (AttributeError in build_value); the CRUD insert (batch) handles them")
        st = s.sql("INSERT INTO t_bulk (id,a,b,c) VALUES " + ",".join(["(?,?,?,?)"] * 1000))
        for b0 in range(1, 1000001, 1000):
            params = []
            for i in range(b0, b0 + 1000): params += (i, i * 3, rowb(i), i * 0.5)
            st.bind(*params).execute()
    else:
        tbl = s.get_schema(E("DB_NAME", "bench")).get_table("t_bulk")
        for b0 in range(1, 1000001, 1000):
            ins = tbl.insert("id", "a", "b", "c")
            for i in range(b0, b0 + 1000): ins = ins.values(i, i * 3, rowb(i), i * 0.5)
            ins.execute()
    ops = 1000; return ""


def main():
    global IDS
    tls = E("DB_TLS", "off")
    meta = dict(stack="py-mysqlx", lib=LIB, test=A.test, variant=V, config=A.config, server=A.server, python=sys.version.split()[0])
    connect("on").close()   # caching_sha2_password: the X plugin authenticates plain connections from its own cache, filled by a TLS login
    if A.test == "T0":
        bench.perf_open(); it = bench.Iter(); it.begin()
        s = connect(tls); rows(s, "SELECT 1").fetch_all()
        r = it.end(1); meta.update(tls=cipher(s), ops_per_iter=1, warmup=0, rss_start_kb=rss_start_kb)
        bench.write(A.out, meta, [r]); return
    if A.test == "T1" and "resume" in V: na("the X DevAPI exposes no TLS session resumption")
    if A.test == "T1":
        t = "verify" if V.startswith("tls-verify") else "on" if V.startswith("tls") else "off"
        s2 = connect(t, V == "socket"); meta["tls"] = cipher(s2); s2.close()
        s = connect("off")
    else:
        s = connect(tls); meta["tls"] = cipher(s)
    if A.test == "T2":
        with open(os.path.join(E("DATA_DIR", "/root/bench/data"), "ids_200k.txt")) as f:
            IDS = [int(x) for x in f]
    meta["rss_baseline_kb"] = bench.status_kb("VmRSS:")
    fn = {"T1": t1, "T2": t2, "T3": t3, "T4": t4, "T5": t5, "T6": t6}[A.test]
    bench.perf_open(); iters = []
    for i in range(A.warmup + A.iters):
        if A.test == "T6": rows(s, "TRUNCATE TABLE t_bulk")
        if i < A.warmup:
            fn(s); continue
        it = bench.Iter(); it.begin(); ck = fn(s); r = it.end(ck)
        if A.test == "T6":
            r["checksum"] = ":".join(str(int(x)) for x in rows(s, "SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk").fetch_one())
        iters.append(r)
    meta.update(ops_per_iter=ops, warmup=A.warmup)
    bench.write(A.out, meta, iters)
    s.close()


main()
