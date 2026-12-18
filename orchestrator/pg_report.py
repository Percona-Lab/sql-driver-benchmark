# PostgreSQL reports (SPEC-PG.md). Executed by build_reports.py, which provides cpu(), mb(), fmt(), rows, mem, tables(),
# tuned_section(), DISCLOSURE, SUM. Writes reports/pg-drivers.md, pg-frameworks.md and mysql-vs-pg.md.
# Numbers in the prose are looked up from the data (summaries and results/pg-profile-stats.json).
import importlib.util as _ilu, statistics as _st
_spec = _ilu.spec_from_file_location("fwtax", "orchestrator/fwtax.py"); fwtax = _ilu.module_from_spec(_spec); _spec.loader.exec_module(fwtax)
_rows_all = fwtax.load(SUM)
PGP = json.load(open("results/pg-profile-stats.json"))

PG_DRV = ("c-libpq,cpp-libpqxx,go-pgx,go-pgx-stdlib,go-lib-pq,java-pgjdbc,rust-postgres,rust-sqlx,dotnet-npgsql,"
          "node-pg,node-pg-native,node-postgres-js,php-pgsql,php-pdo-pgsql,rb-pg,py-psycopg2,py-psycopg,py-psycopg-pure,py-pg8000")
PG_T3 = "py-asyncpg,py-psycopg-async,rust-tokio-postgres,java-r2dbc-postgresql,perl-dbd-pg,odbc-psqlodbc"
FW = ",".join(fwtax.BASE_PG)


def p(stack, test, variant, config="default", server="pg18"):
    return cpu(stack, test, variant, server=server, config=config)


def srv(stack, test, variant, server="pg18", config="default"):
    r = rows[(server, stack, test, variant, config)]
    return fmt((r.get("srv_ns_op") or 0) / DIV[test])


def wall(stack, test, variant, server="pg18", config="default"):
    return fmt(rows[(server, stack, test, variant, config)]["wall_ns_op"] / DIV[test])


def xr(a, b, test, variant, sa="pg18", sb="pg18", ca="default", cb="default", va=None):
    """ratio a/b of client CPU, e.g. '3.0×'"""
    x, y = rows.get((sa, a, test, va or variant, ca)), rows.get((sb, b, test, variant, cb))
    return f"{x['cpu_ns_op'] / y['cpu_ns_op']:.1f}×" if x and y else "n/a"


# PG 19 / PG 18 over every cell measured on both
_r = [rows[("pg19",) + k[1:]]["cpu_ns_op"] / v["cpu_ns_op"] for k, v in rows.items() if k[0] == "pg18" and ("pg19",) + k[1:] in rows]
_r.sort()
PG19_MED, PG19_P10, PG19_P90, PG19_N = f"{_st.median(_r):.3f}", f"{_r[len(_r) // 10]:.2f}", f"{_r[9 * len(_r) // 10]:.2f}", len(_r)

HEAD = """| | |
|---|---|
| Servers | Percona Distribution for PostgreSQL 18.7.1 (`pg18`) and 19.0.1 (`pg19`), one at a time, same host and CPU pinning as the MySQL servers |
| Client library | libpq 19.0.1 for every libpq-based stack |
| Config | `shared_buffers=16GB`, `synchronous_commit=off`, `wal_level=minimal` (the MySQL settings' counterparts); SCRAM-SHA-256 (4,096 iterations, the default); same TLS certificate as MySQL |
| Run | 2026-12-04 → 2026-12-13 (timed runs, memory pass), profiling pass 2026-12-14 on PG 18 |
| Method | [SPEC.md](../SPEC.md) and the PostgreSQL differences in [SPEC-PG.md](../SPEC-PG.md) |

OS packages: Ubuntu's unattended upgrades applied patch releases during the run (glibc 2.43 on Dec 9, PHP 8.5.4 on
Dec 10, .NET runtime 10.0.15 → 10.0.16 on Dec 11) and restarted PostgreSQL once (Dec 9; the 7 cells it interrupted
were rerun). PostgreSQL and libpq did not change; automatic upgrades were then disabled on the host.
"""

COMMON_PG = COMMON.replace("**Percona / MariaDB**", "**PG 18 / PG 19**")

# ====================================================================================================== drivers
pg1 = f"""# PostgreSQL drivers — client CPU and memory

{DISCLOSURE}
The MySQL/MariaDB benchmark repeated for PostgreSQL: the same host, tests, touch rules and steady-state method, 19 drivers
in nine languages plus six Tier 3 drivers (asyncio, async Rust, R2DBC, Perl DBI, ODBC). Frameworks on PostgreSQL:
[pg-frameworks.md](pg-frameworks.md); MySQL compared with PostgreSQL: [mysql-vs-pg.md](mysql-vs-pg.md); where the CPU
goes: [pg-profiles.md](pg-profiles.md); anomalies checked: [validation](validation.md#postgresql).

{HEAD}
{COMMON_PG}
**PG 18 or PG 19 makes no difference to client CPU.** Across the {PG19_N} cells measured on both, PG 19 ÷ PG 18 has a
median of {PG19_MED} (80% of cells between {PG19_P10} and {PG19_P90}). The prose quotes PG 18; the tables show both. The
exceptions are drivers whose CPU follows the server's speed (Npgsql, below): PG 19 sends `bytea` values with about a
third of PG 18's server CPU ({srv('go-pgx','T5','100k-doc_bin','pg18')} → {srv('go-pgx','T5','100k-doc_bin','pg19')} ns/KB of
server CPU for 100 KB values read in binary format).

## Key findings

**1. Connecting is dominated by the SCRAM login, and libpq's SCRAM is slow.**
- A plain TCP connect costs {p('c-libpq','T1','tcp')} µs of client CPU with libpq, {p('c-libpq','T1','tcp@trust')} µs with trust
  authentication. Every libpq-based driver pays the same (psycopg2 {p('py-psycopg2','T1','tcp')}, pgsql {p('php-pgsql','T1','tcp')},
  pg gem {p('rb-pg','T1','tcp')} µs). The SCRAM-SHA-256 client derives the key with 4,096 HMAC-SHA-256 rounds (PBKDF2) on every
  connect; the server stores the derived keys and does not repeat it.
- **libpq re-initializes HMAC in every round:** {PGP['libpq_hmac_init']}% of its connect CPU is `pg_hmac_init` → `HMAC_Init_ex`,
  {PGP['libpq_evp_fetch']}% is OpenSSL 3 looking up the SHA-256 implementation by name (`EVP_MD_fetch`: name hashing and
  read locks) each time, and only {PGP['libpq_sha256']}% is computing SHA-256. Drivers that keep the HMAC state pay a third:
  pgx {p('go-pgx','T1','tcp')}, lib/pq {p('go-lib-pq','T1','tcp')}, sqlx {p('rust-sqlx','T1','tcp')}, pg8000
  {p('py-pg8000','T1','tcp')} µs (pg8000 calls OpenSSL's PBKDF2 once). Fetching the digest once, or setting the HMAC key
  once per connect, would cut libpq's connect CPU by most of this. **postgres.js skips the work on repeated connects:** it
  caches the derived key per password, salt and iteration count (the server sends the same salt for a user every time),
  so its SCRAM connect costs {p('node-postgres-js','T1','tcp')} µs, about the same as with trust
  ({p('node-postgres-js','T1','tcp@trust')} µs). Any driver could do the same.
- The server side of a connect is a new backend process: {srv('c-libpq','T1','tcp')} µs of server CPU with SCRAM and
  {srv('c-libpq','T1','tcp@trust')} µs with trust, against {srv('c-libmysqlclient','T1','tcp','ps')} µs for a Percona Server connect.
  Wall time per libpq connect: {wall('c-libpq','T1','tcp')} µs with SCRAM, {wall('c-libpq','T1','tcp@trust')} µs with trust.
- TLS adds about {fmt(float(p('c-libpq','T1','tls').replace(',','')) - float(p('c-libpq','T1','tcp').replace(',','')))} µs to libpq
  ({p('c-libpq','T1','tls')} µs; verified {p('c-libpq','T1','tls-verify')}). Direct TLS negotiation (PostgreSQL 17+) saves a round
  trip, not CPU: {p('c-libpq','T1','tls-direct')} µs.

**2. Point selects: libpq is cheapest; protocol choices decide the rest.**
- libpq {p('c-libpq','T2','param')} µs (unnamed statement), {p('c-libpq','T2','prepared')} µs prepared; pgsql
  {p('php-pgsql','T2','param')}, PDO_pgsql {p('php-pdo-pgsql','T2','param')}, libpqxx {p('cpp-libpqxx','T2','param')},
  pgjdbc {p('java-pgjdbc','T2','param')} µs.
- **The Rust `postgres` crate** sends Parse and Describe and waits for the answer before every unprepared query:
  {p('rust-postgres','T2','param')} µs, against {p('rust-postgres','T2','prepared')} µs with a prepared statement.
- **pgx prepares every distinct SQL text** (its default statement cache): a query with the id in the text costs
  {p('go-pgx','T2','literal')} µs, with a bound parameter {p('go-pgx','T2','param')} µs.
- pg8000 {p('py-pg8000','T2','param')} µs (it prepares and caches every statement in pure Python); psycopg 3
  {p('py-psycopg','T2','param')}, psycopg2 {p('py-psycopg2','T2','param')} µs.

**3. Npgsql burns CPU while it waits for the server.** Its synchronous API runs on .NET's asynchronous socket engine: a
completed receive goes from the socket thread to a thread-pool worker and back to the caller, and the waiting threads
spin before they sleep. A point select costs {p('dotnet-npgsql','T2','param')} µs (MySqlConnector on MySQL:
{p('dotnet-mysqlconnector','T2','param',server='ps')} µs) with client CPU equal to wall time; {PGP['npgsql_t2_tp_worker']}% of the
samples are on the thread-pool worker, {PGP['npgsql_t2_sched_yield']}% in `sched_yield`. The CPU it uses therefore grows with
server latency: reading 100 KB `bytea` values costs {p('dotnet-npgsql','T5','100k-doc_bin')} ns/KB against PG 18 and
{p('dotnet-npgsql','T5','100k-doc_bin',server='pg19')} against the faster PG 19.

**4. Rows: libpq and pgjdbc are the cheapest; streaming one row at a time is expensive.**
- 1M rows buffered: libpq {p('c-libpq','T3','text-buffered')} ns/row text, {p('c-libpq','T3','binary-buffered')} binary; pgjdbc
  {p('java-pgjdbc','T3','text-buffered')}; pgx {p('go-pgx','T3','binary-streamed')} (it always streams); psycopg2
  {p('py-psycopg2','T3','text-buffered')}; node-postgres {p('node-pg','T3','text-buffered')}.
- libpq's single-row mode makes a result object per row: {p('c-libpq','T3','text-streamed')} ns/row; chunked mode
  (PostgreSQL 17 libpq, 1,000 rows per result) {p('c-libpq','T3','text-streamed',config='tuned')}. psycopg 3's `stream()`
  uses single-row mode by default ({p('py-psycopg','T3','text-streamed')} ns/row); with `size=1000` it uses chunks
  ({p('py-psycopg','T3','text-streamed',config='tuned')}).
- Wide rows (100 mixed columns): libpq {p('c-libpq','T4','mix-text')} ns/cell, pgx {p('go-pgx','T4','mix-binary')} (binary),
  Rust `postgres` {p('rust-postgres','T4','mix-binary')}, pgjdbc {p('java-pgjdbc','T4','mix-text')}.

**5. `bytea` in text format costs 4–5× binary.** In text format the server sends `bytea` hex-encoded and the client
decodes it: libpq {p('c-libpq','T5','10k-doc_bin')} ns/KB (PQunescapeBytea is {PGP['libpq_unescape_bytea']}% of the profile for 100 KB
values) against {p('c-libpq','T5','10k-doc_bin',config='tuned')} in binary format. Drivers that read text by default pay it:
PDO_pgsql {p('php-pdo-pgsql','T5','10k-doc_bin')}, pg gem {p('rb-pg','T5','10k-doc_bin')}, pgjdbc with a plain Statement
{p('java-pgjdbc','T5','10k-doc_bin')}, lib/pq {p('go-lib-pq','T5','10k-doc_bin')}; binary-format drivers do not: pgx
{p('go-pgx','T5','10k-doc_bin')}, Rust `postgres` {p('rust-postgres','T5','10k-doc_bin')}, sqlx {p('rust-sqlx','T5','10k-doc_bin')} ns/KB.
`jsonb` text is 10% larger than the stored document (the server adds spaces) and costs libpq
{p('c-libpq','T5','10k-doc')} ns/KB.

**6. Bulk insert: COPY is the cheapest path.** Per 1,000 rows: libpq COPY {p('c-libpq','T6','copy')} µs, one multi-row INSERT
with bound parameters {p('c-libpq','T6','multiparam')}, app-built SQL text {p('c-libpq','T6','sqltext')}, pipeline mode (1,000
single-row INSERTs per sync) {p('c-libpq','T6','batch')}. pgjdbc: COPY {p('java-pgjdbc','T6','copy')}, batch
{p('java-pgjdbc','T6','batch')} µs (with `reWriteBatchedInserts` {p('java-pgjdbc','T6','batch',config='tuned')}).

**7. Tier 3.** asyncpg point select {p('py-asyncpg','T2','param')} µs, rows {p('py-asyncpg','T3','binary-buffered')} ns/row
(binary); psycopg async {p('py-psycopg-async','T2','param')} µs; tokio-postgres {p('rust-tokio-postgres','T2','prepared')} µs
prepared; r2dbc-postgresql {p('java-r2dbc-postgresql','T2','param')} µs; DBD::Pg {p('perl-dbd-pg','T2','param')} µs;
psqlODBC {p('odbc-psqlodbc','T2','param')} µs.

**Driver quirks found while building the runners** (each is a note under the tables): TypeORM switches to node-postgres's
native client whenever `pg-native` is installed, and that client ignores `ssl: false` and negotiates TLS; Ubuntu's libpqxx
7.10.0 package double-frees at process exit (we built 8.0.2); the precompiled `pg` gem bundles its own libpq 18 (we built
it against libpq 19); direct TLS needs the `postgresql` ALPN protocol, which the Rust `postgres` crate and asyncpg do not
set on their own; node-postgres, postgres.js, sqlx, pg8000 and lib/pq have no direct TLS negotiation.

""" + tuned_section(PG_DRV + "," + PG_T3) + """## Tables

Superscript numbers mark results with a note; the notes follow each table.
""" + tables(PG_DRV + "," + PG_T3, servers="pg18,pg19")
open("reports/pg-drivers.md", "w").write(pg1)

# ====================================================================================================== frameworks
_tax = fwtax.compute(_rows_all, "pg18")


def ptax(fw, test, variant=None, config="default"):
    r = next((r for r in _tax if r["framework"] == fw and r["test"] == test and r["config"] == config
              and (variant is None or r["variant"] == variant) and (variant or test != "T3" or "buffered" in r["variant"])), None)
    return f"{r['ratio']:.1f}×" if r and r["ratio"] else "n/a"


def pg_tax_tables():
    out = []
    for test, variants in fwtax.HEAD:
        sub = [r for r in _tax if r["test"] == test and r["variant"] in variants]
        if not sub:
            continue
        label = {"T2": "Point select (parameterized)", "T3": "1M rows, " + ("buffered" if "buffered" in variants[0] else "streamed"),
                 "T4": "10,000 × 100 mixed-type columns", "T5": "1,000 × 10 KB bytea", "T6": "Bulk insert, 1M rows"}[test]
        out.append(f"\n### {label} — {fwtax.UNIT[test]}, PG 18\n")
        out.append("| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |\n|---|---:|---:|---|---:|---:|")
        for fw in fwtax.BASE_PG:
            d = next((r for r in sub if r["framework"] == fw and r["config"] == "default"), None)
            t = next((r for r in sub if r["framework"] == fw and r["config"] == "tuned"), None)
            if not d and not t:
                continue
            ref = d or t
            f = lambda v: "–" if v is None else (f"{v:,.0f}" if v >= 100 else f"{v:.3g}")
            x = lambda r: "–" if not r or r["ratio"] is None else f"{r['ratio']:.1f}×"
            out.append(f"| {fw} ({ref['variant']}) | {f(d['fw']) if d else '–'} | {f(t['fw']) if t else '–'} | "
                       f"{fwtax.BASE_PG[fw]} ({ref['base_variant'] or '–'}) {f(ref['base'])} | {x(d)} | {x(t)} |")
    return "\n".join(out) + "\n"


pg2 = f"""# PostgreSQL frameworks — client CPU and memory

{DISCLOSURE}
The 22 frameworks of the [MySQL framework report](phase3.md), on PostgreSQL, with the same code paths and configurations
(default = the framework's usual idiom, tuned = its own lighter API, listed below). Each runs on a PostgreSQL driver
measured in [pg-drivers.md](pg-drivers.md), which is its baseline for the framework tax:

| frameworks | PostgreSQL driver underneath |
|---|---|
| SQLAlchemy 2.1 Core/ORM, Django 6.1 ORM | psycopg 3 (C implementation) |
| JdbcTemplate, jOOQ, Hibernate | pgjdbc |
| sqlx, GORM (Go) | pgx through `database/sql` (what gorm.io/driver/postgres uses) |
| Knex, Drizzle, TypeORM, Sequelize, Prisma | node-postgres (Prisma through `@prisma/adapter-pg`) |
| Dapper, EF Core 10 | Npgsql 10.0.4 |
| Doctrine DBAL/ORM, Eloquent | PDO_pgsql |
| Sequel, ActiveRecord | pg gem |
| Diesel (postgres backend), SeaORM | libpq, sqlx |

{HEAD}
{COMMON_PG}
## Key findings (PG 18)

- **Thin layers stay thin:** JdbcTemplate {ptax('java-jdbctemplate','T2')} and Hibernate {ptax('java-hibernate','T2')} of pgjdbc
  per point select, go-sqlx {ptax('go-sqlx','T2')}, Diesel {ptax('rust-diesel','T2')}, Dapper {ptax('dotnet-dapper','T2')},
  Sequel {ptax('rb-sequel','T2')}.
- **Python and Node.js ORMs cost the most per query:** Django {p('py-django-orm','T2','param')} µs and SQLAlchemy ORM
  {p('py-sqlalchemy-orm','T2','param')} µs against psycopg {p('py-psycopg','T2','param')} µs; Prisma {p('node-prisma','T2','param')}
  and Sequelize {p('node-sequelize','T2','param')} µs against node-postgres {p('node-pg','T2','param')} µs; Eloquent
  {p('php-eloquent','T2','param')} µs against PDO_pgsql {p('php-pdo-pgsql','T2','param')} µs.
- **Entities over 1M rows**, ns/row: Eloquent {p('php-eloquent','T3','text-buffered')}, Doctrine ORM
  {p('php-doctrine-orm','T3','text-buffered')}, SQLAlchemy ORM {p('py-sqlalchemy-orm','T3','text-buffered')}, Django
  {p('py-django-orm','T3','text-buffered')}, Sequelize {p('node-sequelize','T3','text-buffered')}, Hibernate
  {p('java-hibernate','T3','text-buffered')}, EF Core {p('dotnet-efcore','T3','binary-buffered')}; drivers underneath:
  PDO_pgsql {p('php-pdo-pgsql','T3','text-buffered')}, psycopg {p('py-psycopg','T3','text-buffered')}, node-postgres
  {p('node-pg','T3','text-buffered')}, pgjdbc {p('java-pgjdbc','T3','text-buffered')}.
- **Bulk insert through the ORM idiom:** Prisma `createMany` {p('node-prisma','T6','batch')} µs, Hibernate `persist`
  {p('java-hibernate','T6','batch')} µs, Dapper (one execute per row) {p('dotnet-dapper','T6','batch')} µs per 1,000 rows, against
  {p('node-pg','T6','multiparam')}, {p('java-pgjdbc','T6','multiparam')} and {p('dotnet-npgsql','T6','multiparam')} µs for the
  driver's single 1,000-row INSERT.
- **Framework cheaper than its driver** — each case explained in [validation](validation.md#postgresql): the Java frameworks
  read `bytea` through prepared statements, which switch to binary transfer ({ptax('java-hibernate','T5')} of pgjdbc's
  plain-Statement read, which decodes hex); Diesel reads binary (libpq default: text); SQLAlchemy streams through a
  server-side cursor in chunks ({ptax('py-sqlalchemy-core','T3','text-streamed')} of psycopg's single-row `stream()`); the PHP
  frameworks' tuned reads use PDO's `fetchAll` in C; Ruby `pluck`/`select_map` read whole columns in C; and Npgsql's
  CPU follows the server's timing (above), which makes its baseline unsteady.

## Framework tax tables
{pg_tax_tables()}
""" + tuned_section(FW) + """## Tables

""" + tables(FW, servers="pg18,pg19")
open("reports/pg-frameworks.md", "w").write(pg2)

# ====================================================================================================== MySQL vs PostgreSQL
PAIRS = [("C client library", "c-libmysqlclient", "c-libpq"), ("C++", "cpp-mysql-connector", "cpp-libpqxx"),
         ("JDBC", "java-connector-j", "java-pgjdbc"), ("Go, database/sql", "go-sql-driver", "go-pgx-stdlib"),
         ("Go, native API", "go-mysql", "go-pgx"), ("Python, C-based", "py-mysqlclient", "py-psycopg2"),
         ("Python, pure", "py-pymysql", "py-pg8000"), ("Node.js, pure JS", "node-mysql2", "node-pg"),
         ("PHP, native ext", "php-mysqli", "php-pgsql"), ("PHP, PDO", "php-pdo-mysql", "php-pdo-pgsql"),
         ("Ruby", "rb-mysql2", "rb-pg"), (".NET", "dotnet-mysqlconnector", "dotnet-npgsql"),
         ("Rust, sync", "rust-mysql", "rust-postgres"), ("Rust, sqlx (same library)", "rust-sqlx", "rust-sqlx"),
         ("Python asyncio", "py-asyncmy", "py-asyncpg"), ("Rust async", "rust-mysql-async", "rust-tokio-postgres"),
         ("R2DBC", "java-r2dbc-mysql", "java-r2dbc-postgresql"), ("Perl DBI", "perl-dbd-mysql", "perl-dbd-pg"),
         ("ODBC", "odbc-mysql", "odbc-psqlodbc")]
CELLS = [("T1", ["tcp"], "connect, µs"), ("T1", ["tls-verify"], "verified TLS connect, µs"), ("T2", ["param", "prepared", "literal"], "point select, µs"),
         ("T3", ["text-buffered", "binary-buffered", "text-streamed", "binary-streamed"], "1M rows, ns/row"),
         ("T4", ["mix-text", "mix-binary"], "wide rows, ns/cell"), ("T5", ["10k-doc"], "10 KB JSON, ns/KB"),
         ("T6", ["multiparam"], "bulk insert, µs/1,000 rows")]


def best(server, stack, test, vs, config="default"):
    for v in vs:
        r = rows.get((server, stack, test, v, config))
        if r:
            return r, v
    return None, None


def pair_table(sm="ps", sp="pg18"):
    out = ["| kind | MySQL driver / PostgreSQL driver | " + " | ".join(c[2] for c in CELLS) + " |", "|---|---|" + "---:|" * len(CELLS)]
    for kind, a, b in PAIRS:
        cells = []
        for t, vs, _ in CELLS:
            x, vx = best(sm, a, t, vs); y, vy = best(sp, b, t, vs)
            cells.append("–" if not (x and y) else f"{fmt(x['cpu_ns_op'] / DIV[t])} / {fmt(y['cpu_ns_op'] / DIV[t])}"
                         + ("" if vx == vy else f" ({vx} / {vy})"))
        out.append(f"| {kind} | {a} / {b} | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def fw_table(sm="ps", sp="pg18"):
    cells = [("T2", ["param"], "point select, µs"), ("T3", ["text-buffered", "binary-buffered"], "1M rows, ns/row"),
             ("T4", ["mix-text", "mix-binary"], "wide rows, ns/cell"), ("T6", ["batch"], "bulk insert, µs/1,000 rows")]
    out = ["| framework | " + " | ".join(c[2] + " (MySQL / PG)" for c in cells) + " |", "|---|" + "---:|" * len(cells)]
    for fw in fwtax.BASE_PG:
        row = []
        for t, vs, _ in cells:
            x, _ = best(sm, fw, t, vs); y, _ = best(sp, fw, t, vs)
            row.append("–" if not (x and y) else f"{fmt(x['cpu_ns_op'] / DIV[t])} / {fmt(y['cpu_ns_op'] / DIV[t])}")
        out.append(f"| {fw} | " + " | ".join(row) + " |")
    return "\n".join(out) + "\n"


def server_table():
    cells = [("T1", "tcp", "connect"), ("T1", "tls", "TLS connect"), ("T2", "prepared", "point select (prepared)"),
             ("T3", "text-buffered", "1M rows (per row)"), ("T5", "10k-doc", "10 KB JSON (per KB)"),
             ("T5", "10k-doc_bin", "10 KB blob (per KB)"), ("T6", "multiparam", "bulk insert (per 1,000 rows)")]
    out = ["| work | unit | client: libmysqlclient → Percona | client: libpq → PG 18 | server: Percona | server: PG 18 | server: PG 19 |",
           "|---|---|---:|---:|---:|---:|---:|"]
    for t, v, label in cells:
        unit = {"T1": "µs", "T2": "µs", "T3": "ns", "T5": "ns", "T6": "µs"}[t]
        out.append(f"| {label} | {unit} | {cpu('c-libmysqlclient', t, v)} | {p('c-libpq', t, v)} | {srv('c-libmysqlclient', t, v, 'ps')} | "
                   f"{srv('c-libpq', t, v)} | {srv('c-libpq', t, v, 'pg19')} |")
    return "\n".join(out) + "\n"


def pair_ratios(test, variant):
    out = []
    for _, a, b in PAIRS:
        x, y = rows.get(("ps", a, test, variant, "default")), rows.get(("pg18", b, test, variant, "default"))
        if x and y:
            out.append(y["cpu_ns_op"] / x["cpu_ns_op"])
    return sorted(out)


_c = pair_ratios("T1", "tcp"); CONN_RANGE, CONN_MED = f"{_c[0]:.0f}–{_c[-1]:.0f}×", f"{_st.median(_c):.0f}×"
_q = pair_ratios("T2", "prepared"); PREP_RANGE, PREP_MED = f"{_q[0]:.2f}–{_q[-1]:.1f}×", f"{_st.median(_q):.2f}×"
_q2 = pair_ratios("T2", "param"); PARAM_CHEAPER = sum(1 for x in _q2 if x < 1); PARAM_N = len(_q2)


pg3 = f"""# MySQL compared with PostgreSQL — the same kind of driver, the same frameworks

{DISCLOSURE}
Client CPU of comparable drivers and of the same frameworks against **Percona Server for MySQL 9.7** and **PostgreSQL 18**
(Percona Distribution), on the same host, with the same data, tests and method ([SPEC.md](../SPEC.md),
[SPEC-PG.md](../SPEC-PG.md)). MariaDB 12.3 and PostgreSQL 19 give the same picture (see the per-database reports:
[MySQL drivers](phase1.md), [frameworks](phase3.md), [PostgreSQL drivers](pg-drivers.md), [PostgreSQL frameworks](pg-frameworks.md)).

"Comparable" pairs drivers of the same kind in each language (the C client library with the C client library, JDBC with
JDBC, the pure-JavaScript driver with the pure-JavaScript driver); sqlx and the frameworks are the same library on both
databases. Where a pair's drivers read different result formats, the variant each one used is named in the cell.

## Key findings

- **Connecting costs {CONN_RANGE} more client CPU on PostgreSQL (median {CONN_MED} over the pairs below)**, because of the SCRAM-SHA-256 login (PBKDF2 on the client)
  and libpq's slow implementation of it: libmysqlclient {cpu('c-libmysqlclient','T1','tcp')} µs (caching_sha2_password fast
  path) vs libpq {p('c-libpq','T1','tcp')} µs; JDBC {cpu('java-connector-j','T1','tcp')} vs {p('java-pgjdbc','T1','tcp')} µs. The server
  side differs as much: a PostgreSQL connection starts a backend process ({srv('c-libpq','T1','tcp')} µs of server CPU), a MySQL
  connection a thread ({srv('c-libmysqlclient','T1','tcp','ps')} µs). With TLS the gap narrows, since the TLS handshake costs both
  ({cpu('c-libmysqlclient','T1','tls-verify')} vs {p('c-libpq','T1','tls-verify')} µs verified). Connection pooling matters more on
  PostgreSQL.
- **Point selects cost about the same:** prepared statements PostgreSQL ÷ MySQL {PREP_RANGE} across the pairs (median
  {PREP_MED}); the C libraries {cpu('c-libmysqlclient','T2','prepared')} vs {p('c-libpq','T2','prepared')} µs. With each driver's
  default parameter API, {PARAM_CHEAPER} of {PARAM_N} PostgreSQL drivers are cheaper than their MySQL counterpart (several MySQL
  drivers prepare and close a statement per query, or interpolate on the client). The expensive outliers come from driver
  design: Npgsql's synchronous API and the Rust `postgres` crate's extra round trip ([pg-drivers.md](pg-drivers.md)).
- **Reading many rows is often cheaper on PostgreSQL:** libpq {p('c-libpq','T3','text-buffered')} vs libmysqlclient
  {cpu('c-libmysqlclient','T3','text-buffered')} ns/row; pgjdbc {p('java-pgjdbc','T3','text-buffered')} vs Connector/J
  {cpu('java-connector-j','T3','text-buffered')}; psycopg2 {p('py-psycopg2','T3','text-buffered')} vs mysqlclient
  {cpu('py-mysqlclient','T3','text-buffered')}. Wide rows go the other way for the C libraries ({cpu('c-libmysqlclient','T4','mix-text')}
  vs {p('c-libpq','T4','mix-text')} ns/cell).
- **Documents cost more on PostgreSQL:** both servers convert their binary JSON to text on every read, and PostgreSQL's
  `jsonb` text is 10% larger than the stored document; client CPU for 10 KB JSON: libmysqlclient
  {cpu('c-libmysqlclient','T5','10k-doc')} vs libpq {p('c-libpq','T5','10k-doc')} ns/KB; libpq's extra cost is kernel work (it polls before each receive, maps and unmaps
  memory for each result and takes more page faults; the PostgreSQL server is also slower to produce the text,
  {srv('c-libpq','T5','10k-doc')} vs {srv('c-libmysqlclient','T5','10k-doc','ps')} ns/KB of server CPU, so libpq waits more). Binary columns are much more expensive in
  PostgreSQL's text format (hex `bytea`: libpq {p('c-libpq','T5','10k-doc_bin')} vs libmysqlclient {cpu('c-libmysqlclient','T5','10k-doc_bin')}
  ns/KB) and similar in binary format ({p('c-libpq','T5','10k-doc_bin',config='tuned')}).
- **Bulk insert:** PostgreSQL's COPY is the cheapest way to load rows in this benchmark on either database (libpq
  {p('c-libpq','T6','copy')} µs per 1,000 rows; MySQL's LOAD DATA was not measured). Multi-row INSERTs with bound parameters cost
  libpq {p('c-libpq','T6','multiparam')} vs libmysqlclient {cpu('c-libmysqlclient','T6','multiparam')} µs.
- **The same framework on both:** framework overhead follows the framework, not the database (tables below): Hibernate,
  Eloquent, Doctrine ORM and Prisma are expensive on both; Dapper, JdbcTemplate, sqlx and Diesel are thin on both.

## Client and server CPU per operation, C client libraries

Server CPU is the database's CPU per operation over the same measured iterations (MySQL: the server process; PostgreSQL:
all backend processes of the service, since each connection has its own). It is measured in 10 ms clock ticks, so small
values are approximate.

{server_table()}
## Comparable drivers (Percona / PG 18), client CPU

{pair_table()}
## The same frameworks (Percona / PG 18), client CPU, default configuration

{fw_table()}
"""
open("reports/mysql-vs-pg.md", "w").write(pg3)
print("wrote reports/pg-drivers.md", len(pg1), "pg-frameworks.md", len(pg2), "mysql-vs-pg.md", len(pg3))
