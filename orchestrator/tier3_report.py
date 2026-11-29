# Tier 3 report (async drivers, R2DBC, Perl DBI, ODBC, X Protocol). Executed by build_reports.py, which provides
# cpu(), mb(), rows, tables(), tuned_section(), DISCLOSURE, COMMON, STEADY. Numbers in the prose come from the data.
T3S = ("py-aiomysql,py-asyncmy,py-mysqlx,rust-mysql-async,java-r2dbc-mysql,java-r2dbc-mariadb,node-xdevapi,"
       "perl-dbd-mysql,perl-dbd-mariadb,odbc-mysql,odbc-mariadb")
# (tier-3 stack, closest comparison, why)
PAIRS = [("py-aiomysql", "py-pymysql", "aiomysql is PyMySQL's protocol code on asyncio"),
         ("py-asyncmy", "py-mysqlclient", "asyncmy (Cython) vs the fastest sync Python driver"),
         ("py-mysqlx", "py-mysql-connector-pure", "same vendor, X Protocol vs classic protocol, both pure Python"),
         ("rust-mysql-async", "rust-mysql", "same authors and protocol code (mysql_common), async vs sync"),
         ("java-r2dbc-mysql", "java-connector-j", "R2DBC vs JDBC for MySQL"),
         ("java-r2dbc-mariadb", "java-mariadb-j", "R2DBC vs JDBC from MariaDB"),
         ("perl-dbd-mysql", "c-libmysqlclient", "DBD::mysql wraps libmysqlclient"),
         ("perl-dbd-mariadb", "c-mariadb-connc", "DBD::MariaDB wraps MariaDB Connector/C"),
         ("odbc-mysql", "c-libmysqlclient", "Connector/ODBC is built on the MySQL client library"),
         ("odbc-mariadb", "c-mariadb-connc", "Connector/ODBC on MariaDB Connector/C")]
PCELLS = [("T1", "tcp", "plain connect, µs"), ("T2", "literal", "point select, µs"), ("T3", "text-buffered", "1M rows buffered, ns/row"),
          ("T3", "text-streamed", "1M rows streamed, ns/row"), ("T4", "mix-text", "wide rows, ns/cell"), ("T6", "multiparam", "bulk insert, µs/1,000 rows")]


def pair_table():
    out = ["| stack | compared with | " + " | ".join(l for _, _, l in PCELLS) + " |", "|---|---|" + "---:|" * len(PCELLS)]
    for a, b, why in PAIRS:
        cells = []
        for t, v, _ in PCELLS:
            x, y = rows.get(("ps", a, t, v, "default")), rows.get(("ps", b, t, v, "default"))
            cells.append("–" if not (x and y) else f"{fmt(x['cpu_ns_op'] / DIV[t])} vs {fmt(y['cpu_ns_op'] / DIV[t])} ({x['cpu_ns_op'] / y['cpu_ns_op']:.1f}×)")
        out.append(f"| {a} | {b} ({why}) | " + " | ".join(cells) + " |")
    return "\n".join(out) + "\n"


def x(a, b, t, v, srv="ps"):
    r1, r2 = rows.get((srv, a, t, v, "default")), rows.get((srv, b, t, v, "default"))
    return f"{r1['cpu_ns_op'] / r2['cpu_ns_op']:.1f}×" if r1 and r2 else "n/a"


p4 = f"""# Tier 3 report — async drivers, R2DBC, Perl DBI, ODBC, X Protocol

{DISCLOSURE}
Run: 2026-11-28 → 2026-11-29, same host, servers and method as the other reports (steady-state rule with the plateau
check, timed runs with counters, a memory pass and a profiling pass). Eleven drivers:

| family | drivers | built on |
|---|---|---|
| asyncio (Python 3.14, default event loop) | aiomysql 0.3.2, asyncmy 0.2.18 | PyMySQL code / Cython |
| async Rust (tokio current-thread) | mysql_async 0.37.1 | rustls on aws-lc, like the sync `mysql` crate |
| R2DBC (Java 25, Reactor + Netty) | r2dbc-mysql 1.4.1 (asyncer), r2dbc-mariadb 1.3.0 | |
| Perl 5.40 DBI 1.656 | DBD::mysql 5.014, DBD::MariaDB 1.24 | Oracle libmysqlclient 9.7, MariaDB Connector/C 3.4 |
| ODBC (unixODBC 2.3.14, ANSI API) | MySQL Connector/ODBC 26.10, MariaDB Connector/ODBC 3.2.10 | client library inside / MariaDB Connector/C 3.4 |
| MySQL X Protocol (Percona only) | mysqlx-connector-python 26.10, @mysql/xdevapi 8.0.35 (last published release) | |

{COMMON}
## Compared with the closest classic driver (Percona)

Client CPU of each Tier 3 driver next to the driver it is built on or most similar to, same server and test; the
ratio is Tier 3 ÷ comparison.

{pair_table()}
## Key findings

- **asyncmy is the cheapest Python driver for rows:** {cpu('py-asyncmy','T3','text-streamed')} ns/row streamed and
  {cpu('py-asyncmy','T3','text-buffered')} buffered, against {cpu('py-mysqlclient','T3','text-streamed')} /
  {cpu('py-mysqlclient','T3','text-buffered')} for mysqlclient (C) and {cpu('py-pymysql','T3','text-buffered')} for PyMySQL:
  its row decoding is compiled (Cython). Per query asyncio still costs: point select {cpu('py-asyncmy','T2','literal')} µs vs
  {cpu('py-mysqlclient','T2','literal')} for mysqlclient.
- **aiomysql pays for asyncio on every query:** point select {cpu('py-aiomysql','T2','literal')} µs vs
  {cpu('py-pymysql','T2','literal')} for PyMySQL, whose protocol code it reuses ({x('py-aiomysql','py-pymysql','T2','literal')}); plain
  connect {x('py-aiomysql','py-pymysql','T1','tcp')}.
- **Async Rust:** mysql_async matches the sync crate on connects, wide rows and bulk insert, and costs
  {x('rust-mysql-async','rust-mysql','T3','text-buffered')} on 1M-row results ({cpu('rust-mysql-async','T3','text-buffered')} vs
  {cpu('rust-mysql','T3','text-buffered')} ns/row).
- **R2DBC:** r2dbc-mariadb reads rows at {x('java-r2dbc-mariadb','java-mariadb-j','T3','text-buffered')} the cost of MariaDB
  Connector/J ({cpu('java-r2dbc-mariadb','T3','text-buffered')} vs {cpu('java-mariadb-j','T3','text-buffered')} ns/row); the profile shows
  the time in Reactor and Netty plumbing on the event-loop thread (`FluxReceive.drainReceiver`, `FluxCreate` buffering),
  not in decoding. r2dbc-mysql is closer to Connector/J ({x('java-r2dbc-mysql','java-connector-j','T3','text-buffered')}) and its
  verified TLS connect is far cheaper ({cpu('java-r2dbc-mysql','T1','tls-verify')} vs {cpu('java-connector-j','T1','tls-verify')} µs:
  it does not rebuild an SSLContext per connection, see [profiles](profiles.md)).
- **Perl DBI multiplies the C library's cost on every value:** wide rows {cpu('perl-dbd-mysql','T4','mix-text')} ns/cell vs
  {cpu('c-libmysqlclient','T4','mix-text')} for libmysqlclient itself, bulk insert {x('perl-dbd-mysql','c-libmysqlclient','T6','multiparam')}
  ({cpu('perl-dbd-mysql','T6','multiparam')} µs per 1,000 rows); the profile is almost all Perl interpreter (scalars and arrays
  built per value). Point selects stay cheap ({cpu('perl-dbd-mysql','T2','literal')} µs).
- **ODBC adds a layer, mostly on connect and per-row fetch:** MySQL Connector/ODBC plain connect
  {cpu('odbc-mysql','T1','tcp')} µs vs {cpu('c-libmysqlclient','T1','tcp')} for libmysqlclient, MariaDB's
  {cpu('odbc-mariadb','T1','tcp')} vs {cpu('c-mariadb-connc','T1','tcp')}. Block fetch (tuned, 1,000 rows per SQLFetch) cuts buffered
  rows from {cpu('odbc-mysql','T3','text-buffered')} to {cpu('odbc-mysql','T3','text-buffered',config='tuned')} ns/row (Connector/ODBC).
  Parameter arrays (T6 batch) cost {cpu('odbc-mysql','T6','batch')} µs per 1,000 rows with Connector/ODBC and
  {cpu('odbc-mariadb','T6','batch')} with MariaDB's driver.
- **X Protocol clients are slower than their classic siblings:** mysqlx (Python) buffered rows
  {cpu('py-mysqlx','T3','text-buffered')} ns/row vs {cpu('py-mysql-connector-pure','T3','text-buffered')} for pure-Python
  mysql-connector; its CRUD insert costs {cpu('py-mysqlx','T6','batch')} µs per 1,000 rows. Node's @mysql/xdevapi, measured over
  TLS only, reads rows at {cpu('node-xdevapi','T3','text-buffered+tls')} ns vs {cpu('node-mysql2','T3','text-buffered+tls')} for mysql2
  over TLS, a third of it in V8's garbage collector.
- **Drivers that could not be configured as documented** (details in the notes under each table): DBD::MariaDB has no
  attribute that turns TLS off (MariaDB Connector/C 3.4 negotiates it by default; plain and unverified TLS needed option
  files); r2dbc-mariadb needs `allowPublicKeyRetrieval` to log in to Percona over TCP and is refused over the Unix socket;
  mysqlx-connector-python cannot bind a Python float and fails with its default zstd compression; @mysql/xdevapi 8.0.35
  cannot authenticate over plain TCP and returns JSON columns parsed; MySQL Connector/ODBC needs `PLUGIN_DIR` to log in to
  MariaDB.

""" + tuned_section("odbc-mysql,odbc-mariadb") + """## Tables

Superscript numbers mark results with a note; the notes follow each table.
""" + tables(T3S)
