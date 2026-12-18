# PostgreSQL drivers — client CPU and memory

> **AI-generated results.** This benchmark was designed, run and analyzed with an AI assistant (Claude). Results and findings have been spot-checked by a person, but not every number and explanation has been verified in detail, and some may be wrong. The code and raw data are published so you can verify anything here; please report problems as [issues](https://github.com/Percona-Lab/sql-driver-benchmark/issues).

The MySQL/MariaDB benchmark repeated for PostgreSQL: the same host, tests, touch rules and steady-state method, 19 drivers
in nine languages plus six Tier 3 drivers (asyncio, async Rust, R2DBC, Perl DBI, ODBC). Frameworks on PostgreSQL:
[pg-frameworks.md](pg-frameworks.md); MySQL compared with PostgreSQL: [mysql-vs-pg.md](mysql-vs-pg.md); where the CPU
goes: [pg-profiles.md](pg-profiles.md); anomalies checked: [validation](validation.md#postgresql).

| | |
|---|---|
| Servers | Percona Distribution for PostgreSQL 18.7.1 (`pg18`) and 19.0.1 (`pg19`), one at a time, same host and CPU pinning as the MySQL servers |
| Client library | libpq 19.0.1 for every libpq-based stack |
| Config | `shared_buffers=16GB`, `synchronous_commit=off`, `wal_level=minimal` (the MySQL settings' counterparts); SCRAM-SHA-256 (4,096 iterations, the default); same TLS certificate as MySQL |
| Run | 2026-12-04 → 2026-12-13 (timed runs, memory pass), profiling pass 2026-12-14 on PG 18 |
| Method | [SPEC.md](../SPEC.md) and the PostgreSQL differences in [SPEC-PG.md](../SPEC-PG.md) |

OS packages: Ubuntu's unattended upgrades applied patch releases during the run (glibc 2.43 on Dec 9, PHP 8.5.4 on
Dec 10, .NET runtime 10.0.15 → 10.0.16 on Dec 11) and restarted PostgreSQL once (Dec 9; the 7 cells it interrupted
were rerun). PostgreSQL and libpq did not change; automatic upgrades were then disabled on the host.

All numbers are **client CPU per operation** (user + kernel, whole process, GC and JIT threads included), median of 5
fresh processes, in steady state, shown as **PG 18 / PG 19**; memory tables come from a separate memory pass.
Interactive version: https://percona-lab.github.io/sql-driver-benchmark/ · Method: [SPEC.md](../SPEC.md) ·
host pitfalls we found and fixed: [measurement-pitfalls](../docs/measurement-pitfalls.md) · anomalies checked and explained: [validation](validation.md).

**Memory measures.** *Memory for the work* is the peak resident memory during a measured iteration minus the memory at its
start. It reads near zero when a runtime keeps freed memory between iterations (Python's allocator, garbage-collected heaps),
so for those *memory growth* is the better measure: the highest peak minus the memory right after connecting, before warm-up.
Growth of JIT/GC runtimes includes heap the runtime chose to keep (the JVM sizes its heap up to a quarter of RAM by default).

**PG 18 or PG 19 makes no difference to client CPU.** Across the 1797 cells measured on both, PG 19 ÷ PG 18 has a
median of 0.999 (80% of cells between 0.97 and 1.01). The prose quotes PG 18; the tables show both. The
exceptions are drivers whose CPU follows the server's speed (Npgsql, below): PG 19 sends `bytea` values with about a
third of PG 18's server CPU (1,050 → 355 ns/KB of
server CPU for 100 KB values read in binary format).

## Key findings

**1. Connecting is dominated by the SCRAM login, and libpq's SCRAM is slow.**
- A plain TCP connect costs 2,060 µs of client CPU with libpq, 41.3 µs with trust
  authentication. Every libpq-based driver pays the same (psycopg2 2,124, pgsql 2,068,
  pg gem 2,178 µs). The SCRAM-SHA-256 client derives the key with 4,096 HMAC-SHA-256 rounds (PBKDF2) on every
  connect; the server stores the derived keys and does not repeat it.
- **libpq re-initializes HMAC in every round:** 77.4% of its connect CPU is `pg_hmac_init` → `HMAC_Init_ex`,
  52.4% is OpenSSL 3 looking up the SHA-256 implementation by name (`EVP_MD_fetch`: name hashing and
  read locks) each time, and only 19.9% is computing SHA-256. Drivers that keep the HMAC state pay a third:
  pgx 688, lib/pq 673, sqlx 703, pg8000
  655 µs (pg8000 calls OpenSSL's PBKDF2 once). Fetching the digest once, or setting the HMAC key
  once per connect, would cut libpq's connect CPU by most of this. **postgres.js skips the work on repeated connects:** it
  caches the derived key per password, salt and iteration count (the server sends the same salt for a user every time),
  so its SCRAM connect costs 316 µs, about the same as with trust
  (263 µs). Any driver could do the same.
- The server side of a connect is a new backend process: 1,370 µs of server CPU with SCRAM and
  1,368 µs with trust, against 46 µs for a Percona Server connect.
  Wall time per libpq connect: 2,747 µs with SCRAM, 718 µs with trust.
- TLS adds about 588 µs to libpq
  (2,648 µs; verified 2,765). Direct TLS negotiation (PostgreSQL 17+) saves a round
  trip, not CPU: 2,668 µs.

**2. Point selects: libpq is cheapest; protocol choices decide the rest.**
- libpq 4.26 µs (unnamed statement), 4.22 µs prepared; pgsql
  4.47, PDO_pgsql 4.5, libpqxx 4.61,
  pgjdbc 4.46 µs.
- **The Rust `postgres` crate** sends Parse and Describe and waits for the answer before every unprepared query:
  15.7 µs, against 5.61 µs with a prepared statement.
- **pgx prepares every distinct SQL text** (its default statement cache): a query with the id in the text costs
  17.7 µs, with a bound parameter 5.97 µs.
- pg8000 40 µs (it prepares and caches every statement in pure Python); psycopg 3
  8.73, psycopg2 5.71 µs.

**3. Npgsql burns CPU while it waits for the server.** Its synchronous API runs on .NET's asynchronous socket engine: a
completed receive goes from the socket thread to a thread-pool worker and back to the caller, and the waiting threads
spin before they sleep. A point select costs 20.8 µs (MySqlConnector on MySQL:
5.38 µs) with client CPU equal to wall time; 51.4% of the
samples are on the thread-pool worker, 36.2% in `sched_yield`. The CPU it uses therefore grows with
server latency: reading 100 KB `bytea` values costs 1,042 ns/KB against PG 18 and
353 against the faster PG 19.

**4. Rows: libpq and pgjdbc are the cheapest; streaming one row at a time is expensive.**
- 1M rows buffered: libpq 27.9 ns/row text, 20.1 binary; pgjdbc
  32; pgx 53.8 (it always streams); psycopg2
  67.9; node-postgres 239.
- libpq's single-row mode makes a result object per row: 69.9 ns/row; chunked mode
  (PostgreSQL 17 libpq, 1,000 rows per result) 25.5. psycopg 3's `stream()`
  uses single-row mode by default (926 ns/row); with `size=1000` it uses chunks
  (78.5).
- Wide rows (100 mixed columns): libpq 24.9 ns/cell, pgx 34.3 (binary),
  Rust `postgres` 33.8, pgjdbc 63.4.

**5. `bytea` in text format costs 4–5× binary.** In text format the server sends `bytea` hex-encoded and the client
decodes it: libpq 1,954 ns/KB (PQunescapeBytea is 64.2% of the profile for 100 KB
values) against 407 in binary format. Drivers that read text by default pay it:
PDO_pgsql 2,411, pg gem 2,158, pgjdbc with a plain Statement
1,444, lib/pq 1,566; binary-format drivers do not: pgx
535, Rust `postgres` 405, sqlx 394 ns/KB.
`jsonb` text is 10% larger than the stored document (the server adds spaces) and costs libpq
471 ns/KB.

**6. Bulk insert: COPY is the cheapest path.** Per 1,000 rows: libpq COPY 56 µs, one multi-row INSERT
with bound parameters 93, app-built SQL text 65.3, pipeline mode (1,000
single-row INSERTs per sync) 220. pgjdbc: COPY 67.1, batch
218 µs (with `reWriteBatchedInserts` 142).

**7. Tier 3.** asyncpg point select 15.7 µs, rows 145 ns/row
(binary); psycopg async 21.3 µs; tokio-postgres 5.3 µs
prepared; r2dbc-postgresql 10.9 µs; DBD::Pg 4.95 µs;
psqlODBC 5 µs.

**Driver quirks found while building the runners** (each is a note under the tables): TypeORM switches to node-postgres's
native client whenever `pg-native` is installed, and that client ignores `ssl: false` and negotiates TLS; Ubuntu's libpqxx
7.10.0 package double-frees at process exit (we built 8.0.2); the precompiled `pg` gem bundles its own libpq 18 (we built
it against libpq 19); direct TLS needs the `postgresql` ALPN protocol, which the Rust `postgres` crate and asyncpg do not
set on their own; node-postgres, postgres.js, sqlx, pg8000 and lib/pq have no direct TLS negotiation.

## What "tuned" changes

Every "tuned" result uses exactly these changes from the library defaults (server settings are never tuned). Stacks not listed have no tuned configuration.



## Tables

Superscript numbers mark results with a note; the notes follow each table.

### T1 — client CPU, µs/connect (PG 18 / PG 19)

| stack | config | socket | tcp | tcp@trust | tls | tls-direct | tls-verify |
|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 693⁴²˒⁴⁴ / 693⁴²˒⁴⁴ | 703⁴²˒⁴⁴ / 706⁴²˒⁴⁴ | 20.7⁴⁴ / 20.7⁴⁴ | 840⁴² / 839⁴² | n/a⁴² / n/a⁴² | 888⁴² / 887⁴² |
| c-libpq | default | 2,030⁴²˒⁴³˒⁴⁴ / 2,049⁴²˒⁴³˒⁴⁴ | 2,060⁴²˒⁴³˒⁴⁴ / 2,060⁴²˒⁴³˒⁴⁴ | 41.3⁴⁴ / 41.4⁴⁴ | 2,648⁴²˒⁴³ / 2,646⁴²˒⁴³ | 2,668⁴²˒⁴³ / 2,647⁴²˒⁴³ | 2,765⁴²˒⁴³ / 2,779⁴²˒⁴³ |
| cpp-libpqxx | default | 2,029⁴²˒⁴³˒⁴⁴ / 2,038⁴²˒⁴³˒⁴⁴ | 2,049⁴²˒⁴³˒⁴⁴ / 2,048⁴²˒⁴³˒⁴⁴ | 41.5⁴⁴ / 41.6⁴⁴ | 2,694⁴²˒⁴³ / 2,677⁴²˒⁴³ | 2,660¹⁵˒⁴²˒⁴³ / 2,637⁴²˒⁴³ | 2,772⁴²˒⁴³ / 2,882⁴²˒⁴³ |
| go-pgx | default | 672⁴²˒⁴⁴ / 672⁴²˒⁴⁴ | 688⁴²˒⁴⁴ / 688⁴²˒⁴⁴ | 45.4⁴⁴ / 45⁴⁴ | 950⁴² / 951⁴² | 946⁴² / 945⁴² | 1,060⁴² / 1,060⁴² |
| go-pgx-stdlib | default | 685⁴²˒⁴⁴ / 685⁴²˒⁴⁴ | 702⁴²˒⁴⁴ / 701⁴²˒⁴⁴ | 48.3⁴⁴ / 47.7⁴⁴ | 964⁴² / 966⁴² | 960⁴² / 958⁴² | 1,077⁴² / 1,077⁴² |
| go-lib-pq | default | 657⁴²˒⁴⁴ / 657⁴²˒⁴⁴ | 673⁴²˒⁴⁴ / 674⁴²˒⁴⁴ | 29.7⁴⁴ / 29.6⁴⁴ | 931⁴² / 930⁴² | n/a⁴² / n/a⁴² | 1,067⁴² / 1,066⁴² |
| go-lib-pq | tuned | 657⁴²˒⁴⁴ / 657⁴²˒⁴⁴ | 673⁴²˒⁴⁴ / 674⁴²˒⁴⁴ | 29.6⁴⁴ / 29.7⁴⁴ | 929⁴² / 930⁴² | n/a⁴² / n/a⁴² | 1,067⁴² / 1,067⁴² |
| java-pgjdbc | default | n/a⁴²˒⁴⁴ / n/a⁴²˒⁴⁴ | 894⁴²˒⁴⁴ / 895⁴²˒⁴⁴ | 42.7⁴⁴ / 42⁴⁴ | 2,034⁴² / 2,035⁴² | 2,056⁴² / 2,059⁴² | 2,212⁴² / 2,140⁴² |
| rust-postgres | default | 949⁴²˒⁴⁴ / 948⁴²˒⁴⁴ | 960⁴²˒⁴⁴ / 960⁴²˒⁴⁴ | 27⁴⁴ / 27.2⁴⁴ | 1,385⁴² / 1,386⁴² | 1,385⁴² / 1,385⁴² | 1,431⁴² / 1,432⁴² |
| dotnet-npgsql | default | 742⁴²˒⁴⁴ / 711⁴²˒⁴⁴ | 743⁴²˒⁴⁴ / 744⁴²˒⁴⁴ | 95.7⁴⁴ / 93.1⁴⁴ | 1,747⁴² / 1,750⁴² | 1,683⁴² / 1,677⁴² | 1,930⁴² / 1,931⁴² |
| node-pg | default | 645⁴²˒⁴⁴ / 647⁴²˒⁴⁴ | 709⁴²˒⁴⁴ / 709⁴²˒⁴⁴ | 47.5⁴⁴ / 47.4⁴⁴ | 1,502⁴² / 1,496⁴² | n/a⁴² / n/a⁴² | 1,680⁴² / 1,678⁴² |
| node-pg | tuned | 646⁴²˒⁴⁴ / 646⁴²˒⁴⁴ | 708⁴²˒⁴⁴ / 709⁴²˒⁴⁴ | 47.5⁴⁴ / 47⁴⁴ | 1,497⁴² / 1,498⁴² | n/a⁴² / n/a⁴² | 1,677⁴² / 1,680⁴² |
| node-pg-native | default | 1,874⁴²˒⁴³˒⁴⁴ / 1,872⁴²˒⁴³˒⁴⁴ | 1,945⁴²˒⁴³˒⁴⁴ / 1,945⁴²˒⁴³˒⁴⁴ | 71.9⁴⁴ / 72.2⁴⁴ | 2,566⁴²˒⁴³ / 2,568⁴²˒⁴³ | 2,567⁴²˒⁴³ / 2,572⁴²˒⁴³ | 2,670⁴²˒⁴³ / 2,670⁴²˒⁴³ |
| node-pg-native | tuned | 1,875⁴²˒⁴³˒⁴⁴ / 1,873⁴²˒⁴³˒⁴⁴ | 1,947⁴²˒⁴³˒⁴⁴ / 1,947⁴²˒⁴³˒⁴⁴ | 72.3⁴⁴ / 72.3⁴⁴ | 2,566⁴²˒⁴³ / 2,570⁴²˒⁴³ | 2,568⁴²˒⁴³ / 2,571⁴²˒⁴³ | 2,668⁴²˒⁴³ / 2,670⁴²˒⁴³ |
| node-postgres-js | default | 246¹⁵˒⁴²˒⁴⁴˒⁵⁵ / 277¹⁵˒⁴²˒⁴⁴˒⁵⁵ | 316⁴²˒⁴⁴˒⁵⁵ / 322⁴²˒⁴⁴˒⁵⁵ | 263⁴⁴˒⁵⁵ / 264⁴⁴˒⁵⁵ | 1,204⁴²˒⁵⁵ / 1,205⁴²˒⁵⁵ | n/a⁴²˒⁵⁵ / n/a⁴²˒⁵⁵ | 1,373⁴²˒⁵⁵ / 1,378⁴²˒⁵⁵ |
| node-postgres-js | tuned | 245¹⁵˒⁴²˒⁴⁴˒⁵⁵ / 277¹⁵˒⁴²˒⁴⁴˒⁵⁵ | 316⁴²˒⁴⁴˒⁵⁵ / 319⁴²˒⁴⁴˒⁵⁵ | 264⁴⁴˒⁵⁵ / 266⁴⁴˒⁵⁵ | 1,203⁴²˒⁵⁵ / 1,202⁴²˒⁵⁵ | n/a⁴²˒⁵⁵ / n/a⁴²˒⁵⁵ | 1,375⁴²˒⁵⁵ / 1,376⁴²˒⁵⁵ |
| php-pgsql | default | 2,113⁴²˒⁴³˒⁴⁴ / 2,104⁴²˒⁴³˒⁴⁴ | 2,068⁴²˒⁴³˒⁴⁴ / 2,071⁴²˒⁴³˒⁴⁴ | 42⁴⁴ / 42.1⁴⁴ | 2,665⁴²˒⁴³ / 2,730⁴²˒⁴³ | 2,667⁴²˒⁴³ / 2,658⁴²˒⁴³ | 2,793⁴²˒⁴³ / 2,797⁴²˒⁴³ |
| php-pgsql | tuned | 2,106⁴²˒⁴³˒⁴⁴ / 2,103⁴²˒⁴³˒⁴⁴ | 2,069⁴²˒⁴³˒⁴⁴ / 2,072⁴²˒⁴³˒⁴⁴ | 42⁴⁴ / 42.2⁴⁴ | 2,665⁴²˒⁴³ / 2,731⁴²˒⁴³ | 2,666⁴²˒⁴³ / 2,656⁴²˒⁴³ | 2,793⁴²˒⁴³ / 2,795⁴²˒⁴³ |
| php-pdo-pgsql | default | 2,163⁴²˒⁴³˒⁴⁴ / 2,161⁴²˒⁴³˒⁴⁴ | 2,059⁴²˒⁴³˒⁴⁴ / 2,072⁴²˒⁴³˒⁴⁴ | 42.6⁴⁴ / 42.8⁴⁴ | 2,671⁴²˒⁴³ / 2,664⁴²˒⁴³ | 2,668⁴²˒⁴³ / 2,665⁴²˒⁴³ | 2,785⁴²˒⁴³ / 2,796⁴²˒⁴³ |
| php-pdo-pgsql | tuned | 2,159⁴²˒⁴³˒⁴⁴ / 2,177⁴²˒⁴³˒⁴⁴ | 2,056⁴²˒⁴³˒⁴⁴ / 2,067⁴²˒⁴³˒⁴⁴ | 42.7⁴⁴ / 42.7⁴⁴ | 2,665⁴²˒⁴³ / 2,666⁴²˒⁴³ | 2,670⁴²˒⁴³ / 2,666⁴²˒⁴³ | 2,785⁴²˒⁴³ / 2,794⁴²˒⁴³ |
| rb-pg | default | 2,128⁴²˒⁴³˒⁴⁴ / 2,132⁴²˒⁴³˒⁴⁴ | 2,178⁴²˒⁴³˒⁴⁴ / 2,184⁴²˒⁴³˒⁴⁴ | 158⁴⁴ / 158⁴⁴ | 2,876⁴²˒⁴³ / 2,880⁴²˒⁴³ | 2,885⁴²˒⁴³ / 2,873⁴²˒⁴³ | 2,996⁴²˒⁴³ / 2,997⁴²˒⁴³ |
| rb-pg | tuned | 2,133⁴²˒⁴³˒⁴⁴ / 2,130⁴²˒⁴³˒⁴⁴ | 2,180⁴²˒⁴³˒⁴⁴ / 2,188⁴²˒⁴³˒⁴⁴ | 157⁴⁴ / 158⁴⁴ | 2,877⁴²˒⁴³ / 2,885⁴²˒⁴³ | 2,888⁴²˒⁴³ / 2,874⁴²˒⁴³ | 2,997⁴²˒⁴³ / 2,998⁴²˒⁴³ |
| py-psycopg2 | default | 2,047⁴²˒⁴³˒⁴⁴ / 2,047⁴²˒⁴³˒⁴⁴ | 2,124¹⁵˒⁴²˒⁴³˒⁴⁴ / 2,115⁴²˒⁴³˒⁴⁴ | 53.4⁴⁴ / 53⁴⁴ | 2,725⁴²˒⁴³ / 2,706⁴²˒⁴³ | 2,716⁴²˒⁴³ / 2,710⁴²˒⁴³ | 2,834⁴²˒⁴³ / 2,838⁴²˒⁴³ |
| py-psycopg | default | 2,078⁴²˒⁴³˒⁴⁴ / 2,082⁴²˒⁴³˒⁴⁴ | 2,139⁴²˒⁴³˒⁴⁴ / 2,143⁴²˒⁴³˒⁴⁴ | 119⁴⁴ / 120⁴⁴ | 2,840⁴²˒⁴³ / 2,845⁴²˒⁴³ | 2,843⁴²˒⁴³ / 2,858⁴²˒⁴³ | 2,967⁴²˒⁴³ / 2,971⁴²˒⁴³ |
| py-psycopg-pure | default | 2,168⁴²˒⁴³˒⁴⁴ / 2,166⁴²˒⁴³˒⁴⁴ | 2,229⁴²˒⁴³˒⁴⁴ / 2,229⁴²˒⁴³˒⁴⁴ | 207⁴⁴ / 207⁴⁴ | 2,956⁴²˒⁴³ / 2,960⁴²˒⁴³ | 2,953⁴²˒⁴³ / 2,957⁴²˒⁴³ | 3,080⁴²˒⁴³ / 3,083⁴²˒⁴³ |
| py-pg8000 | default | 621⁴²˒⁴⁴ / 621⁴²˒⁴⁴ | 655⁴²˒⁴⁴ / 654⁴²˒⁴⁴ | 64.4⁴⁴ / 65.1⁴⁴ | 4,343⁴² / 4,334⁴² | n/a⁴² / n/a⁴² | 1,472⁴² / 1,468⁴² |
| py-asyncpg | default | 648⁴²˒⁴⁴ / 646⁴²˒⁴⁴ | 722⁴²˒⁴⁴ / 721⁴²˒⁴⁴ | 175⁴⁴ / 174⁴⁴ | 4,338⁴² / 4,332⁴² | 4,312⁴² / 4,306⁴² | 1,649⁴² / 1,649⁴² |
| py-psycopg-async | default | 2,121⁴²˒⁴³˒⁴⁴ / 2,128⁴²˒⁴³˒⁴⁴ | 2,196⁴²˒⁴³˒⁴⁴ / 2,210⁴²˒⁴³˒⁴⁴ | 151⁴⁴ / 150⁴⁴ | 2,953⁴²˒⁴³ / 2,991⁴²˒⁴³ | 2,946⁴²˒⁴³ / 2,986⁴²˒⁴³ | 3,087⁴²˒⁴³ / 3,117⁴²˒⁴³ |
| rust-tokio-postgres | default | 951⁴²˒⁴⁴ / 951⁴²˒⁴⁴ | 966⁴²˒⁴⁴ / 967⁴²˒⁴⁴ | 23.9⁴⁴ / 24⁴⁴ | 4,338⁴² / 4,335⁴² | 4,336⁴² / 4,326⁴² | 4,405⁴² / 4,403⁴² |
| java-r2dbc-postgresql | default | 1,106⁴²˒⁴⁴ / 1,111⁴²˒⁴⁴ | 1,198⁴²˒⁴⁴ / 1,203⁴²˒⁴⁴ | 319⁴⁴ / 324¹⁵˒⁴⁴ | 2,464⁴² / 2,408⁴² | n/a⁴² / n/a⁴² | 2,488⁴² / 2,422¹⁶˒⁴² |
| perl-dbd-pg | default | 2,049⁴²˒⁴³˒⁴⁴ / 2,059⁴²˒⁴³˒⁴⁴ | 2,087⁴²˒⁴³˒⁴⁴ / 2,103⁴²˒⁴³˒⁴⁴ | 67.8⁴⁴ / 69.6⁴⁴ | 2,759⁴²˒⁴³ / 2,790⁴²˒⁴³ | 2,757⁴²˒⁴³ / 2,796⁴²˒⁴³ | 2,868⁴²˒⁴³ / 2,902⁴²˒⁴³ |
| odbc-psqlodbc | default | 2,142⁴²˒⁴³˒⁴⁴ / 2,161⁴²˒⁴³˒⁴⁴ | 2,165⁴²˒⁴³˒⁴⁴ / 2,178⁴²˒⁴³˒⁴⁴ | 151⁴⁴ / 150⁴⁴ | 2,822⁴²˒⁴³ / 2,864⁴²˒⁴³ | 2,825⁴²˒⁴³ / 2,876⁴²˒⁴³ | 2,945⁴²˒⁴³ / 2,989⁴²˒⁴³ |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴² **SCRAM login on the client.** PostgreSQL's default SCRAM-SHA-256 login makes the client derive its key with 4,096 PBKDF2 (HMAC-SHA-256) rounds on every connect; the server stores derived keys and does not repeat it. Compare the tcp@trust variant (trust authentication) for the cost of the connect itself.  
⁴³ **libpq re-initializes HMAC in every PBKDF2 round.** libpq calls pg_hmac_init in each of the 4,096 rounds, and OpenSSL 3 looks up the SHA-256 implementation by name each time (EVP_MD_fetch): 77% of a libpq connect, of which only about 20% is SHA-256 itself. Drivers that keep the HMAC state (pgx, lib/pq, sqlx, pg8000) need about a third. (Validation report: reports/validation.md.)  
⁴⁴ **A server process per connection.** Each PostgreSQL connection forks a backend process: about 1.4 ms of server CPU per connect, with any authentication method.  
⁵⁵ **postgres.js caches the SCRAM key.** postgres.js keeps the PBKDF2 result (the salted password) per password, salt and iteration count, up to 64 entries per process; the server sends the same salt for a user on every login, so repeated connects skip the 4,096 rounds. Its SCRAM connect costs about what a trust connect costs.  

### T2 — client CPU, µs/query (PG 18 / PG 19)

| stack | config | literal | param | prepared |
|---|---|---|---|---|
| rust-sqlx | default | 5.23 / 5.21 | 10.1 / 10.1 | 5.14 / 5.19 |
| c-libpq | default | 4.12 / 4.11 | 4.26 / 4.26 | 4.22 / 4.21 |
| cpp-libpqxx | default | 4.37 / 4.39 | 4.61 / 4.61 | 4.53 / 4.53 |
| go-pgx | default | 17.7⁴⁸ / 17.7⁴⁸ | 5.97 / 6.03 | 6 / 5.94 |
| go-pgx-stdlib | default | 18.3⁴⁸ / 18.3⁴⁸ | 6.75 / 6.75 | 7.13 / 7.13 |
| go-lib-pq | default | 6.16 / 6.1 | 11.8 / 11.8 | 6.38 / 6.36 |
| go-lib-pq | tuned | 6.14 / 6.11 | 6.31 / 6.35 | 6.41 / 6.39 |
| java-pgjdbc | default | 4.83 / 4.85 | 4.46 / 4.48 | 4.45 / 4.48 |
| rust-postgres | default | 15.7⁴⁹ / 15.7⁴⁹ | 15.7⁴⁹ / 15.8⁴⁹ | 5.61 / 5.61 |
| dotnet-npgsql | default | 20.6⁴⁵ / 20.6⁴⁵ | 20.8⁴⁵ / 20.3⁴⁵ | 14⁴⁵ / 14.2⁴⁵ |
| dotnet-npgsql | tuned | 20.7⁴⁵ / 21⁴⁵ | 13.9⁴⁵ / 13.8⁴⁵ | 13.9⁴⁵ / 14.1⁴⁵ |
| node-pg | default | 8.8 / 8.82 | 9.51 / 9.5 | 9.69 / 9.71 |
| node-pg | tuned | 9.05 / 9.05 | 9.73 / 9.76 | 9.69 / 9.67 |
| node-pg-native | default | 9.32 / 9.35 | 9.62 / 9.62 | 10 / 10 |
| node-pg-native | tuned | 9.58 / 9.56 | 9.88 / 9.89 | 10 / 9.99 |
| node-postgres-js | default | 7.89 / 7.86 | 8.3 / 8.31 | n/a / n/a |
| node-postgres-js | tuned | 7.87 / 7.85 | 8.3 / 8.32 | n/a / n/a |
| php-pgsql | default | 4.29 / 4.29 | 4.47 / 4.48 | 4.41 / 4.44 |
| php-pgsql | tuned | 4.29 / 4.3 | 4.47 / 4.47 | 4.43 / 4.43 |
| php-pdo-pgsql | default | 12.8 / 12.8 | 4.5 / 4.52 | n/a / n/a |
| php-pdo-pgsql | tuned | 12.7 / 12.8 | 4.5 / 4.51 | n/a / n/a |
| rb-pg | default | 5.37 / 5.35 | 5.63 / 5.59 | 5.58 / 5.57 |
| rb-pg | tuned | 5.2 / 5.16 | 5.46 / 5.44 | 5.38 / 5.4 |
| py-psycopg2 | default | 5.09 / 5.14 | 5.71 / 5.7 | n/a / n/a |
| py-psycopg | default | 8.88 / 8.94 | 8.73 / 8.7 | 8.66 / 8.67 |
| py-psycopg-pure | default | 20 / 20 | 20.4 / 20.4 | 20.5 / 20.4 |
| py-pg8000 | default | 10.6 / 10.7 | 40 / 40 | n/a / n/a |
| py-asyncpg | default | 46.8 / 46.1 | 15.7 / 15.6 | 15 / 14.9 |
| py-psycopg-async | default | 22.3 / 22.1 | 21.3 / 20.9 | 21.3 / 21 |
| rust-tokio-postgres | default | 14⁴⁹ / 14⁴⁹ | 14.1⁴⁹ / 14.1⁴⁹ | 5.3 / 5.32 |
| java-r2dbc-postgresql | default | 9.91 / 9.95 | 10.9 / 10.9 | n/a / n/a |
| perl-dbd-pg | default | 7.6 / 7.6 | 4.95 / 4.98 | n/a / n/a |
| odbc-psqlodbc | default | 6.44 / 6.48 | 5 / 4.99 | n/a / n/a |

⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁸ **pgx prepares every distinct SQL text.** pgx's default query mode prepares and caches each SQL text; a query with the id in the text is a new statement every time (Parse, Describe, then Bind/Execute).  
⁴⁹ **An extra round trip per unprepared query.** The postgres crate sends Parse and Describe and waits for the answer before binding each unprepared query; a prepared statement (variant prepared) avoids it.  

### T3 — client CPU, ns/row (PG 18 / PG 19)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 208 / 208 | 198 / 197 | 209 / 208 | 213 / 213 | 203 / 204 | 208 / 207 |
| c-libpq | default | 20.1 / 20 | 61.1 / 61.6 | 27.9 / 27.7 | 30.8 / 30.8 | 69.9 / 70.2 | 80.7 / 80.3 |
| c-libpq | tuned | n/a / n/a | 16.8 / 16.8 | n/a / n/a | n/a / n/a | 25.5 / 25.4 | 26 / 25.9 |
| cpp-libpqxx | default | n/a / n/a | n/a / n/a | 30.7 / 30.1 | 32.9 / 33 | 25.3 / 25.2 | 26.1 / 26.1 |
| go-pgx | default | n/a / n/a | 53.8 / 53.6 | n/a / n/a | n/a / n/a | 65.1 / 64.4 | 68.6 / 68.6 |
| go-pgx-stdlib | default | n/a / n/a | 124 / 123 | n/a / n/a | n/a / n/a | 140 / 140 | 143 / 143 |
| go-lib-pq | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 130 / 128 | 132 / 131 |
| go-lib-pq | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 128 / 130 | 133 / 132 |
| java-pgjdbc | default | 24.6¹⁵˒¹⁶ / 25.1¹⁶ | 28.7 / 28.4 | 32¹⁶ / 31.6¹⁶ | 36.9¹⁶ / 36.8¹⁶ | 34.8 / 34.9 | 45 / 46.4 |
| rust-postgres | default | 129 / 129 | 352 / 352 | 143 / 143 | 148 / 148 | n/a / n/a | n/a / n/a |
| dotnet-npgsql | default | n/a⁴⁵ / n/a⁴⁵ | 61.9¹⁵˒⁴⁵ / 60.6⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| node-pg | default | n/a / n/a | n/a / n/a | 239¹⁶ / 235¹⁶ | 252¹⁵˒¹⁶ / 268¹⁵˒¹⁶ | 336 / 318¹⁵ | 366 / 369 |
| node-pg | tuned | n/a / n/a | n/a / n/a | 274¹⁵˒¹⁶ / 281¹⁶ | 268¹⁶ / 263¹⁶ | 312 / 306 | 354 / 364 |
| node-pg-native | default | n/a / n/a | n/a / n/a | 144¹⁶ / 144 | 147¹⁶ / 147¹⁶ | n/a / n/a | n/a / n/a |
| node-pg-native | tuned | n/a / n/a | n/a / n/a | 166¹⁶ / 166¹⁶ | 169¹⁶ / 169¹⁶ | n/a / n/a | n/a / n/a |
| node-postgres-js | default | n/a / n/a | n/a / n/a | 116¹⁵˒¹⁶ / 101¹⁶ | 103¹⁶ / 103¹⁶ | 41.5 / 41.4 | 44.6 / 44.5 |
| node-postgres-js | tuned | n/a / n/a | n/a / n/a | 131¹⁶ / 133¹⁶ | 134¹⁶ / 133¹⁶ | 42.4 / 42.3 | 45.4 / 45.4 |
| php-pgsql | default | n/a / n/a | n/a / n/a | 84.2 / 84.2 | 87.2 / 87.7 | 74.8 / 74.7 | 79.8 / 79.5 |
| php-pgsql | tuned | n/a / n/a | n/a / n/a | 70.7 / 70.4 | 74.1 / 74.3 | 61.5 / 61.6 | 65.9 / 66.3 |
| php-pdo-pgsql | default | n/a / n/a | n/a / n/a | 78.6 / 78.4 | 81.6 / 81.8 | 133 / 135 | 145 / 146 |
| php-pdo-pgsql | tuned | n/a / n/a | n/a / n/a | 70.9 / 71 | 73.2 / 73.6 | 113 / 115 | 128 / 129 |
| rb-pg | default | 117 / 117 | 229 / 229 | 165 / 163 | 169 / 167 | 195 / 195 | 178¹⁶ / 180¹⁶ |
| rb-pg | tuned | 61.7 / 61.4 | 229¹⁶ / 230¹⁶ | 96 / 95.9 | 99 / 99.5 | 196 / 195 | 178¹⁶ / 182¹⁶ |
| py-psycopg2 | default | n/a / n/a | n/a / n/a | 67.9 / 67.8 | 71.4 / 71 | 62.9 / 63 | 66.2 / 65.3 |
| py-psycopg | default | 206 / 204 | 905 / 906 | 215 / 217 | 218 / 217 | 926 / 932 | 932 / 936 |
| py-psycopg | tuned | n/a / n/a | 68.1 / 68.5 | n/a / n/a | n/a / n/a | 78.5 / 78.4 | 82.3 / 82 |
| py-psycopg-pure | default | 2,256 / 2,204 | 5,148 / 5,126 | 2,235 / 2,242 | 2,235 / 2,236 | 5,104 / 5,105 | 5,161 / 5,162 |
| py-psycopg-pure | tuned | n/a / n/a | 1,569 / 1,574 | n/a / n/a | n/a / n/a | 1,580 / 1,559 | 1,570 / 1,573 |
| py-pg8000 | default | n/a / n/a | n/a / n/a | 1,235 / 1,240 | 1,223 / 1,241 | n/a / n/a | n/a / n/a |
| py-asyncpg | default | 145 / 146 | 359 / 356 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| py-psycopg-async | default | 104 / 104 | 1,409 / 1,400 | 115 / 115 | 117 / 116 | 1,436 / 1,433 | 1,443 / 1,436 |
| rust-tokio-postgres | default | 130 / 130 | 102 / 102 | 148 / 149 | 153 / 153 | n/a / n/a | n/a / n/a |
| java-r2dbc-postgresql | default | 332 / 331¹⁵ | 294 / 304 | 328 / 329 | 329¹⁶ / 322¹⁵˒¹⁶ | 295 / 295 | 330 / 314¹⁶ |
| perl-dbd-pg | default | n/a / n/a | n/a / n/a | 151 / 151 | 154 / 154 | n/a / n/a | n/a / n/a |
| odbc-psqlodbc | default | n/a / n/a | n/a / n/a | 154 / 157 | 156 / 160 | 162 / 164 | 162 / 166 |
| odbc-psqlodbc | tuned | n/a / n/a | n/a / n/a | 125 / 129 | 128 / 132 | 132 / 134 | 132 / 136 |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T4 — client CPU, ns/cell (PG 18 / PG 19)

| stack | config | int-binary | int-text | mix-binary | mix-text |
|---|---|---|---|---|---|
| rust-sqlx | default | 41.8 / 41.9 | 40.4 / 40.3 | 73 / 73 | 87.5 / 87.5 |
| c-libpq | default | 15.7 / 15.7 | 23.2 / 22.8 | 25.3 / 25.4 | 24.9 / 24.8 |
| cpp-libpqxx | default | n/a / n/a | 25.5 / 25.5 | n/a / n/a | 26.3 / 26.5 |
| go-pgx | default | 14.3 / 14.4 | 23.7 / 23.7 | 34.3 / 34.4 | 56.7 / 56.7 |
| go-pgx-stdlib | default | 60.5 / 60.2 | 76.8 / 78.3 | 75.9 / 78.1 | 99.3 / 98.8 |
| go-lib-pq | default | n/a / n/a | 62.2 / 62.5 | n/a / n/a | 91.8 / 92 |
| go-lib-pq | tuned | n/a / n/a | 62.2 / 62.2 | n/a / n/a | 91.8 / 92 |
| java-pgjdbc | default | 19¹⁵˒¹⁶ / 19.2¹⁶ | 24.9¹⁶ / 25.3¹⁶ | 51.1¹⁵˒¹⁶ / 50.6¹⁵˒¹⁶ | 63.4¹⁵˒¹⁶ / 58.5¹⁵ |
| rust-postgres | default | 16.8 / 16.8 | 22.3 / 22 | 33.8 / 33.9 | 29.8 / 29.9 |
| dotnet-npgsql | default | 48.1⁴⁵ / 47.8⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | 71.5¹⁵˒¹⁶˒⁴⁵ / 117¹⁵˒¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| node-pg | default | n/a / n/a | 118 / 117 | n/a / n/a | 268¹⁶ / 267¹⁶ |
| node-pg | tuned | n/a / n/a | 88.2 / 88¹⁶ | n/a / n/a | 231¹⁶ / 231¹⁶ |
| node-pg-native | default | n/a / n/a | 154 / 154 | n/a / n/a | 297 / 297 |
| node-pg-native | tuned | n/a / n/a | 83.8 / 83.9 | n/a / n/a | 244 / 244 |
| node-postgres-js | default | n/a / n/a | 35.2 / 34.9 | n/a / n/a | 147¹⁶ / 148¹⁶ |
| node-postgres-js | tuned | n/a / n/a | 23.8 / 23.9 | n/a / n/a | 137¹⁶ / 135¹⁶ |
| php-pgsql | default | n/a / n/a | 73.6 / 73.1 | n/a / n/a | 75.2 / 74.7 |
| php-pgsql | tuned | n/a / n/a | 53.8 / 54.3 | n/a / n/a | 55.2 / 55.3 |
| php-pdo-pgsql | default | n/a / n/a | 55.1 / 55.5 | n/a / n/a | 63.8 / 64.1 |
| php-pdo-pgsql | tuned | n/a / n/a | 46.7 / 46.5 | n/a / n/a | 54.5 / 54.9 |
| rb-pg | default | 71.9 / 70.8 | 104 / 103 | 127¹⁶ / 129¹⁶ | 113¹⁶ / 113¹⁶ |
| rb-pg | tuned | 43 / 43.4 | 76.1 / 76.1 | 90.5¹⁶ / 91.8¹⁶ | 86.4¹⁶ / 83.4¹⁶ |
| py-psycopg2 | default | n/a / n/a | 65.6 / 65.5 | n/a / n/a | 119 / 119 |
| py-psycopg | default | 57.9 / 58 | 68.4 / 68.7 | 121 / 121 | 91.8 / 92.2 |
| py-psycopg-pure | default | 1,338 / 1,340 | 1,330 / 1,323 | 1,555 / 1,567 | 1,548 / 1,549 |
| py-pg8000 | default | n/a / n/a | 290 / 292 | n/a / n/a | 976 / 978 |
| py-asyncpg | default | 68.7 / 68.7 | n/a / n/a | 179 / 180 | n/a / n/a |
| py-psycopg-async | default | 75.2 / 74.7 | 85.2 / 85.7 | 159 / 160 | 136 / 136 |
| rust-tokio-postgres | default | 16.8 / 16.8 | n/a / n/a | 34 / 34.2 | n/a / n/a |
| java-r2dbc-postgresql | default | 69.2 / 71 | 72.8 / 70.4 | 185 / 187 | 187 / 191 |
| perl-dbd-pg | default | n/a / n/a | 126 / 126 | n/a / n/a | 164 / 164 |
| odbc-psqlodbc | default | n/a / n/a | 56 / 56.1 | n/a / n/a | 201 / 197 |
| odbc-psqlodbc | tuned | n/a / n/a | 56.2 / 55.9 | n/a / n/a | 205 / 200 |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T5 — client CPU, ns/KB (PG 18 / PG 19)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 289¹⁵ / 273¹⁵ | 562 / 564 | 295¹⁵ / 253¹⁵˒⁵⁴ | 386 / 386 | 394¹⁵ / 376⁵⁴ | 513 / 516 | 455 / 455⁵⁴ | 222 / 223 | 212 / 210⁵⁴ | 4,328 / 4,339 |
| c-libpq | default | 343 / 339 | 505 / 506 | 1,681⁴⁶ / 1,671⁴⁶˒⁵⁴ | 471 / 469 | 1,954⁴⁶ / 1,934⁴⁶˒⁵⁴ | 593 / 592 | 1,698⁴⁶ / 1,638⁴⁶˒⁵⁴ | 337 / 335 | 1,646⁴⁶ / 1,593⁴⁶˒⁵⁴ | n/a / n/a |
| c-libpq | tuned | 344 / 344 | 511 / 508 | 347⁴⁶ / 354⁴⁶˒⁵⁴ | 471 / 473 | 407⁴⁶ / 401⁴⁶˒⁵⁴ | 591 / 591 | 460⁴⁶ / 456⁴⁶˒⁵⁴ | 336 / 338 | 320⁴⁶ / 309⁴⁶˒⁵⁴ | n/a / n/a |
| cpp-libpqxx | default | 327 / 306 | 498 / 474 | 2,516⁴⁶ / 2,470⁴⁶˒⁵⁴ | 493 / 467 | 2,969⁴⁶ / 2,888⁴⁶˒⁵⁴ | 593 / 593 | 2,567⁴⁶ / 2,481⁴⁶˒⁵⁴ | 336 / 336 | 2,592⁴⁶ / 2,508⁴⁶˒⁵⁴ | n/a / n/a |
| go-pgx | default | 262 / 261 | 484 / 485 | 302 / 253⁵⁴ | 608 / 572 | 535 / 485⁵⁴ | 708 / 724 | 562 / 559⁵⁴ | 436 / 419 | 393 / 336⁵⁴ | 16,680 / 16,706 |
| go-pgx-stdlib | default | 423 / 423 | 734 / 729 | 476 / 385⁵⁴ | 817 / 780 | 681 / 587⁵⁴ | 1,058 / 1,062 | 799 / 796⁵⁴ | 649 / 633 | 574 / 423¹⁵˒⁵⁴ | 16,957 / 16,924 |
| go-lib-pq | default | 382 / 379 | 623 / 619 | 1,328⁴⁶ / 1,314⁴⁶˒⁵⁴ | 722 / 709 | 1,566⁴⁶ / 1,383⁴⁶˒⁵⁴ | 954 / 982 | 1,992⁴⁶ / 1,984⁴⁶˒⁵⁴ | 555 / 542 | 1,428⁴⁶ / 1,391⁴⁶˒⁵⁴ | 16,556 / 16,418 |
| go-lib-pq | tuned | 380 / 383 | 623 / 616 | 1,363⁴⁶ / 1,324⁴⁶˒⁵⁴ | 733 / 707 | 1,570⁴⁶ / 1,374⁴⁶˒⁵⁴ | 952 / 973 | 1,999⁴⁶ / 1,991⁴⁶˒⁵⁴ | 554 / 546 | 1,428⁴⁶ / 1,380⁴⁶˒⁵⁴ | 16,516 / 16,540 |
| java-pgjdbc | default | 326¹⁵ / 373¹⁵ | 487 / 489 | 1,290⁴⁶˒⁴⁷ / 1,297⁴⁶˒⁴⁷˒⁵⁴ | 412 / 411 | 1,444¹⁶˒⁴⁶˒⁴⁷ / 1,442¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | 465¹⁵˒¹⁶ / 464¹⁶ | 1,669¹⁶˒⁴⁶˒⁴⁷ / 1,615¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | 336 / 335¹⁵ | 1,420¹⁵˒¹⁶˒⁴⁶˒⁴⁷ / 1,419¹⁵˒¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| rust-postgres | default | 363 / 357 | 494 / 496 | 163 / 163⁵⁴ | 394 / 370 | 405 / 419⁵⁴ | 522 / 520 | 446 / 444⁵⁴ | 225¹⁵ / 227 | 225 / 224⁵⁴ | 4,324 / 4,323 |
| dotnet-npgsql | default | 1,059¹⁶˒⁴⁵ / 953¹⁶˒⁴⁵ | 1,241¹⁶˒⁴⁵ / 1,201¹⁶˒⁴⁵ | 1,042¹⁶˒⁴⁵ / 353⁴⁵˒⁵⁴ | 3,269¹⁶˒⁴⁵ / 2,996⁴⁵ | 1,409¹⁶˒⁴⁵ / 803¹⁶˒⁴⁵˒⁵⁴ | 3,966⁴⁵ / 3,358¹⁶˒⁴⁵ | 691¹⁵˒⁴⁵ / 673¹⁵˒⁴⁵˒⁵⁴ | 1,626¹⁵˒¹⁶˒⁴⁵ / 1,630¹⁶˒⁴⁵ | 802¹⁵˒¹⁶˒⁴⁵ / 425¹⁶˒⁴⁵˒⁵⁴ | 3,670⁴⁵ / 3,178⁴⁵ |
| node-pg | default | 457¹⁶ / 458¹⁶ | 749¹⁶ / 737¹⁶ | 1,359⁴⁶ / 1,196⁴⁶˒⁵⁴ | 968 / 946 | 1,756⁴⁶ / 1,273⁴⁶˒⁵⁴ | 1,381¹⁶ / 1,400 | 1,803¹⁶˒⁴⁶ / 1,830⁴⁶˒⁵⁴ | 749 / 751¹⁶ | 1,459⁴⁶ / 1,347⁴⁶˒⁵⁴ | 2,872 / 2,848 |
| node-pg | tuned | 459¹⁶ / 451¹⁶ | 738¹⁶ / 744¹⁶ | 1,361⁴⁶ / 1,201⁴⁶˒⁵⁴ | 968 / 952 | 1,756⁴⁶ / 1,271⁴⁶˒⁵⁴ | 1,405¹⁶ / 1,391 | 1,801¹⁶˒⁴⁶ / 1,798¹⁶˒⁴⁶˒⁵⁴ | 745 / 758 | 1,461⁴⁶ / 1,339⁴⁶˒⁵⁴ | 2,869 / 2,839 |
| node-pg-native | default | 408¹⁶ / 401¹⁶ | 594¹⁶ / 589¹⁶ | 1,112¹⁵˒⁴⁶ / 1,396⁴⁶˒⁵⁴ | 650 / 651 | 1,523⁴⁶ / 1,507⁴⁶˒⁵⁴ | 697 / 698 | 1,742⁴⁶ / 1,631⁴⁶˒⁵⁴ | 458 / 460 | 1,231⁴⁶ / 1,214⁴⁶˒⁵⁴ | 2,744 / 2,749 |
| node-pg-native | tuned | 407¹⁶ / 401¹⁶ | 584¹⁶ / 590¹⁶ | 1,386¹⁵˒⁴⁶ / 1,404⁴⁶˒⁵⁴ | 637 / 643 | 1,545⁴⁶ / 1,526⁴⁶˒⁵⁴ | 689 / 683 | 1,755⁴⁶ / 1,602⁴⁶˒⁵⁴ | 448 / 458 | 1,236⁴⁶ / 1,216⁴⁶˒⁵⁴ | 2,736 / 2,731 |
| node-postgres-js | default | 410¹⁶ / 416¹⁶ | 643¹⁶ / 635¹⁶ | 1,084⁴⁶ / 1,086⁴⁶˒⁵⁴ | 618¹⁵˒¹⁶ / 626¹⁵˒¹⁶ | 1,591⁴⁶ / 1,228¹⁵˒⁴⁶˒⁵⁴ | 675 / 699 | 1,140⁴⁶ / 1,062¹⁵˒⁴⁶˒⁵⁴ | 432¹⁵˒¹⁶ / 428¹⁵˒¹⁶ | 1,136⁴⁶ / 1,194⁴⁶˒⁵⁴ | 2,808¹⁵˒¹⁶ / 2,484 |
| node-postgres-js | tuned | 409¹⁶ / 410¹⁶ | 639¹⁶ / 631¹⁶ | 1,081⁴⁶ / 1,095⁴⁶˒⁵⁴ | 641¹⁵˒¹⁶ / 656¹⁶ | 1,589⁴⁶ / 1,226¹⁵˒⁴⁶˒⁵⁴ | 681 / 708 | 1,276¹⁵˒¹⁶˒⁴⁶ / 1,097¹⁵˒⁴⁶˒⁵⁴ | 443¹⁵˒¹⁶ / 424¹⁵˒¹⁶ | 1,097⁴⁶ / 1,184⁴⁶˒⁵⁴ | 2,797¹⁵˒¹⁶ / 2,697 |
| php-pgsql | default | 784 / 767 | 994 / 986 | 2,207⁴⁶ / 2,190⁴⁶˒⁵⁴ | 876 / 853 | 2,419⁴⁶ / 2,375⁴⁶˒⁵⁴ | 821 / 831 | 2,086⁴⁶ / 2,029⁴⁶˒⁵⁴ | 589 / 576 | 1,992⁴⁶ / 1,910⁴⁶˒⁵⁴ | 5,880 / 5,840 |
| php-pgsql | tuned | 784 / 769 | 992 / 986 | 2,209⁴⁶ / 2,206⁴⁶˒⁵⁴ | 877 / 854 | 2,421⁴⁶ / 2,379⁴⁶˒⁵⁴ | 824 / 821 | 2,088⁴⁶ / 2,024⁴⁶˒⁵⁴ | 591 / 577 | 1,987⁴⁶ / 1,911⁴⁶˒⁵⁴ | 5,919 / 5,889 |
| php-pdo-pgsql | default | 767 / 750 | 919 / 917 | 2,134⁴⁶ / 2,109⁴⁶˒⁵⁴ | 864 / 841 | 2,411⁴⁶ / 2,372⁴⁶˒⁵⁴ | 842 / 832 | 2,238⁴⁶ / 2,181⁴⁶˒⁵⁴ | 586 / 570 | 1,990⁴⁶ / 1,910⁴⁶˒⁵⁴ | 5,868 / 5,832 |
| php-pdo-pgsql | tuned | 770 / 752 | 922 / 919 | 2,133⁴⁶ / 2,117⁴⁶˒⁵⁴ | 872 / 841 | 2,410⁴⁶ / 2,366⁴⁶˒⁵⁴ | 843 / 834 | 2,232⁴⁶ / 2,177⁴⁶˒⁵⁴ | 587 / 572 | 1,983⁴⁶ / 1,911⁴⁶˒⁵⁴ | 5,865 / 5,834 |
| rb-pg | default | 569¹⁶ / 569¹⁶ | 743¹⁶ / 752¹⁶ | 1,967¹⁶˒⁴⁶ / 1,963¹⁶˒⁴⁶˒⁵⁴ | 771 / 770 | 2,158⁴⁶ / 2,159⁴⁶˒⁵⁴ | 931 / 932 | 2,609⁴⁶ / 2,475¹⁵˒¹⁶˒⁴⁶˒⁵⁴ | 621 / 621 | 1,948¹⁵˒⁴⁶ / 1,949⁴⁶˒⁵⁴ | 2,547 / 2,540 |
| rb-pg | tuned | 541¹⁶ / 541¹⁵˒¹⁶ | 743¹⁶ / 744¹⁶ | 1,965¹⁶˒⁴⁶ / 1,961¹⁶˒⁴⁶˒⁵⁴ | 771 / 769 | 2,166⁴⁶ / 2,166⁴⁶˒⁵⁴ | 930 / 937 | 2,601⁴⁶ / 2,469⁴⁶˒⁵⁴ | 622 / 623 | 1,970⁴⁶ / 1,973⁴⁶˒⁵⁴ | 2,546 / 2,543 |
| py-psycopg2 | default | 353 / 353 | 593 / 581 | 1,096⁴⁶ / 1,095⁴⁶˒⁵⁴ | 544 / 541 | 1,555⁴⁶ / 1,545⁴⁶˒⁵⁴ | 851 / 846 | 1,773⁴⁶ / 1,714⁴⁶˒⁵⁴ | 493 / 490 | 1,218⁴⁶ / 1,208⁴⁶˒⁵⁴ | 3,977 / 3,980 |
| py-psycopg | default | 362 / 361 | 613 / 613 | 1,435⁴⁶ / 1,432⁴⁶˒⁵⁴ | 644 / 644 | 1,904⁴⁶ / 1,900⁴⁶˒⁵⁴ | 1,016 / 1,019 | 2,194⁴⁶ / 2,051⁴⁶˒⁵⁴ | 526 / 529 | 1,563⁴⁶ / 1,559⁴⁶˒⁵⁴ | 4,181 / 4,166 |
| py-psycopg-pure | default | 500 / 489 | 613 / 612 | 1,510⁴⁶ / 1,507⁴⁶˒⁵⁴ | 949 / 950 | 2,393⁴⁶ / 2,391⁴⁶˒⁵⁴ | 3,179 / 3,163 | 5,751⁴⁶ / 5,596⁴⁶˒⁵⁴ | 737 / 739 | 2,066⁴⁶ / 2,052⁴⁶˒⁵⁴ | 4,475 / 4,441 |
| py-pg8000 | default | 378 / 370 | 553 / 556 | 1,026⁴⁶ / 1,010⁴⁶˒⁵⁴ | 705 / 703 | 1,481⁴⁶ / 1,079⁴⁶˒⁵⁴ | 2,015 / 2,013 | 2,601⁴⁶ / 2,611⁴⁶˒⁵⁴ | 580 / 579 | 1,204⁴⁶ / 1,187⁴⁶˒⁵⁴ | 4,171 / 4,149 |
| py-asyncpg | default | 341 / 340 | 614 / 612 | 233 / 232⁵⁴ | 670 / 669 | 548 / 542⁵⁴ | 1,509 / 1,509 | 576 / 577⁵⁴ | 495 / 494 | 370 / 349⁵⁴ | 4,194 / 4,170 |
| py-psycopg-async | default | 496 / 476 | 758 / 759 | 1,579 / 1,568⁵⁴ | 1,469 / 1,474 | 2,494 / 2,368⁵⁴ | 1,814 / 1,816 | 2,720 / 2,671⁵⁴ | 792 / 788 | 1,852 / 1,777⁵⁴ | 5,118 / 5,103 |
| rust-tokio-postgres | default | 345 / 340 | 498 / 497 | 164 / 162⁵⁴ | 379 / 381 | 396 / 392⁵⁴ | 523 / 523 | 439 / 442⁵⁴ | 224 / 223 | 225¹⁵ / 223⁵⁴ | 4,326 / 4,334 |
| java-r2dbc-postgresql | default | 237 / 215¹⁵ | 562 / 559 | 6,636¹⁶˒⁴⁷ / 6,630¹⁶˒⁴⁷˒⁵⁴ | 450¹⁶ / 470¹⁶ | 6,690¹⁵˒⁴⁷ / 6,543⁴⁷˒⁵⁴ | 915¹⁶ / 910¹⁵˒¹⁶ | 7,404⁴⁷ / 7,437⁴⁷˒⁵⁴ | 361¹⁶ / 358¹⁶ | 6,788⁴⁷ / 6,779¹⁵˒⁴⁷˒⁵⁴ | n/a / n/a |
| perl-dbd-pg | default | 1,221 / 1,221 | 1,429 / 1,433 | 3,708⁴⁶ / 3,736⁴⁶˒⁵⁴ | 1,424 / 1,425 | 3,731⁴⁶ / 3,731⁴⁶˒⁵⁴ | 1,980 / 1,992 | 4,157⁴⁶ / 4,093⁴⁶˒⁵⁴ | 1,301 / 1,303 | 3,473⁴⁶ / 3,468⁴⁶˒⁵⁴ | 357,760 / 360,883 |
| odbc-psqlodbc | default | 715 / 707 | 920 / 915 | 3,942⁴⁶ / 3,937⁴⁶˒⁵⁴ | 861 / 857 | 4,222⁴⁶ / 4,198⁴⁶˒⁵⁴ | 1,056 / 1,055 | 4,206⁴⁶ / 4,090⁴⁶˒⁵⁴ | 738 / 731 | 3,861⁴⁶ / 3,814⁴⁶˒⁵⁴ | n/a / n/a |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁶ **bytea in text format is hex.** In the text result format PostgreSQL sends bytea hex-encoded (2 characters per byte) and the driver or application decodes it; that decoding is most of the client CPU here. Binary-format reads skip it (libpq tuned, pgx, the Rust crates).  
⁴⁷ **Prepared statements switch to binary transfer.** pgjdbc sends a PreparedStatement in binary format after prepareThreshold (5) executions, so bytea arrives raw. The frameworks read through prepared statements; the pgjdbc driver cell uses a plain Statement (text format, hex decoding), which is why the frameworks cost less here. (Validation report: reports/validation.md.)  
⁵⁴ **PG 19 sends bytea faster.** PostgreSQL 19 spends about a third of PG 18's server CPU sending bytea values (100 KB, binary format: 355 vs 1,050 ns/KB). Client CPU is unchanged except for drivers whose CPU follows server timing (Npgsql).  

### T6 — client CPU, µs/1000-row stmt (PG 18 / PG 19)

| stack | config | batch | copy | multiparam | sqltext |
|---|---|---|---|---|---|
| rust-sqlx | default | n/a / n/a | 135 / 135 | 146 / 145 | 147 / 145 |
| c-libpq | default | 220 / 217 | 56 / 56 | 93 / 91.4 | 65.3 / 65.3 |
| cpp-libpqxx | default | 507 / 508 | 153 / 150 | 182 / 179 | 105 / 105 |
| go-pgx | default | 922 / 923 | 288 / 287 | 437 / 437 | 143 / 143 |
| go-pgx-stdlib | default | n/a / n/a | n/a / n/a | 517 / 519 | 126 / 126 |
| go-lib-pq | default | n/a / n/a | 509 / 510 | 434 / 432 | 123 / 124 |
| go-lib-pq | tuned | n/a / n/a | 512 / 514 | 442 / 442 | 123 / 122 |
| java-pgjdbc | default | 218 / 219 | 67.1 / 66.6 | 119 / 118 | 262 / 255 |
| java-pgjdbc | tuned | 142 / 143 | 66.8 / 67 | 118 / 118 | 254 / 256 |
| rust-postgres | default | n/a / n/a | 146 / 146 | 92.4 / 92.3 | 148 / 147 |
| dotnet-npgsql | default | 1,129⁴⁵ / 1,139⁴⁵ | 289⁴⁵ / 286⁴⁵ | 544⁴⁵ / 540⁴⁵ | 214⁴⁵ / 212⁴⁵ |
| dotnet-npgsql | tuned | 1,001⁴⁵ / 991⁴⁵ | 284⁴⁵ / 291¹⁵˒⁴⁵ | 301⁴⁵ / 296⁴⁵ | 257⁴⁵ / 259⁴⁵ |
| node-pg | default | n/a / n/a | 173 / 171 | 405 / 411 | 267 / 265 |
| node-pg | tuned | n/a / n/a | 165 / 169 | 409 / 408 | 265 / 265 |
| node-pg-native | default | n/a / n/a | n/a / n/a | 441 / 441 | 246 / 244 |
| node-pg-native | tuned | n/a / n/a | n/a / n/a | 441 / 441 | 243 / 243 |
| node-postgres-js | default | 576 / 573 | 182 / 182 | 584 / 607 | 199 / 199 |
| node-postgres-js | tuned | 571 / 574 | 183 / 180 | 602 / 603 | 200 / 199 |
| php-pgsql | default | n/a / n/a | 285 / 284 | 285 / 285 | 317 / 316 |
| php-pgsql | tuned | n/a / n/a | 283 / 283 | 286 / 289 | 317 / 316 |
| php-pdo-pgsql | default | n/a / n/a | 296 / 297 | 383 / 383 | 321 / 325 |
| php-pdo-pgsql | tuned | n/a / n/a | 296 / 296 | 382 / 383 | 323 / 324 |
| rb-pg | default | 2,392 / 2,328 | 551 / 553 | 742 / 747 | 639 / 640 |
| rb-pg | tuned | 2,410 / 2,334 | 547 / 544 | 741 / 744 | 651 / 639 |
| py-psycopg2 | default | 6,710 / 6,683 | 403 / 404 | 2,230 / 2,206 | 662 / 658 |
| py-psycopg2 | tuned | 2,428 / 2,404 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-psycopg | default | 5,614 / 5,629 | 518 / 502 | 4,224 / 4,219 | 751 / 758 |
| py-psycopg-pure | default | 13,975 / 13,911 | 2,729 / 2,728 | 6,115 / 6,119 | 1,660 / 1,659 |
| py-pg8000 | default | 39,189 / 39,381 | 427 / 432 | 2,885 / 2,929 | 496 / 495 |
| py-asyncpg | default | 873 / 876 | 249 / 248 | 1,587 / 1,572 | 498 / 499 |
| py-psycopg-async | default | 5,713 / 5,733 | 759 / 757 | 4,238 / 4,216 | 594 / 597 |
| rust-tokio-postgres | default | 3,755 / 3,692 | 142 / 143 | 97.4 / 96 | 148 / 148 |
| java-r2dbc-postgresql | default | 8,143 / 8,135 | 121¹⁵ / 127¹⁵ | 1,519 / 1,473 | 352¹⁵ / 334¹⁵ |
| perl-dbd-pg | default | 6,634 / 6,640 | 616 / 592 | 1,040 / 1,045 | 870 / 859 |
| odbc-psqlodbc | default | 1,205 / 1,246 | n/a / n/a | 418 / 407 | 822 / 850 |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T3 — memory for the work, MB (PG 18 / PG 19)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 68.5 / 68.5 | 0 / 0 | 68.5 / 68.5 | 68.6 / 68.9 | 0 / 0 | 0 / 0 |
| c-libpq | default | 30.6 / 30.6 | 0 / 0 | 30.6 / 30.6 | 30.6 / 30.6 | 0 / 0 | 0 / 0 |
| c-libpq | tuned | n/a / n/a | 0 / 0 | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| cpp-libpqxx | default | n/a / n/a | n/a / n/a | 30.6 / 30.6 | 30.6 / 30.6 | 0 / 0 | 0 / 0 |
| go-pgx | default | n/a / n/a | 0 / 0 | n/a / n/a | n/a / n/a | 0.0742 / 0 | 0 / 0.0508 |
| go-pgx-stdlib | default | n/a / n/a | 0.082 / 0 | n/a / n/a | n/a / n/a | 0.164 / 0.0703 | 0.113 / 0 |
| go-lib-pq | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 0.219 / 0.0859 | 0.117 / 0.0742 |
| go-lib-pq | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 0 / 0.184 | 0.379 / 0.168 |
| java-pgjdbc | default | 0¹⁶ / 0¹⁶ | 0 / 0 | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ | 0 / 0 | 0 / 0 |
| rust-postgres | default | 68.6 / 68.6 | 0 / 0 | 76.2 / 76.2 | 76.1 / 76.1 | n/a / n/a | n/a / n/a |
| dotnet-npgsql | default | n/a⁴⁵ / n/a⁴⁵ | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| node-pg | default | n/a / n/a | n/a / n/a | 28¹⁶ / 28.1¹⁶ | 28.2 / 6.91¹⁶ | 0.156 / 0.164 | 0.16 / 0.215 |
| node-pg | tuned | n/a / n/a | n/a / n/a | 28¹⁶ / 28.8¹⁶ | 26.7 / 7.63¹⁶ | 0.16 / 0.16 | 0.219 / 0.164 |
| node-pg-native | default | n/a / n/a | n/a / n/a | 8.73 / 7.69 | 7.63 / 7.63 | n/a / n/a | n/a / n/a |
| node-pg-native | tuned | n/a / n/a | n/a / n/a | 7.68 / 7.63¹⁶ | 7.65 / 7.63 | n/a / n/a | n/a / n/a |
| node-postgres-js | default | n/a / n/a | n/a / n/a | 18.8¹⁶ / 18.5¹⁶ | 4.82¹⁶ / 18.2¹⁶ | 0.0547 / 0.0547 | 0.082 / 0.0703 |
| node-postgres-js | tuned | n/a / n/a | n/a / n/a | 18.5¹⁶ / 18.5¹⁶ | 21.8¹⁶ / 23.4¹⁶ | 0.0547 / 0.0508 | 0.0703 / 0.0703 |
| php-pgsql | default | n/a / n/a | n/a / n/a | 30.6 / 30.6 | 30.6 / 30.6 | 0 / 0 | 0 / 0 |
| php-pgsql | tuned | n/a / n/a | n/a / n/a | 30.6 / 30.6 | 30.6 / 30.6 | 0 / 0 | 0 / 0 |
| php-pdo-pgsql | default | n/a / n/a | n/a / n/a | 26.6 / 26.6 | 27.6 / 27.6 | 0 / 0 | 0 / 0 |
| php-pdo-pgsql | tuned | n/a / n/a | n/a / n/a | 26.6 / 26.6 | 27.6 / 27.6 | 0 / 0 | 0 / 0 |
| rb-pg | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0¹⁶ |
| rb-pg | tuned | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0¹⁶ / 0¹⁶ |
| py-psycopg2 | default | n/a / n/a | n/a / n/a | 30.4 / 30.4 | 30.6 / 30.6 | 0 / 0 | 0 / 0 |
| py-psycopg | default | 30.4 / 30.4 | 0 / 0 | 30.4 / 30.4 | 30.5 / 30.5 | 0 / 0 | 0 / 0 |
| py-psycopg | tuned | n/a / n/a | 0 / 0 | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| py-psycopg-pure | default | 30.5 / 30.5 | 0 / 0 | 30.5 / 30.5 | 30.6 / 30.6 | 0 / 0 | 0 / 0 |
| py-psycopg-pure | tuned | n/a / n/a | 0 / 0 | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| py-pg8000 | default | n/a / n/a | n/a / n/a | 119 / 119 | 119 / 119 | n/a / n/a | n/a / n/a |
| py-asyncpg | default | 0.234 / 0 | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| py-psycopg-async | default | 87 / 87 | 0 / 0 | 87 / 87 | 87 / 87 | 0 / 0 | 0 / 0 |
| rust-tokio-postgres | default | 68.6 / 68.6 | 0 / 0 | 76.2 / 76.2 | 76.2 / 76.2 | n/a / n/a | n/a / n/a |
| java-r2dbc-postgresql | default | 29.7 / 27 | 0 / 0 | 27.1 / 27¹⁶ | 0 / 0 | 0 / 0 | 0 / 0 |
| perl-dbd-pg | default | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| odbc-psqlodbc | default | n/a / n/a | n/a / n/a | 52.5 / 52.5 | 52.5 / 52.5 | 0 / 0 | 0 / 0 |
| odbc-psqlodbc | tuned | n/a / n/a | n/a / n/a | 52.5 / 52.5 | 52.5 / 52.5 | 0 / 0 | 0 / 0 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T4 — memory for the work, MB (PG 18 / PG 19)

| stack | config | int-binary | int-text | mix-binary | mix-text |
|---|---|---|---|---|---|
| rust-sqlx | default | 0 / 0.0938 | 0.426 / 0 | 0 / 3.02 | 0 / 0 |
| c-libpq | default | 23.2 / 23.2 | 22.1 / 22.1 | 36.4 / 36.4 | 33.6 / 33.6 |
| cpp-libpqxx | default | n/a / n/a | 22.1 / 22.1 | n/a / n/a | 33.6 / 33.6 |
| go-pgx | default | 0 / 0 | 0.0703 / 0.145 | 0.0664 / 0 | 0 / 0.0664 |
| go-pgx-stdlib | default | 0.0703 / 0.0781 | 0 / 0.25 | 0 / 0 | 0.148 / 0.0625 |
| go-lib-pq | default | n/a / n/a | 0.25 / 0.43 | n/a / n/a | 0.297 / 0.125 |
| go-lib-pq | tuned | n/a / n/a | 0 / 0 | n/a / n/a | 0.375 / 0 |
| java-pgjdbc | default | 2.21¹⁶ / 2.21¹⁶ | 2.71¹⁶ / 2.44¹⁶ | 36.9 / 36.9 | 29.6 / 0 |
| rust-postgres | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| dotnet-npgsql | default | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| node-pg | default | n/a / n/a | 0¹⁶ / 0.312 | n/a / n/a | 0 / 0.125 |
| node-pg | tuned | n/a / n/a | 0.375 / 0 | n/a / n/a | 0.375 / 0.105 |
| node-pg-native | default | n/a / n/a | 0 / 0 | n/a / n/a | 0 / 0 |
| node-pg-native | tuned | n/a / n/a | 0 / 0 | n/a / n/a | 0 / 0 |
| node-postgres-js | default | n/a / n/a | 0 / 0 | n/a / n/a | 0.629¹⁶ / 1.19 |
| node-postgres-js | tuned | n/a / n/a | 0 / 0 | n/a / n/a | 12.3 / 0.594 |
| php-pgsql | default | n/a / n/a | 22.1 / 22.1 | n/a / n/a | 33.6 / 33.6 |
| php-pgsql | tuned | n/a / n/a | 22.1 / 22.1 | n/a / n/a | 33.6 / 33.6 |
| php-pdo-pgsql | default | n/a / n/a | 12.9 / 12.9 | n/a / n/a | 32.7 / 32.7 |
| php-pdo-pgsql | tuned | n/a / n/a | 12.9 / 12.9 | n/a / n/a | 32.7 / 32.7 |
| rb-pg | default | 0 / 0 | 0 / 0 | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ |
| rb-pg | tuned | 0 / 0 | 0 / 0 | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ |
| py-psycopg2 | default | n/a / n/a | 0 / 0 | n/a / n/a | 0 / 0 |
| py-psycopg | default | 18.3 / 18.3 | 17.5 / 17.5 | 28.8 / 28.8 | 26.7 / 26.7 |
| py-psycopg-pure | default | 18.4 / 18.4 | 17.6 / 17.6 | 28.9 / 28.9 | 26.7 / 26.7 |
| py-pg8000 | default | n/a / n/a | 26.4 / 26.4 | n/a / n/a | 46.2 / 46.2 |
| py-asyncpg | default | 0 / 0 | n/a / n/a | 0 / 0 | n/a / n/a |
| py-psycopg-async | default | 27 / 27 | 28 / 28 | 46 / 46 | 46 / 46 |
| rust-tokio-postgres | default | 0 / 0 | n/a / n/a | 0 / 0 | n/a / n/a |
| java-r2dbc-postgresql | default | 0 / 0 | 0 / 0 | 0.0586 / 0.0508 | 0 / 0 |
| perl-dbd-pg | default | n/a / n/a | 0 / 0 | n/a / n/a | 0 / 0 |
| odbc-psqlodbc | default | n/a / n/a | 0 / 0 | n/a / n/a | 0 / 0 |
| odbc-psqlodbc | tuned | n/a / n/a | 0 / 0 | n/a / n/a | 0 / 0 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T5 — memory for the work, MB (PG 18 / PG 19)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 93.2 / 87.6 | 108 / 104 | 84 / 44.5⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 |
| c-libpq | default | 107 / 107 | 107 / 107 | 195⁴⁶ / 195⁴⁶˒⁵⁴ | 10.6 / 10.6 | 19.4⁴⁶ / 19.4⁴⁶˒⁵⁴ | 0.875 / 0.875 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 8.62 / 8.62 | 15.9⁴⁶ / 15.9⁴⁶˒⁵⁴ | n/a / n/a |
| c-libpq | tuned | 107 / 107 | 107 / 107 | 97.5⁴⁶ / 97.5⁴⁶˒⁵⁴ | 10.6 / 10.6 | 5.25⁴⁶ / 5.25⁴⁶˒⁵⁴ | 0.875 / 0.875 | 0.75⁴⁶ / 0.75⁴⁶˒⁵⁴ | 8.62 / 8.62 | 7.88⁴⁶ / 7.88⁴⁶˒⁵⁴ | n/a / n/a |
| cpp-libpqxx | default | 107 / 107 | 107 / 107 | 195⁴⁶ / 195⁴⁶˒⁵⁴ | 10.6 / 10.6 | 19.3⁴⁶ / 19.3⁴⁶˒⁵⁴ | 0.812 / 0.812 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 8.56 / 8.56 | 15.8⁴⁶ / 15.8⁴⁶˒⁵⁴ | n/a / n/a |
| go-pgx | default | 0 / 0 | 0 / 0 | 0 / 0.152⁵⁴ | 0 / 0 | 0 / 0.0859⁵⁴ | 0 / 0 | 0.273 / 0.527⁵⁴ | 0.43 / 0 | 0 / 0⁵⁴ | 0.48 / 1.83 |
| go-pgx-stdlib | default | 0 / 0 | 0 / 0 | 0.41 / 98.4⁵⁴ | 0.0625 / 0 | 0 / 0.141⁵⁴ | 0 / 0 | 0 / 0.0508⁵⁴ | 0 / 0 | 0.633 / 0⁵⁴ | 1.4 / 1.88 |
| go-lib-pq | default | 0 / 0 | 0.0703 / 0.0586 | 0.324⁴⁶ / 1.33⁴⁶˒⁵⁴ | 0.0508 / 0 | 0.145⁴⁶ / 0.246⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0.102⁴⁶˒⁵⁴ | 0 / 0 |
| go-lib-pq | tuned | 0 / 0 | 0 / 0 | 0.438⁴⁶ / 1.24⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0.434⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0.461 / 0.41 |
| java-pgjdbc | default | 267 / 267 | 45.9 / 61.8 | 566⁴⁶˒⁴⁷ / 362⁴⁶˒⁴⁷˒⁵⁴ | 0 / 0 | 0¹⁶˒⁴⁶˒⁴⁷ / 0¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0 | 0¹⁶˒⁴⁶˒⁴⁷ / 0¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | 7.38 / 7.11 | 0¹⁶˒⁴⁶˒⁴⁷ / 0¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| rust-postgres | default | 0 / 0 | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 |
| dotnet-npgsql | default | 1.17¹⁶˒⁴⁵ / 1.66¹⁶˒⁴⁵ | 2.1¹⁶˒⁴⁵ / 1.68¹⁶˒⁴⁵ | 1.11⁴⁵ / 1.18⁴⁵˒⁵⁴ | 0¹⁶˒⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵˒⁵⁴ | 0⁴⁵ / 0¹⁶˒⁴⁵ | 0⁴⁵ / 0⁴⁵˒⁵⁴ | 1.29¹⁶˒⁴⁵ / 1.29⁴⁵ | 1.65¹⁶˒⁴⁵ / 1.7⁴⁵˒⁵⁴ | 0⁴⁵ / 0⁴⁵ |
| node-pg | default | 5.17¹⁶ / 65¹⁶ | 2.38¹⁶ / 1.89¹⁶ | 9.26⁴⁶ / 40.7⁴⁶˒⁵⁴ | 3.56 / 1.19 | 3.75⁴⁶ / 3.5⁴⁶˒⁵⁴ | 0.0664 / 0.559¹⁶ | 0.383⁴⁶ / 0⁴⁶˒⁵⁴ | 0.477 / 0.48 | 1.06⁴⁶ / 6.7⁴⁶˒⁵⁴ | 0.207 / 0 |
| node-pg | tuned | 28.6¹⁶ / 4.23¹⁶ | 4.4¹⁶ / 13.9¹⁶ | 7.53⁴⁶ / 25.3⁴⁶˒⁵⁴ | 0.941 / 0.457 | 0.375⁴⁶ / 6.12⁴⁶˒⁵⁴ | 0 / 1.27¹⁶ | 0⁴⁶ / 0.0625⁴⁶˒⁵⁴ | 4.07 / 1.61 | 5.22⁴⁶ / 4.62⁴⁶˒⁵⁴ | 0 / 0.254 |
| node-pg-native | default | 1.14¹⁶ / 1.23¹⁶ | 2.73¹⁶ / 1.91¹⁶ | 2.28⁴⁶ / 74.5⁴⁶˒⁵⁴ | 0 / 0 | 10.1⁴⁶ / 6.84⁴⁶˒⁵⁴ | 0 / 0 | 0.0664⁴⁶ / 0⁴⁶˒⁵⁴ | 0.191 / 0.246 | 4.98⁴⁶ / 0.188⁴⁶˒⁵⁴ | 0 / 0 |
| node-pg-native | tuned | 3.05¹⁶ / 2.15¹⁶ | 4.2¹⁶ / 1.92¹⁶ | 86.5⁴⁶ / 1.3⁴⁶˒⁵⁴ | 0 / 0 | 10.2⁴⁶ / 6.82⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0.273⁴⁶˒⁵⁴ | 0.332 / 0.309 | 8.06⁴⁶ / 6.04⁴⁶˒⁵⁴ | 0 / 0 |
| node-postgres-js | default | 76.3¹⁶ / 5.8 | 2.16¹⁶ / 40.5¹⁶ | 6.53⁴⁶ / 7.89⁴⁶˒⁵⁴ | 1.41 / 1.58 | 1.25⁴⁶ / 0.0625⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0.602¹⁶ / 2.73 | 0.754⁴⁶ / 1.77⁴⁶˒⁵⁴ | 10.8 / 0 |
| node-postgres-js | tuned | 5.12¹⁶ / 5.28 | 40.1¹⁶ / 9.89¹⁶ | 3.63⁴⁶ / 3.34⁴⁶˒⁵⁴ | 0.215¹⁶ / 2.19¹⁶ | 8.18⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 1.23 / 1.17¹⁶ | 3.19⁴⁶ / 4.38⁴⁶˒⁵⁴ | 0 / 0.203 |
| php-pgsql | default | 216 / 216 | 216 / 216 | 306⁴⁶ / 306⁴⁶˒⁵⁴ | 20.6 / 20.6 | 29.3⁴⁶ / 29.3⁴⁶˒⁵⁴ | 0.812 / 0.812 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 8.44 / 8.44 | 15.7⁴⁶ / 15.7⁴⁶˒⁵⁴ | 19.2 / 19.2 |
| php-pgsql | tuned | 216 / 216 | 216 / 216 | 306⁴⁶ / 306⁴⁶˒⁵⁴ | 20.6 / 20.6 | 29.3⁴⁶ / 29.3⁴⁶˒⁵⁴ | 0.812 / 0.812 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 8.44 / 8.44 | 15.7⁴⁶ / 15.7⁴⁶˒⁵⁴ | 19.2 / 19.2 |
| php-pdo-pgsql | default | 216 / 216 | 216 / 216 | 294⁴⁶ / 294⁴⁶˒⁵⁴ | 20.6 / 20.6 | 29.3⁴⁶ / 29.3⁴⁶˒⁵⁴ | 0.812 / 0.812 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 8.44 / 8.44 | 15.7⁴⁶ / 15.7⁴⁶˒⁵⁴ | 19.2 / 19.2 |
| php-pdo-pgsql | tuned | 216 / 216 | 216 / 216 | 294⁴⁶ / 294⁴⁶˒⁵⁴ | 20.6 / 20.6 | 29.3⁴⁶ / 29.3⁴⁶˒⁵⁴ | 0.812 / 0.812 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 8.44 / 8.44 | 15.7⁴⁶ / 15.7⁴⁶˒⁵⁴ | 19.2 / 19.2 |
| rb-pg | default | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ | 59.8¹⁶˒⁴⁶ / 227¹⁶˒⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0¹⁶˒⁴⁶ / 0¹⁶˒⁴⁶˒⁵⁴ | 0 / 0 |
| rb-pg | tuned | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ | 59.8¹⁶˒⁴⁶ / 227¹⁶˒⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 |
| py-psycopg2 | default | 322 / 322 | 322 / 322 | 391⁴⁶ / 391⁴⁶˒⁵⁴ | 32.1 / 32.1 | 39⁴⁶ / 39⁴⁶˒⁵⁴ | 2.94 / 2.94 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 26.2 / 26.2 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 32.1 / 32.1 |
| py-psycopg | default | 321 / 321 | 321 / 321 | 391⁴⁶ / 391⁴⁶˒⁵⁴ | 32.1 / 32.1 | 38.8⁴⁶ / 38.8⁴⁶˒⁵⁴ | 2.89 / 2.89 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 26.1 / 26.1 | 0.637⁴⁶ / 0.637⁴⁶˒⁵⁴ | 32.1 / 32.1 |
| py-psycopg-pure | default | 322 / 322 | 322 / 322 | 392⁴⁶ / 392⁴⁶˒⁵⁴ | 32.2 / 32.2 | 38.9⁴⁶ / 38.9⁴⁶˒⁵⁴ | 3.06 / 3.06 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 2.05⁴⁶ / 2.05⁴⁶˒⁵⁴ | 21.3 / 21.3 |
| py-pg8000 | default | 220 / 220 | 220 / 220 | 55.1⁴⁶ / 55.1⁴⁶˒⁵⁴ | 21.6 / 21.6 | 19.6⁴⁶ / 19.6⁴⁶˒⁵⁴ | 1.56 / 1.56 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 1.98 / 1.98 | 2.78⁴⁶ / 2.78⁴⁶˒⁵⁴ | 21.6 / 21.6 |
| py-asyncpg | default | 0.227 / 0.391 | 0 / 0 | 0.594 / 0⁵⁴ | 0 / 0 | 0.0664 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0.258 | 0 / 0.0625⁵⁴ | 0 / 0 |
| py-psycopg-async | default | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.1 / 32.1 | 39 / 39⁵⁴ | 2.97 / 2.97 | 0 / 0⁵⁴ | 26.2 / 26.2 | 2.12 / 2.12⁵⁴ | 32.1 / 32.1 |
| rust-tokio-postgres | default | 0 / 0 | 0 / 0 | 0.344 / 0.082⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0.121 / 0 | 0 / 0.109⁵⁴ | 0 / 0 |
| java-r2dbc-postgresql | default | 0.0625 / 0 | 0.0586 / 0.0625 | 0.977¹⁶˒⁴⁷ / 0.961¹⁶˒⁴⁷˒⁵⁴ | 0 / 0 | 0⁴⁷ / 0⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0¹⁶˒⁴⁷ / 0⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0⁴⁷ / 0⁴⁷˒⁵⁴ | n/a / n/a |
| perl-dbd-pg | default | 0.0898 / 0.0898 | 0 / 0 | 97⁴⁶ / 97⁴⁶˒⁵⁴ | 0 / 0 | 2.09⁴⁶ / 2.09⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 | 0⁴⁶ / 0⁴⁶˒⁵⁴ | 0 / 0 |
| odbc-psqlodbc | default | 107 / 107 | 107 / 107 | 195⁴⁶ / 195⁴⁶˒⁵⁴ | 10.6 / 10.6 | 19.4⁴⁶ / 19.4⁴⁶˒⁵⁴ | 0.875 / 0.875 | 1⁴⁶ / 1⁴⁶˒⁵⁴ | 8.88 / 8.88 | 10.8⁴⁶ / 10.8⁴⁶˒⁵⁴ | n/a / n/a |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁶ **bytea in text format is hex.** In the text result format PostgreSQL sends bytea hex-encoded (2 characters per byte) and the driver or application decodes it; that decoding is most of the client CPU here. Binary-format reads skip it (libpq tuned, pgx, the Rust crates).  
⁴⁷ **Prepared statements switch to binary transfer.** pgjdbc sends a PreparedStatement in binary format after prepareThreshold (5) executions, so bytea arrives raw. The frameworks read through prepared statements; the pgjdbc driver cell uses a plain Statement (text format, hex decoding), which is why the frameworks cost less here. (Validation report: reports/validation.md.)  
⁵⁴ **PG 19 sends bytea faster.** PostgreSQL 19 spends about a third of PG 18's server CPU sending bytea values (100 KB, binary format: 355 vs 1,050 ns/KB). Client CPU is unchanged except for drivers whose CPU follows server timing (Npgsql).  

### T6 — memory for the work, MB (PG 18 / PG 19)

| stack | config | batch | copy | multiparam | sqltext |
|---|---|---|---|---|---|
| rust-sqlx | default | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 |
| c-libpq | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| cpp-libpqxx | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| go-pgx | default | 0.523 / 0.52 | 0.188 / 0.172 | 0.387 / 0.633 | 0 / 0 |
| go-pgx-stdlib | default | n/a / n/a | n/a / n/a | 0 / 0 | 0.0586 / 0.0703 |
| go-lib-pq | default | n/a / n/a | 0 / 0.555 | 0 / 0.0703 | 0 / 0 |
| go-lib-pq | tuned | n/a / n/a | 0.293 / 0.582 | 0.762 / 0.332 | 0 / 0 |
| java-pgjdbc | default | 0 / 0 | 0 / 0 | 0 / 0 | 0.102 / 0.0977 |
| java-pgjdbc | tuned | 0 / 0 | 0 / 0 | 0 / 0 | 0.117 / 0.109 |
| rust-postgres | default | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 |
| dotnet-npgsql | default | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵ | 0.176⁴⁵ / 0.0898⁴⁵ | 0.0898⁴⁵ / 0.082⁴⁵ |
| dotnet-npgsql | tuned | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵ | 0.0938⁴⁵ / 0.0938⁴⁵ | 0⁴⁵ / 0⁴⁵ |
| node-pg | default | n/a / n/a | 0.512 / 0 | 0.777 / 0.211 | 0.254 / 0.246 |
| node-pg | tuned | n/a / n/a | 0.477 / 0.434 | 0 / 0.367 | 0 / 1.46 |
| node-pg-native | default | n/a / n/a | n/a / n/a | 0 / 0 | 0.184 / 0 |
| node-pg-native | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| node-postgres-js | default | 1.25 / 0.711 | 1.09 / 0.867 | 0.215 / 0 | 0.844 / 0.324 |
| node-postgres-js | tuned | 0.664 / 1.22 | 0.52 / 0.449 | 0.602 / 0.438 | 0.734 / 0.723 |
| php-pgsql | default | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 |
| php-pgsql | tuned | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 |
| php-pdo-pgsql | default | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 |
| php-pdo-pgsql | tuned | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 |
| rb-pg | default | 0 / 0 | 0 / 0 | 0.0898 / 0 | 0 / 0 |
| rb-pg | tuned | 0 / 0 | 0 / 0 | 0.125 / 0 | 0 / 0 |
| py-psycopg2 | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| py-psycopg2 | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-psycopg | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| py-psycopg-pure | default | 0 / 0 | 0 / 0 | 0 / 0 | 0.109 / 0.109 |
| py-pg8000 | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| py-asyncpg | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| py-psycopg-async | default | 0 / 0 | 0 / 0 | 0 / 0 | 0.0547 / 0.0547 |
| rust-tokio-postgres | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| java-r2dbc-postgresql | default | 0 / 0 | 0.0742 / 0 | 0.102 / 0.0586 | 0.0586 / 0.0664 |
| perl-dbd-pg | default | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| odbc-psqlodbc | default | 0 / 0 | n/a / n/a | 0 / 0 | 0 / 0 |

⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T3 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 114 / 114 | 0 / 0 | 116 / 116 | 137 / 137 | 0 / 0 | 0 / 0 |
| c-libpq | default | 30.8 / 30.8 | 0 / 0 | 30.8 / 30.8 | 30.7 / 30.8 | 0 / 0 | 0 / 0 |
| c-libpq | tuned | n/a / n/a | 0 / 0 | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| cpp-libpqxx | default | n/a / n/a | n/a / n/a | 30.7 / 30.7 | 30.7 / 30.8 | 0 / 0 | 0 / 0 |
| go-pgx | default | n/a / n/a | 5.28 / 5.27 | n/a / n/a | n/a / n/a | 5.48 / 5.85 | 5.32 / 5.7 |
| go-pgx-stdlib | default | n/a / n/a | 5.91 / 4.75 | n/a / n/a | n/a / n/a | 5.44 / 5.23 | 5.57 / 5.57 |
| go-lib-pq | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 5.46 / 5.5 | 5.64 / 5.12 |
| go-lib-pq | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 5.42 / 5.48 | 5.36 / 5.1 |
| java-pgjdbc | default | 1,973¹⁶ / 1,973¹⁶ | 39.6 / 40.2 | 1,973¹⁶ / 1,973¹⁶ | 2,002¹⁶ / 2,004¹⁶ | 38.2 / 38.3 | 33 / 35.6 |
| rust-postgres | default | 114 / 114 | 0 / 0 | 123 / 123 | 123 / 123 | n/a / n/a | n/a / n/a |
| dotnet-npgsql | default | n/a⁴⁵ / n/a⁴⁵ | 22.5⁴⁵ / 18.1⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| node-pg | default | n/a / n/a | n/a / n/a | 407¹⁶ / 406¹⁶ | 434 / 383¹⁶ | 38.9 / 39.3 | 38.5 / 38.7 |
| node-pg | tuned | n/a / n/a | n/a / n/a | 459¹⁶ / 443¹⁶ | 387 / 389¹⁶ | 39.5 / 38.4 | 38.9 / 38.7 |
| node-pg-native | default | n/a / n/a | n/a / n/a | 496 / 479 | 489 / 505 | n/a / n/a | n/a / n/a |
| node-pg-native | tuned | n/a / n/a | n/a / n/a | 482 / 479¹⁶ | 478 / 475 | n/a / n/a | n/a / n/a |
| node-postgres-js | default | n/a / n/a | n/a / n/a | 410¹⁶ / 416¹⁶ | 331¹⁶ / 381¹⁶ | 15.9 / 16.2 | 17.3 / 17.6 |
| node-postgres-js | tuned | n/a / n/a | n/a / n/a | 414¹⁶ / 422¹⁶ | 376¹⁶ / 463¹⁶ | 16.8 / 16.6 | 17.8 / 17.2 |
| php-pgsql | default | n/a / n/a | n/a / n/a | 30.8 / 30.8 | 30.8 / 30.8 | 0.102 / 0.102 | 0.0742 / 0.0742 |
| php-pgsql | tuned | n/a / n/a | n/a / n/a | 30.8 / 30.8 | 30.8 / 30.8 | 0.102 / 0.102 | 0.0742 / 0.0742 |
| php-pdo-pgsql | default | n/a / n/a | n/a / n/a | 30.8 / 30.8 | 30.8 / 30.8 | 0.0703 / 0.0703 | 0.0664 / 0.0664 |
| php-pdo-pgsql | tuned | n/a / n/a | n/a / n/a | 30.8 / 30.8 | 30.8 / 30.8 | 0.0703 / 0.0703 | 0.0664 / 0.0664 |
| rb-pg | default | 190 / 190 | 0.758 / 0.758 | 188 / 188 | 188 / 188 | 0.742 / 0.742 | 0.75 / 0.738¹⁶ |
| rb-pg | tuned | 189 / 189 | 0.758 / 0.758 | 187 / 187 | 187 / 187 | 0.742 / 0.742 | 0.75¹⁶ / 0.75¹⁶ |
| py-psycopg2 | default | n/a / n/a | n/a / n/a | 30.7 / 30.7 | 30.8 / 30.8 | 0.191 / 0.191 | 0.172 / 0.172 |
| py-psycopg | default | 30.6 / 30.6 | 0 / 0 | 30.6 / 30.6 | 30.7 / 30.7 | 0 / 0 | 0 / 0 |
| py-psycopg | tuned | n/a / n/a | 0.0859 / 0.0859 | n/a / n/a | n/a / n/a | 0.0859 / 0.0898 | 0.0625 / 0.0625 |
| py-psycopg-pure | default | 30.9 / 30.9 | 0.082 / 0.082 | 30.9 / 30.9 | 30.9 / 30.9 | 0.082 / 0.145 | 0.082 / 0.082 |
| py-psycopg-pure | tuned | n/a / n/a | 0.207 / 0.207 | n/a / n/a | n/a / n/a | 0.207 / 0.207 | 0.188 / 0.188 |
| py-pg8000 | default | n/a / n/a | n/a / n/a | 130 / 130 | 130 / 130 | n/a / n/a | n/a / n/a |
| py-asyncpg | default | 101 / 102 | 0.25 / 0.25 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| py-psycopg-async | default | 130 / 130 | 0 / 0 | 130 / 130 | 130 / 130 | 0 / 0 | 0 / 0 |
| rust-tokio-postgres | default | 114 / 114 | 0 / 0 | 123 / 123 | 123 / 123 | n/a / n/a | n/a / n/a |
| java-r2dbc-postgresql | default | 528 / 509 | 33.9 / 37.8 | 507 / 1,354¹⁶ | 585 / 473 | 31 / 43.7 | 44 / 56.5 |
| perl-dbd-pg | default | n/a / n/a | n/a / n/a | 30.8 / 30.8 | 30.9 / 30.8 | n/a / n/a | n/a / n/a |
| odbc-psqlodbc | default | n/a / n/a | n/a / n/a | 52.8 / 52.8 | 52.8 / 52.8 | 0.0742 / 0.0742 | 0.0547 / 0.0547 |
| odbc-psqlodbc | tuned | n/a / n/a | n/a / n/a | 52.8 / 52.8 | 52.8 / 52.8 | 0.0898 / 0.0898 | 0.0703 / 0.0703 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T4 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | int-binary | int-text | mix-binary | mix-text |
|---|---|---|---|---|---|
| rust-sqlx | default | 28.6 / 28.6 | 32.1 / 32.1 | 50.8 / 50.8 | 46.4 / 46.4 |
| c-libpq | default | 23.4 / 23.4 | 22.3 / 22.3 | 36.6 / 36.6 | 33.8 / 33.8 |
| cpp-libpqxx | default | n/a / n/a | 22.2 / 22.2 | n/a / n/a | 33.7 / 33.7 |
| go-pgx | default | 0.887 / 0.875 | 1.39 / 1.58 | 6.16 / 5.83 | 6.23 / 6.33 |
| go-pgx-stdlib | default | 5.55 / 7.66 | 5.86 / 6 | 6.16 / 6.22 | 6.25 / 6.21 |
| go-lib-pq | default | n/a / n/a | 5.49 / 5.67 | n/a / n/a | 5.84 / 5.62 |
| go-lib-pq | tuned | n/a / n/a | 5.41 / 5.2 | n/a / n/a | 5.88 / 5.65 |
| java-pgjdbc | default | 402¹⁶ / 402¹⁶ | 401¹⁶ / 417¹⁶ | 775 / 918 | 1,300 / 611 |
| rust-postgres | default | 33 / 33 | 35.3 / 35.3 | 48.7 / 48.7 | 50.7 / 50.7 |
| dotnet-npgsql | default | 21.5⁴⁵ / 20.9⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | 23.3⁴⁵ / 24⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| node-pg | default | n/a / n/a | 139¹⁶ / 139 | n/a / n/a | 305 / 304 |
| node-pg | tuned | n/a / n/a | 138 / 139 | n/a / n/a | 304 / 290 |
| node-pg-native | default | n/a / n/a | 130 / 130 | n/a / n/a | 225 / 224 |
| node-pg-native | tuned | n/a / n/a | 130 / 130 | n/a / n/a | 224 / 226 |
| node-postgres-js | default | n/a / n/a | 109 / 130 | n/a / n/a | 330¹⁶ / 330 |
| node-postgres-js | tuned | n/a / n/a | 115 / 107 | n/a / n/a | 328 / 347 |
| php-pgsql | default | n/a / n/a | 22.3 / 22.3 | n/a / n/a | 33.8 / 33.8 |
| php-pgsql | tuned | n/a / n/a | 22.3 / 22.3 | n/a / n/a | 33.8 / 33.8 |
| php-pdo-pgsql | default | n/a / n/a | 22.3 / 22.3 | n/a / n/a | 33.7 / 33.7 |
| php-pdo-pgsql | tuned | n/a / n/a | 22.3 / 22.3 | n/a / n/a | 33.7 / 33.7 |
| rb-pg | default | 66 / 65.9 | 158 / 158 | 188¹⁶ / 188¹⁶ | 173¹⁶ / 173¹⁶ |
| rb-pg | tuned | 80.4 / 80.5 | 158 / 158 | 187¹⁶ / 187¹⁶ | 172¹⁶ / 172¹⁶ |
| py-psycopg2 | default | n/a / n/a | 22.5 / 22.5 | n/a / n/a | 34 / 34 |
| py-psycopg | default | 23.3 / 23.3 | 22.2 / 22.2 | 36.5 / 36.5 | 33.7 / 33.7 |
| py-psycopg-pure | default | 23.6 / 23.6 | 22.5 / 22.5 | 36.9 / 36.9 | 33.9 / 33.9 |
| py-pg8000 | default | n/a / n/a | 39.9 / 39.9 | n/a / n/a | 60.9 / 60.9 |
| py-asyncpg | default | 40.1 / 40.1 | n/a / n/a | 61 / 61 | n/a / n/a |
| py-psycopg-async | default | 62.7 / 62.7 | 61.7 / 61.7 | 96.7 / 96.7 | 93.8 / 93.8 |
| rust-tokio-postgres | default | 33 / 33 | n/a / n/a | 48.8 / 48.8 | n/a / n/a |
| java-r2dbc-postgresql | default | 27.5 / 27.8 | 31 / 27.8 | 32.6 / 35.2 | 31.2 / 33.8 |
| perl-dbd-pg | default | n/a / n/a | 22.4 / 22.4 | n/a / n/a | 33.9 / 33.9 |
| odbc-psqlodbc | default | n/a / n/a | 46.5 / 46.5 | n/a / n/a | 55.5 / 55.5 |
| odbc-psqlodbc | tuned | n/a / n/a | 48.1 / 48.1 | n/a / n/a | 69.6 / 69.6 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  

### T5 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| rust-sqlx | default | 175 / 159 | 159 / 118 | 138 / 153⁵⁴ | 13.6 / 13.5 | 12.8 / 12.8⁵⁴ | 2.2 / 2.2 | 1.87 / 1.78⁵⁴ | 12.7 / 12.8 | 12 / 12⁵⁴ | 13.7 / 13.7 |
| c-libpq | default | 107 / 107 | 107 / 107 | 196⁴⁶ / 196⁴⁶˒⁵⁴ | 10.8 / 10.8 | 19.5⁴⁶ / 19.5⁴⁶˒⁵⁴ | 1.01 / 1.01 | 1.94⁴⁶ / 1.94⁴⁶˒⁵⁴ | 8.87 / 8.88 | 16.3⁴⁶ / 16.3⁴⁶˒⁵⁴ | n/a / n/a |
| c-libpq | tuned | 107 / 107 | 107 / 107 | 97.8⁴⁶ / 97.8⁴⁶˒⁵⁴ | 10.8 / 10.8 | 9.75⁴⁶ / 9.75⁴⁶˒⁵⁴ | 1.01 / 1.01 | 0.887⁴⁶ / 0.887⁴⁶˒⁵⁴ | 8.87 / 8.88 | 8.13⁴⁶ / 8.14⁴⁶˒⁵⁴ | n/a / n/a |
| cpp-libpqxx | default | 107 / 107 | 107 / 108 | 196⁴⁶ / 196⁴⁶˒⁵⁴ | 10.7 / 10.7 | 19.5⁴⁶ / 19.5⁴⁶˒⁵⁴ | 0.945 / 0.945 | 1.92⁴⁶ / 1.92⁴⁶˒⁵⁴ | 8.82 / 8.82 | 16.2⁴⁶ / 16.2⁴⁶˒⁵⁴ | n/a / n/a |
| go-pgx | default | 4.93 / 4.96 | 5.04 / 5.07 | 4.6 / 5.32⁵⁴ | 4.78 / 4.68 | 4.43 / 5.17⁵⁴ | 4.52 / 4.53 | 5.1 / 5.35⁵⁴ | 4.96 / 4.7 | 4.57 / 5.22⁵⁴ | 8.23 / 8.61 |
| go-pgx-stdlib | default | 5.11 / 5 | 4.59 / 4.59 | 5.9 / 186⁵⁴ | 4.58 / 4.55 | 5.24 / 5.45⁵⁴ | 4.74 / 4.48 | 5.42 / 5.65⁵⁴ | 4.46 / 4.54 | 5.85 / 5.43⁵⁴ | 10.2 / 12.1 |
| go-lib-pq | default | 4.69 / 4.62 | 4.82 / 4.73 | 5.64⁴⁶ / 13.6⁴⁶˒⁵⁴ | 4.75 / 4.71 | 5.43⁴⁶ / 5.78⁴⁶˒⁵⁴ | 4.67 / 4.68 | 5.4⁴⁶ / 5.18⁴⁶˒⁵⁴ | 5.01 / 4.92 | 5.34⁴⁶ / 5.38⁴⁶˒⁵⁴ | 6.04 / 6.24 |
| go-lib-pq | tuned | 4.64 / 4.59 | 4.82 / 4.9 | 5.73⁴⁶ / 6.94⁴⁶˒⁵⁴ | 4.77 / 4.68 | 5.39⁴⁶ / 19.3⁴⁶˒⁵⁴ | 4.77 / 4.52 | 5.11⁴⁶ / 5.35⁴⁶˒⁵⁴ | 4.93 / 4.91 | 5.36⁴⁶ / 5.34⁴⁶˒⁵⁴ | 15.4 / 6.77 |
| java-pgjdbc | default | 1,926 / 1,924 | 1,936 / 1,905 | 1,569⁴⁶˒⁴⁷ / 1,624⁴⁶˒⁴⁷˒⁵⁴ | 1,924 / 1,926 | 1,936¹⁶˒⁴⁶˒⁴⁷ / 1,936¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | 34.8¹⁶ / 34.8 | 35¹⁶˒⁴⁶˒⁴⁷ / 34.9¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | 1,921 / 1,930 | 1,937¹⁶˒⁴⁶˒⁴⁷ / 1,943¹⁶˒⁴⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| rust-postgres | default | 148 / 148 | 148 / 148 | 149 / 149⁵⁴ | 15.8 / 15.8 | 15.8 / 15.8⁵⁴ | 1.28 / 1.28 | 1.16 / 1.13⁵⁴ | 10.4 / 10.5 | 9.77 / 9.75⁵⁴ | 16 / 16 |
| dotnet-npgsql | default | 11.8¹⁶˒⁴⁵ / 12.2¹⁶˒⁴⁵ | 9.2¹⁶˒⁴⁵ / 8.26¹⁶˒⁴⁵ | 15.7⁴⁵ / 14.9⁴⁵˒⁵⁴ | 32.3¹⁶˒⁴⁵ / 31.7⁴⁵ | 24.3⁴⁵ / 23.2⁴⁵˒⁵⁴ | 22.5⁴⁵ / 22.5¹⁶˒⁴⁵ | 20⁴⁵ / 20⁴⁵˒⁵⁴ | 19.5¹⁶˒⁴⁵ / 19.9⁴⁵ | 12.5¹⁶˒⁴⁵ / 10.5⁴⁵˒⁵⁴ | 33.1⁴⁵ / 29.4⁴⁵ |
| node-pg | default | 549¹⁶ / 526¹⁶ | 277¹⁶ / 315¹⁶ | 235⁴⁶ / 236⁴⁶˒⁵⁴ | 147 / 170 | 147⁴⁶ / 161⁴⁶˒⁵⁴ | 104 / 102¹⁶ | 128⁴⁶ / 125⁴⁶˒⁵⁴ | 197 / 197 | 144⁴⁶ / 164⁴⁶˒⁵⁴ | 107 / 199 |
| node-pg | tuned | 545¹⁶ / 518¹⁶ | 288¹⁶ / 333¹⁶ | 238⁴⁶ / 237⁴⁶˒⁵⁴ | 168 / 171 | 145⁴⁶ / 157⁴⁶˒⁵⁴ | 103 / 103¹⁶ | 127⁴⁶ / 117⁴⁶˒⁵⁴ | 192 / 195 | 141⁴⁶ / 165⁴⁶˒⁵⁴ | 129 / 129 |
| node-pg-native | default | 821¹⁶ / 816¹⁶ | 816¹⁶ / 823¹⁶ | 443⁴⁶ / 676⁴⁶˒⁵⁴ | 112 / 112 | 171⁴⁶ / 187⁴⁶˒⁵⁴ | 61.9 / 61.1 | 50.8⁴⁶ / 54.7⁴⁶˒⁵⁴ | 93.8 / 98.3 | 184⁴⁶ / 183⁴⁶˒⁵⁴ | 113 / 114 |
| node-pg-native | tuned | 814¹⁶ / 813¹⁶ | 818¹⁶ / 820¹⁶ | 634⁴⁶ / 789⁴⁶˒⁵⁴ | 112 / 113 | 171⁴⁶ / 185⁴⁶˒⁵⁴ | 62 / 60.5 | 54.1⁴⁶ / 54.6⁴⁶˒⁵⁴ | 96.1 / 99.3 | 183⁴⁶ / 184⁴⁶˒⁵⁴ | 114 / 114 |
| node-postgres-js | default | 485¹⁶ / 484 | 513¹⁶ / 512¹⁶ | 220⁴⁶ / 220⁴⁶˒⁵⁴ | 132 / 132 | 162⁴⁶ / 154⁴⁶˒⁵⁴ | 67.1 / 67.1 | 57.4⁴⁶ / 55.5⁴⁶˒⁵⁴ | 123¹⁶ / 130 | 166⁴⁶ / 170⁴⁶˒⁵⁴ | 209 / 208 |
| node-postgres-js | tuned | 485¹⁶ / 554 | 543¹⁶ / 546¹⁶ | 218⁴⁶ / 221⁴⁶˒⁵⁴ | 131¹⁶ / 145¹⁶ | 164⁴⁶ / 156⁴⁶˒⁵⁴ | 65.9 / 67.4 | 58.7⁴⁶ / 97⁴⁶˒⁵⁴ | 131 / 137¹⁶ | 166⁴⁶ / 172⁴⁶˒⁵⁴ | 97.8 / 209 |
| php-pgsql | default | 217 / 217 | 217 / 217 | 308⁴⁶ / 308⁴⁶˒⁵⁴ | 22.5 / 22.5 | 31.7⁴⁶ / 31.7⁴⁶˒⁵⁴ | 2.17 / 2.17 | 2.89⁴⁶ / 2.89⁴⁶˒⁵⁴ | 18.1 / 18.1 | 25.5⁴⁶ / 25.5⁴⁶˒⁵⁴ | 22.5 / 22.5 |
| php-pgsql | tuned | 217 / 217 | 217 / 217 | 308⁴⁶ / 308⁴⁶˒⁵⁴ | 22.5 / 22.5 | 31.7⁴⁶ / 31.7⁴⁶˒⁵⁴ | 2.17 / 2.17 | 2.89⁴⁶ / 2.89⁴⁶˒⁵⁴ | 18.1 / 18.1 | 25.5⁴⁶ / 25.5⁴⁶˒⁵⁴ | 22.5 / 22.5 |
| php-pdo-pgsql | default | 217 / 217 | 217 / 217 | 296⁴⁶ / 296⁴⁶˒⁵⁴ | 22.5 / 22.5 | 31.3⁴⁶ / 31.3⁴⁶˒⁵⁴ | 2.17 / 2.17 | 2.89⁴⁶ / 2.89⁴⁶˒⁵⁴ | 18.1 / 18.1 | 26⁴⁶ / 26⁴⁶˒⁵⁴ | 22.5 / 22.5 |
| php-pdo-pgsql | tuned | 217 / 217 | 217 / 217 | 296⁴⁶ / 296⁴⁶˒⁵⁴ | 22.5 / 22.5 | 31.3⁴⁶ / 31.3⁴⁶˒⁵⁴ | 2.17 / 2.17 | 2.89⁴⁶ / 2.89⁴⁶˒⁵⁴ | 18.1 / 18.1 | 26⁴⁶ / 26⁴⁶˒⁵⁴ | 22.5 / 22.5 |
| rb-pg | default | 279¹⁶ / 279¹⁶ | 279¹⁶ / 279¹⁶ | 457¹⁶˒⁴⁶ / 458¹⁶˒⁴⁶˒⁵⁴ | 82.8 / 82.8 | 93.1⁴⁶ / 93.1⁴⁶˒⁵⁴ | 18.4 / 18.4 | 28.7⁴⁶ / 28.7⁴⁶˒⁵⁴ | 44.4 / 63.1 | 117¹⁶˒⁴⁶ / 117¹⁶˒⁴⁶˒⁵⁴ | 145 / 145 |
| rb-pg | tuned | 279¹⁶ / 279¹⁶ | 279¹⁶ / 279¹⁶ | 457¹⁶˒⁴⁶ / 458¹⁶˒⁴⁶˒⁵⁴ | 82.8 / 82.8 | 93.1⁴⁶ / 80.8⁴⁶˒⁵⁴ | 18.4 / 18.4 | 28.7⁴⁶ / 28.7⁴⁶˒⁵⁴ | 44.4 / 44.4 | 117⁴⁶ / 117⁴⁶˒⁵⁴ | 145 / 145 |
| py-psycopg2 | default | 322 / 322 | 322 / 322 | 392⁴⁶ / 392⁴⁶˒⁵⁴ | 32.4 / 32.4 | 40⁴⁶ / 40⁴⁶˒⁵⁴ | 3.25 / 3.25 | 4.72⁴⁶ / 4.72⁴⁶˒⁵⁴ | 26.5 / 26.6 | 33.2⁴⁶ / 33.2⁴⁶˒⁵⁴ | 32.5 / 32.5 |
| py-psycopg | default | 322 / 322 | 322 / 322 | 391⁴⁶ / 391⁴⁶˒⁵⁴ | 32.4 / 32.4 | 39.1⁴⁶ / 39.1⁴⁶˒⁵⁴ | 3.14 / 3.14 | 3.97⁴⁶ / 3.97⁴⁶˒⁵⁴ | 26.4 / 26.4 | 32.6⁴⁶ / 32.6⁴⁶˒⁵⁴ | 32.4 / 32.4 |
| py-psycopg-pure | default | 323 / 323 | 323 / 323 | 392⁴⁶ / 392⁴⁶˒⁵⁴ | 32.5 / 32.5 | 39.3⁴⁶ / 39.3⁴⁶˒⁵⁴ | 3.39 / 3.39 | 4.13⁴⁶ / 4.13⁴⁶˒⁵⁴ | 27.1 / 27.1 | 33⁴⁶ / 33.1⁴⁶˒⁵⁴ | 32.5 / 32.5 |
| py-pg8000 | default | 220 / 220 | 220 / 220 | 205⁴⁶ / 205⁴⁶˒⁵⁴ | 21.8 / 21.8 | 19.8⁴⁶ / 19.8⁴⁶˒⁵⁴ | 2.37 / 2.37 | 2.09⁴⁶ / 2.09⁴⁶˒⁵⁴ | 18.3 / 18.3 | 17.2⁴⁶ / 17.2⁴⁶˒⁵⁴ | 21.8 / 21.8 |
| py-asyncpg | default | 218 / 220 | 343 / 349 | 198 / 198⁵⁴ | 21.8 / 21.8 | 20.3 / 20.4⁵⁴ | 2.3 / 2.3 | 3.06 / 2.81⁵⁴ | 19.6 / 19.2 | 17 / 18.3⁵⁴ | 21.8 / 21.8 |
| py-psycopg-async | default | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.4 / 32.4 | 39.3 / 39.3⁵⁴ | 3.28 / 3.28 | 3.98 / 3.98⁵⁴ | 26.6 / 26.6 | 32.7 / 32.7⁵⁴ | 32.5 / 32.5 |
| rust-tokio-postgres | default | 148 / 148 | 148 / 148 | 149 / 149⁵⁴ | 15.8 / 15.9 | 15.8 / 15.8⁵⁴ | 1.29 / 1.29 | 1.14 / 1.14⁵⁴ | 10.5 / 10.6 | 9.68 / 9.75⁵⁴ | 16 / 16 |
| java-r2dbc-postgresql | default | 41.1 / 47.5 | 31.8 / 27 | 56.5¹⁶˒⁴⁷ / 65.2¹⁶˒⁴⁷˒⁵⁴ | 39.2 / 40.9 | 49.4⁴⁷ / 49⁴⁷˒⁵⁴ | 39.2¹⁶ / 52.7¹⁶ | 36.8¹⁶˒⁴⁷ / 56.3⁴⁷˒⁵⁴ | 52.9¹⁶ / 36.9¹⁶ | 53.7⁴⁷ / 42.7⁴⁷˒⁵⁴ | n/a / n/a |
| perl-dbd-pg | default | 215 / 215 | 215 / 215 | 293⁴⁶ / 293⁴⁶˒⁵⁴ | 21.7 / 21.7 | 29.3⁴⁶ / 29.3⁴⁶˒⁵⁴ | 2.26 / 2.26 | 2.94⁴⁶ / 2.93⁴⁶˒⁵⁴ | 17.9 / 17.9 | 24.4⁴⁶ / 24.4⁴⁶˒⁵⁴ | 21.9 / 21.9 |
| odbc-psqlodbc | default | 108 / 108 | 108 / 108 | 196⁴⁶ / 196⁴⁶˒⁵⁴ | 10.8 / 10.8 | 19.5⁴⁶ / 19.5⁴⁶˒⁵⁴ | 1.01 / 1.01 | 1.9⁴⁶ / 1.9⁴⁶˒⁵⁴ | 9.22 / 9.22 | 16.6⁴⁶ / 16.6⁴⁶˒⁵⁴ | n/a / n/a |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁶ **bytea in text format is hex.** In the text result format PostgreSQL sends bytea hex-encoded (2 characters per byte) and the driver or application decodes it; that decoding is most of the client CPU here. Binary-format reads skip it (libpq tuned, pgx, the Rust crates).  
⁴⁷ **Prepared statements switch to binary transfer.** pgjdbc sends a PreparedStatement in binary format after prepareThreshold (5) executions, so bytea arrives raw. The frameworks read through prepared statements; the pgjdbc driver cell uses a plain Statement (text format, hex decoding), which is why the frameworks cost less here. (Validation report: reports/validation.md.)  
⁵⁴ **PG 19 sends bytea faster.** PostgreSQL 19 spends about a third of PG 18's server CPU sending bytea values (100 KB, binary format: 355 vs 1,050 ns/KB). Client CPU is unchanged except for drivers whose CPU follows server timing (Npgsql).  

### T6 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | batch | copy | multiparam | sqltext |
|---|---|---|---|---|---|
| rust-sqlx | default | n/a / n/a | 0.125 / 0.125 | 0.465 / 0.465 | 0.207 / 0.203 |
| c-libpq | default | 0.0586 / 0.0586 | 0.0898 / 0.0898 | 0.156 / 0.156 | 0.148 / 0.148 |
| cpp-libpqxx | default | 1.01 / 1.04 | 0.129 / 0.129 | 0.551 / 0.551 | 0.289 / 0.289 |
| go-pgx | default | 5.26 / 5.32 | 5.35 / 5.34 | 5.32 / 5.39 | 4.83 / 4.78 |
| go-pgx-stdlib | default | n/a / n/a | n/a / n/a | 5.45 / 5.55 | 5.25 / 5.01 |
| go-lib-pq | default | n/a / n/a | 5.14 / 5.22 | 4.98 / 4.98 | 5.05 / 4.89 |
| go-lib-pq | tuned | n/a / n/a | 5.21 / 5.15 | 5.42 / 5 | 4.92 / 5.18 |
| java-pgjdbc | default | 42.9 / 42.5 | 30.6 / 31.6 | 40.4 / 40.3 | 46.4 / 46.5 |
| java-pgjdbc | tuned | 46.9 / 42.5 | 31.1 / 31.6 | 39.8 / 38.9 | 46.4 / 46.1 |
| rust-postgres | default | n/a / n/a | 0.18 / 0.18 | 0.555 / 0.555 | 0.141 / 0.141 |
| dotnet-npgsql | default | 34.6⁴⁵ / 30⁴⁵ | 25.3⁴⁵ / 25.3⁴⁵ | 39.2⁴⁵ / 31.8⁴⁵ | 27.8⁴⁵ / 28.7⁴⁵ |
| dotnet-npgsql | tuned | 28.8⁴⁵ / 25.6⁴⁵ | 25.7⁴⁵ / 25.2⁴⁵ | 32.3⁴⁵ / 35.9⁴⁵ | 37.3⁴⁵ / 37.4⁴⁵ |
| node-pg | default | n/a / n/a | 85.7 / 88.5 | 101 / 102 | 84.7 / 81.3 |
| node-pg | tuned | n/a / n/a | 88 / 87.2 | 101 / 100 | 84.6 / 81.3 |
| node-pg-native | default | n/a / n/a | n/a / n/a | 67 / 67 | 69.1 / 70 |
| node-pg-native | tuned | n/a / n/a | n/a / n/a | 66.5 / 66.7 | 70 / 69.4 |
| node-postgres-js | default | 76.4 / 77.1 | 90.5 / 88.2 | 75.8 / 76.4 | 71.6 / 71 |
| node-postgres-js | tuned | 76.7 / 76.6 | 90.6 / 91.4 | 76.5 / 75.8 | 70.8 / 71.3 |
| php-pgsql | default | n/a / n/a | 0.148 / 0.148 | 0.367 / 0.367 | 0.312 / 0.312 |
| php-pgsql | tuned | n/a / n/a | 0.148 / 0.148 | 0.367 / 0.367 | 0.312 / 0.312 |
| php-pdo-pgsql | default | n/a / n/a | 0.137 / 0.137 | 1.3 / 1.3 | 0.301 / 0.301 |
| php-pdo-pgsql | tuned | n/a / n/a | 0.137 / 0.137 | 1.3 / 1.3 | 0.301 / 0.301 |
| rb-pg | default | 1.16 / 1.16 | 1.47 / 1.44 | 1.54 / 1.56 | 1.76 / 1.72 |
| rb-pg | tuned | 1.16 / 1.16 | 1.44 / 1.44 | 1.61 / 1.56 | 1.75 / 1.72 |
| py-psycopg2 | default | 0.422 / 0.43 | 0.609 / 0.609 | 0.832 / 0.832 | 0.379 / 0.379 |
| py-psycopg2 | tuned | 0.938 / 0.941 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-psycopg | default | 0.445 / 0.441 | 0.391 / 0.379 | 3.32 / 3.32 | 4.99 / 4.99 |
| py-psycopg-pure | default | 0.805 / 0.812 | 0.605 / 0.609 | 3.61 / 3.61 | 5.14 / 5.14 |
| py-pg8000 | default | 0.188 / 0.188 | 0.207 / 0.207 | 0.613 / 0.609 | 0.223 / 0.223 |
| py-asyncpg | default | 0.426 / 0.426 | 0.355 / 0.355 | 0.535 / 0.535 | 0.25 / 0.25 |
| py-psycopg-async | default | 0.457 / 0.453 | 0.164 / 0.164 | 3.32 / 3.32 | 4.98 / 4.98 |
| rust-tokio-postgres | default | 1.75 / 1.75 | 0.18 / 0.18 | 0.555 / 0.555 | 0.141 / 0.141 |
| java-r2dbc-postgresql | default | 27.2 / 28.9 | 30 / 31.9 | 33.6 / 45.4 | 34.4 / 38.7 |
| perl-dbd-pg | default | 0.551 / 0.551 | 0.312 / 0.316 | 1.2 / 1.19 | 0.332 / 0.332 |
| odbc-psqlodbc | default | 0.469 / 0.469 | n/a / n/a | 0.75 / 0.75 | 0.297 / 0.297 |

⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
