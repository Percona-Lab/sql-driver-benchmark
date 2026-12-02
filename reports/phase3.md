# Phase 3 report — frameworks, ORMs and query builders

> **AI-generated results.** This benchmark was designed, run and analyzed with an AI assistant (Claude). Results and findings have been spot-checked by a person, but not every number and explanation has been verified in detail, and some may be wrong. The code and raw data are published so you can verify anything here; please report problems as [issues](https://github.com/Percona-Lab/sql-driver-benchmark/issues).

Run: 2026-11-22 → 2026-11-26, same host, servers and method as [Phase 1](phase1.md) and [Phase 2](phase2.md); JIT cells
were rerun on 2026-11-26 with the plateau check described below. 22 frameworks in eight languages, each measured on the
same tests as the drivers, in two configurations: **default** (the framework's usual idiom: entities/models, its query
builder) and **tuned** (the framework's own lighter API: scalar/array results, streaming, bulk insert — listed exactly
below). Tests that a framework does not change (connects go through the driver) are not repeated here.

| language | frameworks | on driver |
|---|---|---|
| Python 3.14 | SQLAlchemy 2.1.9 Core and ORM, Django 6.1.3 ORM | mysqlclient |
| Java 25 | Spring JDBC 7.1.0 (JdbcTemplate), jOOQ 3.21.10, Hibernate ORM 7.4.17 | MySQL Connector/J 26.10 |
| Go | sqlx 1.4.0, GORM 1.31.2 | go-sql-driver/mysql 1.10.2 |
| Node.js 26 | Knex 3.3.0, Drizzle 0.45.4, TypeORM 1.1.3, Sequelize 6.37.8 | mysql2 3.24.6 |
| Node.js 26 | Prisma 7.10.1 (driver adapter) | mariadb 3.5.5 |
| .NET 10 | Dapper 2.1.100, EF Core 9.0.23 + Pomelo 9.0.0 | MySqlConnector |
| PHP 8.5 | Doctrine DBAL 4.6.0, Doctrine ORM 3.8.0, Eloquent (illuminate/database 13.43.0) | PDO_MySQL (mysqlnd) |
| Ruby 4.0 (YJIT) | Sequel 5.110.0, ActiveRecord 8.1.4.1 | mysql2 0.5.7 |
| Rust | Diesel 2.4.0 | libmysqlclient 9.7 (C) |
| Rust | SeaORM 2.0.4 | sqlx 0.9.1 |

All numbers are **client CPU per operation** (user + kernel, whole process, GC and JIT threads included), median of 5
fresh processes, in steady state, shown as **Percona / MariaDB**; memory tables come from a separate memory pass.
Interactive version: https://percona-lab.github.io/sql-driver-benchmark/ · Method: [SPEC.md](../SPEC.md) ·
host pitfalls we found and fixed: [measurement-pitfalls](../docs/measurement-pitfalls.md) · anomalies checked and explained: [validation](validation.md).

**Memory measures.** *Memory for the work* is the peak resident memory during a measured iteration minus the memory at its
start. It reads near zero when a runtime keeps freed memory between iterations (Python's allocator, garbage-collected heaps),
so for those *memory growth* is the better measure: the highest peak minus the memory right after connecting, before warm-up.
Growth of JIT/GC runtimes includes heap the runtime chose to keep (the JVM sizes its heap up to a quarter of RAM by default).

**Framework tax** = framework CPU ÷ CPU of the driver it runs on, same server, test and configuration. The driver
baseline is the driver's result for the same variant; for point selects where the driver has no such variant, the
protocol the framework uses (Ruby frameworks: escaped literal SQL; Diesel and SeaORM: prepared statements). For bulk
insert the baseline is the driver's single 1,000-row `INSERT … VALUES (?,?,?,?),…` with bound parameters.

## Correction: steady state for JIT runtimes (2026-11-26)

The adaptive warm-up stopped once three iterations agreed within 5%. Three equal iterations can be a plateau of
not-yet-optimized code: .NET ran streamed reads at about 600 ms per iteration for several iterations, then about 120 ms
once optimized code arrived, so the reported median mixed both. Every timed JIT process is now checked after it runs (first
measured iteration more than 10% above the median of the last three → rerun with 10, 20, then 40 warm-up iterations), and
the 90 earlier JIT cells whose median was more than 5% above their late-iteration level were rerun this way
([SPEC.md](../SPEC.md) section 6). Examples (Percona unless noted, before → after): MySqlConnector streamed rows
480 → **113 ns/row**,
MySql.Data 1,078 → 600 ns/row,
Connector/J buffered rows on MariaDB 272 →
162 ns/row, MariaDB Connector/J 1 KB documents on MariaDB
1,107 → 352 ns/KB. A few JIT cells
still vary between or within processes (GC cycles, or different JIT outcomes per process); they carry the "noisy" note.
The Node.js drivers' streamed results also changed: the runner consumed the driver's stream through an extra async
generator (one more promise per row); it now iterates the driver's stream directly, as an application would (mysql2
288 → 168 ns/row, mariadb
165 → 91.2 ns/row).

**Validation pass (2026-11-29 → 12-02).** Cases where a framework beat its driver, or a driver beat a lower-level library,
were all checked; the measurement problems found were fixed and the affected cells rerun ([validation](validation.md)):
.NET and Ruby YJIT optimize a method only after about 30 calls, so all short-iteration JIT cells were rerun with a minimum
warm-up of 40 (.NET, Ruby), 20 (Node.js) or 10 (Java); Java 1k/10k/mixed documents with 40 and 15 measured iterations; the
PHP driver runner, the C/C++/Go/Rust SQL-text inserts and a Ruby mysql2 runner bug were fixed. Now, for example,
MySqlConnector wide rows cost 32.9 ns/cell and libmysqlclient builds a 1,000-row
INSERT text for 99.5 µs.

## Key findings (Percona; MariaDB is similar, see the tables)

**Point selects: thin layers are nearly free, ORMs are not**
- Dapper 6.07 µs vs MySqlConnector 5.38 µs
  (1.1×); go-sqlx 1.1×; Diesel 5.29 µs vs
  libmysqlclient prepared 4.23 µs; Hibernate with StatelessSession
  6.98 µs vs Connector/J 6.11 µs.
- **Python ORMs are the most expensive per query:** Django 98.4 µs and SQLAlchemy ORM
  76.7 µs vs mysqlclient 6.99 µs
  (14.1× and 11.0×). Building the SQLAlchemy statement once and reusing it
  cuts Core from 45.3 to 15.8 µs.
- Prisma 44.6 µs vs its mariadb driver 7.24 µs
  (6.2×); Eloquent models 48.8 µs vs its query builder
  20.7 µs; Sequelize 36.9 µs.
- In Ruby the model lookup by primary key *is* the fastest path: ActiveRecord `find` 14
  µs, Sequel `Model[pk]` 10.1 µs; the "lighter" APIs we tried were slower (see the tuned list).

**Large results: entities cost 8–43× the driver; the framework's own scalar/array API removes most of it**
- 1M rows as entities, ns/row: Eloquent 4,576, Doctrine ORM
  3,982, SQLAlchemy ORM 3,397, Sequelize
  1,636, Hibernate 1,552, Prisma
  763 — against 107 (PDO),
  218 (mysqlclient), 102 (mysql2),
  161 (Connector/J).
- Tuned (scalars / arrays, no entities): Doctrine DQL scalar 79.7,
  Django `values_list` 202, Hibernate StatelessSession
  314, Sequelize `raw: true`
  217 ns/row. Prisma has no such option
  (685 with `select`).
- **Memory for 1M entities** (growth since connect): Hibernate 1,532 MB,
  ActiveRecord 1,478 MB, Sequelize
  1,309 MB, SQLAlchemy ORM
  1,203 MB, Eloquent 1,204 MB,
  Doctrine 1,059 MB; with `yield_per` SQLAlchemy needs
  3.81 MB, Hibernate StatelessSession
  13.4 MB, Doctrine scalar results
  42.1 MB.
- Streaming through the framework: GORM `Rows` + `ScanRows` 893 ns/row vs go-sql-driver
  101 (8.9×); Drizzle's `iterator()`
  1,807 ns/row vs mysql2 168. ActiveRecord cannot
  stream (its `find_each` runs 1,000 keyset queries); Sequelize and Prisma have no row streaming.

**Wide rows and large values**
- 100 mixed-type columns: Doctrine ORM 640 ns/cell and Eloquent
  802 vs PDO 53.9; Prisma
  875 vs mariadb 218; Diesel
  53.7 vs libmysqlclient 11.1 (its per-column
  deserialization dominates in an otherwise cheap stack).
- Large values cost little extra: on 10 KB BLOBs most frameworks are within 1.1–1.8× of their driver (Dapper
  1.9×, GORM 1.2×, TypeORM
  1.2×); copying the bytes is the driver's work. Defaults that load the whole entity
  also read the row's other large column: SQLAlchemy ORM 2.4× and Diesel
  2.2× by default, 1.1× and
  0.8× selecting only that column. Prisma 2.9×.
- **SeaORM 2.0.4 cannot read a MySQL JSON column as text** (only as parsed JSON), so its text-JSON results are n/a on
  Percona.

**Bulk insert: the API decides, and some "bulk" APIs insert row by row**
- Per-row model inserts (the default ORM idiom), µs per 1,000 rows: Sequel 27,909, ActiveRecord
  26,285, SQLAlchemy ORM unit of work 15,389, Doctrine ORM
  11,009, Hibernate 8,118. With the framework's bulk API:
  Sequel `multi_insert` 1,660, ActiveRecord `insert_all`
  5,408, SQLAlchemy ORM bulk INSERT
  4,400, Hibernate `StatelessSession.insertMultiple()`
  1,762 — against one driver-level 1,000-row INSERT: mysql2 (Ruby)
  351, mysqlclient 1,811, Connector/J
  397.
- **Prisma `createMany`: 33,744 µs per 1,000 rows**, 134.4× its driver's
  multi-row INSERT (251 µs). Drizzle builds one multi-row INSERT but needs
  6,648 µs to do it (33.9×).
- **Dapper's `Execute(sql, list)` runs the statement once per element** (5,613 µs per 1,000 rows),
  as does Doctrine DBAL's `insert()` (6,241). Neither is a multi-row insert.
- **Hibernate's `StatelessSession.insert()` is not batched** even with `hibernate.jdbc.batch_size`: our first tuned run
  used it and measured 6,109 µs per 1,000 rows; `insertMultiple()` batches (1,762 µs).

**Other**
- Diesel runs session-setup statements on every connection: a plain connect costs 63.3 µs vs
  23.9 µs for libmysqlclient alone.
- JdbcTemplate with a global streaming fetch size (`setFetchSize(Integer.MIN_VALUE)`) makes every single-row lookup slower:
  16.2 vs 7.75 µs. Set it per query.

## Framework tax tables

Default and tuned framework CPU next to the driver baseline (Percona). Ratios below 1 happen where the framework uses a
cheaper API than the driver's default (e.g. numeric arrays instead of PDO's FETCH_BOTH, or typed readers).

### Point select (parameterized) — µs/query, Percona

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (param) | 45.3 | 15.8 | py-mysqlclient (param) 6.99 | 6.5× | 2.3× |
| py-sqlalchemy-orm (param) | 76.7 | 35.9 | py-mysqlclient (param) 6.99 | 11.0× | 5.1× |
| py-django-orm (param) | 98.4 | 96.5 | py-mysqlclient (param) 6.99 | 14.1× | 13.8× |
| java-jdbctemplate (param) | 7.75 | 16.2 | java-connector-j (param) 6.11 | 1.3× | 2.7× |
| java-jooq (param) | 9.58 | 7.91 | java-connector-j (param) 6.11 | 1.6× | 1.3× |
| java-hibernate (param) | 10.2 | 6.98 | java-connector-j (param) 6.11 | 1.7× | 1.2× |
| go-sqlx (param) | 14.2 | 6.82 | go-sql-driver (param) 13.4 | 1.1× | 1.1× |
| go-gorm (param) | 17.7 | 9.77 | go-sql-driver (param) 13.4 | 1.3× | 1.6× |
| node-knex (param) | 12.9 | – | node-mysql2 (param) 8.86 | 1.5× | – |
| node-drizzle (param) | 21.4 | 10.6 | node-mysql2 (param) 8.86 | 2.4× | 1.2× |
| node-sequelize (param) | 36.9 | 32.6 | node-mysql2 (param) 8.86 | 4.2× | 3.7× |
| node-typeorm (param) | 18.5 | 15 | node-mysql2 (param) 8.86 | 2.1× | 1.7× |
| node-prisma (param) | 44.6 | 43.9 | node-mariadb (param) 7.24 | 6.2× | 6.2× |
| dotnet-dapper (param) | 6.07 | 6.08 | dotnet-mysqlconnector (param) 5.38 | 1.1× | 1.1× |
| dotnet-efcore (param) | 11.9 | 7.65 | dotnet-mysqlconnector (param) 5.38 | 2.2× | 1.4× |
| php-dbal (param) | 7.52 | 5.78 | php-pdo-mysql (param) 4.98 | 1.5× | 1.2× |
| php-doctrine-orm (param) | 14 | 14.5 | php-pdo-mysql (param) 4.98 | 2.8× | 2.9× |
| php-eloquent (param) | 48.8 | 20.7 | php-pdo-mysql (param) 4.98 | 9.8× | 4.2× |
| rb-sequel (param) | 10.1 | 10.1 | rb-mysql2 (literal) 7.7 | 1.3× | 1.3× |
| rb-activerecord (param) | 14 | 13.9 | rb-mysql2 (literal) 7.7 | 1.8× | 1.8× |
| rust-seaorm (param) | 18.8 | 18.5 | rust-sqlx (param) 12.6 | 1.5× | 1.5× |
| rust-diesel (param) | 5.29 | 5.05 | c-libmysqlclient (prepared) 4.23 | 1.3× | 1.2× |

### 1M rows, buffered — ns/row, Percona

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (text-buffered) | 483 | 484 | py-mysqlclient (text-buffered) 218 | 2.2× | 2.2× |
| py-sqlalchemy-orm (text-buffered) | 3,397 | 2,137 | py-mysqlclient (text-buffered) 218 | 15.6× | 9.8× |
| py-django-orm (text-buffered) | 1,987 | 202 | py-mysqlclient (text-buffered) 218 | 9.1× | 0.9× |
| java-jdbctemplate (text-buffered) | 165 | 117 | java-connector-j (text-buffered) 161 | 1.0× | 0.9× |
| java-jooq (text-buffered) | 306 | 164 | java-connector-j (text-buffered) 161 | 1.9× | 1.3× |
| java-hibernate (text-buffered) | 1,552 | 314 | java-connector-j (text-buffered) 161 | 9.6× | 2.4× |
| go-sqlx (text-buffered) | 222 | 222 | go-sql-driver (–) – | – | – |
| go-gorm (text-buffered) | 323 | 291 | go-sql-driver (–) – | – | – |
| node-knex (text-buffered) | 102 | – | node-mysql2 (text-buffered) 102 | 1.0× | – |
| node-drizzle (text-buffered) | 216 | 214 | node-mysql2 (text-buffered) 102 | 2.1× | 4.4× |
| node-sequelize (text-buffered) | 1,636 | 217 | node-mysql2 (text-buffered) 102 | 16.1× | 4.4× |
| node-typeorm (text-buffered) | 641 | 110 | node-mysql2 (text-buffered) 102 | 6.3× | 2.2× |
| node-prisma (text-buffered) | 763 | 685 | node-mariadb (text-buffered) 97.7 | 7.8× | 16.8× |
| dotnet-dapper (text-buffered) | 160 | 130 | dotnet-mysqlconnector (–) – | – | – |
| dotnet-efcore (text-buffered) | 1,140 | 333 | dotnet-mysqlconnector (–) – | – | – |
| php-dbal (text-buffered) | 170 | 80 | php-pdo-mysql (text-buffered) 107 | 1.6× | 0.8× |
| php-doctrine-orm (text-buffered) | 3,982 | 79.7 | php-pdo-mysql (text-buffered) 107 | 37.1× | 0.8× |
| php-eloquent (text-buffered) | 4,576 | 230 | php-pdo-mysql (text-buffered) 107 | 42.6× | 2.3× |
| rb-sequel (text-buffered) | 249 | 220 | rb-mysql2 (text-buffered) 244 | 1.0× | 1.3× |
| rb-activerecord (text-buffered) | 601 | 191 | rb-mysql2 (text-buffered) 244 | 2.5× | 1.1× |
| rust-seaorm (binary-buffered) | 325 | 301 | rust-sqlx (binary-buffered) 293 | 1.1× | 1.0× |
| rust-diesel (binary-buffered) | 71.4 | 44.2 | c-libmysqlclient (binary-buffered) 26.8 | 2.7× | 1.6× |

### 1M rows, streamed — ns/row, Percona

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (text-streamed) | 351 | 339 | py-mysqlclient (text-streamed) 320 | 1.1× | 1.1× |
| py-sqlalchemy-orm (text-streamed) | 2,121 | 2,122 | py-mysqlclient (text-streamed) 320 | 6.6× | 6.6× |
| py-django-orm (text-streamed) | 1,824 | 184 | py-mysqlclient (text-streamed) 320 | 5.7× | 0.6× |
| java-jdbctemplate (text-streamed) | 144 | 117 | java-connector-j (text-streamed) 148 | 1.0× | 1.0× |
| java-jooq (text-streamed) | 196 | 164 | java-connector-j (text-streamed) 148 | 1.3× | 1.4× |
| java-hibernate (text-streamed) | 1,093 | 304 | java-connector-j (text-streamed) 148 | 7.4× | 2.6× |
| go-sqlx (text-streamed) | 197 | 197 | go-sql-driver (text-streamed) 101 | 1.9× | 2.0× |
| go-gorm (text-streamed) | 893 | 843 | go-sql-driver (text-streamed) 101 | 8.9× | 8.4× |
| node-knex (text-streamed) | 264 | – | node-mysql2 (text-streamed) 168 | 1.6× | – |
| node-drizzle (text-streamed) | 1,807 | 1,826 | node-mysql2 (text-streamed) 168 | 10.7× | 11.8× |
| node-typeorm (text-streamed) | 167 | 163 | node-mysql2 (text-streamed) 168 | 1.0× | 1.1× |
| dotnet-dapper (text-streamed) | 127 | 129 | dotnet-mysqlconnector (text-streamed) 113 | 1.1× | 1.1× |
| dotnet-efcore (text-streamed) | 1,049 | 211 | dotnet-mysqlconnector (text-streamed) 113 | 9.3× | 1.9× |
| php-dbal (text-streamed) | 154 | 155 | php-pdo-mysql (text-streamed) 102 | 1.5× | 1.6× |
| php-doctrine-orm (text-streamed) | 4,135 | 79.3 | php-pdo-mysql (text-streamed) 102 | 40.6× | 0.8× |
| php-eloquent (text-streamed) | 541 | 541 | php-pdo-mysql (text-streamed) 102 | 5.3× | 5.6× |
| rb-sequel (text-streamed) | 239 | 182 | rb-mysql2 (text-streamed) 196 | 1.2× | 1.1× |
| rb-activerecord (text-streamed) | 730 | 231 | rb-mysql2 (text-streamed) 196 | 3.7× | 1.4× |
| rust-seaorm (binary-streamed) | 344 | 319 | rust-sqlx (binary-streamed) 277 | 1.2× | 1.2× |
| rust-diesel (binary-streamed) | 68.6 | 43.7 | c-libmysqlclient (binary-streamed) 24.6 | 2.8× | 1.8× |

### 10,000 × 100 mixed-type columns — ns/cell, Percona

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (mix-text) | 205 | 205 | py-mysqlclient (mix-text) 197 | 1.0× | 1.0× |
| py-sqlalchemy-orm (mix-text) | 449 | 367 | py-mysqlclient (mix-text) 197 | 2.3× | 1.9× |
| py-django-orm (mix-text) | 366 | 199 | py-mysqlclient (mix-text) 197 | 1.9× | 1.0× |
| java-jdbctemplate (mix-text) | 63.9 | 59.2 | java-connector-j (mix-text) 88.6 | 0.7× | 0.7× |
| java-jooq (mix-text) | 184 | 221 | java-connector-j (mix-text) 88.6 | 2.1× | 2.5× |
| java-hibernate (mix-text) | 192 | 131 | java-connector-j (mix-text) 88.6 | 2.2× | 1.5× |
| go-sqlx (mix-text) | 127 | 131 | go-sql-driver (mix-text) 61.9 | 2.1× | 2.1× |
| go-gorm (mix-text) | 222 | 207 | go-sql-driver (mix-text) 61.9 | 3.6× | 3.4× |
| node-knex (mix-text) | 129 | – | node-mysql2 (mix-text) 130 | 1.0× | – |
| node-drizzle (mix-text) | 288 | 286 | node-mysql2 (mix-text) 130 | 2.2× | 2.9× |
| node-sequelize (mix-text) | 499 | 283 | node-mysql2 (mix-text) 130 | 3.9× | 2.9× |
| node-typeorm (mix-text) | 278 | 304 | node-mysql2 (mix-text) 130 | 2.1× | 3.1× |
| node-prisma (mix-text) | 875 | 888 | node-mariadb (mix-text) 218 | 4.0× | 8.1× |
| dotnet-dapper (mix-text) | 97.5 | 41.3 | dotnet-mysqlconnector (mix-text) 32.9 | 3.0× | 1.3× |
| dotnet-efcore (mix-text) | 132 | 84 | dotnet-mysqlconnector (mix-text) 32.9 | 4.0× | 2.6× |
| php-dbal (mix-text) | 124 | 102 | php-pdo-mysql (mix-text) 53.9 | 2.3× | 2.4× |
| php-doctrine-orm (mix-text) | 640 | 432 | php-pdo-mysql (mix-text) 53.9 | 11.9× | 10.1× |
| php-eloquent (mix-text) | 802 | 140 | php-pdo-mysql (mix-text) 53.9 | 14.9× | 3.3× |
| rb-sequel (mix-text) | 324 | 242 | rb-mysql2 (mix-text) 259 | 1.3× | 1.3× |
| rb-activerecord (mix-text) | 556 | 323 | rb-mysql2 (mix-text) 259 | 2.1× | 1.7× |
| rust-seaorm (mix-binary) | 145 | 144 | rust-sqlx (mix-binary) 132 | 1.1× | 1.1× |
| rust-diesel (mix-binary) | 53.7 | 53.1 | c-libmysqlclient (mix-binary) 11.1 | 4.9× | 4.8× |

### 1,000 × 10 KB BLOBs — ns/KB, Percona

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (10k-doc_bin) | 379 | 377 | py-mysqlclient (10k-doc_bin) 349 | 1.1× | 1.1× |
| py-sqlalchemy-orm (10k-doc_bin) | 855 | 378 | py-mysqlclient (10k-doc_bin) 349 | 2.4× | 1.1× |
| py-django-orm (10k-doc_bin) | 514 | 370 | py-mysqlclient (10k-doc_bin) 349 | 1.5× | 1.1× |
| java-jdbctemplate (10k-doc_bin) | 319 | 274 | java-connector-j (10k-doc_bin) 282 | 1.1× | 1.0× |
| java-jooq (10k-doc_bin) | 358 | 345 | java-connector-j (10k-doc_bin) 282 | 1.3× | 1.2× |
| java-hibernate (10k-doc_bin) | 345 | 328 | java-connector-j (10k-doc_bin) 282 | 1.2× | 1.2× |
| go-sqlx (10k-doc_bin) | 306 | 307 | go-sql-driver (10k-doc_bin) 257 | 1.2× | 1.2× |
| go-gorm (10k-doc_bin) | 314 | 309 | go-sql-driver (10k-doc_bin) 257 | 1.2× | 1.2× |
| node-knex (10k-doc_bin) | 598 | – | node-mysql2 (10k-doc_bin) 513 | 1.2× | – |
| node-drizzle (10k-doc_bin) | 674 | 675 | node-mysql2 (10k-doc_bin) 513 | 1.3× | 1.4× |
| node-sequelize (10k-doc_bin) | 854 | 706 | node-mysql2 (10k-doc_bin) 513 | 1.7× | 1.4× |
| node-typeorm (10k-doc_bin) | 636 | 619 | node-mysql2 (10k-doc_bin) 513 | 1.2× | 1.3× |
| node-prisma (10k-doc_bin) | 1,545 | 1,546 | node-mariadb (10k-doc_bin) 525 | 2.9× | 3.0× |
| dotnet-dapper (10k-doc_bin) | 430 | 394 | dotnet-mysqlconnector (10k-doc_bin) 227 | 1.9× | 1.7× |
| dotnet-efcore (10k-doc_bin) | 380 | 371 | dotnet-mysqlconnector (10k-doc_bin) 227 | 1.7× | 1.6× |
| php-dbal (10k-doc_bin) | 791 | 789 | php-pdo-mysql (10k-doc_bin) 558 | 1.4× | 1.4× |
| php-doctrine-orm (10k-doc_bin) | 792 | 771 | php-pdo-mysql (10k-doc_bin) 558 | 1.4× | 1.4× |
| php-eloquent (10k-doc_bin) | 670 | 669 | php-pdo-mysql (10k-doc_bin) 558 | 1.2× | 1.2× |
| rb-sequel (10k-doc_bin) | 934 | 611 | rb-mysql2 (10k-doc_bin) 558 | 1.7× | 1.0× |
| rb-activerecord (10k-doc_bin) | 966 | 577 | rb-mysql2 (10k-doc_bin) 558 | 1.7× | 0.9× |
| rust-seaorm (10k-doc_bin) | 267 | 255 | rust-sqlx (10k-doc_bin) 222 | 1.2× | 1.1× |
| rust-diesel (10k-doc_bin) | 512 | 178 | c-libmysqlclient (10k-doc_bin) 230 | 2.2× | 0.8× |

### Bulk insert, 1M rows — µs/1,000 rows, Percona

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (batch) | 3,225 | 3,264 | py-mysqlclient (multiparam) 1,811 | 1.8× | 1.8× |
| py-sqlalchemy-orm (batch) | 15,389 | 4,400 | py-mysqlclient (multiparam) 1,811 | 8.5× | 2.4× |
| py-django-orm (batch) | 8,014 | 8,028 | py-mysqlclient (multiparam) 1,811 | 4.4× | 4.4× |
| java-jdbctemplate (batch) | 5,661 | 1,488 | java-connector-j (multiparam) 397 | 14.2× | 5.1× |
| java-jooq (batch) | 6,097 | 1,793 | java-connector-j (multiparam) 397 | 15.3× | 6.1× |
| java-hibernate (batch) | 8,118 | 1,762 | java-connector-j (multiparam) 397 | 20.4× | 6.0× |
| go-sqlx (batch) | 466 | 379 | go-sql-driver (multiparam) 312 | 1.5× | 1.7× |
| go-gorm (batch) | 619 | 454 | go-sql-driver (multiparam) 312 | 2.0× | 2.0× |
| node-knex (batch) | 379 | – | node-mysql2 (multiparam) 196 | 1.9× | – |
| node-drizzle (batch) | 6,648 | 6,665 | node-mysql2 (multiparam) 196 | 33.9× | 34.0× |
| node-sequelize (batch) | 2,833 | 728 | node-mysql2 (multiparam) 196 | 14.4× | 3.7× |
| node-typeorm (batch) | 8,163 | 3,826 | node-mysql2 (multiparam) 196 | 41.6× | 19.5× |
| node-prisma (batch) | 33,744 | 33,261 | node-mariadb (multiparam) 251 | 134.4× | 132.4× |
| dotnet-dapper (batch) | 5,613 | 5,595 | dotnet-mysqlconnector (multiparam) 405 | 13.9× | 13.8× |
| dotnet-efcore (batch) | 3,252 | 4,121 | dotnet-mysqlconnector (multiparam) 405 | 8.0× | 10.2× |
| php-dbal (batch) | 6,241 | 6,225 | php-pdo-mysql (multiparam) 467 | 13.4× | 13.4× |
| php-doctrine-orm (batch) | 11,009 | 11,007 | php-pdo-mysql (multiparam) 467 | 23.6× | 23.6× |
| php-eloquent (batch) | 1,600 | 1,599 | php-pdo-mysql (multiparam) 467 | 3.4× | 3.4× |
| rb-sequel (batch) | 27,909 | 1,660 | rb-mysql2 (multiparam) 351 | 79.5× | 4.7× |
| rb-activerecord (batch) | 26,285 | 5,408 | rb-mysql2 (multiparam) 351 | 74.9× | 15.4× |
| rust-seaorm (batch) | 316 | 318 | rust-sqlx (multiparam) 87.6 | 3.6× | 3.6× |
| rust-diesel (batch) | 1,137 | 1,138 | c-libmysqlclient (multiparam) 65.9 | 17.2× | 17.3× |

## What "tuned" changes

Every "tuned" result uses exactly these changes from the library defaults (server settings are never tuned). Stacks not listed have no tuned configuration.

- **py-sqlalchemy-core**: Point select: statement built once with bindparam() and reused, instead of building select() on every call. Other tests identical to default.
- **py-sqlalchemy-orm**: Point select: column query select(TInt.v) instead of loading entities; large results: execution_options(yield_per=1000); JSON/BLOB: column query; bulk insert: ORM bulk INSERT session.execute(insert(TBulk), list_of_dicts) instead of add_all() + flush (unit of work).
- **py-django-orm**: values_list() (tuples, no model instances) instead of model instances for point select, large results, wide rows and JSON/BLOB; bulk insert identical (bulk_create, batch_size=1000, in both configs).
- **java-hibernate**: hibernate.jdbc.batch_size=1000, hibernate.order_inserts=true, StatelessSession (no persistence context) for reads, bulk insert via StatelessSession.insertMultiple() (one JDBC batch per 1,000 rows), plus all Connector/J tuned options above.
- **java-jooq**: Point select: query built once, keepStatement(true), rebound per call; large results: fetchLazy() with row streaming (fetchSize=Integer.MIN_VALUE); plus all Connector/J tuned options above.
- **java-jdbctemplate**: setFetchSize(Integer.MIN_VALUE) on the template (Connector/J row streaming for every query, which slows single-row lookups); wide rows: RowCallbackHandler instead of RowMapper into a List; plus all Connector/J tuned options above.
- **go-sqlx**: go-sql-driver interpolateParams=true; framework code identical to default.
- **go-gorm**: gorm.Config{SkipDefaultTransaction: true, PrepareStmt: true} plus go-sql-driver interpolateParams=true.
- **node-sequelize**: raw: true (plain objects instead of model instances); bulk insert: queryInterface.bulkInsert() instead of Model.bulkCreate().
- **node-typeorm**: Query builder with getRawOne()/getRawMany() (no entities) for point select, large results and wide rows; bulk insert: repository.insert() instead of repository.save().
- **node-drizzle**: Point select: prepared query with sql.placeholder(), built once. Other tests identical to default.
- **node-prisma**: select only the needed field (select: { v: true }) for point select and large results; other tests identical to default.
- **dotnet-dapper**: buffered: false (streamed rows) for large results and wide rows; bulk insert: one explicit transaction per 1,000 rows.
- **dotnet-efcore**: Point select: EF.CompileQuery with AsNoTracking; large results and wide rows: AsNoTracking(); bulk insert: ChangeTracker.AutoDetectChangesEnabled=false and Pomelo MaxBatchSize(1000).
- **php-dbal**: Connection::fetchOne()/fetchFirstColumn()/fetchAllNumeric() instead of the query builder and associative arrays.
- **php-doctrine-orm**: DQL with scalar/array hydration (getSingleScalarResult, getSingleColumnResult, getArrayResult) instead of entities; bulk insert identical (persist + flush per 1,000 rows).
- **php-eloquent**: Query builder (DB::table / toBase(), value(), pluck()) instead of Eloquent model instances; bulk insert identical (Model::insert of 1,000 rows).
- **rb-activerecord**: pluck() (arrays, no model objects) for large results, wide rows and JSON/BLOB; large results streamed variant: in_batches(of: 1000) + pluck instead of find_each; bulk insert: insert_all (one multi-row INSERT per 1,000 rows) instead of create! per row in a transaction. Point select identical (find, which uses a cached statement; pick, select(:v) and prepared_statements: true were all slower).
- **rb-sequel**: Datasets without models: select_map (arrays/values) for large results, wide rows and JSON/BLOB, stream for the streamed variant; bulk insert: multi_insert (one multi-row INSERT per 1,000 rows) instead of Model.create per row in a transaction. Point select identical (Model[pk]; a prepared statement, get(:v) and bound variables were all slower).
- **rust-diesel**: select() of only the needed column (t_int.v, t_blob.doc / doc_bin) instead of loading the Queryable struct for point select, large results and JSON/BLOB; wide rows and bulk insert identical (all columns needed; insert_into().values(&Vec) is one multi-row INSERT in both).
- **rust-seaorm**: select_only().column(..).into_tuple() (no Model) for point select, large results and JSON/BLOB; wide rows and bulk insert identical (insert_many is one multi-row INSERT in both).

## Full tables

Superscript numbers mark results with a note; the notes follow each table. Connects (T1) appear only for frameworks that
open their own connections.

### T1 — client CPU, µs/connect (Percona / MariaDB)

| stack | config | tcp | tls | tls-verify | socket | tcp@ed25519 | tls-verify-resume | tls-resume |
|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 63.3³ / 60.7³ | 3,735 / 4,009¹ | 863 / 1,153¹ | 41.5³ / 41.1³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| py-sqlalchemy-core | tuned | 63.4³ / 60.5³ | 3,736 / 4,008¹ | 863 / 1,156¹ | 41.7³ / 40.4³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| py-sqlalchemy-orm | default | 95.9³ / 92.8³ | 3,797 / 4,066¹ | 917 / 1,207¹ | 68.7³ / 67.9³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| py-sqlalchemy-orm | tuned | 96.9³ / 93.3³ | 3,794 / 4,066¹ | 916 / 1,208¹ | 68.7³ / 67.4³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| py-django-orm | default | 86.4³ / 83.1³ | 3,784 / 4,049¹ | 903 / 1,192¹ | 61.9³ / 59.5³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| py-django-orm | tuned | 86.6³ / 83.1³ | 3,786 / 4,048¹ | 904 / 1,192¹ | 61.8³ / 60³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| java-hibernate | default | 73.1³ / 67.5³ | 1,651¹⁵ / 6,971¹˒¹⁵ | 4,389 / 10,183¹ | n/a³ / n/a³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| java-hibernate | tuned | 55.9³ / 51.7³ | 1,498¹⁵ / 7,716¹˒¹⁵ | 4,410 / 10,264¹ | n/a³ / n/a³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| rb-sequel | default | 48.6³ / 45³ | 3,824² / 4,100¹˒² | 829 / 1,118¹ | 30.4³ / 28.5³ | n/a / n/a | n/a / n/a¹ | n/a² / n/a¹˒² |
| rb-sequel | tuned | 48.5³ / 45.3³ | 3,824² / 4,102¹˒² | 829 / 1,119¹ | 30.4³ / 28.5³ | n/a / n/a | n/a / n/a¹ | n/a² / n/a¹˒² |
| rb-activerecord | default | 53.5³ / 49.7³ | 3,870² / 4,136¹˒² | 852 / 1,142¹ | 33.1³ / 31.2³ | n/a / n/a | n/a / n/a¹ | n/a² / n/a¹˒² |
| rb-activerecord | tuned | 53.8³ / 49.8³ | 3,872² / 4,140¹˒² | 853 / 1,143¹ | 33.2³ / 31.3³ | n/a / n/a | n/a / n/a¹ | n/a² / n/a¹˒² |
| rust-diesel | default | 63.3³ / 62.2³ | 3,674 / 3,944¹ | 811 / 1,104¹ | 38³ / 37.9³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| rust-diesel | tuned | 63.3³ / 62.5³ | 3,668 / 3,944¹ | 811 / 1,103¹ | 38.1³ / 37.9³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| rust-seaorm | default | 40.6³ / 37.5³ | 197 / 712¹ | 262 / 779¹ | 26.4³ / 24.8³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |
| rust-seaorm | tuned | 40.8³ / 37.4³ | 197 / 712¹ | 261 / 779¹ | 26.4³ / 24.9³ | n/a / n/a | n/a / n/a¹ | n/a / n/a¹ |

¹ **MariaDB TLS key exchange.** MariaDB 12.3 negotiates ECDH on P-521 (secp521r1); Percona Server uses P-256. Much of the extra client CPU per TLS connect on MariaDB is that server-side choice, not the driver.  
² **TLS without a CA loads the system trust store.** With no CA configured, libmysqlclient, MariaDB Connector/C and the drivers built on them (Connector/C++, mysqlclient, MariaDB Connector/Python, Ruby mysql2) and trilogy load and parse the full system CA bundle (120 certificates) on every connection although they verify nothing.  
³ **Different default authentication.** Each server uses its own default authentication: Percona Server caching_sha2_password (SHA-256 plus an extra round trip on the fast path), MariaDB mysql_native_password. Part of the Percona-vs-MariaDB difference in plain connect cost comes from this, not the driver.  
¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  

### T2 — client CPU, µs/query (Percona / MariaDB)

| stack | config | param | prepared | literal |
|---|---|---|---|---|
| py-sqlalchemy-core | default | 45.3 / 45.7 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 15.8 / 16.1 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 76.7 / 76.4 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 35.9 / 35.3 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 98.4 / 97.4 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 96.5 / 95.2 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 7.75 / 7.5 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 16.2 / 15.8 | n/a / n/a | n/a / n/a |
| java-jooq | default | 9.58 / 9.36 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 7.91 / 7.81 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 10.2¹⁵ / 9.96¹⁵ | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 6.98 / 6.82 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 14.2 / 14.7 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 6.82 / 6.84 | n/a / n/a | n/a / n/a |
| go-gorm | default | 17.7 / 17.5 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 9.77 / 9.66 | n/a / n/a | n/a / n/a |
| node-knex | default | 12.9 / 12.9 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 21.4 / 21.5 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 10.6 / 10.6 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 18.5 / 18.7 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 15 / 15.1 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 36.9 / 36.6 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 32.6 / 33.2 | n/a / n/a | n/a / n/a |
| node-prisma | default | 44.6 / 45.2 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 43.9 / 44.8 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 6.07 / 6.08 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 6.08 / 6.07 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 11.9 / 11.8 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 7.65 / 7.66 | n/a / n/a | n/a / n/a |
| php-dbal | default | 7.52 / 7.48 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 5.78 / 5.75 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 14 / 14 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 14.5 / 14.5 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 48.8 / 48.4 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 20.7 / 20.6 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 10.1²⁰ / 9.97²⁰ | n/a²⁰ / n/a²⁰ | n/a²⁰ / n/a²⁰ |
| rb-sequel | tuned | 10.1²⁰ / 9.98²⁰ | n/a²⁰ / n/a²⁰ | n/a²⁰ / n/a²⁰ |
| rb-activerecord | default | 14²⁰ / 13.9²⁰ | n/a²⁰ / n/a²⁰ | n/a²⁰ / n/a²⁰ |
| rb-activerecord | tuned | 13.9²⁰ / 13.9²⁰ | n/a²⁰ / n/a²⁰ | n/a²⁰ / n/a²⁰ |
| rust-diesel | default | 5.29 / 5.27 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 5.05 / 5.07 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 18.8 / 18.7 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 18.5 / 18.4 | n/a / n/a | n/a / n/a |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
²⁰ **Ruby point select: tuned = default.** The cached primary-key lookup (ActiveRecord find, Sequel Model[pk]) was the fastest framework path measured; pick/select/prepared statements and Sequel bound variables were slower, so tuned uses the same code.  

### T3 — client CPU, ns/row (Percona / MariaDB)

| stack | config | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls | binary-buffered | binary-streamed |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 483 / 484 | 523 / 522 | 351³⁵ / 338³⁵ | 384³⁵ / 380³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-core | tuned | 484 / 485 | 522 / 525 | 339³⁵ / 339³⁵ | 379³⁵ / 379³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-orm | default | 3,397 / 3,439 | 3,463 / 3,471 | 2,121³⁵ / 2,145³⁵ | 2,154³⁵ / 2,163³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-orm | tuned | 2,137 / 2,123 | 2,160 / 2,163 | 2,122³⁵ / 2,130³⁵ | 2,172³⁵ / 2,161³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-django-orm | default | 1,987 / 1,979 | 2,030 / 2,028 | 1,824³⁵ / 1,818³⁵ | 1,869³⁵ / 1,851³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-django-orm | tuned | 202 / 203 | 244 / 243 | 184³⁵ / 184³⁵ | 225³⁵ / 225³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| java-jdbctemplate | default | 165¹⁶ / 165¹⁵˒¹⁶ | 203¹⁶ / 173¹⁶ | 144 / 144 | 145 / 146 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 117³² / 118³² | 124³² / 121³² | 117³² / 117³² | 124³² / 125³² | n/a³² / n/a³² | n/a³² / n/a³² |
| java-jooq | default | 306¹⁵˒¹⁶ / 286¹⁵˒¹⁶ | 268¹⁶ / 267¹⁶ | 196 / 197 | 202 / 202 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 164 / 164 | 167 / 168 | 164 / 163 | 167 / 167 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 1,552¹⁶ / 1,579¹⁵˒¹⁶ | 1,471¹⁵˒¹⁶ / 1,143¹⁵˒¹⁶ | 1,093¹⁵˒¹⁶ / 1,200¹⁵˒¹⁶ | 981¹⁵˒¹⁶ / 987¹⁵˒¹⁶ | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 314 / 310¹⁵ | 322 / 307 | 304 / 305 | 308 / 310 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 222 / 221 | 228 / 231 | 197 / 198 | 196 / 202 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 222 / 223 | 225 / 229 | 197 / 197 | 197 / 201 | n/a / n/a | n/a / n/a |
| go-gorm | default | 323 / 323 | 325 / 328 | 893 / 895 | 907 / 944 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 291 / 288 | 291 / 290 | 843 / 842 | 855 / 891 | n/a / n/a | n/a / n/a |
| node-knex | default | 102¹⁶ / 102¹⁶ | 104¹⁶ / 106¹⁶ | 264 / 259 | 259 / 251 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 216¹⁶ / 216¹⁶ | 218¹⁵˒¹⁶ / 217¹⁵˒¹⁶ | 1,807¹⁶˒³⁸ / 1,819¹⁶˒³⁸ | 1,827¹⁶˒³⁸ / 1,873¹⁶˒³⁸ | n/a / n/a | n/a³⁸ / n/a³⁸ |
| node-drizzle | tuned | 214¹⁶ / 215¹⁶ | 222¹⁵˒¹⁶ / 217¹⁶ | 1,826³⁸ / 1,823³⁸ | 1,832¹⁶˒³⁸ / 1,840¹⁶˒³⁸ | n/a / n/a | n/a³⁸ / n/a³⁸ |
| node-typeorm | default | 641¹⁶ / 636¹⁵˒¹⁶ | 639 / 640 | 167 / 169 | 191 / 168¹⁵ | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 110¹⁶ / 108¹⁶ | 112¹⁶ / 113¹⁶ | 163 / 166¹⁵ | 169¹⁵ / 182¹⁵ | n/a / n/a | n/a / n/a |
| node-sequelize | default | 1,636¹⁶ / 1,653¹⁶ | 1,686¹⁶ / 1,661¹⁶ | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 217¹⁵˒¹⁶ / 217¹⁶ | 216¹⁶ / 225¹⁶ | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | default | 763¹⁶ / 739¹⁶ | 751 / 762 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 685¹⁶ / 693¹⁶ | 671 / 681¹⁶ | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 160¹⁶ / 160¹⁶ | 138¹⁵˒¹⁶ / 160¹⁵˒¹⁶ | 127 / 126 | 127¹⁶ / 127 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 130¹⁶ / 127 | 127 / 128 | 129¹⁶ / 127 | 127 / 128 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 1,140¹⁶ / 1,150¹⁶ | 1,147¹⁶ / 1,145¹⁶ | 1,049¹⁶ / 1,045¹⁶ | 1,048¹⁶ / 1,053¹⁶ | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 333 / 330¹⁶ | 330 / 331¹⁶ | 211 / 194 | 194 / 196 | n/a / n/a | n/a / n/a |
| php-dbal | default | 170 / 169 | 173 / 171 | 154 / 155 | 155 / 155 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 80 / 80.8 | 82.6 / 81.6 | 155 / 155 | 155 / 155 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 3,982 / 3,936 | 3,994 / 3,947 | 4,135 / 4,102 | 4,123 / 4,093 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 79.7 / 79.8 | 81.3 / 81.5 | 79.3 / 80.4 | 81.6 / 81.8 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 4,576 / 4,579 | 4,601 / 4,608 | 541 / 541 | 540 / 540 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 230 / 229 | 230 / 229 | 541 / 541 | 540 / 543 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 249¹⁶ / 247¹⁶ | 289¹⁶ / 287¹⁶ | 239 / 236 | 289¹⁶ / 282 | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 220 / 222 | 262 / 262 | 182 / 181 | 225 / 226 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 601¹⁶ / 607¹⁶ | 641¹⁶ / 645¹⁶ | 730¹⁸ / 732¹⁸ | 778¹⁸ / 778¹⁸ | n/a / n/a | n/a¹⁸ / n/a¹⁸ |
| rb-activerecord | tuned | 191 / 191 | 233 / 233 | 231¹⁸ / 230¹⁸ | 275¹⁸ / 276¹⁸ | n/a / n/a | n/a¹⁸ / n/a¹⁸ |
| rust-diesel | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 71.4 / 70.1 | 68.6 / 67.6 |
| rust-diesel | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 44.2 / 44.2 | 43.7 / 44.3 |
| rust-seaorm | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 325 / 332 | 344 / 344 |
| rust-seaorm | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 301 / 302 | 319 / 321 |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
¹⁸ **ActiveRecord has no row streaming.** ActiveRecord cannot stream a result set. The streamed variant uses its batch API (find_each / in_batches, 1,000 rows per keyset page), i.e. 1,000 queries instead of one.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  
³⁵ **Frameworks fetch in chunks.** Django and SQLAlchemy read streamed results with fetchmany(); the driver runner uses the plain cursor iterator, one call per row. A cheaper driver API, not lower framework overhead. (Validation report: reports/validation.md.)  
³⁸ **Drizzle iterator per-row cost.** Drizzle's iterator pauses and resumes the driver stream and races three promises for every row. (Validation report: reports/validation.md.)  

### T4 — client CPU, ns/cell (Percona / MariaDB)

| stack | config | int-text | mix-text | int-binary | mix-binary |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 68.1 / 68.1 | 205 / 204 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 67.7 / 68.1 | 205 / 204 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 273 / 276 | 449 / 447 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 242 / 238 | 367 / 361 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 183 / 182 | 366 / 363 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 68.5 / 69.4 | 199 / 203 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 87.4 / 90.5 | 63.9¹⁶ / 64.7¹⁶ | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 48.2³² / 48.5³² | 59.2³² / 60³² | n/a³² / n/a³² | n/a³² / n/a³² |
| java-jooq | default | 132 / 133 | 184¹⁶ / 175¹⁵˒¹⁶ | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 122¹⁵˒¹⁶ / 123¹⁵ | 221¹⁵ / 222¹⁵ | n/a / n/a | n/a / n/a |
| java-hibernate | default | 65.4 / 65.1 | 192¹⁶ / 194¹⁶ | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 56.9¹⁶ / 57¹⁵ | 131¹⁶ / 128¹⁶ | n/a / n/a | n/a / n/a |
| go-sqlx | default | 86.8 / 86.7 | 127 / 129 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 87.2 / 87.3 | 131 / 130 | n/a / n/a | n/a / n/a |
| go-gorm | default | 151 / 150 | 222 / 224 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 136 / 135 | 207 / 206 | n/a / n/a | n/a / n/a |
| node-knex | default | 35.5¹⁶ / 36.3¹⁶ | 129¹⁶ / 128 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 91.5 / 91.5 | 288 / 285 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 91.3 / 91.1 | 286 / 287 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 118¹⁶ / 123¹⁶ | 278¹⁶ / 281¹⁶ | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 156 / 154 | 304¹⁶ / 303¹⁶ | n/a / n/a | n/a / n/a |
| node-sequelize | default | 275¹⁶ / 275¹⁵˒¹⁶ | 499¹⁵˒¹⁶ / 540¹⁵˒¹⁶ | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 89.9 / 93 | 283¹⁵˒¹⁶ / 277¹⁵˒¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | default | 389¹⁶ / 379¹⁶ | 875¹⁶ / 896¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 388¹⁶ / 365¹⁶ | 888¹⁶ / 875¹⁶ | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 45¹⁵˒¹⁶ / 28.1¹⁶ | 97.5¹⁶ / 97.7¹⁶ | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 37.6¹⁵˒¹⁶ / 37.8¹⁵˒¹⁶ | 41.3 / 42.2 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 52.7¹⁶ / 52.4¹⁶ | 132¹⁶ / 128¹⁶ | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 24.6¹⁵˒¹⁶ / 24.9¹⁵˒¹⁶ | 84¹⁶ / 85.6¹⁶ | n/a / n/a | n/a / n/a |
| php-dbal | default | 70.1 / 70 | 124 / 123 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 56.9 / 56.6 | 102 / 101 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 329 / 328 | 640 / 637 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 164 / 162 | 432 / 432 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 709 / 708 | 802 / 798 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 66.6 / 67 | 140 / 139 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 170 / 171 | 324¹⁶ / 326¹⁶ | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 90.1 / 90 | 242¹⁶ / 243¹⁶ | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 281 / 280 | 556¹⁶ / 544¹⁶ | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 78.5 / 78.4 | 323 / 310 | n/a / n/a | n/a / n/a |
| rust-diesel | default | n/a / n/a | n/a / n/a | 22.9 / 22.8 | 53.7 / 53.7 |
| rust-diesel | tuned | n/a / n/a | n/a / n/a | 23 / 22.8 | 53.1 / 53.7 |
| rust-seaorm | default | n/a / n/a | n/a / n/a | 38.3 / 38.2 | 145 / 144 |
| rust-seaorm | tuned | n/a / n/a | n/a / n/a | 38.4 / 38.1 | 144 / 144 |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  

### T5 — client CPU, ns/KB (Percona / MariaDB)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 353⁵ / 359 | 481⁵ / 492 | 255 / 261 | 489⁵ / 485 | 379 / 373 | 876⁵ / 921 | 728 / 731 | 481⁵ / 378 | 267 / 269 | 3,918⁵ / 4,337 |
| py-sqlalchemy-core | tuned | 352⁵ / 358 | 481⁵ / 494 | 255 / 261 | 491⁵ / 486 | 377 / 375 | 934⁵ / 919 | 733 / 731 | 483⁵ / 379 | 269 / 268 | 3,952⁵ / 4,317 |
| py-sqlalchemy-orm | default | 591⁵ / 734 | 824⁵ / 983 | 668 / 666 | 882⁵ / 961 | 855 / 885 | 2,890⁵ / 3,141 | 3,058 / 2,996 | 848⁵ / 892 | 828 / 810 | 4,394⁵ / 4,894 |
| py-sqlalchemy-orm | tuned | 353⁵ / 358 | 481⁵ / 492 | 256 / 261 | 492⁵ / 493 | 378 / 383 | 945⁵ / 932 | 740 / 738 | 483⁵ / 381 | 269 / 267 | 3,925⁵ / 4,380 |
| py-django-orm | default | 374⁵ / 379 | 500⁵ / 513 | 276 / 279 | 613⁵ / 615 | 514 / 505 | 2,656⁵ / 2,908 | 2,730 / 2,736 | 610⁵ / 626 | 519 / 515 | 4,237⁵ / 4,529 |
| py-django-orm | tuned | 351⁵ / 359 | 481⁵ / 492 | 256 / 259 | 485⁵ / 478 | 370 / 366 | 762⁵ / 800 | 606 / 606 | 380⁵ / 367 | 256 / 252 | 4,033⁵ / 4,423 |
| java-jdbctemplate | default | 471⁵˒¹⁵˒¹⁶ / 519¹⁵˒¹⁶ | 693⁵˒¹⁵˒¹⁶ / 685¹⁵˒¹⁶ | 436¹⁵˒¹⁶ / 478¹⁵˒¹⁶ | 323⁵˒¹⁶˒⁴⁰ / 322¹⁶˒⁴⁰ | 319¹⁶˒⁴⁰ / 316¹⁶˒⁴⁰ | 520⁵˒¹⁵˒¹⁶˒⁴⁰ / 589¹⁶˒⁴⁰ | 1,407¹⁵˒¹⁶˒⁴⁰ / 1,350¹⁵˒¹⁶˒⁴⁰ | 273⁵˒¹⁶˒⁴⁰ / 276¹⁶˒⁴⁰ | 279¹⁶˒⁴⁰ / 278¹⁶˒⁴⁰ | n/a⁵ / n/a |
| java-jdbctemplate | tuned | 170⁵˒³² / 173³² | 381⁵˒³² / 415³² | 160³² / 166³² | 300⁵˒¹⁶˒³²˒⁴⁰ / 284¹⁶˒³²˒⁴⁰ | 274¹⁶˒³²˒⁴⁰ / 272¹⁶˒³²˒⁴⁰ | 444⁵˒¹⁶˒³²˒⁴⁰ / 462¹⁶˒³²˒⁴⁰ | 485¹⁵˒¹⁶˒³²˒⁴⁰ / 435¹⁶˒³²˒⁴⁰ | 251⁵˒¹⁶˒³²˒⁴⁰ / 229¹⁶˒³²˒⁴⁰ | 217¹⁶˒³²˒⁴⁰ / 222¹⁶˒³²˒⁴⁰ | n/a⁵˒³² / n/a³² |
| java-jooq | default | 431⁵˒¹⁵˒¹⁶ / 469¹⁵˒¹⁶ | 753⁵˒¹⁶ / 779¹⁵˒¹⁶ | 435¹⁵˒¹⁶ / 409¹⁵˒¹⁶ | 361⁵˒¹⁶˒⁴⁰ / 375¹⁶˒⁴⁰ | 358¹⁶˒⁴⁰ / 356¹⁶˒⁴⁰ | 879⁵˒¹⁶˒⁴⁰ / 1,301¹⁵˒¹⁶˒⁴⁰ | 1,199¹⁵˒¹⁶˒⁴⁰ / 1,442¹⁵˒¹⁶˒⁴⁰ | 312⁵˒¹⁶˒⁴⁰ / 334¹⁶˒⁴⁰ | 319¹⁵˒¹⁶˒⁴⁰ / 325¹⁶˒⁴⁰ | n/a⁵ / n/a |
| java-jooq | tuned | 427⁵˒¹⁵˒¹⁶ / 496¹⁵˒¹⁶ | 621⁵˒¹⁵˒¹⁶ / 888¹⁵˒¹⁶ | 448¹⁵˒¹⁶ / 417¹⁵˒¹⁶ | 356⁵˒¹⁶˒⁴⁰ / 360¹⁶˒⁴⁰ | 345¹⁶˒⁴⁰ / 342¹⁶˒⁴⁰ | 719⁵˒¹⁵˒¹⁶˒⁴⁰ / 814¹⁶˒⁴⁰ | 780¹⁶˒⁴⁰ / 760¹⁶˒⁴⁰ | 311⁵˒¹⁶˒⁴⁰ / 320¹⁶˒⁴⁰ | 286¹⁶˒⁴⁰ / 302¹⁶˒⁴⁰ | n/a⁵ / n/a |
| java-hibernate | default | 435⁵˒¹⁵˒¹⁶ / 421¹⁵˒¹⁶ | 620⁵˒¹⁵˒¹⁶ / 738¹⁵ | 414¹⁵˒¹⁶ / 402¹⁵˒¹⁶ | 347⁵˒¹⁶˒⁴⁰ / 356¹⁶˒⁴⁰ | 345¹⁶˒⁴⁰ / 339¹⁶˒⁴⁰ | 671⁵˒¹⁶˒⁴⁰ / 815¹⁵˒¹⁶˒⁴⁰ | 782¹⁵˒¹⁶˒⁴⁰ / 799¹⁵˒¹⁶˒⁴⁰ | 298⁵˒¹⁶˒⁴⁰ / 312¹⁶˒⁴⁰ | 286¹⁶˒⁴⁰ / 297¹⁶˒⁴⁰ | n/a⁵ / n/a |
| java-hibernate | tuned | 436⁵˒¹⁵˒¹⁶ / 434¹⁵˒¹⁶ | 686⁵˒¹⁵˒¹⁶ / 752¹⁵˒¹⁶ | 402¹⁵˒¹⁶ / 398¹⁵˒¹⁶ | 338⁵˒¹⁶˒⁴⁰ / 336¹⁶˒⁴⁰ | 328¹⁶˒⁴⁰ / 326¹⁶˒⁴⁰ | 659⁵˒¹⁵˒¹⁶˒⁴⁰ / 629¹⁶˒⁴⁰ | 647¹⁶˒⁴⁰ / 639¹⁵˒¹⁶˒⁴⁰ | 288⁵˒¹⁶˒⁴⁰ / 293¹⁶˒⁴⁰ | 281¹⁶˒⁴⁰ / 282¹⁶˒⁴⁰ | n/a⁵ / n/a |
| go-sqlx | default | 244⁵ / 189 | 426⁵ / 375 | 196 / 192 | 482⁵ / 301 | 306 / 306 | 698⁵ / 689 | 694 / 699 | 368⁵ / 238 | 241 / 237 | 14,638⁵ / 16,088 |
| go-sqlx | tuned | 251⁵ / 189 | 436⁵ / 371 | 196 / 194 | 478⁵ / 301 | 307 / 302 | 696⁵ / 692 | 694 / 701 | 367⁵ / 235 | 228 / 236 | 14,684⁵ / 16,084 |
| go-gorm | default | 248⁵ / 189 | 424⁵ / 371 | 199 / 194 | 486⁵ / 308 | 314 / 309 | 715⁵ / 713 | 715 / 725 | 370⁵ / 228 | 231 / 231 | 14,564⁵ / 16,077 |
| go-gorm | tuned | 245⁵ / 193 | 429⁵ / 367 | 196 / 194 | 495⁵ / 308 | 309 / 307 | 723⁵ / 708 | 716 / 720 | 383⁵ / 246 | 245 / 242 | 14,672⁵ / 16,078 |
| node-knex | default | 454⁵ / 463 | 613⁵ / 610 | 473 / 464 | 550⁵˒¹⁶ / 429¹⁶ | 598 / 602¹⁶ | 540⁵˒¹⁶ / 556¹⁶ | 437 / 442¹⁶ | 402⁵˒¹⁶ / 370¹⁶ | 563¹⁶ / 564 | 2,355⁵ / 2,377 |
| node-drizzle | default | 463⁵ / 463 | 612⁵ / 614 | 506 / 494 | 565⁵˒¹⁶ / 426¹⁶ | 674 / 655 | 608⁵˒¹⁵˒¹⁶ / 630 | 488¹⁵˒¹⁶ / 482¹⁶ | 403⁵˒¹⁶ / 382¹⁵˒¹⁶ | 634¹⁶ / 632¹⁶ | 2,408⁵ / 2,427 |
| node-drizzle | tuned | 458⁵ / 476 | 612⁵ / 615 | 503 / 504 | 575⁵˒¹⁵˒¹⁶ / 424¹⁶ | 675 / 647¹⁶ | 601⁵˒¹⁵ / 644¹⁶ | 489¹⁵ / 480¹⁵˒¹⁶ | 407⁵˒¹⁶ / 364¹⁶ | 644¹⁵˒¹⁶ / 645¹⁵˒¹⁶ | 2,369⁵ / 2,432 |
| node-typeorm | default | 464⁵ / 468 | 622⁵ / 613 | 537 / 536 | 496⁵˒¹⁶ / 434¹⁵˒¹⁶ | 636 / 613¹⁶ | 544⁵˒¹⁶ / 552 | 442¹⁵˒¹⁶ / 440¹⁶ | 401⁵˒¹⁶ / 370¹⁶ | 597¹⁶ / 592¹⁶ | 2,351⁵ / 2,348 |
| node-typeorm | tuned | 465⁵ / 468 | 619⁵ / 611 | 537 / 523 | 487⁵˒¹⁵˒¹⁶ / 433¹⁶ | 619 / 629¹⁶ | 541⁵ / 550¹⁶ | 439¹⁶ / 431¹⁵˒¹⁶ | 398⁵˒¹⁶ / 380¹⁶ | 605¹⁶ / 597¹⁶ | 2,370⁵ / 2,355 |
| node-sequelize | default | 495⁵ / 496 | 637⁵ / 648 | 571 / 567 | 648⁵˒¹⁵˒¹⁶ / 552¹⁶ | 854¹⁶ / 894¹⁵ | 1,788⁵ / 1,832 | 1,890 / 1,771 | 601⁵˒¹⁵ / 533¹⁵˒¹⁶ | 911¹⁶ / 869¹⁵˒¹⁶ | 2,495⁵ / 2,505 |
| node-sequelize | tuned | 473⁵ / 483 | 636⁵ / 630 | 571 / 568 | 501⁵˒¹⁶ / 463¹⁵˒¹⁶ | 706¹⁶ / 688¹⁶ | 611⁵˒¹⁶ / 745¹⁵ | 518¹⁵ / 504¹⁵ | 424⁵˒¹⁵˒¹⁶ / 390 | 705¹⁶ / 668¹⁵˒¹⁶ | 2,339⁵ / 2,393 |
| node-prisma | default | 465⁵ / 478 | 626⁵ / 627 | 1,359 / 1,364 | 799⁵ / 747 | 1,545 / 1,494 | 1,302⁵˒¹⁵˒¹⁶ / 1,432¹⁶ | 3,082¹⁵˒¹⁶ / 2,848¹⁵˒¹⁶ | 770⁵ / 763¹⁶ | 1,609 / 1,580 | 2,719⁵ / 2,681 |
| node-prisma | tuned | 464⁵ / 481 | 624⁵ / 621 | 1,365 / 1,354 | 804⁵ / 755 | 1,546 / 1,494 | 1,350⁵˒¹⁵˒¹⁶ / 1,439¹⁶ | 3,057¹⁵˒¹⁶ / 2,354¹⁵˒¹⁶ | 754⁵ / 743 | 1,596 / 1,582 | 2,718⁵ / 2,670 |
| dotnet-dapper | default | 244⁵˒¹⁶ / 241¹⁶ | 410⁵˒¹⁶ / 416¹⁶ | 175¹⁶ / 182¹⁶ | 616⁵˒¹⁶ / 583 | 430¹⁶ / 429¹⁵˒¹⁶ | 1,570⁵ / 1,224 | 1,097 / 1,085 | 465⁵˒¹⁶ / 624¹⁵˒¹⁶ | 372¹⁵˒¹⁶ / 355¹⁶ | n/a⁵ / n/a |
| dotnet-dapper | tuned | 243⁵˒¹⁶ / 235¹⁶ | 405⁵˒¹⁶ / 418¹⁶ | 178¹⁶ / 181¹⁶ | 641⁵˒¹⁶ / 603¹⁶ | 394¹⁶ / 423¹⁶ | 1,573⁵ / 1,227 | 1,091 / 1,091 | 454⁵˒¹⁶ / 625¹⁵˒¹⁶ | 378¹⁶ / 367¹⁵˒¹⁶ | n/a⁵ / n/a |
| dotnet-efcore | default | 252⁵˒¹⁶ / 263¹⁶ | 417⁵˒¹⁶ / 440¹⁶ | 190¹⁶ / 192¹⁶ | 731⁵˒¹⁶ / 810¹⁶ | 380¹⁶ / 364¹⁶ | 1,905⁵ / 1,485 | 1,366 / 1,382 | 564⁵˒¹⁵˒¹⁶ / 664¹⁵˒¹⁶ | 381¹⁶ / 355¹⁶ | n/a⁵ / n/a |
| dotnet-efcore | tuned | 253⁵˒¹⁶ / 260¹⁶ | 416⁵˒¹⁶ / 436¹⁶ | 189¹⁶ / 188¹⁶ | 674⁵˒¹⁶ / 854¹⁶ | 371¹⁶ / 363¹⁶ | 1,909⁵ / 1,486 | 1,372 / 1,361 | 548⁵˒¹⁶ / 750¹⁶ | 385¹⁵˒¹⁶ / 355¹⁶ | n/a⁵ / n/a |
| php-dbal | default | 730⁵ / 719 | 894⁵ / 870 | 771 / 725 | 778⁵ / 763 | 791 / 781 | 578⁵ / 599 | 597 / 607 | 486⁵˒⁴¹ / 388⁴¹ | 388⁴¹ / 390⁴¹ | n/a⁵ / n/a |
| php-dbal | tuned | 730⁵ / 728 | 895⁵ / 865 | 770 / 728 | 774⁵ / 777 | 789 / 772 | 579⁵ / 598 | 599 / 601 | 487⁵˒⁴¹ / 387⁴¹ | 389⁴¹ / 386⁴¹ | n/a⁵ / n/a |
| php-doctrine-orm | default | 744⁵ / 731 | 901⁵ / 871 | 770 / 729 | 770⁵ / 752 | 792 / 768 | 608⁵ / 628 | 632 / 629 | 486⁵˒⁴¹ / 394⁴¹ | 405⁴¹ / 408⁴¹ | n/a⁵ / n/a |
| php-doctrine-orm | tuned | 745⁵ / 733 | 898⁵ / 863 | 775 / 724 | 783⁵ / 760 | 771 / 753 | 605⁵ / 629 | 629 / 628 | 476⁵˒⁴¹ / 393⁴¹ | 402⁴¹ / 396⁴¹ | n/a⁵ / n/a |
| php-eloquent | default | 700⁵ / 713 | 851⁵ / 856 | 754 / 712 | 658⁵ / 669 | 670 / 663 | 665⁵ / 703 | 701 / 702 | 516⁵˒⁴¹ / 407⁴¹ | 411⁴¹ / 408⁴¹ | n/a⁵ / n/a |
| php-eloquent | tuned | 693⁵ / 713 | 846⁵ / 858 | 756 / 713 | 661⁵ / 666 | 669 / 667 | 666⁵ / 697 | 704 / 702 | 521⁵˒⁴¹ / 404⁴¹ | 408⁴¹ / 408⁴¹ | n/a⁵ / n/a |
| rb-sequel | default | 735⁵˒¹⁶ / 769 | 1,132⁵˒¹⁶ / 1,127 | 788¹⁶ / 770 | 876⁵ / 914 | 934 / 926 | 1,484⁵ / 1,540 | 1,622 / 1,540 | 851⁵˒¹⁶ / 884 | 899 / 883 | 2,796⁵ / 2,988 |
| rb-sequel | tuned | 547⁵˒¹⁶ / 569 | 729⁵˒¹⁶ / 735 | 572 / 585 | 610⁵ / 610 | 611 / 614 | 965⁵ / 1,000¹⁶ | 972 / 977 | 601⁵ / 603 | 595 / 596 | 2,466⁵ / 2,558 |
| rb-activerecord | default | 920⁵˒¹⁵˒¹⁶ / 814 | 1,256⁵˒¹⁶ / 1,194 | 930¹⁶ / 948¹⁵ | 918⁵ / 952 | 966 / 936 | 1,915⁵ / 2,016 | 1,922 / 1,836 | 869⁵ / 908 | 895 / 868 | 3,469⁵ / 3,800¹⁶ |
| rb-activerecord | tuned | 593⁵˒¹⁶ / 598 | 767⁵˒¹⁶ / 786 | 600 / 597 | 587⁵ / 588 | 577 / 580 | 967⁵˒¹⁶ / 1,013¹⁶ | 913¹⁶ / 950¹⁶ | 589⁵ / 588 | 573 / 573 | 2,705⁵ / 2,863 |
| rust-diesel | default | 660⁵˒³⁷ / 714³⁷ | 1,080⁵˒³⁷ / 1,105³⁷ | 743³⁷ / 713³⁷ | 468⁵˒³⁷ / 497³⁷ | 512³⁷ / 493³⁷ | 585⁵˒³⁷ / 609³⁷ | 646³⁷ / 614³⁷ | 395⁵˒³⁷ / 402³⁷ | 432³⁷ / 402³⁷ | 4,724⁵˒³⁷ / 5,149³⁷ |
| rust-diesel | tuned | 383⁵˒³⁷ / 418³⁷ | 524⁵˒³⁷ / 555³⁷ | 373³⁷ / 400³⁷ | 208⁵˒³⁷ / 199³⁷ | 178³⁷ / 179³⁷ | 293⁵˒³⁷ / 299³⁷ | 269³⁷ / 268³⁷ | 189⁵˒³⁷ / 181³⁷ | 155³⁷ / 161³⁷ | 4,413⁵˒³⁷ / 4,791³⁷ |
| rust-seaorm | default | n/a⁵˒¹⁷ / 269¹⁵˒¹⁷ | n/a⁵˒¹⁷ / 584¹⁷ | 256¹⁷ / 255¹⁷ | n/a⁵˒¹⁷ / 289¹⁷ | 267¹⁷ / 267¹⁷ | n/a⁵˒¹⁷ / 740¹⁷ | 693¹⁷ / 698¹⁷ | n/a⁵˒¹⁷ / 231¹⁷ | 207¹⁷ / 206¹⁷ | n/a⁵˒¹⁷ / 5,113¹⁷ |
| rust-seaorm | tuned | n/a⁵˒¹⁷ / 286¹⁷ | n/a⁵˒¹⁷ / 594¹⁵˒¹⁷ | 275¹⁵˒¹⁷ / 281¹⁷ | n/a⁵˒¹⁷ / 275¹⁷ | 255¹⁷ / 254¹⁷ | n/a⁵˒¹⁷ / 613¹⁷ | 614¹⁷ / 619¹⁷ | n/a⁵˒¹⁷ / 208¹⁷ | 190¹⁷ / 189¹⁷ | n/a⁵˒¹⁷ / 4,994¹⁷ |

⁵ **Percona converts JSON on every read.** Percona Server (like MySQL) stores JSON in a binary format and converts it to text on every read: about 13× the server CPU of the same bytes as LONGBLOB, and ~10% larger output. The slower send makes most clients spend more CPU per KB than reading the same documents from MariaDB, which stores JSON as text.  
¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
¹⁷ **SeaORM and MySQL JSON columns.** SeaORM 2.0.4 cannot read a MySQL JSON column into a String (sqlx reports mismatched types); it only maps JSON to Json, which parses every value. The text-read doc cells are therefore n/a on Percona; on MariaDB JSON is LONGTEXT and works. t_blob is mapped as two entities (doc / doc_bin) so the default model can be loaded at all.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  
³⁷ **Diesel uses the binary protocol.** Diesel reads through server-side prepared statements (binary protocol); the text-protocol drivers it is compared with do different work. (Validation report: reports/validation.md.)  
⁴⁰ **Java: 15 measured iterations.** Iterations take 7–60 ms here and background JIT-compiler and GC threads add 2–4× spikes to single iterations, so these cells use a minimum warm-up of 40 and the median of 15 measured iterations per process. (Validation report: reports/validation.md.)  
⁴¹ **Frameworks read with fetchAll().** Doctrine and Eloquent read the whole result with one fetchAll() inside PDO's C code; the driver runner calls fetch() from PHP once per row, which costs more when a result has many small values. A cheaper PDO API, not lower framework overhead. (Validation report: reports/validation.md.)  

### T6 — client CPU, µs/1000-row stmt (Percona / MariaDB)

| stack | config | batch | multiparam | sqltext |
|---|---|---|---|---|
| py-sqlalchemy-core | default | 3,225 / 3,253 | 23,770 / 23,639 | n/a / n/a |
| py-sqlalchemy-core | tuned | 3,264 / 3,250 | 23,871 / 23,791 | n/a / n/a |
| py-sqlalchemy-orm | default | 15,389 / 15,473 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 4,400 / 4,425 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 8,014 / 7,929 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 8,028 / 7,953 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 5,661 / 5,563 | 779 / 814 | n/a / n/a |
| java-jdbctemplate | tuned | 1,488 / 1,451 | 1,295³¹ / 1,201³¹ | n/a / n/a |
| java-jooq | default | 6,097 / 5,986 | 1,358¹⁵ / 1,342 | n/a / n/a |
| java-jooq | tuned | 1,793 / 1,819 | 1,913³¹ / 1,855³¹ | n/a / n/a |
| java-hibernate | default | 8,118 / 7,983 | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 1,762¹⁵ / 1,751¹⁵ | n/a / n/a | n/a / n/a |
| go-sqlx | default | 466 / 466 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 379 / 377 | n/a / n/a | n/a / n/a |
| go-gorm | default | 619 / 618 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 454 / 452 | n/a / n/a | n/a / n/a |
| node-knex | default | 379 / 365 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 6,648 / 6,646 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 6,665 / 6,695 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 8,163 / 8,092 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 3,826 / 3,865 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 2,833 / 2,824 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 728 / 727 | n/a / n/a | n/a / n/a |
| node-prisma | default | 33,744 / 33,580 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 33,261 / 33,511 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 5,613 / 5,578 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 5,595 / 5,562 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 3,252 / 3,220 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 4,121 / 4,134 | n/a / n/a | n/a / n/a |
| php-dbal | default | 6,241 / 6,193 | 812 / 803 | n/a / n/a |
| php-dbal | tuned | 6,225 / 6,188 | 820 / 808 | n/a / n/a |
| php-doctrine-orm | default | 11,009¹⁹ / 10,975¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| php-doctrine-orm | tuned | 11,007 / 10,959 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 1,600 / 1,581 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 1,599 / 1,578 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 27,909¹⁹ / 19,088¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| rb-sequel | tuned | 1,660 / 1,651 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 26,285¹⁹ / 29,890¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| rb-activerecord | tuned | 5,408 / 5,633 | n/a / n/a | n/a / n/a |
| rust-diesel | default | 1,137 / 1,113 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 1,138 / 1,104 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 316 / 326 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 318 / 326 | n/a / n/a | n/a / n/a |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁹ **Per-row ORM inserts.** Default config inserts model objects one INSERT per row (1,000,000 statements, one transaction per 1,000 rows), the ORM's usual idiom; the tuned config uses the framework's bulk insert (one multi-row INSERT per 1,000 rows). Sequel Model.create also re-reads each row after INSERT.  
³¹ **Statement re-prepared on every call.** Connector/J's prepared-statement cache skips SQL longer than prepStmtCacheSqlLimit (256 characters by default); the 4,000-parameter INSERT is about 36 KB, so it is prepared on the server again on every call. Raising prepStmtCacheSqlLimit avoids it. (Validation report: reports/validation.md.)  

### T3 — memory for the work, MB (Percona / MariaDB)

| stack | config | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls | binary-buffered | binary-streamed |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 193 / 193 | 193 / 193 | 0³⁵ / 0³⁵ | 0³⁵ / 0³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-core | tuned | 193 / 193 | 193 / 193 | 0³⁵ / 0³⁵ | 0³⁵ / 0³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-orm | default | 1,187 / 1,187 | 1,187 / 1,187 | 0³⁵ / 0³⁵ | 0³⁵ / 0³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-orm | tuned | 0 / 0 | 0 / 0 | 0³⁵ / 0³⁵ | 0³⁵ / 0³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-django-orm | default | 299 / 299 | 299 / 299 | 192³⁵ / 192³⁵ | 192³⁵ / 192³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-django-orm | tuned | 178 / 178 | 178 / 178 | 192³⁵ / 192³⁵ | 192³⁵ / 192³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| java-jdbctemplate | default | 120 / 108 | 67.9 / 91.2 | 0 / 0.121 | 0 / 0 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 0.0977³² / 0.0586³² | 0³² / 0³² | 0³² / 0.102³² | 0³² / 0³² | n/a³² / n/a³² | n/a³² / n/a³² |
| java-jooq | default | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 324 / 185 | 233 / 337¹⁶ | 129¹⁶ / 83.4 | 5.18¹⁶ / 235¹⁶ | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 10.2 / 11.6 | 11.8 / 7.05 | 0 / 0.0859 | 0 / 0 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 11.1 / 4.29 | 9.45 / 14.3 | 0 / 0.312 | 0 / 0.285 | n/a / n/a | n/a / n/a |
| go-gorm | default | 16.1 / 12.9 | 7.74 / 8.65 | 0.0664 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 7.18 / 7.23 | 10.7 / 7.33 | 0 / 0.43 | 0 / 0 | n/a / n/a | n/a / n/a |
| node-knex | default | 17.4 / 23¹⁶ | 25.9 / 16.6¹⁶ | 0.0625 / 0.0508 | 0.145 / 0.148 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 35.1 / 34.3 | 35.4¹⁶ / 35.9 | 0.164³⁸ / 0.316³⁸ | 43³⁸ / 26.5³⁸ | n/a / n/a | n/a³⁸ / n/a³⁸ |
| node-drizzle | tuned | 32.3¹⁶ / 35.2 | 36.8 / 33.9¹⁶ | 15.6³⁸ / 0.082³⁸ | 0.203³⁸ / 0¹⁶˒³⁸ | n/a / n/a | n/a³⁸ / n/a³⁸ |
| node-typeorm | default | 34.7 / 89.1 | 110 / 36.6 | 0.133 / 0.117 | 0.0898 / 0.117 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 27.5 / 28.3 | 27.2 / 6.95¹⁶ | 0.129 / 0.188 | 0.0938 / 0.121 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 39.9 / 41 | 40.3 / 38.4 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 38.4¹⁶ / 38.6 | 10.9 / 35.7¹⁶ | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | default | 59.9¹⁶ / 67.4¹⁶ | 0 / 44.5 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 44.4¹⁶ / 67.1 | 59.9 / 44.7 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 0.137 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 34.5 / 122 | 27.2 / 27.2 | 31.6 / 31.6 | 40 / 35.2 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 10.5 / 6.41 | 10.9 / 9.82 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-dbal | default | 31.3 / 31.2 | 31.2 / 31.3 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 38.5 / 38.5 | 38.5 / 38.5 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 200 / 200 | 200 / 200 | 154 / 154 | 154 / 154 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 36.4 / 36.4 | 36.4 / 36.5 | 36.4 / 36.4 | 36.4 / 36.5 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 47.1 / 47 | 47 / 47.1 | 40.7 / 40.6 | 40.6 / 40.7 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 35.2 / 35.2 | 35.2 / 35.2 | 40.7 / 40.6 | 40.6 / 40.7 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 60.8 / 60.8 | 60.8 / 60.8 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 18 / 17.7 | 17.7 / 17.7 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 40.2 / 40.2 | 40.1 / 40.1 | 0¹⁸ / 0¹⁸ | 0¹⁸ / 0¹⁸ | n/a / n/a | n/a¹⁸ / n/a¹⁸ |
| rb-activerecord | tuned | 13.6 / 13.6 | 13.6 / 13.6 | 0.0703¹⁸ / 0.0664¹⁸ | 0.0625¹⁸ / 0.0664¹⁸ | n/a / n/a | n/a¹⁸ / n/a¹⁸ |
| rust-diesel | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| rust-diesel | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 12.9 / 12.9 | 12.9 / 12.9 |
| rust-seaorm | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 76.2 / 76.2 | 0 / 0 |
| rust-seaorm | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 76.2 / 76.2 | 0 / 0 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
¹⁸ **ActiveRecord has no row streaming.** ActiveRecord cannot stream a result set. The streamed variant uses its batch API (find_each / in_batches, 1,000 rows per keyset page), i.e. 1,000 queries instead of one.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  
³⁵ **Frameworks fetch in chunks.** Django and SQLAlchemy read streamed results with fetchmany(); the driver runner uses the plain cursor iterator, one call per row. A cheaper driver API, not lower framework overhead. (Validation report: reports/validation.md.)  
³⁸ **Drizzle iterator per-row cost.** Drizzle's iterator pauses and resumes the driver stream and races three promises for every row. (Validation report: reports/validation.md.)  

### T4 — memory for the work, MB (Percona / MariaDB)

| stack | config | int-text | mix-text | int-binary | mix-binary |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 27 / 27.2 | 46.3 / 44.9 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 27 / 27.2 | 44.9 / 44.9 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 45.7 / 45.7 | 49.9 / 48.9 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 0 / 0 | 2.17 / 2.17 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 43.9 / 42.9 | 47.9 / 47.9 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 37.9 / 39.9 | 70.1 / 72 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 47.2 / 47.4 | 128 / 0 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 0³² / 0³² | 0³² / 0³² | n/a³² / n/a³² | n/a³² / n/a³² |
| java-jooq | default | 52.4 / 52.4 | 79.1 / 79.2 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 52.4 / 52.3 | 81.8 / 80.6 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 48.5 / 0 | 82.4 / 82.1 | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 0 / 0 | 86.2 / 0¹⁶ | n/a / n/a | n/a / n/a |
| go-sqlx | default | 0.0977 / 2.51 | 1.84 / 0.617 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 0.18 / 3.19 | 13.2 / 4.7 | n/a / n/a | n/a / n/a |
| go-gorm | default | 5.15 / 0.723 | 3.74 / 3.25 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 1.38 / 0.152 | 1.46 / 2.59 | n/a / n/a | n/a / n/a |
| node-knex | default | 8.92 / 9.16 | 1.38 / 0.148 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 16.2 / 2.5 | 0.0586 / 0.754 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 17.2 / 16.1 | 0.254 / 0 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 0.441¹⁶ / 0.816 | 0.492 / 0.492 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 17 / 17.2 | 0 / 0 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 0 / 0 | 0 / 0.0547 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 0 / 16.9 | 0 / 0 | n/a / n/a | n/a / n/a |
| node-prisma | default | 0¹⁶ / 0.0742 | 0¹⁶ / 0.0586¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 0¹⁶ / 0¹⁶ | 0 / 0¹⁶ | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 0.727 / 0.723 | 8.55 / 13.8 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 1.92 / 1.92 | 22.5 / 17.8 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 0 / 0 | 9.25¹⁶ / 17.2 | n/a / n/a | n/a / n/a |
| php-dbal | default | 30.2 / 30.2 | 44.2 / 44.2 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 6 / 5.94 | 18 / 17.9 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 5.36 / 5.8 | 18.3 / 16.3 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 6.99 / 6.93 | 17.6 / 17.9 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 4.24 / 4.18 | 15.9 / 15.9 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 3.38 / 3.31 | 14.9 / 15 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 0 / 0 | 13.5 / 22.4 | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 0.34 / 0.184 | 2.38 / 2.19 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 0.0625 / 0.0625 | 1.44 / 0.625 | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| rust-diesel | default | n/a / n/a | n/a / n/a | 0.422 / 0.418 | 0 / 0 |
| rust-diesel | tuned | n/a / n/a | n/a / n/a | 0.422 / 0.418 | 0 / 0 |
| rust-seaorm | default | n/a / n/a | n/a / n/a | 1.39 / 0 | 0 / 0 |
| rust-seaorm | tuned | n/a / n/a | n/a / n/a | 0.191 / 0 | 0 / 0 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  

### T5 — memory for the work, MB (Percona / MariaDB)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 332⁵ / 312 | 332⁵ / 311 | 312 / 312 | 32.3⁵ / 29.4 | 29.3 / 29.3 | 1.86⁵ / 0 | 0 / 0 | 24.6⁵ / 0 | 0 / 0 | 32.3⁵ / 29.3 |
| py-sqlalchemy-core | tuned | 332⁵ / 312 | 332⁵ / 311 | 312 / 312 | 32.3⁵ / 29.3 | 29.3 / 29.3 | 2.98⁵ / 0 | 0 / 0 | 26.2⁵ / 0 | 0 / 0 | 32.3⁵ / 29.3 |
| py-sqlalchemy-orm | default | 577⁵ / 504 | 577⁵ / 504 | 523 / 502 | 54.4⁵ / 50.6 | 0 / 50.7 | 0⁵ / 0 | 0 / 0 | 0⁵ / 0.0547 | 0.0781 / 0 | 54.4⁵ / 50.7 |
| py-sqlalchemy-orm | tuned | 332⁵ / 312 | 332⁵ / 312 | 312 / 312 | 32.3⁵ / 29.4 | 29.3 / 29.3 | 2.98⁵ / 0 | 0 / 0 | 26.2⁵ / 0 | 0 / 0 | 32.3⁵ / 29.3 |
| py-django-orm | default | 332⁵ / 312 | 309⁵ / 312 | 312 / 312 | 35.1⁵ / 29.7 | 29.7 / 29.7 | 0⁵ / 0 | 0 / 0 | 0⁵ / 0 | 0 / 0 | 35.1⁵ / 29.7 |
| py-django-orm | tuned | 332⁵ / 311 | 332⁵ / 311 | 311 / 311 | 32.2⁵ / 29.3 | 29.2 / 29.2 | 1.38⁵ / 0 | 0 / 0 | 0⁵ / 0 | 0 / 0 | 32.2⁵ / 29.3 |
| java-jdbctemplate | default | 299⁵˒¹⁶ / 589¹⁶ | 908⁵ / 0.105 | 582¹⁶ / 73.9 | 95.6⁵˒⁴⁰ / 79.6⁴⁰ | 73.4⁴⁰ / 78.4⁴⁰ | 0.082⁵˒⁴⁰ / 0.602⁴⁰ | 0⁴⁰ / 0.164¹⁶˒⁴⁰ | 58.6⁵˒⁴⁰ / 1.89¹⁶˒⁴⁰ | 39.2⁴⁰ / 48.6⁴⁰ | n/a⁵ / n/a |
| java-jdbctemplate | tuned | 0.129⁵˒³² / 0.105³² | 0.121⁵˒³² / 0.0742³² | 0³² / 0.0742³² | 6.97⁵˒³²˒⁴⁰ / 10.1³²˒⁴⁰ | 10.4³²˒⁴⁰ / 8.04³²˒⁴⁰ | 0⁵˒³²˒⁴⁰ / 0.25³²˒⁴⁰ | 0¹⁶˒³²˒⁴⁰ / 0¹⁶˒³²˒⁴⁰ | 4.21⁵˒³²˒⁴⁰ / 3.05³²˒⁴⁰ | 3.6³²˒⁴⁰ / 5.08³²˒⁴⁰ | n/a⁵˒³² / n/a³² |
| java-jooq | default | 136⁵ / 104 | 667⁵ / 0.102 | 205 / 161 | 90.1⁵˒⁴⁰ / 78⁴⁰ | 69.2⁴⁰ / 76.2⁴⁰ | 0.242⁵˒⁴⁰ / 0¹⁶˒⁴⁰ | 0.156⁴⁰ / 0.246⁴⁰ | 5.76⁵˒⁴⁰ / 44.3⁴⁰ | 40.8⁴⁰ / 39.6⁴⁰ | n/a⁵ / n/a |
| java-jooq | tuned | 380⁵ / 227 | 411⁵ / 0.141 | 0.27 / 58.5 | 89.7⁵˒⁴⁰ / 75.1⁴⁰ | 76.2⁴⁰ / 76.4⁴⁰ | 0.113⁵˒⁴⁰ / 0.195⁴⁰ | 0.0742⁴⁰ / 0.0625⁴⁰ | 54.5⁵˒⁴⁰ / 47.3⁴⁰ | 40.3⁴⁰ / 33.8⁴⁰ | n/a⁵ / n/a |
| java-hibernate | default | 261⁵ / 0.129 | 144⁵ / 0.0781 | 404 / 319¹⁶ | 0⁵˒⁴⁰ / 70.6⁴⁰ | 70.7⁴⁰ / 65.1⁴⁰ | 0.188⁵˒⁴⁰ / 0.0664⁴⁰ | 0.0625⁴⁰ / 0¹⁶˒⁴⁰ | 52⁵˒⁴⁰ / 49.1⁴⁰ | 40.9⁴⁰ / 44.2⁴⁰ | n/a⁵ / n/a |
| java-hibernate | tuned | 138⁵ / 555 | 415⁵ / 542 | 589¹⁶ / 518¹⁶ | 102⁵˒⁴⁰ / 83⁴⁰ | 72⁴⁰ / 73.8⁴⁰ | 0.129⁵˒⁴⁰ / 0.0742⁴⁰ | 0.0586⁴⁰ / 0.082⁴⁰ | 51.9⁵˒⁴⁰ / 11.6⁴⁰ | 44.2⁴⁰ / 0¹⁶˒⁴⁰ | n/a⁵ / n/a |
| go-sqlx | default | 47.1⁵ / 33.8 | 62.8⁵ / 10.9 | 27.3 / 2.61 | 12.1⁵ / 6.62 | 4.11 / 5.48 | 0⁵ / 0 | 0 / 0 | 0.0781⁵ / 0.191 | 0.0547 / 0.188 | 1.9⁵ / 4.54 |
| go-sqlx | tuned | 46.5⁵ / 57.3 | 11.7⁵ / 44.1 | 25.8 / 73.6 | 5.96⁵ / 10.1 | 3.39 / 3.57 | 0⁵ / 0 | 0 / 0 | 1.88⁵ / 4.08 | 1.86 / 0.996 | 2.89⁵ / 4.75 |
| go-gorm | default | 55.3⁵ / 82.7 | 91.8⁵ / 25.2 | 39.5 / 19.5 | 2.15⁵ / 4.67 | 4.29 / 0.559 | 0⁵ / 0 | 0 / 0 | 1.98⁵ / 0.0742 | 0 / 0.176 | 3.61⁵ / 4.27 |
| go-gorm | tuned | 13.5⁵ / 0.398 | 31.6⁵ / 0.641 | 58.6 / 56.9 | 1.2⁵ / 0 | 4.19 / 1.8 | 0⁵ / 0 | 0 / 0 | 5.25⁵ / 4.91 | 3.8 / 0.121 | 2.88⁵ / 4.52 |
| node-knex | default | 3⁵ / 2.44 | 2.37⁵ / 4.11 | 14.9 / 0 | 0⁵ / 0.578¹⁶ | 4.63 / 7.75 | 0.0625⁵ / 0 | 0 / 0 | 0.207⁵˒¹⁶ / 1.72 | 5.34 / 0.27 | 0⁵ / 1.91 |
| node-drizzle | default | 3.86⁵ / 17.3 | 2.77⁵ / 3.34 | 23.3 / 2.96 | 2.03⁵ / 9.88 | 0.953 / 2.22 | 1⁵ / 0 | 0 / 0 | 0.527⁵˒¹⁶ / 3.57 | 11 / 15.4 | 0.422⁵ / 1.57 |
| node-drizzle | tuned | 2.46⁵ / 6.03 | 46⁵ / 9.43 | 23.5 / 47.6 | 3.67⁵ / 9.87 | 1.98 / 5.7 | 1.02⁵ / 0 | 0 / 0 | 0.0664⁵˒¹⁶ / 2.94 | 10.2 / 13.2 | 0.0625⁵ / 0 |
| node-typeorm | default | 3.26⁵ / 7.19 | 7.23⁵ / 4.9 | 0 / 9.81 | 0⁵ / 10.2 | 0 / 0 | 0⁵ / 0 | 0 / 0.324 | 0.121⁵ / 3.81 | 1.62¹⁶ / 5 | 0.0547⁵ / 6.36 |
| node-typeorm | tuned | 3.38⁵ / 12.4 | 4.27⁵ / 4.75 | 0 / 6.89 | 0⁵˒¹⁶ / 10.9 | 0 / 6.81 | 0⁵ / 0 | 0 / 0.418 | 4.57⁵ / 0.184 | 0.621 / 2.38 | 0.0742⁵ / 5.68 |
| node-sequelize | default | 4.89⁵ / 7.84 | 8.98⁵ / 8.09 | 0 / 21.7 | 0⁵ / 0 | 0 / 0 | 1.27⁵ / 1.14 | 2.67 / 2.67 | 1.02⁵ / 2.68 | 3.79 / 0¹⁶ | 0.0664⁵ / 0 |
| node-sequelize | tuned | 2.68⁵ / 5.02 | 3.75⁵ / 3.29 | 11.8 / 28.6 | 10.9⁵ / 2.37 | 0.082 / 0 | 0⁵ / 0 | 0 / 0 | 6.75⁵ / 5.57 | 0.906 / 6.75 | 0⁵ / 6.67 |
| node-prisma | default | 2.97⁵ / 14.2 | 4.22⁵ / 5.7 | 8.91 / 0 | 0.0625⁵ / 0 | 0 / 0 | 0⁵˒¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ | 1.46⁵ / 2.32 | 6.63 / 0 | 0⁵ / 1.38 |
| node-prisma | tuned | 8.32⁵ / 6.8 | 3.97⁵ / 5.41 | 14.8 / 24.5 | 1.78⁵ / 0 | 0 / 0 | 0⁵˒¹⁶ / 0¹⁶ | 0¹⁶ / 0.25 | 0.195⁵ / 2.36 | 6.59 / 6.57 | 0.262⁵ / 0.0742 |
| dotnet-dapper | default | 1.03⁵ / 0.0703 | 64⁵ / 65 | 32 / 0 | 14.4⁵ / 8.88 | 0 / 0 | 0⁵ / 0 | 0 / 0 | 20.3⁵ / 23.9 | 18.4 / 12 | n/a⁵ / n/a |
| dotnet-dapper | tuned | 64.2⁵ / 34.6 | 31.6⁵ / 32.4 | 26 / 0.141 | 14.2⁵ / 15.4 | 0 / 0 | 0⁵ / 0 | 0 / 0 | 1.25⁵ / 26.9 | 20.8 / 19.9 | n/a⁵ / n/a |
| dotnet-efcore | default | 32.1⁵ / 0 | 0.281⁵ / 25 | 3.85 / 0.215 | 29.7⁵ / 11.4 | 2.04 / 7.5 | 0⁵ / 0 | 0 / 0 | 26.4⁵ / 25.6 | 16.8 / 14.1 | n/a⁵ / n/a |
| dotnet-efcore | tuned | 32.2⁵ / 0 | 32.8⁵ / 0.465 | 28.5 / 30.3 | 25.4⁵ / 13.4 | 7.62 / 7.55 | 0⁵ / 0 | 0 / 0 | 33.4⁵ / 29.5 | 14.9 / 22.5 | n/a⁵ / n/a |
| php-dbal | default | 218⁵ / 199 | 218⁵ / 199 | 199 / 199 | 22.8⁵ / 22.7 | 22.8 / 22.7 | 0⁵ / 0 | 0 / 0 | 4.88⁵˒⁴¹ / 0⁴¹ | 0⁴¹ / 0⁴¹ | n/a⁵ / n/a |
| php-dbal | tuned | 218⁵ / 199 | 218⁵ / 199 | 199 / 199 | 22.8⁵ / 22.7 | 22.8 / 22.7 | 0⁵ / 0 | 0 / 0 | 4.88⁵˒⁴¹ / 0⁴¹ | 0⁴¹ / 0⁴¹ | n/a⁵ / n/a |
| php-doctrine-orm | default | 218⁵ / 199 | 218⁵ / 199 | 199 / 199 | 19.8⁵ / 19.8 | 19.8 / 19.8 | 0⁵ / 0 | 0 / 0 | 2.86⁵˒⁴¹ / 0⁴¹ | 0⁴¹ / 0⁴¹ | n/a⁵ / n/a |
| php-doctrine-orm | tuned | 218⁵ / 199 | 218⁵ / 199 | 199 / 199 | 19.8⁵ / 19.8 | 19.8 / 19.8 | 0⁵ / 0 | 0 / 0 | 2.86⁵˒⁴¹ / 0⁴¹ | 0⁴¹ / 0⁴¹ | n/a⁵ / n/a |
| php-eloquent | default | 193⁵ / 189 | 193⁵ / 189 | 189 / 189 | 13.5⁵ / 13.3 | 13.3 / 13.3 | 0⁵ / 0 | 0 / 0 | 6.12⁵˒⁴¹ / 0⁴¹ | 0⁴¹ / 0⁴¹ | n/a⁵ / n/a |
| php-eloquent | tuned | 193⁵ / 189 | 193⁵ / 189 | 189 / 189 | 13.5⁵ / 13.3 | 13.3 / 13.3 | 0⁵ / 0 | 0 / 0 | 6.12⁵˒⁴¹ / 0⁴¹ | 0⁴¹ / 0⁴¹ | n/a⁵ / n/a |
| rb-sequel | default | 245⁵ / 220 | 255⁵ / 220 | 291 / 187 | 0⁵ / 0 | 0 / 0 | 0.0938⁵ / 0 | 0 / 0 | 12.8⁵ / 0.137 | 9.64 / 0 | 0⁵ / 0 |
| rb-sequel | tuned | 144⁵ / 43.8 | 0⁵ / 20.1 | 41.8 / 22.9 | 0.121⁵ / 0 | 0 / 0 | 0⁵ / 0 | 0 / 0.0703 | 0⁵ / 0 | 0 / 0 | 21.6⁵ / 19.6 |
| rb-activerecord | default | 0.0625⁵ / 52.2 | 0.352⁵ / 20.2 | 0.273 / 20.6 | 0.0508⁵ / 0 | 0.0547 / 0 | 0⁵ / 0.0859 | 0.125 / 0 | 0⁵ / 0 | 0 / 0 | 0⁵ / 0 |
| rb-activerecord | tuned | 56⁵ / 2.99 | 45.4⁵ / 35.4 | 2.93 / 0 | 0⁵ / 0 | 0 / 0 | 0⁵ / 0 | 0 / 0 | 0⁵ / 0 | 0 / 0 | 10.7⁵ / 0 |
| rust-diesel | default | 192⁵˒³⁷ / 182³⁷ | 205⁵˒³⁷ / 195³⁷ | 192³⁷ / 182³⁷ | 0⁵˒³⁷ / 0³⁷ | 0³⁷ / 0³⁷ | 0⁵˒³⁷ / 0³⁷ | 0³⁷ / 0³⁷ | 0⁵˒³⁷ / 0³⁷ | 0³⁷ / 0³⁷ | 0⁵˒³⁷ / 0³⁷ |
| rust-diesel | tuned | 107⁵˒³⁷ / 97.1³⁷ | 107⁵˒³⁷ / 97.1³⁷ | 97.1³⁷ / 97.1³⁷ | 0⁵˒³⁷ / 0³⁷ | 0³⁷ / 0³⁷ | 0⁵˒³⁷ / 0³⁷ | 0³⁷ / 0³⁷ | 0⁵˒³⁷ / 0³⁷ | 0³⁷ / 0³⁷ | 0⁵˒³⁷ / 0³⁷ |
| rust-seaorm | default | n/a⁵˒¹⁷ / 0.168¹⁷ | n/a⁵˒¹⁷ / 69.9¹⁷ | 14¹⁷ / 3.24¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ | 0¹⁷ / 0¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ | 0¹⁷ / 0¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ | 0¹⁷ / 0.102¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ |
| rust-seaorm | tuned | n/a⁵˒¹⁷ / 1.39¹⁷ | n/a⁵˒¹⁷ / 120¹⁷ | 77.1¹⁷ / 15.4¹⁷ | n/a⁵˒¹⁷ / 0.168¹⁷ | 0¹⁷ / 0¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ | 0¹⁷ / 0¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ | 0¹⁷ / 0.199¹⁷ | n/a⁵˒¹⁷ / 0¹⁷ |

⁵ **Percona converts JSON on every read.** Percona Server (like MySQL) stores JSON in a binary format and converts it to text on every read: about 13× the server CPU of the same bytes as LONGBLOB, and ~10% larger output. The slower send makes most clients spend more CPU per KB than reading the same documents from MariaDB, which stores JSON as text.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
¹⁷ **SeaORM and MySQL JSON columns.** SeaORM 2.0.4 cannot read a MySQL JSON column into a String (sqlx reports mismatched types); it only maps JSON to Json, which parses every value. The text-read doc cells are therefore n/a on Percona; on MariaDB JSON is LONGTEXT and works. t_blob is mapped as two entities (doc / doc_bin) so the default model can be loaded at all.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  
³⁷ **Diesel uses the binary protocol.** Diesel reads through server-side prepared statements (binary protocol); the text-protocol drivers it is compared with do different work. (Validation report: reports/validation.md.)  
⁴⁰ **Java: 15 measured iterations.** Iterations take 7–60 ms here and background JIT-compiler and GC threads add 2–4× spikes to single iterations, so these cells use a minimum warm-up of 40 and the median of 15 measured iterations per process. (Validation report: reports/validation.md.)  
⁴¹ **Frameworks read with fetchAll().** Doctrine and Eloquent read the whole result with one fetchAll() inside PDO's C code; the driver runner calls fetch() from PHP once per row, which costs more when a result has many small values. A cheaper PDO API, not lower framework overhead. (Validation report: reports/validation.md.)  

### T6 — memory for the work, MB (Percona / MariaDB)

| stack | config | batch | multiparam | sqltext |
|---|---|---|---|---|
| py-sqlalchemy-core | default | 0 / 0 | 0 / 0 | n/a / n/a |
| py-sqlalchemy-core | tuned | 0 / 0 | 0 / 0 | n/a / n/a |
| py-sqlalchemy-orm | default | 0 / 0 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 0 / 0 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 0 / 0 | 0 / 0 | n/a / n/a |
| java-jdbctemplate | tuned | 0.0664 / 0 | 2.36³¹ / 0³¹ | n/a / n/a |
| java-jooq | default | 0 / 0 | 0 / 0 | n/a / n/a |
| java-jooq | tuned | 0 / 0 | 0.0547³¹ / 0³¹ | n/a / n/a |
| java-hibernate | default | 0 / 0 | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 0.402 / 0.227 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 0.336 / 0.316 | n/a / n/a | n/a / n/a |
| go-gorm | default | 0.293 / 0.312 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 0.254 / 0 | n/a / n/a | n/a / n/a |
| node-knex | default | 0.578 / 0.293 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 3.08 / 2.99 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 3.1 / 3.45 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 4.48 / 3.52 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 6.27 / 4.72 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 0.207 / 0.109 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 0.172 / 0 | n/a / n/a | n/a / n/a |
| node-prisma | default | 27.6 / 7.15 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 28.1 / 6.55 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 0 / 0 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 0.0859 / 0 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 7.12 / 7.5 | n/a / n/a | n/a / n/a |
| php-dbal | default | 0 / 0 | 0 / 0 | n/a / n/a |
| php-dbal | tuned | 0 / 0 | 0 / 0 | n/a / n/a |
| php-doctrine-orm | default | 0¹⁹ / 0¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| php-doctrine-orm | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 0 / 0 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 0¹⁹ / 0¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| rb-sequel | tuned | 0.125 / 0 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 0¹⁹ / 0.465¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| rb-activerecord | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| rust-diesel | default | 0 / 0 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 0 / 0 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 0 / 0 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 0 / 0 | n/a / n/a | n/a / n/a |

¹⁹ **Per-row ORM inserts.** Default config inserts model objects one INSERT per row (1,000,000 statements, one transaction per 1,000 rows), the ORM's usual idiom; the tuned config uses the framework's bulk insert (one multi-row INSERT per 1,000 rows). Sequel Model.create also re-reads each row after INSERT.  
³¹ **Statement re-prepared on every call.** Connector/J's prepared-statement cache skips SQL longer than prepStmtCacheSqlLimit (256 characters by default); the 4,000-parameter INSERT is about 36 KB, so it is prepared on the server again on every call. Raising prepStmtCacheSqlLimit avoids it. (Validation report: reports/validation.md.)  

### T3 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls | binary-buffered | binary-streamed |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 199 / 199 | 199 / 199 | 0.32³⁵ / 0.332³⁵ | 0.285³⁵ / 0.281³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-core | tuned | 199 / 199 | 199 / 199 | 0.324³⁵ / 0.336³⁵ | 0.285³⁵ / 0.281³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-orm | default | 1,203 / 1,203 | 1,203 / 1,203 | 3.82³⁵ / 3.82³⁵ | 3.79³⁵ / 3.79³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-sqlalchemy-orm | tuned | 3.81 / 3.82 | 3.79 / 3.79 | 3.82³⁵ / 3.82³⁵ | 3.78³⁵ / 3.79³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-django-orm | default | 328 / 328 | 328 / 328 | 199³⁵ / 199³⁵ | 199³⁵ / 199³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| py-django-orm | tuned | 201 / 201 | 200 / 201 | 199³⁵ / 199³⁵ | 199³⁵ / 199³⁵ | n/a / n/a | n/a³⁵ / n/a³⁵ |
| java-jdbctemplate | default | 1,955 / 1,933 | 2,021 / 2,029 | 23.9 / 24.3 | 22.6 / 32.9 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 24³² / 23.9³² | 31.7³² / 35³² | 24.3³² / 23.9³² | 27.9³² / 27.4³² | n/a³² / n/a³² | n/a³² / n/a³² |
| java-jooq | default | 1,711¹⁶ / 1,839¹⁶ | 1,838¹⁶ / 1,820 | 34.9 / 35 | 39 / 40.4 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 34.2 / 35.4 | 33.6 / 39.5 | 34.7 / 35.7 | 25.9 / 39.2 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 1,532 / 1,417 | 1,391 / 1,560¹⁶ | 1,709¹⁶ / 1,676 | 1,601¹⁶ / 1,453¹⁶ | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 13.4 / 15.5 | 15.7 / 13.7 | 18.2 / 11.6 | 9.39 / 17.2 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 66.9 / 67.1 | 66.9 / 84.5 | 5.44 / 5.64 | 6.02 / 5.11 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 66.8 / 71.9 | 66.6 / 77.8 | 5.39 / 5.83 | 5.64 / 5.31 | n/a / n/a | n/a / n/a |
| go-gorm | default | 80.3 / 82.4 | 79 / 75.8 | 6.07 / 6.05 | 6.14 / 5.61 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 65.1 / 65.1 | 81.4 / 65.3 | 5.39 / 30.8 | 5.74 / 5.47 | n/a / n/a | n/a / n/a |
| node-knex | default | 430 / 450¹⁶ | 367 / 392¹⁶ | 65.2 / 66.6 | 66.6 / 68.9 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 662 / 623 | 627¹⁶ / 637 | 1,245³⁸ / 1,210³⁸ | 1,265³⁸ / 1,267³⁸ | n/a / n/a | n/a³⁸ / n/a³⁸ |
| node-drizzle | tuned | 599¹⁶ / 642 | 635 / 600¹⁶ | 1,212³⁸ / 1,211³⁸ | 1,267³⁸ / 1,267¹⁶˒³⁸ | n/a / n/a | n/a³⁸ / n/a³⁸ |
| node-typeorm | default | 965 / 986 | 1,108 / 1,003 | 63.4 / 64.3 | 29.7 / 32.5 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 439 / 438 | 397 / 442¹⁶ | 63.6 / 62.4 | 30.9 / 30.5 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 1,309 / 1,247 | 1,363 / 1,250 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 690¹⁶ / 651 | 622 / 595¹⁶ | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | default | 979¹⁶ / 955¹⁶ | 671 / 705 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 990¹⁶ / 885 | 958 / 723 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 29.2 / 28.6 | 28 / 28 | 20.5 / 20.5 | 19.3 / 19.4 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 20.5 / 20.4 | 19.4 / 19.4 | 20.5 / 20.5 | 19.4 / 19.4 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 533 / 515 | 539 / 537 | 343 / 343 | 342 / 400 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 87.7 / 92.1 | 92.7 / 91.2 | 19.8 / 19.7 | 19.4 / 19.8 | n/a / n/a | n/a / n/a |
| php-dbal | default | 403 / 402 | 402 / 403 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 40.1 / 40 | 40 / 40.1 | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 1,059 / 1,059 | 1,059 / 1,059 | 980 / 980 | 980 / 980 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 42.1 / 42.1 | 42 / 42.2 | 42.1 / 42.1 | 42 / 42.2 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 1,204 / 1,204 | 1,204 / 1,204 | 44.4 / 44.4 | 44.4 / 44.4 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 449 / 449 | 448 / 449 | 44.4 / 44.4 | 44.4 / 44.4 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 308 / 308 | 308 / 308 | 2.23 / 2.22 | 2.22 / 2.23 | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 193 / 183 | 183 / 183 | 5.34 / 5.34 | 5.33 / 5.34 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 1,478 / 1,478 | 1,478 / 1,478 | 12.3¹⁸ / 12.2¹⁸ | 12.2¹⁸ / 12.2¹⁸ | n/a / n/a | n/a¹⁸ / n/a¹⁸ |
| rb-activerecord | tuned | 188 / 188 | 188 / 188 | 2.74¹⁸ / 2.75¹⁸ | 2.72¹⁸ / 2.75¹⁸ | n/a / n/a | n/a¹⁸ / n/a¹⁸ |
| rust-diesel | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 45.9 / 45.9 | 38.5 / 38.5 |
| rust-diesel | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 34.4 / 34.4 | 30.9 / 30.9 |
| rust-seaorm | default | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 155 / 155 | 0.113 / 0.105 |
| rust-seaorm | tuned | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a | 117 / 118 | 0.109 / 0.0977 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
¹⁸ **ActiveRecord has no row streaming.** ActiveRecord cannot stream a result set. The streamed variant uses its batch API (find_each / in_batches, 1,000 rows per keyset page), i.e. 1,000 queries instead of one.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  
³⁵ **Frameworks fetch in chunks.** Django and SQLAlchemy read streamed results with fetchmany(); the driver runner uses the plain cursor iterator, one call per row. A cheaper driver API, not lower framework overhead. (Validation report: reports/validation.md.)  
³⁸ **Drizzle iterator per-row cost.** Drizzle's iterator pauses and resumes the driver stream and races three promises for every row. (Validation report: reports/validation.md.)  

### T4 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | int-text | mix-text | int-binary | mix-binary |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 54.6 / 55.3 | 90.1 / 86.3 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 54.6 / 55.3 | 86.3 / 86.3 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 84.3 / 84.3 | 108 / 108 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 17.6 / 17.6 | 22.6 / 22.6 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 75.6 / 75.6 | 96.4 / 96.4 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 54.4 / 54.4 | 86.2 / 86.2 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 667 / 668 | 1,943 / 2,011 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 24.5³² / 24.3³² | 32.9³² / 32³² | n/a³² / n/a³² | n/a³² / n/a³² |
| java-jooq | default | 732 / 1,043 | 1,158 / 1,154 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 938 / 728 | 1,429 / 1,084 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 1,865 / 1,898 | 1,575 / 1,357 | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 1,905 / 1,898 | 1,630 / 1,990¹⁶ | n/a / n/a | n/a / n/a |
| go-sqlx | default | 37.3 / 41.1 | 90.9 / 98.8 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 41.1 / 42.2 | 91.7 / 100 | n/a / n/a | n/a / n/a |
| go-gorm | default | 47.1 / 42 | 106 / 95.8 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 47.9 / 42.1 | 96.1 / 90.2 | n/a / n/a | n/a / n/a |
| node-knex | default | 220 / 213 | 340 / 344 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 274 / 266 | 376 / 253 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 346 / 278 | 371 / 378 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 412¹⁶ / 399 | 588 / 514 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 296 / 328 | 333 / 329 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 327 / 330 | 235 / 230 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 283 / 370 | 396 / 392 | n/a / n/a | n/a / n/a |
| node-prisma | default | 542¹⁶ / 589 | 1,095¹⁶ / 1,171¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 668¹⁶ / 571¹⁶ | 1,082 / 1,022¹⁶ | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 36 / 36.2 | 138 / 119 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 25 / 24.8 | 25.6 / 25.4 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 68.2 / 65.4 | 127 / 140 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 34.7 / 34.6 | 116¹⁶ / 106 | n/a / n/a | n/a / n/a |
| php-dbal | default | 136 / 136 | 184 / 184 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 57.7 / 57.6 | 102 / 102 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 138 / 138 | 246 / 246 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 115 / 115 | 223 / 223 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 122 / 122 | 166 / 166 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 111 / 111 | 155 / 155 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 94.7 / 94.7 | 185 / 186 | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 98.9 / 98.4 | 192 / 192 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 202 / 203 | 405 / 406 | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 75.7 / 75.7 | 245 / 220 | n/a / n/a | n/a / n/a |
| rust-diesel | default | n/a / n/a | n/a / n/a | 15 / 15 | 65.8 / 65.8 |
| rust-diesel | tuned | n/a / n/a | n/a / n/a | 15 / 15 | 65.8 / 65.8 |
| rust-seaorm | default | n/a / n/a | n/a / n/a | 34.8 / 34.9 | 52.9 / 52.9 |
| rust-seaorm | tuned | n/a / n/a | n/a / n/a | 34.8 / 34.9 | 53 / 52.9 |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  

### T5 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 333⁵ / 313 | 333⁵ / 313 | 313 / 313 | 32.6⁵ / 29.7 | 29.6 / 29.6 | 3.68⁵ / 3.57 | 3.59 / 3.59 | 27.1⁵ / 26.8 | 28.1 / 28.1 | 32.6⁵ / 29.7 |
| py-sqlalchemy-core | tuned | 333⁵ / 313 | 333⁵ / 313 | 313 / 313 | 32.6⁵ / 29.7 | 29.6 / 29.6 | 3.45⁵ / 3.57 | 3.59 / 3.59 | 26.8⁵ / 26.8 | 28.1 / 28.1 | 32.7⁵ / 29.7 |
| py-sqlalchemy-orm | default | 579⁵ / 508 | 580⁵ / 533 | 526 / 506 | 56.7⁵ / 53.2 | 61.9 / 53.3 | 8.3⁵ / 8.09 | 7.8 / 7.39 | 53.2⁵ / 51.3 | 52.6 / 51.2 | 56.8⁵ / 53.1 |
| py-sqlalchemy-orm | tuned | 333⁵ / 313 | 333⁵ / 313 | 313 / 313 | 32.6⁵ / 29.7 | 29.6 / 29.6 | 3.47⁵ / 3.59 | 3.61 / 3.6 | 26.8⁵ / 26.8 | 26.8 / 26.8 | 32.7⁵ / 29.8 |
| py-django-orm | default | 333⁵ / 314 | 333⁵ / 314 | 314 / 314 | 37.6⁵ / 30.5 | 30.6 / 30.6 | 4.19⁵ / 4.03 | 4 / 4.02 | 28.9⁵ / 27.3 | 27.2 / 27.2 | 37.6⁵ / 30.5 |
| py-django-orm | tuned | 333⁵ / 313 | 333⁵ / 313 | 313 / 313 | 32.8⁵ / 29.9 | 29.8 / 29.9 | 3.99⁵ / 3.88 | 3.77 / 3.77 | 28.6⁵ / 27 | 27 / 27 | 32.9⁵ / 29.9 |
| java-jdbctemplate | default | 1,653⁵˒¹⁶ / 1,598¹⁶ | 1,859⁵ / 1,901 | 1,599¹⁶ / 1,892 | 1,852⁵˒⁴⁰ / 1,908⁴⁰ | 1,096⁴⁰ / 1,913⁴⁰ | 32.5⁵˒⁴⁰ / 31.2⁴⁰ | 34.4⁴⁰ / 31.5¹⁶˒⁴⁰ | 1,269⁵˒⁴⁰ / 1,935¹⁶˒⁴⁰ | 1,948⁴⁰ / 731⁴⁰ | n/a⁵ / n/a |
| java-jdbctemplate | tuned | 1,983⁵˒³² / 2,067³² | 2,030⁵˒³² / 2,005³² | 2,056³² / 1,987³² | 244⁵˒³²˒⁴⁰ / 250³²˒⁴⁰ | 431³²˒⁴⁰ / 258³²˒⁴⁰ | 27.9⁵˒³²˒⁴⁰ / 27.1³²˒⁴⁰ | 27.6¹⁶˒³²˒⁴⁰ / 28.6¹⁶˒³²˒⁴⁰ | 216⁵˒³²˒⁴⁰ / 136³²˒⁴⁰ | 74.4³²˒⁴⁰ / 78.3³²˒⁴⁰ | n/a⁵˒³² / n/a³² |
| java-jooq | default | 1,569⁵ / 1,895 | 1,890⁵ / 1,861 | 1,689 / 1,656 | 1,409⁵˒⁴⁰ / 1,908⁴⁰ | 1,115⁴⁰ / 1,888⁴⁰ | 41.5⁵˒⁴⁰ / 44.4¹⁶˒⁴⁰ | 39.5⁴⁰ / 41.9⁴⁰ | 1,963⁵˒⁴⁰ / 1,929⁴⁰ | 1,310⁴⁰ / 1,027⁴⁰ | n/a⁵ / n/a |
| java-jooq | tuned | 1,876⁵ / 1,895 | 1,872⁵ / 1,877 | 1,895 / 1,897 | 867⁵˒⁴⁰ / 1,921⁴⁰ | 1,125⁴⁰ / 783⁴⁰ | 41.3⁵˒⁴⁰ / 39.5⁴⁰ | 39.3⁴⁰ / 39⁴⁰ | 899⁵˒⁴⁰ / 1,267⁴⁰ | 424⁴⁰ / 477⁴⁰ | n/a⁵ / n/a |
| java-hibernate | default | 1,853⁵ / 1,860 | 1,837⁵ / 1,906 | 1,573 / 1,618¹⁶ | 1,925⁵˒⁴⁰ / 1,254⁴⁰ | 1,073⁴⁰ / 1,214⁴⁰ | 18.4⁵˒⁴⁰ / 31.1⁴⁰ | 16.5⁴⁰ / 17.2¹⁶˒⁴⁰ | 474⁵˒⁴⁰ / 905⁴⁰ | 735⁴⁰ / 673⁴⁰ | n/a⁵ / n/a |
| java-hibernate | tuned | 1,873⁵ / 1,566 | 1,878⁵ / 1,522 | 1,506¹⁶ / 1,598¹⁶ | 1,871⁵˒⁴⁰ / 1,891⁴⁰ | 1,230⁴⁰ / 1,228⁴⁰ | 19⁵˒⁴⁰ / 16.4⁴⁰ | 11.2⁴⁰ / 15.2⁴⁰ | 1,197⁵˒⁴⁰ / 1,886⁴⁰ | 981⁴⁰ / 1,912¹⁶˒⁴⁰ | n/a⁵ / n/a |
| go-sqlx | default | 218⁵ / 200 | 216⁵ / 198 | 206 / 206 | 26.3⁵ / 27.2 | 29.4 / 29.4 | 4.99⁵ / 5.64 | 5.39 / 5.76 | 13.6⁵ / 21.9 | 19.2 / 23.4 | 34.8⁵ / 35.1 |
| go-sqlx | tuned | 218⁵ / 198 | 213⁵ / 198 | 206 / 206 | 26.2⁵ / 28.6 | 25.3 / 25.9 | 5.04⁵ / 5.66 | 5.31 / 5.51 | 21.2⁵ / 23 | 21.8 / 22.3 | 34.8⁵ / 35.6 |
| go-gorm | default | 219⁵ / 203 | 205⁵ / 201 | 206 / 206 | 24.7⁵ / 21.9 | 22.2 / 21.9 | 5.15⁵ / 5.61 | 5.57 / 5.53 | 21.5⁵ / 19.5 | 19.3 / 19.2 | 35.5⁵ / 35.2 |
| go-gorm | tuned | 212⁵ / 198 | 215⁵ / 201 | 206 / 206 | 25.1⁵ / 25.2 | 25.2 / 28.9 | 4.93⁵ / 5.34 | 5.39 / 5.54 | 20.9⁵ / 24.7 | 27 / 24.7 | 36⁵ / 35.1 |
| node-knex | default | 556⁵ / 780 | 550⁵ / 951 | 193 / 248 | 177⁵ / 194¹⁶ | 87 / 89.4 | 77.2⁵ / 85.7 | 39.2 / 39.6 | 137⁵˒¹⁶ / 140 | 93.4 / 90.2 | 173⁵ / 194 |
| node-drizzle | default | 569⁵ / 870 | 586⁵ / 993 | 283 / 280 | 171⁵ / 159 | 88.7 / 84.3 | 71.3⁵ / 74.4 | 59.3 / 52.6 | 152⁵˒¹⁶ / 156 | 88.8 / 96.5 | 208⁵ / 222 |
| node-drizzle | tuned | 579⁵ / 995 | 613⁵ / 826 | 273 / 282 | 182⁵ / 203 | 90.9 / 89.9 | 71.8⁵ / 73.9 | 59.6 / 55.8 | 152⁵˒¹⁶ / 158 | 97.4 / 93.1 | 217⁵ / 234 |
| node-typeorm | default | 554⁵ / 846 | 588⁵ / 804 | 254 / 198 | 199⁵ / 172 | 85.5 / 88.6 | 76⁵ / 85.9 | 40.7 / 32.1 | 176⁵ / 157 | 87.3¹⁶ / 92.4 | 198⁵ / 253 |
| node-typeorm | tuned | 525⁵ / 781 | 584⁵ / 880 | 241 / 206 | 165⁵˒¹⁶ / 187 | 88.5 / 87.2 | 77.9⁵ / 90.1 | 37 / 37.8 | 164⁵ / 172 | 92 / 91 | 181⁵ / 239 |
| node-sequelize | default | 603⁵ / 924 | 598⁵ / 1,030 | 246 / 193 | 160⁵ / 156 | 104 / 85.2 | 80.2⁵ / 73.3 | 102 / 102 | 213⁵ / 162 | 87.6 / 94.6¹⁶ | 188⁵ / 247 |
| node-sequelize | tuned | 584⁵ / 761 | 582⁵ / 851 | 198 / 201 | 207⁵ / 205 | 91.1 / 87.9 | 76.1⁵ / 72.5 | 52.4 / 54.8 | 152⁵ / 146 | 93.7 / 91.9 | 228⁵ / 250 |
| node-prisma | default | 584⁵ / 810 | 576⁵ / 935 | 519 / 520 | 199⁵ / 194 | 203 / 219 | 103⁵˒¹⁶ / 109¹⁶ | 131¹⁶ / 140¹⁶ | 201⁵ / 224 | 135 / 146 | 218⁵ / 237 |
| node-prisma | tuned | 582⁵ / 888 | 569⁵ / 940 | 520 / 514 | 195⁵ / 180 | 227 / 222 | 112⁵˒¹⁶ / 113¹⁶ | 129¹⁶ / 125 | 208⁵ / 227 | 137 / 137 | 220⁵ / 230 |
| dotnet-dapper | default | 2,077⁵ / 1,855 | 2,100⁵ / 1,846 | 958 / 948 | 124⁵ / 120 | 63.5 / 63.4 | 36.3⁵ / 32.1 | 30.5 / 30.5 | 141⁵ / 149 | 90.5 / 88.7 | n/a⁵ / n/a |
| dotnet-dapper | tuned | 2,078⁵ / 1,850 | 2,005⁵ / 1,843 | 947 / 926 | 124⁵ / 120 | 63.6 / 67.6 | 36.3⁵ / 32.2 | 30.5 / 30.5 | 143⁵ / 173 | 92.2 / 89.8 | n/a⁵ / n/a |
| dotnet-efcore | default | 2,040⁵ / 1,846 | 1,979⁵ / 1,814 | 952 / 947 | 116⁵ / 116 | 62 / 65.8 | 29.8⁵ / 26.2 | 25.6 / 25.7 | 139⁵ / 164 | 81.8 / 84.4 | n/a⁵ / n/a |
| dotnet-efcore | tuned | 2,073⁵ / 1,817 | 2,012⁵ / 1,819 | 920 / 955 | 117⁵ / 117 | 58 / 61.8 | 29.5⁵ / 26.1 | 25.6 / 25.6 | 169⁵ / 167 | 81.9 / 82.5 | n/a⁵ / n/a |
| php-dbal | default | 219⁵ / 201 | 219⁵ / 201 | 201 / 201 | 24.4⁵ / 24.3 | 24.4 / 24.3 | 2.35⁵ / 1.96 | 1.96 / 1.96 | 20.4⁵˒⁴¹ / 19.4⁴¹ | 19.4⁴¹ / 19.4⁴¹ | n/a⁵ / n/a |
| php-dbal | tuned | 219⁵ / 201 | 219⁵ / 201 | 201 / 201 | 24.4⁵ / 24.3 | 24.4 / 24.3 | 2.35⁵ / 1.96 | 1.96 / 1.96 | 20.4⁵˒⁴¹ / 19.4⁴¹ | 19.4⁴¹ / 19.4⁴¹ | n/a⁵ / n/a |
| php-doctrine-orm | default | 222⁵ / 203 | 221⁵ / 203 | 203 / 203 | 27.2⁵ / 27.2 | 27.2 / 27.2 | 5.62⁵ / 5.16 | 5.11 / 5.15 | 22.5⁵˒⁴¹ / 21.6⁴¹ | 21.7⁴¹ / 21.6⁴¹ | n/a⁵ / n/a |
| php-doctrine-orm | tuned | 222⁵ / 203 | 221⁵ / 203 | 203 / 203 | 27.2⁵ / 27.2 | 27.2 / 27.2 | 5.62⁵ / 5.16 | 5.11 / 5.15 | 22.5⁵˒⁴¹ / 21.6⁴¹ | 21.7⁴¹ / 21.6⁴¹ | n/a⁵ / n/a |
| php-eloquent | default | 221⁵ / 203 | 221⁵ / 203 | 203 / 203 | 28.7⁵ / 28.5 | 28.5 / 28.4 | 5.24⁵ / 3.73 | 3.73 / 3.73 | 21.8⁵˒⁴¹ / 21.7⁴¹ | 21.7⁴¹ / 21.7⁴¹ | n/a⁵ / n/a |
| php-eloquent | tuned | 221⁵ / 203 | 221⁵ / 203 | 203 / 203 | 28.7⁵ / 28.5 | 28.5 / 28.4 | 5.24⁵ / 3.73 | 3.73 / 3.73 | 21.8⁵˒⁴¹ / 21.7⁴¹ | 21.7⁴¹ / 21.7⁴¹ | n/a⁵ / n/a |
| rb-sequel | default | 1,194⁵ / 1,167 | 1,194⁵ / 1,159 | 1,194 / 1,167 | 182⁵ / 167 | 197 / 167 | 31.5⁵ / 25.2 | 30.7 / 25.2 | 192⁵ / 158 | 207 / 147 | 147⁵ / 108 |
| rb-sequel | tuned | 823⁵ / 803 | 832⁵ / 803 | 805 / 803 | 201⁵ / 164 | 158 / 158 | 33⁵ / 32.1 | 31.9 / 31.8 | 183⁵ / 201 | 201 / 216 | 170⁵ / 170 |
| rb-activerecord | default | 902⁵ / 866 | 903⁵ / 885 | 918 / 858 | 127⁵ / 126 | 127 / 109 | 29.4⁵ / 27.4 | 35 / 31 | 104⁵ / 112 | 100 / 117 | 114⁵ / 118 |
| rb-activerecord | tuned | 499⁵ / 472 | 483⁵ / 473 | 472 / 472 | 111⁵ / 101 | 130 / 130 | 20.7⁵ / 19.9 | 30.7 / 30.4 | 85.2⁵ / 93.1 | 120 / 110 | 97.4⁵ / 75.7 |
| rust-diesel | default | 411⁵˒³⁷ / 391³⁷ | 411⁵˒³⁷ / 391³⁷ | 411³⁷ / 391³⁷ | 41.3⁵˒³⁷ / 39.3³⁷ | 41.3³⁷ / 39.3³⁷ | 4.17⁵˒³⁷ / 3.99³⁷ | 4.17³⁷ / 3.99³⁷ | 34.2⁵˒³⁷ / 32.6³⁷ | 34.2³⁷ / 32.6³⁷ | 41.4⁵˒³⁷ / 39.4³⁷ |
| rust-diesel | tuned | 215⁵˒³⁷ / 196³⁷ | 215⁵˒³⁷ / 196³⁷ | 196³⁷ / 196³⁷ | 21.7⁵˒³⁷ / 19.7³⁷ | 19.7³⁷ / 19.7³⁷ | 2.2⁵˒³⁷ / 2.01³⁷ | 2.01³⁷ / 2.01³⁷ | 17.9⁵˒³⁷ / 16.3³⁷ | 16.3³⁷ / 16.3³⁷ | 21.8⁵˒³⁷ / 19.8³⁷ |
| rust-seaorm | default | n/a⁵˒¹⁷ / 131¹⁷ | n/a⁵˒¹⁷ / 126¹⁷ | 131¹⁷ / 130¹⁷ | n/a⁵˒¹⁷ / 14¹⁷ | 14¹⁷ / 14¹⁷ | n/a⁵˒¹⁷ / 1.75¹⁷ | 1.73¹⁷ / 1.74¹⁷ | n/a⁵˒¹⁷ / 12.1¹⁷ | 12.1¹⁷ / 12.2¹⁷ | n/a⁵˒¹⁷ / 14¹⁷ |
| rust-seaorm | tuned | n/a⁵˒¹⁷ / 131¹⁷ | n/a⁵˒¹⁷ / 125¹⁷ | 131¹⁷ / 131¹⁷ | n/a⁵˒¹⁷ / 14¹⁷ | 14¹⁷ / 14¹⁷ | n/a⁵˒¹⁷ / 1.7¹⁷ | 1.71¹⁷ / 1.7¹⁷ | n/a⁵˒¹⁷ / 12.1¹⁷ | 12.1¹⁷ / 12.2¹⁷ | n/a⁵˒¹⁷ / 14.1¹⁷ |

⁵ **Percona converts JSON on every read.** Percona Server (like MySQL) stores JSON in a binary format and converts it to text on every read: about 13× the server CPU of the same bytes as LONGBLOB, and ~10% larger output. The slower send makes most clients spend more CPU per KB than reading the same documents from MariaDB, which stores JSON as text.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
¹⁷ **SeaORM and MySQL JSON columns.** SeaORM 2.0.4 cannot read a MySQL JSON column into a String (sqlx reports mismatched types); it only maps JSON to Json, which parses every value. The text-read doc cells are therefore n/a on Percona; on MariaDB JSON is LONGTEXT and works. t_blob is mapped as two entities (doc / doc_bin) so the default model can be loaded at all.  
³² **JdbcTemplate tuned streams every result.** Tuned sets setFetchSize(Integer.MIN_VALUE), which makes Connector/J stream every result row by row, small results included. On large documents this is cheaper than the buffered Connector/J cell: each value is dropped after use, so the GC has much less live data to handle. (Validation report: reports/validation.md.)  
³⁷ **Diesel uses the binary protocol.** Diesel reads through server-side prepared statements (binary protocol); the text-protocol drivers it is compared with do different work. (Validation report: reports/validation.md.)  
⁴⁰ **Java: 15 measured iterations.** Iterations take 7–60 ms here and background JIT-compiler and GC threads add 2–4× spikes to single iterations, so these cells use a minimum warm-up of 40 and the median of 15 measured iterations per process. (Validation report: reports/validation.md.)  
⁴¹ **Frameworks read with fetchAll().** Doctrine and Eloquent read the whole result with one fetchAll() inside PDO's C code; the driver runner calls fetch() from PHP once per row, which costs more when a result has many small values. A cheaper PDO API, not lower framework overhead. (Validation report: reports/validation.md.)  

### T6 — memory growth since connect, MB (Percona / MariaDB)

| stack | config | batch | multiparam | sqltext |
|---|---|---|---|---|
| py-sqlalchemy-core | default | 1.33 / 1.34 | 3.32 / 3.32 | n/a / n/a |
| py-sqlalchemy-core | tuned | 1.33 / 1.33 | 3.32 / 3.32 | n/a / n/a |
| py-sqlalchemy-orm | default | 4.31 / 4.3 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 1.85 / 1.86 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 2.42 / 2.42 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 2.42 / 2.42 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 48.4 / 47.9 | 44 / 50.1 | n/a / n/a |
| java-jdbctemplate | tuned | 54.2 / 52.9 | 54.8³¹ / 49.9³¹ | n/a / n/a |
| java-jooq | default | 54.5 / 53.6 | 58.6 / 54.6 | n/a / n/a |
| java-jooq | tuned | 55.9 / 59 | 54.2³¹ / 62.5³¹ | n/a / n/a |
| java-hibernate | default | 24.6 / 34.3 | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 9.14 / 24 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 5.45 / 5.44 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 5.25 / 5.46 | n/a / n/a | n/a / n/a |
| go-gorm | default | 5.45 / 5.43 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 5.05 / 4.9 | n/a / n/a | n/a / n/a |
| node-knex | default | 61.5 / 64.6 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 115 / 115 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 114 / 120 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 141 / 142 | n/a / n/a | n/a / n/a |
| node-typeorm | tuned | 118 / 118 | n/a / n/a | n/a / n/a |
| node-sequelize | default | 99.9 / 101 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 101 / 99.7 | n/a / n/a | n/a / n/a |
| node-prisma | default | 514 / 518 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 513 / 504 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 31 / 31.5 | n/a / n/a | n/a / n/a |
| dotnet-dapper | tuned | 31 / 31.1 | n/a / n/a | n/a / n/a |
| dotnet-efcore | default | 30.8 / 30.4 | n/a / n/a | n/a / n/a |
| dotnet-efcore | tuned | 46.3 / 42.1 | n/a / n/a | n/a / n/a |
| php-dbal | default | 0 / 0 | 1.01 / 1.01 | n/a / n/a |
| php-dbal | tuned | 0 / 0 | 1.01 / 1.01 | n/a / n/a |
| php-doctrine-orm | default | 3.67¹⁹ / 3.8¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| php-doctrine-orm | tuned | 3.67 / 3.8 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 3.77 / 3.77 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 3.77 / 3.77 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 13¹⁹ / 10.1¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| rb-sequel | tuned | 2.91 / 2.54 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 17.8¹⁹ / 18.3¹⁹ | n/a¹⁹ / n/a¹⁹ | n/a¹⁹ / n/a¹⁹ |
| rb-activerecord | tuned | 4.86 / 4.74 | n/a / n/a | n/a / n/a |
| rust-diesel | default | 2.18 / 2.18 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 2.18 / 2.18 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 1.15 / 1.09 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 1.15 / 1.09 | n/a / n/a | n/a / n/a |

¹⁹ **Per-row ORM inserts.** Default config inserts model objects one INSERT per row (1,000,000 statements, one transaction per 1,000 rows), the ORM's usual idiom; the tuned config uses the framework's bulk insert (one multi-row INSERT per 1,000 rows). Sequel Model.create also re-reads each row after INSERT.  
³¹ **Statement re-prepared on every call.** Connector/J's prepared-statement cache skips SQL longer than prepStmtCacheSqlLimit (256 characters by default); the 4,000-parameter INSERT is about 36 KB, so it is prepared on the server again on every call. Raising prepStmtCacheSqlLimit avoids it. (Validation report: reports/validation.md.)  
