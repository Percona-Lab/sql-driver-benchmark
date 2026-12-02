# Tier 3 report — async drivers, R2DBC, Perl DBI, ODBC, X Protocol

> **AI-generated results.** This benchmark was designed, run and analyzed with an AI assistant (Claude). Results and findings have been spot-checked by a person, but not every number and explanation has been verified in detail, and some may be wrong. The code and raw data are published so you can verify anything here; please report problems as [issues](https://github.com/Percona-Lab/sql-driver-benchmark/issues).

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

All numbers are **client CPU per operation** (user + kernel, whole process, GC and JIT threads included), median of 5
fresh processes, in steady state, shown as **Percona / MariaDB**; memory tables come from a separate memory pass.
Interactive version: https://percona-lab.github.io/sql-driver-benchmark/ · Method: [SPEC.md](../SPEC.md) ·
host pitfalls we found and fixed: [measurement-pitfalls](../docs/measurement-pitfalls.md) · anomalies checked and explained: [validation](validation.md).

**Memory measures.** *Memory for the work* is the peak resident memory during a measured iteration minus the memory at its
start. It reads near zero when a runtime keeps freed memory between iterations (Python's allocator, garbage-collected heaps),
so for those *memory growth* is the better measure: the highest peak minus the memory right after connecting, before warm-up.
Growth of JIT/GC runtimes includes heap the runtime chose to keep (the JVM sizes its heap up to a quarter of RAM by default).

## Compared with the closest classic driver (Percona)

Client CPU of each Tier 3 driver next to the driver it is built on or most similar to, same server and test; the
ratio is Tier 3 ÷ comparison.

| stack | compared with | plain connect, µs | point select, µs | 1M rows buffered, ns/row | 1M rows streamed, ns/row | wide rows, ns/cell | bulk insert, µs/1,000 rows |
|---|---|---:|---:|---:|---:|---:|---:|
| py-aiomysql | py-pymysql (aiomysql is PyMySQL's protocol code on asyncio) | 184 vs 64.4 (2.9×) | 27.7 vs 12.4 (2.2×) | 1,846 vs 1,125 (1.6×) | 1,984 vs 1,191 (1.7×) | 511 vs 504 (1.0×) | 1,313 vs 1,613 (0.8×) |
| py-asyncmy | py-mysqlclient (asyncmy (Cython) vs the fastest sync Python driver) | 156 vs 46.6 (3.3×) | 11.1 vs 6.4 (1.7×) | 134 vs 218 (0.6×) | 67.8 vs 320 (0.2×) | 95.8 vs 197 (0.5×) | 1,057 vs 1,811 (0.6×) |
| py-mysqlx | py-mysql-connector-pure (same vendor, X Protocol vs classic protocol, both pure Python) | 381 vs 128 (3.0×) | 35.7 vs 26.2 (1.4×) | 4,670 vs 2,446 (1.9×) | 4,257 vs 3,743 (1.1×) | 944 vs 469 (2.0×) | – |
| rust-mysql-async | rust-mysql (same authors and protocol code (mysql_common), async vs sync) | 31.2 vs 34.1 (0.9×) | 5.48 vs 4.37 (1.3×) | 247 vs 89.4 (2.8×) | 242 vs 91 (2.7×) | 37.2 vs 36.9 (1.0×) | 77.7 vs 75.9 (1.0×) |
| java-r2dbc-mysql | java-connector-j (R2DBC vs JDBC for MySQL) | 69.9 vs 71.6 (1.0×) | 10.2 vs 6.83 (1.5×) | 336 vs 161 (2.1×) | 328 vs 148 (2.2×) | 98.6 vs 88.6 (1.1×) | 449 vs 397 (1.1×) |
| java-r2dbc-mariadb | java-mariadb-j (R2DBC vs JDBC from MariaDB) | 160 vs 57.1 (2.8×) | 9.84 vs 4.22 (2.3×) | 270 vs 26.3 (10.3×) | 247 vs 16.5 (14.9×) | 44.9 vs 32.2 (1.4×) | 237 vs 132 (1.8×) |
| perl-dbd-mysql | c-libmysqlclient (DBD::mysql wraps libmysqlclient) | 49.2 vs 23.9 (2.1×) | 7.88 vs 4.32 (1.8×) | 155 vs 37.1 (4.2×) | 158 vs 28.1 (5.6×) | 140 vs 14.5 (9.7×) | 971 vs 65.9 (14.7×) |
| perl-dbd-mariadb | c-mariadb-connc (DBD::MariaDB wraps MariaDB Connector/C) | 85.4 vs 25.6 (3.3×) | 7.97 vs 4.48 (1.8×) | 154 vs 38.1 (4.0×) | 148 vs 28.8 (5.1×) | 144 vs 16.2 (8.9×) | 864 vs 54 (16.0×) |
| odbc-mysql | c-libmysqlclient (Connector/ODBC is built on the MySQL client library) | 157 vs 23.9 (6.6×) | 7.7 vs 4.32 (1.8×) | 127 vs 37.1 (3.4×) | 108 vs 28.1 (3.8×) | 54.1 vs 14.5 (3.7×) | 424 vs 65.9 (6.4×) |
| odbc-mariadb | c-mariadb-connc (Connector/ODBC on MariaDB Connector/C) | 118 vs 25.6 (4.6×) | 6.67 vs 4.48 (1.5×) | 110 vs 38.1 (2.9×) | 101 vs 28.8 (3.5×) | 63.9 vs 16.2 (4.0×) | 144 vs 54 (2.7×) |

## Key findings

- **asyncmy is the cheapest Python driver for rows:** 67.8 ns/row streamed and
  134 buffered, against 320 /
  218 for mysqlclient (C) and 1,125 for PyMySQL:
  its row decoding is compiled (Cython). Per query asyncio still costs: point select 11.1 µs vs
  6.4 for mysqlclient.
- **aiomysql pays for asyncio on every query:** point select 27.7 µs vs
  12.4 for PyMySQL, whose protocol code it reuses (2.2×); plain
  connect 2.9×.
- **Async Rust:** mysql_async matches the sync crate on connects, wide rows and bulk insert, and costs
  2.8× on 1M-row results (247 vs
  89.4 ns/row).
- **R2DBC:** r2dbc-mariadb reads rows at 10.3× the cost of MariaDB
  Connector/J (270 vs 26.3 ns/row); the profile shows
  the time in Reactor and Netty plumbing on the event-loop thread (`FluxReceive.drainReceiver`, `FluxCreate` buffering),
  not in decoding. r2dbc-mysql is closer to Connector/J (2.1×) and its
  verified TLS connect is far cheaper (1,634 vs 4,233 µs:
  it does not rebuild an SSLContext per connection, see [profiles](profiles.md)).
- **Perl DBI multiplies the C library's cost on every value:** wide rows 140 ns/cell vs
  14.5 for libmysqlclient itself, bulk insert 14.7×
  (971 µs per 1,000 rows); the profile is almost all Perl interpreter (scalars and arrays
  built per value). Point selects stay cheap (7.88 µs).
- **ODBC adds a layer, mostly on connect and per-row fetch:** MySQL Connector/ODBC plain connect
  157 µs vs 23.9 for libmysqlclient, MariaDB's
  118 vs 25.6. Block fetch (tuned, 1,000 rows per SQLFetch) cuts buffered
  rows from 127 to 78 ns/row (Connector/ODBC).
  Parameter arrays (T6 batch) cost 4,656 µs per 1,000 rows with Connector/ODBC and
  321 with MariaDB's driver.
- **X Protocol clients are slower than their classic siblings:** mysqlx (Python) buffered rows
  4,670 ns/row vs 2,446 for pure-Python
  mysql-connector; its CRUD insert costs 49,989 µs per 1,000 rows. Node's @mysql/xdevapi, measured over
  TLS only, reads rows at 2,974 ns vs 111 for mysql2
  over TLS, a third of it in V8's garbage collector.
- **Drivers that could not be configured as documented** (details in the notes under each table): DBD::MariaDB has no
  attribute that turns TLS off (MariaDB Connector/C 3.4 negotiates it by default; plain and unverified TLS needed option
  files); r2dbc-mariadb needs `allowPublicKeyRetrieval` to log in to Percona over TCP and is refused over the Unix socket;
  mysqlx-connector-python cannot bind a Python float and fails with its default zstd compression; @mysql/xdevapi 8.0.35
  cannot authenticate over plain TCP and returns JSON columns parsed; MySQL Connector/ODBC needs `PLUGIN_DIR` to log in to
  MariaDB.

## What "tuned" changes

Every "tuned" result uses exactly these changes from the library defaults (server settings are never tuned). Stacks not listed have no tuned configuration.

- **odbc-mysql**: Block fetch: SQL_ATTR_ROW_ARRAY_SIZE = 1000 (1,000 rows per SQLFetch into column-wise bound arrays) for large results and wide rows, instead of one SQLFetch per row.
- **odbc-mariadb**: Block fetch: SQL_ATTR_ROW_ARRAY_SIZE = 1000 (1,000 rows per SQLFetch into column-wise bound arrays) for large results and wide rows, instead of one SQLFetch per row.

## Tables

Superscript numbers mark results with a note; the notes follow each table.

### T1 — client CPU, µs/connect (Percona / MariaDB)

| stack | config | socket | tcp | tcp@ed25519 | tls | tls-verify | tls-verify-resume | tls-resume |
|---|---|---|---|---|---|---|---|---|
| py-aiomysql | default | 107³˒²⁶ / 104³˒²⁶ | 184³˒²⁶ / 175³˒²⁶ | n/a²⁶ / n/a²⁶ | 4,094²⁶ / 4,376¹˒²⁶ | 1,151²⁶ / 1,445¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ |
| py-asyncmy | default | 84.9³˒²⁶ / 80.6³˒²⁶ | 156³˒²⁶ / 153³˒²⁶ | n/a²⁶ / 215²⁶ | 4,045²⁶ / 4,322¹˒²⁶ | 1,168²⁶ / 1,466¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ |
| py-mysqlx | default | 282³˒²³ / n/a³˒²³ | 381³˒²³ / n/a³˒²³ | n/a²³ / n/a²³ | 4,304²³ / n/a¹˒²³ | 4,378²³ / n/a¹˒²³ | n/a²³ / n/a¹˒²³ | n/a²³ / n/a¹˒²³ |
| rust-mysql-async | default | 18.7³˒²⁶ / 17.1³˒²⁶ | 31.2³˒²⁶ / 28.4³˒²⁶ | n/a²⁶ / n/a²⁶ | 197²⁶ / 332¹˒²⁶ | 263²⁶ / 398¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ |
| java-r2dbc-mysql | default | 44.7³˒²⁶ / 42.3³˒²⁶ | 69.9³˒²⁶ / 68.6³˒²⁶ | n/a²⁶ / n/a²⁶ | 1,444²⁶ / 7,888¹˒¹⁶˒²⁶ | 1,634²⁶ / 7,529¹˒¹⁶˒²⁶ | n/a²⁶ / n/a¹˒²⁶ | n/a²⁶ / n/a¹˒²⁶ |
| java-r2dbc-mariadb | default | n/a³˒²²˒²⁶˒²⁸ / 37.2³˒²⁶ | 160³˒²²˒²⁶ / 60.8³˒²⁶ | n/a²²˒²⁶ / 197²⁶ | 1,762¹⁵˒²²˒²⁶ / 7,591¹˒²⁶ | 1,855¹⁵˒²²˒²⁶ / 7,565¹˒¹⁵˒²⁶ | n/a²²˒²⁶ / n/a¹˒²⁶ | n/a²²˒²⁶ / n/a¹˒²⁶ |
| node-xdevapi | default | n/a³˒²⁴ / n/a³˒²⁴ | n/a³˒²⁴ / n/a³˒²⁴ | n/a²⁴ / n/a²⁴ | 1,038²⁴ / n/a¹˒²⁴ | 1,327²⁴ / n/a¹˒²⁴ | n/a²⁴ / n/a¹˒²⁴ | n/a²⁴ / n/a¹˒²⁴ |
| perl-dbd-mysql | default | 32.8³ / 31.7³ | 49.2³ / 46.8³ | n/a / n/a | 3,726 / 3,991¹ | 851 / 1,145¹ | n/a / n/a¹ | n/a / n/a¹ |
| perl-dbd-mariadb | default | 56.9³˒²¹ / 55.8³˒²¹ | 85.4³˒²¹ / 84.1³˒²¹ | n/a²¹ / 134²¹ | 3,739²¹ / 3,958¹˒²¹ | 824²¹ / 1,112¹˒²¹ | n/a²¹ / n/a¹˒²¹ | n/a²¹ / n/a¹˒²¹ |
| odbc-mysql | default | 139³˒²⁹ / 134³˒²⁹ | 157³˒²⁹ / 151³˒²⁹ | n/a²⁹ / n/a²⁹ | 3,808²⁹ / 4,076¹˒²⁹ | 944²⁹ / 1,231¹˒²⁹ | n/a²⁹ / n/a¹˒²⁹ | n/a²⁹ / n/a¹˒²⁹ |
| odbc-mariadb | default | 96.6³˒²⁵ / 94.5³˒²⁵ | 118³˒²⁵ / 113³˒²⁵ | n/a²⁵ / 159²⁵ | 3,791²⁵ / 3,996¹˒²⁵ | 831²⁵ / 1,116¹˒²⁵ | n/a²⁵ / n/a¹˒²⁵ | n/a²⁵ / n/a¹˒²⁵ |

¹ **MariaDB TLS key exchange.** MariaDB 12.3 negotiates ECDH on P-521 (secp521r1); Percona Server uses P-256. Much of the extra client CPU per TLS connect on MariaDB is that server-side choice, not the driver.  
³ **Different default authentication.** Each server uses its own default authentication: Percona Server caching_sha2_password (SHA-256 plus an extra round trip on the fast path), MariaDB mysql_native_password. Part of the Percona-vs-MariaDB difference in plain connect cost comes from this, not the driver.  
¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁸ **r2dbc-mariadb over a Unix socket.** r2dbc-mariadb 1.3.0 is refused ('Access denied') over the Unix socket for a caching_sha2_password user; the same user connects over TCP and over the socket with every other driver.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T2 — client CPU, µs/query (Percona / MariaDB)

| stack | config | literal | param | prepared |
|---|---|---|---|---|
| py-aiomysql | default | 27.7²⁶ / 23.6²⁶ | 29.3²⁶ / 29.1²⁶ | n/a²⁶ / n/a²⁶ |
| py-asyncmy | default | 11.1²⁶ / 10.9²⁶ | 11.4²⁶ / 11.4²⁶ | n/a²⁶ / n/a²⁶ |
| py-mysqlx | default | 35.7²³ / n/a²³ | 46.3²³ / n/a²³ | n/a²³ / n/a²³ |
| rust-mysql-async | default | 5.48²⁶ / 5.44²⁶ | 5.78²⁶ / 5.36²⁶ | 5.66²⁶ / 5.26²⁶ |
| java-r2dbc-mysql | default | 10.2²⁶ / 10²⁶ | 10.5²⁶ / 10.4²⁶ | 15.6²⁶ / 15.6²⁶ |
| java-r2dbc-mariadb | default | 9.84²²˒²⁶ / 9.82²⁶ | 9.84²²˒²⁶ / 9.71²⁶ | 9.82²²˒²⁶ / 9.54²⁶ |
| perl-dbd-mysql | default | 7.88 / 7.85 | 5.15 / 5.11 | 4.99 / 5.04 |
| perl-dbd-mariadb | default | 7.97²¹ / 7.96²¹ | 5.07²¹ / 5.2²¹ | 5.06²¹ / 5.01²¹ |
| odbc-mysql | default | 7.7²⁹ / 7.65²⁹ | 5.51²⁹ / 5.46²⁹ | n/a²⁹ / n/a²⁹ |
| odbc-mariadb | default | 6.67²⁵ / 6.8²⁵ | 5.33²⁵ / 5.29²⁵ | n/a²⁵ / n/a²⁵ |

²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T3 — client CPU, ns/row (Percona / MariaDB)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| py-aiomysql | default | n/a²⁶ / n/a²⁶ | n/a²⁶ / n/a²⁶ | 1,846²⁶ / 1,812²⁶ | 1,812²⁶ / 1,811²⁶ | 1,984²⁶ / 1,967²⁶ | 1,962²⁶ / 1,966²⁶ |
| py-asyncmy | default | n/a²⁶ / n/a²⁶ | n/a²⁶ / n/a²⁶ | 134²⁶ / 137²⁶ | 140²⁶ / 139²⁶ | 67.8²⁶ / 66.7²⁶ | 71.8²⁶ / 70.2²⁶ |
| py-mysqlx | default | n/a²³ / n/a²³ | n/a²³ / n/a²³ | 4,670²³ / n/a²³ | 4,615²³ / n/a²³ | 4,257²³ / n/a²³ | 4,247²³ / n/a²³ |
| rust-mysql-async | default | 232²⁶ / 232²⁶ | 230²⁶ / 231²⁶ | 247²⁶ / 241²⁶ | 241²⁶ / 241²⁶ | 242²⁶ / 246²⁶ | 247²⁶ / 248²⁶ |
| java-r2dbc-mysql | default | 343²⁶ / 343¹⁵˒¹⁶˒²⁶ | 311²⁶ / 301¹⁵˒²⁶ | 336²⁶ / 335²⁶ | 358²⁶ / 408¹⁵˒¹⁶˒²⁶ | 328²⁶ / 302²⁶ | 319²⁶ / 307²⁶ |
| java-r2dbc-mariadb | default | 268²²˒²⁶ / 270²⁶ | 242²²˒²⁶ / 247²⁶ | 270¹⁵˒²²˒²⁶ / 267²⁶ | 281²²˒²⁶ / 270²⁶ | 247²²˒²⁶ / 245²⁶ | 252²²˒²⁶ / 263¹⁵˒²⁶ |
| node-xdevapi | default | n/a²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | 2,974¹⁵˒¹⁶˒²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | 1,638²⁴ / n/a²⁴ |
| perl-dbd-mysql | default | 159 / 158 | n/a / n/a | 155 / 156 | 197 / 198 | 158 / 158 | 213 / 212 |
| perl-dbd-mariadb | default | 149²¹ / 150²¹ | n/a²¹ / n/a²¹ | 154²¹ / 155²¹ | 156²¹ / 156²¹ | 148²¹ / 149²¹ | 150²¹ / 150²¹ |
| odbc-mysql | default | 122²⁹ / 122²⁹ | 108²⁹ / 109²⁹ | 127²⁹ / 127²⁹ | 168²⁹ / 168²⁹ | 108²⁹ / 109²⁹ | 164²⁹ / 163²⁹ |
| odbc-mysql | tuned | 72.1²⁹ / 72.2²⁹ | 66.7²⁹ / 66.9²⁹ | 78²⁹ / 78.8²⁹ | 119²⁹ / 118²⁹ | 69.2²⁹ / 68.5²⁹ | 116²⁹ / 116²⁹ |
| odbc-mariadb | default | 120²⁵ / 122²⁵ | 112²⁵ / 113²⁵ | 110²⁵ / 109²⁵ | 110²⁵ / 110²⁵ | 101²⁵ / 101²⁵ | 101²⁵ / 101²⁵ |
| odbc-mariadb | tuned | 92.9²⁵ / 95²⁵ | 87.8²⁵ / 89.1²⁵ | 83²⁵ / 82.7²⁵ | 83.6²⁵ / 83.4²⁵ | 75.9²⁵ / 75.8²⁵ | 75.1²⁵ / 75.6²⁵ |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T4 — client CPU, ns/cell (Percona / MariaDB)

| stack | config | int-binary | int-text | mix-binary | mix-text |
|---|---|---|---|---|---|
| py-aiomysql | default | n/a²⁶ / n/a²⁶ | 277²⁶ / 277²⁶ | n/a²⁶ / n/a²⁶ | 511²⁶ / 511²⁶ |
| py-asyncmy | default | n/a²⁶ / n/a²⁶ | 59.5²⁶ / 61.2²⁶ | n/a²⁶ / n/a²⁶ | 95.8²⁶ / 98.9²⁶ |
| py-mysqlx | default | n/a²³ / n/a²³ | 691²³ / n/a²³ | n/a²³ / n/a²³ | 944²³ / n/a²³ |
| rust-mysql-async | default | 12.5²⁶ / 12.6²⁶ | 35.8²⁶ / 36.2²⁶ | 19²⁶ / 19²⁶ | 37.2²⁶ / 37.3²⁶ |
| java-r2dbc-mysql | default | 64.7²⁶ / 64¹⁶˒²⁶ | 74.6²⁶ / 76.5²⁶ | 87.8¹⁵˒²⁶ / 84.6²⁶ | 98.6²⁶ / 99.4²⁶ |
| java-r2dbc-mariadb | default | 27.9¹⁵˒¹⁶˒²²˒²⁶ / 25.9¹⁵˒²⁶ | 25.6¹⁵˒¹⁶˒²²˒²⁶ / 28.7¹⁵˒¹⁶˒²⁶ | 44.8¹⁵˒¹⁶˒²²˒²⁶ / 57.9¹⁵˒²⁶ | 44.9¹⁵˒¹⁶˒²²˒²⁶ / 53.2¹⁵˒¹⁶˒²⁶ |
| perl-dbd-mysql | default | 99.5 / 99.2 | 111 / 112 | 130 / 133 | 140 / 140 |
| perl-dbd-mariadb | default | 99.8²¹ / 99.8²¹ | 110²¹ / 110²¹ | 158²¹ / 156²¹ | 144²¹ / 142²¹ |
| odbc-mysql | default | 34.7²⁹ / 34.5²⁹ | 45.8²⁹ / 46²⁹ | 86.5²⁹ / 85.9²⁹ | 54.1²⁹ / 53.9²⁹ |
| odbc-mysql | tuned | 34.8²⁹ / 34.4²⁹ | 45.5²⁹ / 45.4²⁹ | 88.5²⁹ / 89.3²⁹ | 57.9²⁹ / 58²⁹ |
| odbc-mariadb | default | 50.1²⁵ / 50²⁵ | 53.1²⁵ / 52.9²⁵ | 110²⁵ / 108²⁵ | 63.9²⁵ / 63.8²⁵ |
| odbc-mariadb | tuned | 48.5²⁵ / 48.3²⁵ | 51.2²⁵ / 51²⁵ | 110²⁵ / 111²⁵ | 65.2²⁵ / 64.7²⁵ |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T5 — client CPU, ns/KB (Percona / MariaDB)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-aiomysql | default | 396⁵˒²⁶ / 406²⁶ | 696⁵˒²⁶ / 576²⁶ | 252²⁶ / 258²⁶ | 851⁵˒²⁶ / 589²⁶ | 433²⁶ / 447²⁶ | 3,026⁵˒²⁶ / 2,740²⁶ | 2,491²⁶ / 2,497²⁶ | 723⁵˒²⁶ / 642²⁶ | 486²⁶ / 489²⁶ | 4,279⁵˒²⁶ / 4,360²⁶ |
| py-asyncmy | default | 362⁵˒²⁶ / 323²⁶ | 610⁵˒²⁶ / 480²⁶ | 250²⁶ / 249²⁶ | 618⁵˒²⁶ / 463²⁶ | 398²⁶ / 385²⁶ | 818⁵˒²⁶ / 782²⁶ | 582²⁶ / 579²⁶ | 459⁵˒²⁶ / 395²⁶ | 301²⁶ / 300²⁶ | 4,050⁵˒²⁶ / 4,218²⁶ |
| py-mysqlx | default | 616⁵˒²³ / n/a²³ | 844⁵˒²³ / n/a²³ | 585²³ / n/a²³ | 839⁵˒²³ / n/a²³ | 862²³ / n/a²³ | 4,493⁵˒²³ / n/a²³ | 4,799²³ / n/a²³ | 993⁵˒²³ / n/a²³ | 862²³ / n/a²³ | 4,384⁵˒²³ / n/a²³ |
| rust-mysql-async | default | 313⁵˒²⁶ / 309¹⁵˒²⁶ | 323⁵˒²⁶ / 438²⁶ | 306²⁶ / 310²⁶ | 339⁵˒²⁶ / 313²⁶ | 318²⁶ / 315²⁶ | 580⁵˒²⁶ / 607²⁶ | 601²⁶ / 605²⁶ | 209⁵˒²⁶ / 187²⁶ | 188²⁶ / 187²⁶ | 4,380⁵˒²⁶ / 4,768²⁶ |
| java-r2dbc-mysql | default | 205⁵˒²⁶ / 197²⁶ | 527⁵˒²⁶ / 539²⁶ | 164²⁶ / 156²⁶ | 325⁵˒¹⁶˒²⁶˒⁴⁰ / 324¹⁶˒²⁶˒⁴⁰ | 276¹⁶˒²⁶˒⁴⁰ / 271¹⁶˒²⁶˒⁴⁰ | 826⁵˒¹⁵˒¹⁶˒²⁶˒⁴⁰ / 1,374¹⁵˒¹⁶˒²⁶˒⁴⁰ | 1,433¹⁶˒²⁶˒⁴⁰ / 1,399¹⁶˒²⁶˒⁴⁰ | 301⁵˒¹⁶˒²⁶˒⁴⁰ / 346¹⁶˒²⁶˒⁴⁰ | 304¹⁵˒¹⁶˒²⁶˒⁴⁰ / 295¹⁶˒²⁶˒⁴⁰ | n/a⁵˒²⁶ / n/a²⁶ |
| java-r2dbc-mariadb | default | 205⁵˒²²˒²⁶ / 194²⁶ | 529⁵˒²²˒²⁶ / 524²⁶ | 159²²˒²⁶ / 154²⁶ | 319⁵˒¹⁶˒²²˒²⁶˒⁴⁰ / 308¹⁶˒²⁶˒⁴⁰ | 267¹⁶˒²²˒²⁶˒⁴⁰ / 257¹⁶˒²⁶˒⁴⁰ | 781⁵˒¹⁵˒¹⁶˒²²˒²⁶˒⁴⁰ / 1,211¹⁵˒¹⁶˒²⁶˒⁴⁰ | 1,197¹⁶˒²²˒²⁶˒⁴⁰ / 1,167¹⁶˒²⁶˒⁴⁰ | 297⁵˒¹⁶˒²²˒²⁶˒⁴⁰ / 302¹⁶˒²⁶˒⁴⁰ | 242¹⁵˒¹⁶˒²²˒²⁶˒⁴⁰ / 252¹⁵˒¹⁶˒²⁶˒⁴⁰ | n/a⁵˒²²˒²⁶ / n/a²⁶ |
| perl-dbd-mysql | default | 1,363⁵ / 1,383¹⁵ | 1,533⁵ / 1,502 | 1,343 / 1,388 | 1,260⁵ / 1,228 | 1,249 / 1,262 | 1,578⁵ / 1,514 | 1,505 / 1,512 | 1,212⁵ / 1,058 | 1,058 / 1,056 | 358,439⁵ / 371,324 |
| perl-dbd-mariadb | default | 1,270⁵˒²¹ / 1,318²¹ | 1,447⁵˒²¹ / 1,457²¹ | 1,274²¹ / 1,279²¹ | 1,268⁵˒²¹ / 1,292²¹ | 1,253²¹ / 1,255²¹ | 1,489⁵˒²¹ / 1,605²¹ | 1,520²¹ / 1,534²¹ | 1,080⁵˒²¹ / 1,114²¹ | 1,075²¹ / 1,079²¹ | 358,511⁵˒²¹ / 372,867²¹ |
| odbc-mysql | default | 264⁵˒²⁹ / 246²⁹ | 399⁵˒²⁹ / 384²⁹ | 262²⁹ / 261²⁹ | 240⁵˒²⁹ / 251²⁹ | 251²⁹ / 249²⁹ | 395⁵˒²⁹ / 403²⁹ | 396²⁹ / 350¹⁵˒²⁹ | 239⁵˒²⁹ / 221²⁹ | 214²⁹ / 217²⁹ | n/a⁵˒²⁹ / n/a²⁹ |
| odbc-mariadb | default | 319⁵˒²⁵˒³⁹ / 304²⁵ | 455⁵˒²⁵˒³⁹ / 414²⁵ | 310²⁵˒³⁹ / 305²⁵ | 355⁵˒²⁵˒³⁹ / 327²⁵ | 330²⁵˒³⁹ / 328²⁵ | 460⁵˒²⁵˒³⁹ / 327¹⁵˒²⁵ | 471²⁵˒³⁹ / 326¹⁵˒²⁵ | 292⁵˒²⁵˒³⁹ / 268²⁵ | 263²⁵˒³⁹ / 270²⁵ | n/a⁵˒²⁵˒³⁹ / n/a²⁵ |

⁵ **Percona converts JSON on every read.** Percona Server (like MySQL) stores JSON in a binary format and converts it to text on every read: about 13× the server CPU of the same bytes as LONGBLOB, and ~10% larger output. The slower send makes most clients spend more CPU per KB than reading the same documents from MariaDB, which stores JSON as text.  
¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  
³⁹ **MariaDB Connector/ODBC on Percona.** Page faults inside Connector/C's result buffering occur only against Percona through this ODBC driver; MariaDB Connector/C used directly shows no difference between the servers. Not traced further. (Validation report: reports/validation.md.)  
⁴⁰ **Java: 15 measured iterations.** Iterations take 7–60 ms here and background JIT-compiler and GC threads add 2–4× spikes to single iterations, so these cells use a minimum warm-up of 40 and the median of 15 measured iterations per process. (Validation report: reports/validation.md.)  

### T6 — client CPU, µs/1000-row stmt (Percona / MariaDB)

| stack | config | batch | multiparam | sqltext |
|---|---|---|---|---|
| py-aiomysql | default | 1,943²⁶ / 1,927²⁶ | 1,313²⁶ / 1,300²⁶ | 761²⁶ / 755²⁶ |
| py-asyncmy | default | 1,554²⁶ / 1,553²⁶ | 1,057²⁶ / 1,063²⁶ | 649²⁶ / 645²⁶ |
| py-mysqlx | default | 49,989²³ / n/a²³ | n/a²³˒²⁷ / n/a²³˒²⁷ | n/a²³ / n/a²³ |
| rust-mysql-async | default | 4,759²⁶ / 141²⁶ | 77.7²⁶ / 77.1²⁶ | 163²⁶ / 161²⁶ |
| java-r2dbc-mysql | default | 6,285²⁶ / 6,274²⁶ | 449²⁶ / 471²⁶ | 197¹⁵˒²⁶ / 203¹⁵˒²⁶ |
| java-r2dbc-mariadb | default | 6,807²²˒²⁶ / 6,768²⁶ | 237²²˒²⁶ / 237²⁶ | 211¹⁵˒²²˒²⁶ / 205²⁶ |
| perl-dbd-mysql | default | 6,447 / 6,421 | 971 / 974 | 855 / 855 |
| perl-dbd-mariadb | default | 6,509²¹ / 6,516²¹ | 864²¹ / 864²¹ | 941²¹ / 941²¹ |
| odbc-mysql | default | 4,656²⁹ / 4,595²⁹ | 424²⁹ / 410²⁹ | 1,309¹⁵˒²⁹ / 1,310²⁹ |
| odbc-mariadb | default | 321²⁵ / 95.7²⁵ | 144²⁵ / 143²⁵ | 325²⁵ / 320²⁵ |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁷ **mysqlx (Python) cannot bind floats.** mysqlx-connector-python 26.10 raises AttributeError inside build_value when a Python float is bound to session.sql(...).bind(); integers and strings bind. The CRUD insert (batch variant) accepts floats.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T3 — memory for the work, MB (Percona / MariaDB)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| py-aiomysql | default | n/a²⁶ / n/a²⁶ | n/a²⁶ / n/a²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0.277²⁶ / 0.277²⁶ | 0.625²⁶ / 0.488²⁶ |
| py-asyncmy | default | n/a²⁶ / n/a²⁶ | n/a²⁶ / n/a²⁶ | 0²⁶ / 0²⁶ | 0.918²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| py-mysqlx | default | n/a²³ / n/a²³ | n/a²³ / n/a²³ | 22.1²³ / n/a²³ | 22²³ / n/a²³ | 0²³ / n/a²³ | 0²³ / n/a²³ |
| rust-mysql-async | default | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| java-r2dbc-mysql | default | 31.2²⁶ / 33²⁶ | 0²⁶ / 0²⁶ | 30²⁶ / 30.8²⁶ | 29.7²⁶ / 29.7²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| java-r2dbc-mariadb | default | 30.8²²˒²⁶ / 30.7²⁶ | 0.0586²²˒²⁶ / 0²⁶ | 29.3²²˒²⁶ / 32²⁶ | 25.5²²˒²⁶ / 25.5²⁶ | 0.0547²²˒²⁶ / 0.0547²⁶ | 0²²˒²⁶ / 0²⁶ |
| node-xdevapi | default | n/a²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | 49¹⁶˒²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | 0²⁴ / n/a²⁴ |
| perl-dbd-mysql | default | 0 / 0 | n/a / n/a | 30.2 / 30.2 | 30.2 / 30.2 | 0 / 0 | 0 / 0 |
| perl-dbd-mariadb | default | 0²¹ / 0²¹ | n/a²¹ / n/a²¹ | 45.5²¹ / 45.5²¹ | 45.6²¹ / 45.6²¹ | 0²¹ / 0²¹ | 0²¹ / 0²¹ |
| odbc-mysql | default | 30.3²⁹ / 30.4²⁹ | 0²⁹ / 0²⁹ | 30.2²⁹ / 30.3²⁹ | 30.2²⁹ / 30.3²⁹ | 0²⁹ / 0²⁹ | 0²⁹ / 0²⁹ |
| odbc-mysql | tuned | 30.3²⁹ / 30.4²⁹ | 0²⁹ / 0²⁹ | 30.2²⁹ / 30.3²⁹ | 30.2²⁹ / 30.3²⁹ | 0²⁹ / 0²⁹ | 0²⁹ / 0²⁹ |
| odbc-mariadb | default | 0²⁵ / 0²⁵ | 0²⁵ / 0²⁵ | 45.6²⁵ / 41.4²⁵ | 45.5²⁵ / 45.6²⁵ | 0²⁵ / 0²⁵ | 0²⁵ / 0²⁵ |
| odbc-mariadb | tuned | 0²⁵ / 0²⁵ | 0²⁵ / 0²⁵ | 45.6²⁵ / 41.4²⁵ | 45.5²⁵ / 45.6²⁵ | 0²⁵ / 0²⁵ | 0²⁵ / 0²⁵ |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T4 — memory for the work, MB (Percona / MariaDB)

| stack | config | int-binary | int-text | mix-binary | mix-text |
|---|---|---|---|---|---|
| py-aiomysql | default | n/a²⁶ / n/a²⁶ | 0²⁶ / 0²⁶ | n/a²⁶ / n/a²⁶ | 0²⁶ / 0²⁶ |
| py-asyncmy | default | n/a²⁶ / n/a²⁶ | 0²⁶ / 0²⁶ | n/a²⁶ / n/a²⁶ | 0²⁶ / 0²⁶ |
| py-mysqlx | default | n/a²³ / n/a²³ | 40.4²³ / n/a²³ | n/a²³ / n/a²³ | 39.8²³ / n/a²³ |
| rust-mysql-async | default | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| java-r2dbc-mysql | default | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| java-r2dbc-mariadb | default | 0²²˒²⁶ / 0¹⁶˒²⁶ | 0²²˒²⁶ / 0²⁶ | 0¹⁶˒²²˒²⁶ / 0.0586²⁶ | 0²²˒²⁶ / 0¹⁶˒²⁶ |
| perl-dbd-mysql | default | 3.88 / 3.88 | 0 / 0 | 0 / 0 | 0 / 0 |
| perl-dbd-mariadb | default | 0²¹ / 0²¹ | 0²¹ / 0²¹ | 7²¹ / 7²¹ | 0²¹ / 0²¹ |
| odbc-mysql | default | 3.81²⁹ / 3.88²⁹ | 14.3²⁹ / 14.4²⁹ | 15²⁹ / 14.9²⁹ | 25.3²⁹ / 25.2²⁹ |
| odbc-mysql | tuned | 5.31²⁹ / 5.38²⁹ | 15.8²⁹ / 15.9²⁹ | 29.1²⁹ / 29.1²⁹ | 39.5²⁹ / 39.3²⁹ |
| odbc-mariadb | default | 0²⁵ / 0²⁵ | 11.2²⁵ / 11.2²⁵ | 0²⁵ / 0²⁵ | 22.2²⁵ / 22.2²⁵ |
| odbc-mariadb | tuned | 1.48²⁵ / 1.47²⁵ | 12.9²⁵ / 12.9²⁵ | 14.1²⁵ / 14.1²⁵ | 36.4²⁵ / 36.4²⁵ |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T5 — memory for the work, MB (Percona / MariaDB)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-aiomysql | default | 0.684⁵˒²⁶ / 0.734²⁶ | 0⁵˒²⁶ / 0.617²⁶ | 0.25²⁶ / 0.359²⁶ | 0.0547⁵˒²⁶ / 0.0664²⁶ | 0.0781²⁶ / 0.195²⁶ | 0⁵˒²⁶ / 0.0859²⁶ | 0.344²⁶ / 0.348²⁶ | 0.0938⁵˒²⁶ / 0.168²⁶ | 0²⁶ / 0.0781²⁶ | 0.0508⁵˒²⁶ / 0.18²⁶ |
| py-asyncmy | default | 0⁵˒²⁶ / 0.0547²⁶ | 0⁵˒²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0⁵˒²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0⁵˒²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0⁵˒²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0⁵˒²⁶ / 0²⁶ |
| py-mysqlx | default | 0.0898⁵˒²³ / n/a²³ | 0.0938⁵˒²³ / n/a²³ | 0.0898²³ / n/a²³ | 0.0898⁵˒²³ / n/a²³ | 0.0898²³ / n/a²³ | 0.0898⁵˒²³ / n/a²³ | 0.0898²³ / n/a²³ | 0.0898⁵˒²³ / n/a²³ | 0.0898²³ / n/a²³ | 0⁵˒²³ / n/a²³ |
| rust-mysql-async | default | 104⁵˒²⁶ / 94.4²⁶ | 0⁵˒²⁶ / 94.5²⁶ | 94.4²⁶ / 94.4²⁶ | 9.75⁵˒²⁶ / 8.88²⁶ | 8.88²⁶ / 8.88²⁶ | 0.75⁵˒²⁶ / 0.809²⁶ | 0.73²⁶ / 0.809²⁶ | 1.5⁵˒²⁶ / 1.38²⁶ | 1.38²⁶ / 1.38²⁶ | 0⁵˒²⁶ / 7.25²⁶ |
| java-r2dbc-mysql | default | 0.105⁵˒²⁶ / 0.137²⁶ | 0.164⁵˒²⁶ / 0.133²⁶ | 0.0703²⁶ / 0.082²⁶ | 0.0781⁵˒²⁶˒⁴⁰ / 0.137²⁶˒⁴⁰ | 0.121²⁶˒⁴⁰ / 0.258²⁶˒⁴⁰ | 0.129⁵˒²⁶˒⁴⁰ / 0.137²⁶˒⁴⁰ | 0.113²⁶˒⁴⁰ / 0.125²⁶˒⁴⁰ | 0.0938⁵˒²⁶˒⁴⁰ / 0.145²⁶˒⁴⁰ | 0.164²⁶˒⁴⁰ / 0.145²⁶˒⁴⁰ | n/a⁵˒²⁶ / n/a²⁶ |
| java-r2dbc-mariadb | default | 0⁵˒²²˒²⁶ / 0.0938²⁶ | 0.148⁵˒²²˒²⁶ / 0.133²⁶ | 0²²˒²⁶ / 0.0781²⁶ | 0.0703⁵˒²²˒²⁶˒⁴⁰ / 0²⁶˒⁴⁰ | 0.191²²˒²⁶˒⁴⁰ / 0.125²⁶˒⁴⁰ | 0⁵˒¹⁶˒²²˒²⁶˒⁴⁰ / 0.082²⁶˒⁴⁰ | 0¹⁶˒²²˒²⁶˒⁴⁰ / 0.797²⁶˒⁴⁰ | 0⁵˒²²˒²⁶˒⁴⁰ / 0²⁶˒⁴⁰ | 0.0742¹⁶˒²²˒²⁶˒⁴⁰ / 0.133²⁶˒⁴⁰ | n/a⁵˒²²˒²⁶ / n/a²⁶ |
| perl-dbd-mysql | default | 215⁵ / 194 | 215⁵ / 194 | 195 / 195 | 13⁵ / 10.2 | 11.8 / 11.8 | 0.75⁵ / 0 | 0 / 0 | 9.38⁵ / 0 | 0 / 0 | 0⁵ / 0 |
| perl-dbd-mariadb | default | 138⁵˒²¹ / 125²¹ | 138⁵˒²¹ / 125²¹ | 125²¹ / 125²¹ | 9.2⁵˒²¹ / 8.02²¹ | 8.06²¹ / 8.05²¹ | 0⁵˒²¹ / 0²¹ | 0²¹ / 0²¹ | 0⁵˒²¹ / 0²¹ | 0²¹ / 0²¹ | 0⁵˒²¹ / 2.04²¹ |
| odbc-mysql | default | 84.3⁵˒²⁹ / 74.5²⁹ | 84.3⁵˒²⁹ / 74.5²⁹ | 74.4²⁹ / 74.5²⁹ | 6.07⁵˒²⁹ / 6.61²⁹ | 6.55²⁹ / 6.61²⁹ | 0.438⁵˒²⁹ / 0.375²⁹ | 0.312²⁹ / 0.375²⁹ | 5.82⁵˒²⁹ / 4.88²⁹ | 4.82²⁹ / 4.88²⁹ | n/a⁵˒²⁹ / n/a²⁹ |
| odbc-mariadb | default | 108⁵˒²⁵˒³⁹ / 97²⁵ | 108⁵˒²⁵˒³⁹ / 97²⁵ | 97²⁵˒³⁹ / 97²⁵ | 10.9⁵˒²⁵˒³⁹ / 10²⁵ | 10²⁵˒³⁹ / 10²⁵ | 0.891⁵˒²⁵˒³⁹ / 0²⁵ | 0.766²⁵˒³⁹ / 0²⁵ | 8.62⁵˒²⁵˒³⁹ / 7.75²⁵ | 7.75²⁵˒³⁹ / 7.75²⁵ | n/a⁵˒²⁵˒³⁹ / n/a²⁵ |

⁵ **Percona converts JSON on every read.** Percona Server (like MySQL) stores JSON in a binary format and converts it to text on every read: about 13× the server CPU of the same bytes as LONGBLOB, and ~10% larger output. The slower send makes most clients spend more CPU per KB than reading the same documents from MariaDB, which stores JSON as text.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  
³⁹ **MariaDB Connector/ODBC on Percona.** Page faults inside Connector/C's result buffering occur only against Percona through this ODBC driver; MariaDB Connector/C used directly shows no difference between the servers. Not traced further. (Validation report: reports/validation.md.)  
⁴⁰ **Java: 15 measured iterations.** Iterations take 7–60 ms here and background JIT-compiler and GC threads add 2–4× spikes to single iterations, so these cells use a minimum warm-up of 40 and the median of 15 measured iterations per process. (Validation report: reports/validation.md.)  

### T6 — memory for the work, MB (Percona / MariaDB)

| stack | config | batch | multiparam | sqltext |
|---|---|---|---|---|
| py-aiomysql | default | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| py-asyncmy | default | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ | 0²⁶ / 0²⁶ |
| py-mysqlx | default | 0²³ / n/a²³ | n/a²³˒²⁷ / n/a²³˒²⁷ | n/a²³ / n/a²³ |
| rust-mysql-async | default | 0²⁶ / 0²⁶ | 0.0977²⁶ / 0.0898²⁶ | 0²⁶ / 0²⁶ |
| java-r2dbc-mysql | default | 0²⁶ / 0²⁶ | 0.0938²⁶ / 0.578²⁶ | 0.0781²⁶ / 0.223²⁶ |
| java-r2dbc-mariadb | default | 0²²˒²⁶ / 0²⁶ | 0.0508²²˒²⁶ / 0.0547²⁶ | 0.0781²²˒²⁶ / 0.082²⁶ |
| perl-dbd-mysql | default | 0 / 0 | 0 / 0 | 0 / 0 |
| perl-dbd-mariadb | default | 0²¹ / 0²¹ | 0²¹ / 0²¹ | 0²¹ / 0²¹ |
| odbc-mysql | default | 0²⁹ / 0²⁹ | 3.31²⁹ / 2²⁹ | 0²⁹ / 0²⁹ |
| odbc-mariadb | default | 0²⁵ / 0²⁵ | 3.75²⁵ / 3.75²⁵ | 0²⁵ / 0²⁵ |

²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁷ **mysqlx (Python) cannot bind floats.** mysqlx-connector-python 26.10 raises AttributeError inside build_value when a Python float is bound to session.sql(...).bind(); integers and strings bind. The CRUD insert (batch variant) accepts floats.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T3 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| py-aiomysql | default | n/a²⁶ / n/a²⁶ | n/a²⁶ / n/a²⁶ | 108²⁶ / 108²⁶ | 108²⁶ / 108²⁶ | 0.555²⁶ / 0.555²⁶ | 1.2²⁶ / 1.19²⁶ |
| py-asyncmy | default | n/a²⁶ / n/a²⁶ | n/a²⁶ / n/a²⁶ | 107²⁶ / 107²⁶ | 111²⁶ / 108²⁶ | 2.19²⁶ / 1.31²⁶ | 2.48²⁶ / 1.6²⁶ |
| py-mysqlx | default | n/a²³ / n/a²³ | n/a²³ / n/a²³ | 510²³ / n/a²³ | 511²³ / n/a²³ | 0.0625²³ / n/a²³ | 0.0625²³ / n/a²³ |
| rust-mysql-async | default | 7.43²⁶ / 7.66²⁶ | 0.0508²⁶ / 0.0547²⁶ | 7.43²⁶ / 7.66²⁶ | 7.64²⁶ / 7.67²⁶ | 0.0508²⁶ / 0.0508²⁶ | 0.0508²⁶ / 0.082²⁶ |
| java-r2dbc-mysql | default | 382²⁶ / 493²⁶ | 46.3²⁶ / 47.1²⁶ | 538²⁶ / 466²⁶ | 785²⁶ / 1,028²⁶ | 45.5²⁶ / 54.2²⁶ | 60.3²⁶ / 60.4²⁶ |
| java-r2dbc-mariadb | default | 415²²˒²⁶ / 508²⁶ | 37.4²²˒²⁶ / 32²⁶ | 421²²˒²⁶ / 358²⁶ | 590²²˒²⁶ / 557²⁶ | 29.3²²˒²⁶ / 29.9²⁶ | 30.6²²˒²⁶ / 33²⁶ |
| node-xdevapi | default | n/a²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | 1,717¹⁶˒²⁴ / n/a²⁴ | n/a²⁴ / n/a²⁴ | 135²⁴ / n/a²⁴ |
| perl-dbd-mysql | default | 0.0781 / 0.0742 | n/a / n/a | 45.8 / 45.8 | 45.7 / 45.7 | 0.0703 / 0.0742 | 0.0664 / 0 |
| perl-dbd-mariadb | default | 0²¹ / 0²¹ | n/a²¹ / n/a²¹ | 45.7²¹ / 45.7²¹ | 45.7²¹ / 45.7²¹ | 0²¹ / 0²¹ | 0²¹ / 0²¹ |
| odbc-mysql | default | 30.4²⁹ / 30.5²⁹ | 0²⁹ / 0²⁹ | 45.7²⁹ / 45.8²⁹ | 45.7²⁹ / 45.8²⁹ | 0²⁹ / 0²⁹ | 0²⁹ / 0²⁹ |
| odbc-mysql | tuned | 30.5²⁹ / 30.5²⁹ | 0.0547²⁹ / 0.0547²⁹ | 45.7²⁹ / 45.8²⁹ | 45.7²⁹ / 45.8²⁹ | 0.0508²⁹ / 0.0508²⁹ | 0²⁹ / 0²⁹ |
| odbc-mariadb | default | 30.6²⁵ / 30.6²⁵ | 0.102²⁵ / 0.0938²⁵ | 45.8²⁵ / 45.8²⁵ | 45.7²⁵ / 45.8²⁵ | 0.0898²⁵ / 0.0898²⁵ | 0.0703²⁵ / 0.0859²⁵ |
| odbc-mariadb | tuned | 30.6²⁵ / 30.6²⁵ | 0.117²⁵ / 0.109²⁵ | 45.8²⁵ / 45.8²⁵ | 45.7²⁵ / 45.8²⁵ | 0.105²⁵ / 0.105²⁵ | 0.0859²⁵ / 0.102²⁵ |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T4 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | int-binary | int-text | mix-binary | mix-text |
|---|---|---|---|---|---|
| py-aiomysql | default | n/a²⁶ / n/a²⁶ | 39.6²⁶ / 39.7²⁶ | n/a²⁶ / n/a²⁶ | 61.2²⁶ / 61.2²⁶ |
| py-asyncmy | default | n/a²⁶ / n/a²⁶ | 39.2²⁶ / 39.2²⁶ | n/a²⁶ / n/a²⁶ | 60²⁶ / 60.2²⁶ |
| py-mysqlx | default | n/a²³ / n/a²³ | 242²³ / n/a²³ | n/a²³ / n/a²³ | 228²³ / n/a²³ |
| rust-mysql-async | default | 0.0508²⁶ / 0.105²⁶ | 0.0508²⁶ / 0.164²⁶ | 0.188²⁶ / 0.422²⁶ | 0.184²⁶ / 0.449²⁶ |
| java-r2dbc-mysql | default | 33.1²⁶ / 21.2²⁶ | 20²⁶ / 20.1²⁶ | 21.8²⁶ / 27.7²⁶ | 21.7²⁶ / 21.4²⁶ |
| java-r2dbc-mariadb | default | 21.2²²˒²⁶ / 28.8¹⁶˒²⁶ | 21.3²²˒²⁶ / 30.2²⁶ | 31.6¹⁶˒²²˒²⁶ / 28.6²⁶ | 29.4²²˒²⁶ / 33.2¹⁶˒²⁶ |
| perl-dbd-mysql | default | 4.43 / 4.43 | 19.2 / 19.2 | 15.6 / 15.6 | 25.8 / 28.4 |
| perl-dbd-mariadb | default | 4.41²¹ / 4.41²¹ | 15.8²¹ / 15.8²¹ | 15.5²¹ / 15.6²¹ | 26.8²¹ / 26.8²¹ |
| odbc-mysql | default | 4.39²⁹ / 4.45²⁹ | 14.8²⁹ / 14.8²⁹ | 15.7²⁹ / 15.7²⁹ | 25.9²⁹ / 25.8²⁹ |
| odbc-mysql | tuned | 5.89²⁹ / 5.95²⁹ | 16.2²⁹ / 16.3²⁹ | 29.8²⁹ / 29.7²⁹ | 40²⁹ / 39.9²⁹ |
| odbc-mariadb | default | 4.63²⁵ / 4.63²⁵ | 15.8²⁵ / 15.8²⁵ | 15.8²⁵ / 15.9²⁵ | 26.8²⁵ / 26.8²⁵ |
| odbc-mariadb | tuned | 6.16²⁵ / 6.14²⁵ | 17.4²⁵ / 17.4²⁵ | 29.9²⁵ / 29.9²⁵ | 40.9²⁵ / 40.9²⁵ |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  

### T5 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-aiomysql | default | 224⁵˒²⁶ / 210²⁶ | 221⁵˒²⁶ / 206²⁶ | 201²⁶ / 199²⁶ | 23⁵˒²⁶ / 21.4²⁶ | 21²⁶ / 21.1²⁶ | 2.45⁵˒²⁶ / 2.61²⁶ | 2.57²⁶ / 2.57²⁶ | 18.5⁵˒²⁶ / 17.6²⁶ | 16.9²⁶ / 17²⁶ | 23.1⁵˒²⁶ / 21.4²⁶ |
| py-asyncmy | default | 217⁵˒²⁶ / 198²⁶ | 218⁵˒²⁶ / 197²⁶ | 196²⁶ / 196²⁶ | 21.6⁵˒²⁶ / 19.6²⁶ | 19.6²⁶ / 19.6²⁶ | 2.14⁵˒²⁶ / 1.91²⁶ | 1.92²⁶ / 1.92²⁶ | 17.9⁵˒²⁶ / 16.3²⁶ | 16.3²⁶ / 16.3²⁶ | 21.6⁵˒²⁶ / 19.6²⁶ |
| py-mysqlx | default | 2,282⁵˒²³ / n/a²³ | 2,282⁵˒²³ / n/a²³ | 2,076²³ / n/a²³ | 233⁵˒²³ / n/a²³ | 212²³ / n/a²³ | 26.7⁵˒²³ / n/a²³ | 24.7²³ / n/a²³ | 191⁵˒²³ / n/a²³ | 174²³ / n/a²³ | 233⁵˒²³ / n/a²³ |
| rust-mysql-async | default | 108⁵˒²⁶ / 98.2²⁶ | 111⁵˒²⁶ / 98.2²⁶ | 98²⁶ / 98.2²⁶ | 10.6⁵˒²⁶ / 9.76²⁶ | 9.52²⁶ / 9.77²⁶ | 0.668⁵˒²⁶ / 0.957²⁶ | 0.652²⁶ / 0.961²⁶ | 9.05⁵˒²⁶ / 8.54²⁶ | 8.27²⁶ / 8.55²⁶ | 10.7⁵˒²⁶ / 9.95²⁶ |
| java-r2dbc-mysql | default | 39.5⁵˒²⁶ / 55.1²⁶ | 38.9⁵˒²⁶ / 57.7²⁶ | 79.1²⁶ / 52.1²⁶ | 52.4⁵˒²⁶˒⁴⁰ / 70.3²⁶˒⁴⁰ | 45.6²⁶˒⁴⁰ / 52.8²⁶˒⁴⁰ | 62.5⁵˒²⁶˒⁴⁰ / 52.7²⁶˒⁴⁰ | 38.5²⁶˒⁴⁰ / 61.1²⁶˒⁴⁰ | 41.3⁵˒²⁶˒⁴⁰ / 48.3²⁶˒⁴⁰ | 47.8²⁶˒⁴⁰ / 70.1²⁶˒⁴⁰ | n/a⁵˒²⁶ / n/a²⁶ |
| java-r2dbc-mariadb | default | 26⁵˒²²˒²⁶ / 36.2²⁶ | 37.6⁵˒²²˒²⁶ / 41.8²⁶ | 37.4²²˒²⁶ / 44²⁶ | 34.7⁵˒²²˒²⁶˒⁴⁰ / 42.4²⁶˒⁴⁰ | 38.8²²˒²⁶˒⁴⁰ / 42.4²⁶˒⁴⁰ | 29.6⁵˒¹⁶˒²²˒²⁶˒⁴⁰ / 32²⁶˒⁴⁰ | 34.6¹⁶˒²²˒²⁶˒⁴⁰ / 28.1²⁶˒⁴⁰ | 32.9⁵˒²²˒²⁶˒⁴⁰ / 47.2²⁶˒⁴⁰ | 42¹⁶˒²²˒²⁶˒⁴⁰ / 48.2²⁶˒⁴⁰ | n/a⁵˒²²˒²⁶ / n/a²⁶ |
| perl-dbd-mysql | default | 215⁵ / 196 | 215⁵ / 195 | 196 / 196 | 21.7⁵ / 20.1 | 19.7 / 19.7 | 2.18⁵ / 2.07 | 2.07 / 2.08 | 18.2⁵ / 17 | 17 / 17 | 26.4⁵ / 20.3 |
| perl-dbd-mariadb | default | 228⁵˒²¹ / 207²¹ | 228⁵˒²¹ / 207²¹ | 207²¹ / 207²¹ | 22.1⁵˒²¹ / 20.1²¹ | 20.1²¹ / 20.1²¹ | 2.23⁵˒²¹ / 2.01²¹ | 2.02²¹ / 2.02²¹ | 18⁵˒²¹ / 16.5²¹ | 16.5²¹ / 16.5²¹ | 22.4⁵˒²¹ / 20.2²¹ |
| odbc-mysql | default | 108⁵˒²⁹ / 97.9²⁹ | 108⁵˒²⁹ / 97.9²⁹ | 97.9²⁹ / 97.9²⁹ | 10.7⁵˒²⁹ / 9.79²⁹ | 9.71²⁹ / 9.79²⁹ | 0.957⁵˒²⁹ / 0.898²⁹ | 0.832²⁹ / 0.898²⁹ | 8.94⁵˒²⁹ / 8.22²⁹ | 8.17²⁹ / 8.22²⁹ | n/a⁵˒²⁹ / n/a²⁹ |
| odbc-mariadb | default | 109⁵˒²⁵˒³⁹ / 99²⁵ | 109⁵˒²⁵˒³⁹ / 99²⁵ | 99²⁵˒³⁹ / 99²⁵ | 11.1⁵˒²⁵˒³⁹ / 10.2²⁵ | 10.2²⁵˒³⁹ / 10.2²⁵ | 1.07⁵˒²⁵˒³⁹ / 1.05²⁵ | 0.945²⁵˒³⁹ / 1.05²⁵ | 9.13⁵˒²⁵˒³⁹ / 8.23²⁵ | 8.23²⁵˒³⁹ / 8.23²⁵ | n/a⁵˒²⁵˒³⁹ / n/a²⁵ |

⁵ **Percona converts JSON on every read.** Percona Server (like MySQL) stores JSON in a binary format and converts it to text on every read: about 13× the server CPU of the same bytes as LONGBLOB, and ~10% larger output. The slower send makes most clients spend more CPU per KB than reading the same documents from MariaDB, which stores JSON as text.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  
³⁹ **MariaDB Connector/ODBC on Percona.** Page faults inside Connector/C's result buffering occur only against Percona through this ODBC driver; MariaDB Connector/C used directly shows no difference between the servers. Not traced further. (Validation report: reports/validation.md.)  
⁴⁰ **Java: 15 measured iterations.** Iterations take 7–60 ms here and background JIT-compiler and GC threads add 2–4× spikes to single iterations, so these cells use a minimum warm-up of 40 and the median of 15 measured iterations per process. (Validation report: reports/validation.md.)  

### T6 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | batch | multiparam | sqltext |
|---|---|---|---|---|
| py-aiomysql | default | 0.48²⁶ / 0.48²⁶ | 0.609²⁶ / 0.613²⁶ | 0.285²⁶ / 0.285²⁶ |
| py-asyncmy | default | 0.457²⁶ / 0.457²⁶ | 0.457²⁶ / 0.457²⁶ | 0.129²⁶ / 0.129²⁶ |
| py-mysqlx | default | 3.91²³ / n/a²³ | n/a²³˒²⁷ / n/a²³˒²⁷ | n/a²³ / n/a²³ |
| rust-mysql-async | default | 0²⁶ / 0.645²⁶ | 6.68²⁶ / 6.93²⁶ | 0.129²⁶ / 0.379²⁶ |
| java-r2dbc-mysql | default | 51.1²⁶ / 50.6²⁶ | 53.6²⁶ / 48.5²⁶ | 45.6²⁶ / 46.3²⁶ |
| java-r2dbc-mariadb | default | 45²²˒²⁶ / 41²⁶ | 43.1²²˒²⁶ / 41.5²⁶ | 46.5²²˒²⁶ / 35.8²⁶ |
| perl-dbd-mysql | default | 0.641 / 0.648 | 0.883 / 0.883 | 0.43 / 0.461 |
| perl-dbd-mariadb | default | 0.578²¹ / 0.566²¹ | 0.785²¹ / 0.793²¹ | 0.352²¹ / 0.352²¹ |
| odbc-mysql | default | 0.0664²⁹ / 0.0664²⁹ | 5.57²⁹ / 4.25²⁹ | 0.219²⁹ / 0.215²⁹ |
| odbc-mariadb | default | 0.246²⁵ / 0.488²⁵ | 5.11²⁵ / 5.1²⁵ | 0.293²⁵ / 0.293²⁵ |

²¹ **DBD::MariaDB always negotiates TLS.** mariadb_ssl=0 sets nothing, and MariaDB Connector/C 3.4 underneath negotiates TLS by default; DBD::MariaDB has no attribute that turns it off. Plain connections were made through an option file with ssl-verify-server-cert=0 (read on every connect, included in the cost). Without it a 'plain' connect costs a TLS handshake (about 3.7 ms instead of 0.09 ms). TLS without certificate verification cannot be expressed with its attributes either (refused, or still verified against MariaDB Server); it was set through an option file (ssl-enforce=1, ssl-verify-server-cert=0).  
²² **r2dbc-mariadb needs allowPublicKeyRetrieval on Percona.** r2dbc-mariadb has no caching_sha2_password fast-auth path over plain TCP: it always asks for the server's RSA key, which it refuses to fetch unless allowPublicKeyRetrieval=true. With it, every plain connection includes an RSA key exchange.  
²³ **mysqlx (Python): compression disabled.** With its default (zstd compression preferred) mysqlx-connector-python 26.10 failed on every connection against Percona Server 9.7 ('Already at the end of a Zstandard frame'); measured with compression disabled. TLS for X sessions is reported in Mysqlx_ssl_cipher.  
²⁴ **@mysql/xdevapi: TLS cells only.** @mysql/xdevapi 8.0.35 is the last published release. Over plain TCP its SHA256_MEMORY authentication is refused by Percona Server 9.7 for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), so only TLS cells were measured. JSON columns come back parsed into objects (reading 20 × 1,000 × 100 KB documents took about 145 s of CPU), so JSON reads are n/a.  
²⁵ **MariaDB Connector/ODBC TLS default.** Built on MariaDB Connector/C 3.4, which uses TLS by default; plain connections set SSLVERIFY=0 in the connection string.  
²⁶ **Async drivers.** Each test is one coroutine / reactive pipeline run to completion per iteration (Python: default asyncio loop; Rust: tokio current-thread runtime; Java: Reactor on the drivers' Netty event loops, blocked on per query). Event-loop and scheduling overhead is part of the measured client CPU.  
²⁷ **mysqlx (Python) cannot bind floats.** mysqlx-connector-python 26.10 raises AttributeError inside build_value when a Python float is bound to session.sql(...).bind(); integers and strings bind. The CRUD insert (batch variant) accepts floats.  
²⁹ **MySQL Connector/ODBC needs PLUGIN_DIR.** Like Connector/C++, Oracle's ODBC driver does not find its client authentication plugins on its own (mysql_native_password, used by MariaDB) and needs PLUGIN_DIR in the connection string. Uses the ANSI driver (libmyodbc26a) with the ANSI ODBC API.  
