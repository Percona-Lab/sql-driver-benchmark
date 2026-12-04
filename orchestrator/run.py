#!/usr/bin/env python3
"""Benchmark orchestrator (runs on the bench host as root).

Runs each (server, stack, test, variant, config) as N fresh processes pinned to the
client CPU, wrapped in `perf stat` that only counts measured iterations (runner
toggles it through FIFOs), validates checksums, and stores one JSON per process.

usage: run.py --stacks c-libmysqlclient,c-mariadb-connc [--servers ps,maria]
              [--tests T0,T1,...] [--configs default,tuned] [--repeats 5] [--variants REGEX]
"""
import argparse, json, os, re, subprocess, sys, tempfile, time

ROOT = "/root/bench"
SRC = os.environ.get("BENCH_SRC", f"{ROOT}/src")   # memory pass runs from a second checkout
RESULTS = f"{ROOT}/results"
CLIENT_CPU = os.environ.get("BENCH_CLIENT_CPU", "5")   # main box: core 5 isolated; validation VM: 7
CLIENT_MEM = "8G"   # per client process; the servers have 16 GB buffer pools on a 32 GB host

SERVERS = {
    "ps":    {"port": "3306", "socket": "/var/run/mysqld/mysqld.sock"},
    "maria": {"port": "3307", "socket": "/run/mariadb/mariadb.sock"},
    # PostgreSQL: DB_SOCKET is the socket directory (libpq convention); server CPU from the service cgroup, since
    # every connection has its own backend process
    "pg18":  {"port": "5432", "socket": "/var/run/postgresql", "kind": "pg", "unit": "postgresql@18-main"},
    "pg19":  {"port": "5433", "socket": "/var/run/postgresql", "kind": "pg", "unit": "postgresql@19-main"},
}
CGROUP = "/sys/fs/cgroup/system.slice/system-postgresql.slice/{unit}.service/cpu.stat"

# Variants per test. "+tls": run with DB_TLS=on. "@ed25519": run as bench_ed (maria only).
VARIANTS = {
    "T0": ["-"],
    "T1": ["tcp", "tls", "tls-verify", "tls-resume", "tls-verify-resume", "socket", "tcp@ed25519"],
    "T2": ["literal", "param", "prepared"],
    "T3": ["text-buffered", "text-streamed", "binary-buffered", "binary-streamed", "text-buffered+tls", "text-streamed+tls"],
    "T4": ["int-text", "mix-text", "int-binary", "mix-binary"],
    "T5": [f"{c}-{col}" for c in ("1k", "10k", "100k", "mix") for col in ("doc", "doc_bin")]
          + ["100k-doc+tls", "10k-doc-parse"],
    "T6": ["sqltext", "multiparam", "batch"],
}
# PostgreSQL variants (SPEC-PG.md): no TLS session resumption (the server disables it); direct TLS negotiation
# (PostgreSQL 17+, no SSLRequest round trip); "@trust": trust authentication, no SCRAM key derivation on the client;
# T6 "copy": COPY FROM STDIN through the driver's copy API.
VARIANTS_PG = dict(VARIANTS, T1=["tcp", "tls", "tls-verify", "tls-direct", "socket", "tcp@trust"],
                   T6=["sqltext", "multiparam", "batch", "copy"])


def variants(server, test):
    return (VARIANTS_PG if SERVERS[server].get("kind") == "pg" else VARIANTS)[test]


# measured iterations / warm-up per test (JIT runtimes get a longer warm-up from the stack entry)
ITERS = {"T0": 1, "T1": 3, "T2": 3, "T3": 5, "T4": 5, "T5": 3, "T6": 3}

# Stack registry: name -> (working dir, argv prefix, jit?)
STACKS = {
    "c-libmysqlclient": ("stacks/c", ["./run-libmysqlclient"], False),
    "c-mariadb-connc":  ("stacks/c", ["./run-mariadb-connc"], False),
}
for _d in ("mysqlclient", "pymysql", "mysql-connector-c", "mysql-connector-pure", "mariadb"):
    STACKS["py-" + _d] = ("stacks/python", ["venv/bin/python", "runner.py", "--driver", _d], False)
for _d in ("connector-j", "mariadb-j"):
    STACKS["java-" + _d] = ("stacks/java", ["./run", "--driver", _d], True)
for _d in ("go-sql-driver", "go-mysql"):
    STACKS[_d] = ("stacks/go", ["./runner", "--driver", _d], False)
# Phase 2. jit=True gets the longer warm-up (V8, YJIT, .NET tiered JIT)
for _d in ("mysql2", "mariadb", "mysql"):
    STACKS["node-" + _d] = ("stacks/node", ["/opt/node/bin/node", "runner.mjs", "--driver", _d], True)
STACKS["php-mysqli"] = ("stacks/php", ["php", "runner.php", "--driver", "mysqli"], False)
STACKS["php-pdo-mysql"] = ("stacks/php", ["php", "runner.php", "--driver", "pdo"], False)
for _d in ("mysql2", "trilogy"):
    STACKS["rb-" + _d] = ("stacks/ruby", ["./run", "--driver", _d], True)
# Tier 3: asyncio drivers and the X Protocol (Percona only)
for _d in ("aiomysql", "asyncmy"):
    STACKS["py-" + _d] = ("stacks/python", ["venv/bin/python", "aio.py", "--driver", _d], False)
STACKS["py-mysqlx"] = ("stacks/python", ["venv/bin/python", "xdev.py", "--driver", "mysqlx"], False)
for _f in ("activerecord", "sequel"):
    STACKS["rb-" + _f] = ("stacks/ruby", ["./fw", "--fw", _f], True)
STACKS["dotnet-mysqlconnector"] = ("stacks/dotnet", ["./run", "--driver", "mysqlconnector"], True)
STACKS["dotnet-mysql-data"] = ("stacks/dotnet", ["./run", "--driver", "mysql-data"], True)
# Phase 3: frameworks (each on a Phase 1/2 driver)
STACKS["php-dbal"] = ("stacks/php", ["php", "fw.php", "--fw", "dbal"], False)
STACKS["php-doctrine-orm"] = ("stacks/php", ["php", "fw.php", "--fw", "doctrine"], False)
STACKS["php-eloquent"] = ("stacks/php", ["php", "fw.php", "--fw", "eloquent"], False)
for _f in ("dapper", "efcore"):
    STACKS["dotnet-" + _f] = ("stacks/dotnet", ["./run", "--fw", _f], True)
for _f in ("knex", "sequelize", "typeorm", "drizzle", "prisma"):
    STACKS["node-" + _f] = ("stacks/node", ["/opt/node/bin/node", "fw.mjs", "--fw", _f], True)
for _f in ("sqlx", "gorm"):
    STACKS["go-" + _f] = ("stacks/go", ["./runner", "--driver", _f], False)
for _f in ("hibernate", "jooq", "jdbctemplate"):
    STACKS["java-" + _f] = ("stacks/java", ["./run", "--fw", _f], True)
for _f in ("sqlalchemy-core", "sqlalchemy-orm", "django-orm"):
    STACKS["py-" + _f] = ("stacks/python", ["venv/bin/python", "fw.py", "--fw", _f], False)
STACKS["cpp-mysql-connector"] = ("stacks/cpp", ["./run-mysql-connector"], False)
STACKS["cpp-mariadb"] = ("stacks/cpp", ["./run-mariadb"], False)
for _d in ("mysql", "sqlx"):
    STACKS["rust-" + _d] = ("stacks/rust", ["./target/release/runner", "--driver", _d], False)
for _d in ("mysql", "mariadb"):   # Tier 3: Perl DBI
    STACKS["perl-dbd-" + _d] = ("stacks/perl", ["./run", "--driver", _d], False)
for _d in ("mysql", "mariadb"):   # Tier 3: ODBC through unixODBC
    STACKS["odbc-" + _d] = ("stacks/odbc", ["./run", "--driver", _d], False)
for _d in ("mysql", "mariadb"):   # Tier 3: R2DBC (JIT: adaptive warm-up)
    STACKS["java-r2dbc-" + _d] = ("stacks/java", ["./run", "--r2dbc", _d], True)
STACKS["node-xdevapi"] = ("stacks/node", ["/opt/node/bin/node", "xdev.mjs"], True)   # Tier 3: X Protocol (TLS cells only)
STACKS["rust-mysql-async"] = ("stacks/rust", ["./target/release/runner", "--driver", "mysql_async"], False)   # Tier 3
for _f in ("diesel", "seaorm"):
    STACKS["rust-" + _f] = ("stacks/rust", ["./fw/target/release/fwrunner", "--fw", _f], False)

# Hardware counter sets (<= 6 HW counters each so the PMU never multiplexes; NMI watchdog is off)
EVENTS = {
    "A": "task-clock,context-switches,page-faults,cycles:u,cycles:k,instructions:u,instructions:k,branch-misses",
    "B": "task-clock,cycles,instructions,L1-dcache-load-misses,cache-misses,dTLB-load-misses,iTLB-load-misses",
}


# ---------------------------------------------------------------- PostgreSQL (SPEC-PG.md)
# A stack runs on PostgreSQL when it is in STACKS_PG; the same name in STACKS and STACKS_PG is the same library or
# framework on each database (sqlx, the frameworks), which the MySQL-vs-PostgreSQL comparison pairs up.
STACKS_PG = {"c-libpq": ("stacks/c", ["./run-libpq"], False),
             "cpp-libpqxx": ("stacks/cpp", ["./run-libpqxx"], False),
             "java-pgjdbc": ("stacks/java", ["./run", "--driver", "pgjdbc"], True),
             "php-pgsql": ("stacks/php", ["php", "pg.php", "--driver", "pgsql"], False),
             "php-pdo-pgsql": ("stacks/php", ["php", "pg.php", "--driver", "pdo"], False),
             "rb-pg": ("stacks/ruby", ["./pgrun"], True),
             "dotnet-npgsql": ("stacks/dotnet-pg", ["./run", "--driver", "npgsql"], True)}
for _d in ("psycopg2", "psycopg", "psycopg-pure", "pg8000"):
    STACKS_PG["py-" + _d] = ("stacks/python", ["venv/bin/python", "pg.py", "--driver", _d], False)
for _d in ("pgx", "pgx-stdlib", "lib-pq"):
    STACKS_PG["go-" + _d] = ("stacks/go", ["./runner", "--driver", _d], False)
for _d in ("pg", "pg-native", "postgres"):
    STACKS_PG["node-" + ("postgres-js" if _d == "postgres" else _d)] = ("stacks/node", ["/opt/node/bin/node", "pg.mjs", "--driver", _d], True)
for _d in ("postgres", "sqlx", "tokio-postgres"):
    STACKS_PG["rust-" + _d] = ("stacks/rust-pg", ["./target/release/runner", "--driver", _d], False)
# Tier 3 (SPEC-PG.md): asyncio drivers, R2DBC, Perl DBI, ODBC
for _d in ("asyncpg", "psycopg"):
    STACKS_PG["py-" + ("asyncpg" if _d == "asyncpg" else "psycopg-async")] = ("stacks/python", ["venv/bin/python", "pgaio.py", "--driver", _d], False)
STACKS_PG["java-r2dbc-postgresql"] = ("stacks/java", ["./run", "--r2dbc", "postgresql"], True)
STACKS_PG["perl-dbd-pg"] = ("stacks/perl", ["./run", "--driver", "pg"], False)
STACKS_PG["odbc-psqlodbc"] = ("stacks/odbc", ["./run", "--driver", "psqlodbc"], False)
# frameworks on PostgreSQL (same names as on MySQL; each on its PostgreSQL driver, see SPEC-PG.md)
for _f in ("sqlalchemy-core", "sqlalchemy-orm", "django-orm"):
    STACKS_PG["py-" + _f] = STACKS["py-" + _f]
for _f in ("hibernate", "jooq", "jdbctemplate"):
    STACKS_PG["java-" + _f] = STACKS["java-" + _f]
for _f in ("sqlx", "gorm"):
    STACKS_PG["go-" + _f] = STACKS["go-" + _f]
for _f in ("knex", "sequelize", "typeorm", "drizzle", "prisma"):
    STACKS_PG["node-" + _f] = STACKS["node-" + _f]
for _f in ("dbal", "doctrine-orm", "eloquent", "activerecord", "sequel"):
    _k = ("php-" if _f in ("dbal", "doctrine-orm", "eloquent") else "rb-") + _f
    STACKS_PG[_k] = STACKS[_k]
for _f in ("dapper", "efcore"):
    STACKS_PG["dotnet-" + _f] = ("stacks/dotnet-pg", ["./run", "--fw", _f], True)
for _f in ("diesel", "seaorm"):
    STACKS_PG["rust-" + _f] = ("stacks/rust-pg/fw", ["./target/release/fwrunner", "--fw", _f], False)


def stack_def(stack, server):
    return (STACKS_PG if SERVERS[server].get("kind") == "pg" else STACKS)[stack]


def supports(stack, server):
    return stack in (STACKS_PG if SERVERS[server].get("kind") == "pg" else STACKS)


def expected_checksum(exp, test, variant):
    v = variant.split("+")[0].split("@")[0]
    if test == "T2": return str(exp["T2"])
    if test == "T3": return str(exp["T3"])
    if test == "T4": return str(exp["T4_int" if v.startswith("int") else "T4_mix"])
    if test == "T5":
        cls, col = v.split("-", 1)
        col = "doc" if col == "doc-parse" else col
        return str(exp["T5"][f"{cls}-{col}"]["checksum"])
    if test == "T6": return f"{exp['T6']['rows']}:{exp['T6']['sum_a']}:{exp['T6']['sum_len_b']}"
    return None  # T0/T1: count only


def parse_perf(path):
    out = {}
    for line in open(path):
        f = line.strip().split(",")
        if len(f) < 3 or line.startswith("#"):
            continue
        val, name = f[0], f[2]
        if val in ("<not counted>", "<not supported>", ""):
            continue
        out[name] = float(val)
        if len(f) > 4 and f[4] and f[4] != "100.00":
            out[name + ":pct_running"] = float(f[4])
    return out


def run_one(server, stack, test, variant, config, rep, pid, exp, args, min_warmup=None):
    cwd, argv, jit = stack_def(stack, server)
    srv = SERVERS[server]
    base = variant.split("+")[0].split("@")[0]
    env = dict(os.environ, DB_HOST="127.0.0.1", DB_PORT=srv["port"], DB_SOCKET=srv["socket"], DB_USER="bench",
               DB_PASS="bench", DB_NAME="bench", DB_CA="/etc/dbbench/tls/ca.pem", DB_TLS="off",
               DATA_DIR=f"{ROOT}/data", MYSQLD_PID=str(pid))
    if "+tls" in variant:
        env["DB_TLS"] = "on"
    if srv.get("kind") == "pg":
        env.update(DB_KIND="pg", SRV_CPU_FILE=CGROUP.format(unit=srv["unit"]))
        env.pop("MYSQLD_PID")
    if "@trust" in variant:
        env.update(DB_USER="bench_trust", DB_PASS="")
    if "@ed25519" in variant:
        if server != "maria":
            return "n/a", "ed25519 auth is MariaDB-only"
        env["DB_USER"] = "bench_ed"
    warmup = (5 if jit else 2) if test != "T1" else (3 if jit else 1)
    iters = ITERS[test]
    if jit and test != "T0":
        env["ADAPTIVE_WARMUP"] = "1"   # runner warms up until stable (SPEC section 6)
        warmup, iters = min_warmup or args.min_warmup, iters + 2
    if args.iters:
        iters = args.iters   # more measured iterations for short, noisy cells (median of more samples)
    if args.quick:
        warmup, iters = 0, 1
        env.pop("ADAPTIVE_WARMUP", None)
    outdir = f"{args.results}/{server}/{stack}"
    os.makedirs(outdir, exist_ok=True)
    label = f"{test}-{variant}-{config}-{rep}".replace("/", "_")
    res, perfout = f"{outdir}/{label}.json", f"{outdir}/{label}.perf"
    evset = {"cA": "A", "cB": "B"}.get(str(rep))
    with tempfile.TemporaryDirectory() as td:
        ctl, ack = f"{td}/ctl", f"{td}/ack"
        os.mkfifo(ctl); os.mkfifo(ack)
        env.update(PERF_CTL=ctl, PERF_ACK=ack)
        # Timed runs carry no perf at all: counting hardware events adds cost to every context switch
        # (+26% on a TCP connect). Counters come from separate processes (evset A / B).
        # client memory cap (cgroup): a runaway client is killed, not the database server
        prefix = ["systemd-run", "--scope", "--quiet", "-p", f"MemoryMax={CLIENT_MEM}", "-p", "MemorySwapMax=0",
                  "taskset", "-c", CLIENT_CPU]
        if args.profile:
            # CPU profile of the measured iterations only (perf record gated by the runner's control fifo).
            # JIT runtimes write perf maps (/tmp/perf-<pid>.map) so their generated code has names.
            env.update(PROFILE_ENV)
            cg = "fp"
            if stack.startswith("rust-"):   # profile a frame-pointer build of the same code (build.sh: target-fp/)
                argv = [a.replace("target/release", "target-fp/release") for a in argv]
            prefix += ["perf", "record", "-q", "-F", str(args.profile_hz), "--call-graph", cg, "-o", perfout + ".data",
                       "-D", "-1", "--control", f"fifo:{ctl},{ack}", "--"]
        elif evset:
            prefix += ["perf", "stat", "-x", ",", "-o", perfout, "-D", "-1", "--control", f"fifo:{ctl},{ack}",
                       "-e", EVENTS[evset], "--"]
        if not args.profile and not evset:
            env.pop("PERF_CTL"); env.pop("PERF_ACK")
        cmd = (prefix
               + argv + ["--test", test, "--variant", base, "--config", config, "--server", server,
                         "--warmup", str(warmup), "--iters", str(iters), "--out", res])
        t0 = time.time()
        try:
            p = subprocess.run(cmd, cwd=f"{SRC}/{cwd}", env=env, capture_output=True, text=True, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            return "fail", f"timeout after {args.timeout} s"
    if p.returncode in (-9, 137) or "oom" in (p.stderr or "").lower():
        return "fail", f"client killed: exceeded the {CLIENT_MEM} memory cap"
    if p.returncode == 3:
        return "n/a", (p.stderr.strip().splitlines() or ["?"])[-1].removeprefix("n/a: ")
    if p.returncode != 0:
        msg = (p.stderr.strip().splitlines() or ["?"])[-1][:300]
        if "@ed25519" in variant:  # missing client support for MariaDB's ed25519 plugin is a capability, not a bug
            return "n/a", "no ed25519 client support: " + msg
        return "fail", msg
    d = json.load(open(res))
    # the negotiated TLS state must be the intended one (a driver may enable TLS on its own)
    want_tls = ("+tls" in variant) or (test == "T1" and base.startswith("tls"))
    got_tls = d.get("tls") not in (None, "", "none")
    if test != "T0" and want_tls != got_tls:
        return "fail", f"TLS state mismatch: wanted {'TLS' if want_tls else 'no TLS'}, got {d.get('tls')}"
    want = expected_checksum(exp, test, variant)
    bad = [it["checksum"] for it in d["iters"] if want is not None and it["checksum"] != want]
    d.update(variant=variant, rep=rep, event_set=evset, perf=parse_perf(perfout) if evset else None, min_warmup=warmup,
             stderr_bytes=len(p.stderr or ""),   # output during a run (warnings) costs CPU; flagged in validation
             elapsed_s=round(time.time() - t0, 2), checksum_ok=not bad, expected=want)
    json.dump(d, open(res, "w"))
    if evset:
        os.unlink(perfout)
    if args.profile and os.path.exists(perfout + ".data"):
        folded = res.replace(".json", ".folded")
        with open(folded, "w") as fo:
            ps = subprocess.Popen(["perf", "script", "-i", perfout + ".data"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            col = subprocess.Popen(["python3", f"{SRC}/orchestrator/collapse_perf.py"], stdin=ps.stdout, stdout=fo)   # keeps each frame's library
            ps.stdout.close()   # only the collapser reads the pipe (else perf blocks if it exits early)
            col.wait(); ps.wait()
        os.unlink(perfout + ".data")
    if bad:
        return "fail", f"checksum {bad[0]} != {want}"
    cpu = sorted(it["cpu_ns"] for it in d["iters"])[len(d["iters"]) // 2]
    return "ok", f"cpu/op {cpu / d['ops_per_iter'] / 1000:.3f} us  tls={d['tls']}"


# runtime switches that let perf name JIT-generated code (and keep frame pointers for the unwinder)
PROFILE_ENV = {
    "JAVA_TOOL_OPTIONS": "-XX:+PreserveFramePointer -XX:+UnlockDiagnosticVMOptions -XX:+DumpPerfMapAtExit",
    "NODE_OPTIONS": "--perf-basic-prof --interpreted-frames-native-stack",
    "PYTHONPERFSUPPORT": "1",
    "DOTNET_PerfMapEnabled": "1",
    "DOTNET_EnableWriteXorExecute": "0",   # W^X double-maps JIT code through a memfd, which hides it from the perf map
    "RUBYOPT": "--yjit-perf",
}


def trending(server, stack, test, variant, config, rep, args):
    label = f"{test}-{variant}-{config}-{rep}".replace("/", "_")
    d = json.load(open(f"{args.results}/{server}/{stack}/{label}.json"))
    it = [i["cpu_ns"] for i in d["iters"]]
    return len(it) >= 4 and it[0] > 1.10 * sorted(it[-3:])[1]


def server_pid(server):
    unit = SERVERS[server].get("unit") or ("mysql" if server == "ps" else "mariadb-bench")
    return subprocess.run(["systemctl", "show", "-p", "MainPID", "--value", unit], capture_output=True, text=True).stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stacks", required=True)
    ap.add_argument("--servers", default="ps,maria")
    ap.add_argument("--tests", default="T0,T1,T2,T3,T4,T5,T6")
    ap.add_argument("--configs", default="default,tuned")
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--iters", type=int, default=None, help="measured iterations per process (default: per test)")
    ap.add_argument("--variants", default=".*")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--quick", action="store_true", help="smoke test: 1 process, 1 iteration, no warm-up")
    ap.add_argument("--results", default=RESULTS)
    ap.add_argument("--no-counters", action="store_true", help="skip the two hardware-counter processes per cell")
    ap.add_argument("--profile", action="store_true", help="CPU profile (perf record) of the measured iterations instead of timing")
    ap.add_argument("--profile-hz", type=int, default=2999)
    ap.add_argument("--min-warmup", type=int, default=3, help="JIT runtimes: minimum warm-up iterations before the stability test")
    args = ap.parse_args()
    if args.quick:
        args.repeats, args.results = 1, f"{ROOT}/results-smoke"
    if args.profile:   # one profiled process per cell, no counter processes, separate results
        args.repeats, args.no_counters = 1, True
        if args.results == RESULTS:
            args.results = f"{ROOT}/results-prof"
    subprocess.run(["/root/03-runtime-cpu.sh"], capture_output=True)
    log = open(f"{ROOT}/run.log", "a")
    for server in args.servers.split(","):
        pid = subprocess.run(["/root/dbctl.sh", "start", server], capture_output=True, text=True, check=True).stdout.split()[-1]
        exp = json.load(open(f"{ROOT}/data/expected-{server}.json"))
        for stack in args.stacks.split(","):
            if not supports(stack, server):
                continue
            for test in args.tests.split(","):
                for variant in variants(server, test):
                    if not re.search(args.variants, variant):
                        continue
                    for config in args.configs.split(","):
                        for ext in ("na", "fail"):  # drop status left by an earlier run of this cell
                            stale = f"{args.results}/{server}/{stack}/{test}-{variant}-{config}.{ext}"
                            if os.path.exists(stale):
                                os.unlink(stale)
                        reps = list(range(args.repeats if test != "T0" else min(3, args.repeats)))
                        if not args.quick and not args.no_counters:
                            reps += ["cA", "cB"]   # hardware-counter processes (not used for timing)
                        for rep in reps:
                            status, msg = run_one(server, stack, test, variant, config, rep, pid, exp, args)
                            # steady-state check (JIT runtimes): a process whose measured iterations still get faster
                            # (first > 1.10 x median of the last three) stopped warming up on a plateau; rerun it with
                            # twice the minimum warm-up, up to the 40-iteration cap. See SPEC.md section 6.
                            mw, retries = args.min_warmup, 0
                            while (status == "ok" and not args.profile and stack_def(stack, server)[2] and test != "T0" and not args.quick
                                   and str(rep) not in ("cA", "cB") and mw < 40 and trending(server, stack, test, variant, config, rep, args)):
                                mw, retries = min(40, mw * 2 if mw >= 5 else 10), retries + 1
                                status, msg = run_one(server, stack, test, variant, config, rep, pid, exp, args, min_warmup=mw)
                                msg += f"  (rerun: min warm-up {mw})"
                            now = server_pid(server)
                            if now != pid:   # the server died (e.g. OOM) and systemd restarted it: re-prime, flag the cell
                                status, msg = "fail", f"database server restarted during this run ({msg})"
                                pid = subprocess.run(["/root/dbctl.sh", "start", server], capture_output=True, text=True).stdout.split()[-1]
                            line = f"{time.strftime('%H:%M:%S')} {server:5} {stack:18} {test} {variant:20} {config:7} r{rep} {status:4} {msg}"
                            print(line, flush=True); log.write(line + "\n"); log.flush()
                            if status != "ok":
                                d = f"{args.results}/{server}/{stack}"
                                os.makedirs(d, exist_ok=True)
                                json.dump({"stack": stack, "test": test, "variant": variant, "config": config,
                                           "server": server, "status": status, "reason": msg},
                                          open(f"{d}/{test}-{variant}-{config}.{status.replace('/', '')}", "w"))
                                break  # n/a or failure: no point repeating


if __name__ == "__main__":
    main()
