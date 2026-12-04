#!/usr/bin/env python3
"""PostgreSQL counterpart of load.py: same tables, rows and values, then expected checksums computed from what the
server returns (jsonb is normalized on output, so the doc checksums are per server).

Type mapping: INT -> integer, BIGINT -> bigint, DECIMAL(15,2) -> numeric(15,2), DOUBLE -> double precision,
VARCHAR(n) -> varchar(n), DATETIME(6) -> timestamp(6), DATE -> date, TINYINT -> smallint, JSON -> jsonb (stored
binary and converted to text on every read, like MySQL JSON), LONGBLOB -> bytea.

usage: load_pg.py pg18|pg19   (run on the bench host as root; uses psql over the Unix socket)
"""
import json, os, random, subprocess, sys

SRV = sys.argv[1]
PORT = {"pg18": "5432", "pg19": "5433"}[SRV]
OUT = f"/root/bench/data/expected-{SRV}.json"
os.makedirs(os.path.dirname(OUT), exist_ok=True)


def sql(text, db="bench", capture=False, role=True):
    args = ["sudo", "-u", "postgres", "psql", "-p", PORT, "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", db or "postgres"]
    if capture:
        args += ["-A", "-t"]
    r = subprocess.run(args, input=(("SET ROLE bench;\n" if role and db else "") + text).encode(), capture_output=True)
    if r.returncode:
        sys.exit(r.stderr.decode()[:2000])
    return r.stdout


def esc(s):
    return s.replace("'", "''")


# ---------------------------------------------------------------- schema/users
sql("""
DROP DATABASE IF EXISTS bench;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bench') THEN CREATE ROLE bench LOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bench_trust') THEN CREATE ROLE bench_trust LOGIN; END IF;
END $$;
SET password_encryption = 'scram-sha-256';
ALTER ROLE bench PASSWORD 'bench';
CREATE DATABASE bench OWNER bench ENCODING 'UTF8' TEMPLATE template0;
GRANT bench TO bench_trust;
ALTER ROLE bench_trust SET role = 'bench';
""", db=None)

TYPES = ["integer NOT NULL", "bigint NOT NULL", "numeric(15,2) NOT NULL", "double precision NOT NULL",
         "varchar(32) NOT NULL", "timestamp(6) NOT NULL", "date NOT NULL", "smallint NOT NULL",
         "varchar(255) NULL", "integer NULL"]
cols_int = ",".join(f"c{k:03d} integer NOT NULL" for k in range(1, 101))
cols_mix = ",".join(f"c{k:03d} {TYPES[(k - 1) % 10]}" for k in range(1, 101))
sql(f"""
CREATE TABLE t_int (id integer PRIMARY KEY, v integer NOT NULL);
CREATE TABLE t_wide_int (id integer PRIMARY KEY, {cols_int});
CREATE TABLE t_wide_mix (id integer PRIMARY KEY, {cols_mix});
CREATE TABLE t_blob (id integer PRIMARY KEY, size_class varchar(8) NOT NULL, doc jsonb NOT NULL, doc_bin bytea NOT NULL);
CREATE INDEX ON t_blob (size_class);
CREATE TABLE t_bulk (id integer PRIMARY KEY, a integer NOT NULL, b varchar(32) NOT NULL, c double precision NOT NULL);
INSERT INTO t_int (id, v) SELECT n, (n::bigint * 7919 % 1000003)::int FROM generate_series(1, 1000000) n;
""")


# ---------------------------------------------------------------- wide tables (same values as load.py)
def mix_value(r, k):
    t = (k - 1) % 10
    if t == 0: return (r * 31 + k * 7) % 100000
    if t == 1: return r * 1000003 + k
    if t == 2: return "%d.%02d" % divmod((r * 17 + k) % 10000000, 100)
    if t == 3: return r * 1.5 + k * 0.25
    if t == 4: return f"s{r}-{k}"
    if t == 5:
        s = r * 60 + k
        return "2020-01-%02d %02d:%02d:%02d.%06d" % (1 + s // 86400 % 28, s // 3600 % 24, s // 60 % 60, s % 60, r % 1000000)
    if t == 6:
        d = (r + k) % 3650
        return "%04d-%02d-%02d" % (2000 + d // 336, 1 + d // 28 % 12, 1 + d % 28)
    if t == 7: return (r + k) % 128
    if t == 8: return None if (r + k) % 10 == 0 else "x" * ((r * k) % 200 + 10)
    if t == 9: return None if (r * 3 + k) % 10 == 0 else r - k


def lit(v):
    if v is None: return "NULL"
    if isinstance(v, str): return f"'{esc(v)}'"
    return repr(v)


for table, gen in (("t_wide_int", lambda r, k: (r * 131 + k * 17) % 1000000), ("t_wide_mix", mix_value)):
    stmts = []
    for start in range(1, 10001, 500):
        rows = [f"({r}," + ",".join(lit(gen(r, k)) for k in range(1, 101)) + ")" for r in range(start, start + 500)]
        stmts.append(f"INSERT INTO {table} VALUES " + ",".join(rows) + ";")
    sql("\n".join(stmts))


# ---------------------------------------------------------------- blobs (same documents as load.py)
def make_doc(i, size):
    rnd = random.Random(i)
    base = {"id": i, "name": f"doc-{i}", "created": "2026-01-01T00:00:00Z", "tags": ["alpha", "beta", "gamma"]}
    head = json.dumps(base, separators=(",", ":"))[:-1] + ',"items":['
    parts, cur = [], len(head) + 2
    while True:
        it = json.dumps({"k": len(parts), "score": rnd.randint(0, 10**6),
                         "label": "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(24))},
                        separators=(",", ":"))
        if cur + len(it) + (1 if parts else 0) > size:
            break
        cur += len(it) + (1 if parts else 0)
        parts.append(it)
    return head + ",".join(parts) + "]}"


classes = {"1k": (1, lambda i: 1024), "10k": (1001, lambda i: 10240), "100k": (2001, lambda i: 102400),
           "mix": (3001, lambda i: [1024, 10240, 102400][0 if i % 20 < 14 else (1 if i % 20 < 19 else 2)])}
docs = {}
for cls, (start, size) in classes.items():
    batch, blen = [], 0
    for i in range(start, start + 1000):
        d = make_doc(i, size(i)); docs[i] = d
        e = esc(d)
        batch.append(f"({i},'{cls}','{e}'::jsonb,convert_to('{e}','UTF8'))"); blen += len(e)
        if blen > 8_000_000:
            sql("INSERT INTO t_blob VALUES " + ",".join(batch) + ";"); batch, blen = [], 0
    if batch:
        sql("INSERT INTO t_blob VALUES " + ",".join(batch) + ";")
# set hint bits and the visibility map now, so the first reads in a run do not write
sql("VACUUM (FREEZE, ANALYZE) t_int, t_wide_int, t_wide_mix, t_blob;", role=False)
sql("ALTER TABLE t_bulk SET (autovacuum_enabled = off);")


# ---------------------------------------------------------------- expected checksums
def touch(b):
    """T5 touch: length + sum of code units at stride 64 (ASCII, so bytes == chars)."""
    return len(b) + sum(b[0::64])


exp = {"server": SRV, "version": sql("SHOW server_version", capture=True).decode().strip()}
exp["T3"] = int(sql("SELECT SUM(v) FROM t_int", capture=True))
exp["T2_ids"] = "ids_200k.txt"
rnd = random.Random(20261117)
ids = [rnd.randint(1, 1000000) for _ in range(200000)]
with open("/root/bench/data/ids_200k.txt", "w") as f:
    f.write("\n".join(map(str, ids)) + "\n")
exp["T2"] = sum(((i * 7919) % 1000003) for i in ids)
exp["T4_int"] = int(sql("SELECT " + "+".join(f"SUM(c{k:03d})" for k in range(1, 101)) + " + 1000000 FROM t_wide_int", capture=True))
nn = "+".join(f"COUNT(c{k:03d})" for k in range(1, 101))
ints = "+".join(f"COALESCE(SUM(c{k:03d}),0)" for k in range(1, 101) if (k - 1) % 10 in (0, 1, 7, 9))
strs = "+".join(f"COALESCE(SUM(CHAR_LENGTH(c{k:03d})),0)" for k in range(1, 101) if (k - 1) % 10 in (4, 8))
exp["T4_mix"] = int(sql(f"SELECT {nn} + {ints} + {strs} FROM t_wide_mix", capture=True))
exp["T5"] = {}
for cls in classes:
    out = sql(f"SELECT doc FROM t_blob WHERE size_class='{cls}' ORDER BY id", capture=True)
    vals = out.rstrip(b"\n").split(b"\n")
    assert len(vals) == 1000, (cls, len(vals))
    exp["T5"][f"{cls}-doc"] = {"checksum": sum(touch(v) for v in vals), "bytes": sum(len(v) for v in vals)}
    start = classes[cls][0]
    raw = [docs[i].encode() for i in range(start, start + 1000)]
    exp["T5"][f"{cls}-doc_bin"] = {"checksum": sum(touch(v) for v in raw), "bytes": sum(len(v) for v in raw)}
    srv = sql(f"SELECT SUM(octet_length(doc_bin)) FROM t_blob WHERE size_class='{cls}'", capture=True)
    assert int(srv) == exp["T5"][f"{cls}-doc_bin"]["bytes"], (cls, srv)
exp["T6"] = {"rows": 1000000, "sum_a": sum(i * 3 for i in range(1, 1000001)),
             "sum_len_b": sum(len(("o'k-" if i % 10 == 0 else "name-") + str(i)) for i in range(1, 1000001))}
with open(OUT, "w") as f:
    json.dump(exp, f, indent=1)
print(json.dumps({k: v for k, v in exp.items() if k != "T5"}), "\nT5:", exp["T5"])
