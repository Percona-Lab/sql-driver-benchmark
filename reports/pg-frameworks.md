# PostgreSQL frameworks — client CPU and memory

> **AI-generated results.** This benchmark was designed, run and analyzed with an AI assistant (Claude). Results and findings have been spot-checked by a person, but not every number and explanation has been verified in detail, and some may be wrong. The code and raw data are published so you can verify anything here; please report problems as [issues](https://github.com/Percona-Lab/sql-driver-benchmark/issues).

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

## Key findings (PG 18)

- **Thin layers stay thin:** JdbcTemplate 1.1× and Hibernate 1.2× of pgjdbc
  per point select, go-sqlx 1.1×, Diesel 1.1×, Dapper 1.0×,
  Sequel 1.1×.
- **Python and Node.js ORMs cost the most per query:** Django 114 µs and SQLAlchemy ORM
  98.3 µs against psycopg 8.73 µs; Prisma 36.4
  and Sequelize 35.9 µs against node-postgres 9.51 µs; Eloquent
  50.4 µs against PDO_pgsql 4.5 µs.
- **Entities over 1M rows**, ns/row: Eloquent 4,728, Doctrine ORM
  3,975, SQLAlchemy ORM 3,352, Django
  2,111, Sequelize 1,937, Hibernate
  613, EF Core 1,046; drivers underneath:
  PDO_pgsql 78.6, psycopg 215, node-postgres
  239, pgjdbc 32.
- **Bulk insert through the ORM idiom:** Prisma `createMany` 34,069 µs, Hibernate `persist`
  5,425 µs, Dapper (one execute per row) 20,768 µs per 1,000 rows, against
  405, 119 and 544 µs for the
  driver's single 1,000-row INSERT.
- **Framework cheaper than its driver** — each case explained in [validation](validation.md#postgresql): the Java frameworks
  read `bytea` through prepared statements, which switch to binary transfer (0.3× of pgjdbc's
  plain-Statement read, which decodes hex); Diesel reads binary (libpq default: text); SQLAlchemy streams through a
  server-side cursor in chunks (0.4× of psycopg's single-row `stream()`); the PHP
  frameworks' tuned reads use PDO's `fetchAll` in C; Ruby `pluck`/`select_map` read whole columns in C; and Npgsql's
  CPU follows the server's timing (above), which makes its baseline unsteady.

## Framework tax tables

### Point select (parameterized) — µs/query, PG 18

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (param) | 64 | 29.2 | py-psycopg (param) 8.73 | 7.3× | 3.3× |
| py-sqlalchemy-orm (param) | 98.3 | 50.3 | py-psycopg (param) 8.73 | 11.3× | 5.8× |
| py-django-orm (param) | 114 | 113 | py-psycopg (param) 8.73 | 13.1× | 13.0× |
| java-jdbctemplate (param) | 4.69 | 4.71 | java-pgjdbc (param) 4.46 | 1.1× | 1.1× |
| java-jooq (param) | 6.93 | 6.36 | java-pgjdbc (param) 4.46 | 1.6× | 1.4× |
| java-hibernate (param) | 5.37 | 5.24 | java-pgjdbc (param) 4.46 | 1.2× | 1.2× |
| go-sqlx (param) | 7.27 | 7.28 | go-pgx-stdlib (param) 6.75 | 1.1× | 1.1× |
| go-gorm (param) | 10 | 10.4 | go-pgx-stdlib (param) 6.75 | 1.5× | 1.5× |
| node-knex (param) | 15.4 | – | node-pg (param) 9.51 | 1.6× | – |
| node-drizzle (param) | 23.5 | 10.1 | node-pg (param) 9.51 | 2.5× | 1.0× |
| node-sequelize (param) | 35.9 | 32.6 | node-pg (param) 9.51 | 3.8× | 3.3× |
| node-typeorm (param) | 19.1 | 15.4 | node-pg (param) 9.51 | 2.0× | 1.6× |
| node-prisma (param) | 36.4 | 35.6 | node-pg (param) 9.51 | 3.8× | 3.7× |
| dotnet-dapper (param) | 21 | 13.8 | dotnet-npgsql (param) 20.8 | 1.0× | 1.0× |
| dotnet-efcore (param) | 28.9 | 16 | dotnet-npgsql (param) 20.8 | 1.4× | 1.2× |
| php-dbal (param) | 7.38 | 5.67 | php-pdo-pgsql (param) 4.5 | 1.6× | 1.3× |
| php-doctrine-orm (param) | 14.1 | 14.6 | php-pdo-pgsql (param) 4.5 | 3.1× | 3.3× |
| php-eloquent (param) | 50.4 | 21.4 | php-pdo-pgsql (param) 4.5 | 11.2× | 4.8× |
| rb-sequel (param) | 6.3 | 6.36 | rb-pg (param) 5.63 | 1.1× | 1.2× |
| rb-activerecord (param) | 13.1 | 13 | rb-pg (param) 5.63 | 2.3× | 2.4× |
| rust-seaorm (param) | 17.7 | 17.7 | rust-sqlx (param) 10.1 | 1.8× | 1.7× |
| rust-diesel (param) | 4.72 | 4.64 | c-libpq (param) 4.26 | 1.1× | 1.1× |

### 1M rows, buffered — ns/row, PG 18

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (text-buffered) | 580 | 582 | py-psycopg (text-buffered) 215 | 2.7× | 2.7× |
| py-sqlalchemy-orm (text-buffered) | 3,352 | 2,180 | py-psycopg (text-buffered) 215 | 15.6× | 10.2× |
| py-django-orm (text-buffered) | 2,111 | 304 | py-psycopg (text-buffered) 215 | 9.8× | 1.4× |
| java-jdbctemplate (text-buffered) | 38.8 | 36.6 | java-pgjdbc (text-buffered) 32 | 1.2× | 1.1× |
| java-jooq (text-buffered) | 79.4 | 73 | java-pgjdbc (text-buffered) 32 | 2.5× | 2.3× |
| java-hibernate (text-buffered) | 613 | 194 | java-pgjdbc (text-buffered) 32 | 19.1× | 6.1× |
| go-sqlx (binary-buffered) | 249 | 251 | go-pgx-stdlib (–) – | – | – |
| go-gorm (binary-buffered) | 362 | 365 | go-pgx-stdlib (–) – | – | – |
| node-knex (text-buffered) | 236 | – | node-pg (text-buffered) 239 | 1.0× | – |
| node-drizzle (text-buffered) | 378 | 343 | node-pg (text-buffered) 239 | 1.6× | 1.2× |
| node-sequelize (text-buffered) | 1,937 | 474 | node-pg (text-buffered) 239 | 8.1× | 1.7× |
| node-typeorm (text-buffered) | 815 | 243 | node-pg (text-buffered) 239 | 3.4× | 0.9× |
| node-prisma (text-buffered) | 687 | 614 | node-pg (text-buffered) 239 | 2.9× | 2.2× |
| dotnet-dapper (binary-buffered) | 62.8 | 62.7 | dotnet-npgsql (–) – | – | – |
| dotnet-efcore (binary-buffered) | 1,046 | 231 | dotnet-npgsql (–) – | – | – |
| php-dbal (text-buffered) | 147 | 56.1 | php-pdo-pgsql (text-buffered) 78.6 | 1.9× | 0.8× |
| php-doctrine-orm (text-buffered) | 3,975 | 55.5 | php-pdo-pgsql (text-buffered) 78.6 | 50.5× | 0.8× |
| php-eloquent (text-buffered) | 4,728 | 203 | php-pdo-pgsql (text-buffered) 78.6 | 60.1× | 2.9× |
| rb-sequel (text-buffered) | 230 | 162 | rb-pg (text-buffered) 165 | 1.4× | 1.7× |
| rb-activerecord (text-buffered) | 456 | 74 | rb-pg (text-buffered) 165 | 2.8× | 0.8× |
| rust-seaorm (binary-buffered) | 271 | 218 | rust-sqlx (binary-buffered) 208 | 1.3× | 1.0× |
| rust-diesel (binary-buffered) | 60.9 | 32 | c-libpq (binary-buffered) 20.1 | 3.0× | 1.6× |

### 1M rows, streamed — ns/row, PG 18

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (text-streamed) | 335 | 332 | py-psycopg (text-streamed) 926 | 0.4× | 4.2× |
| py-sqlalchemy-orm (text-streamed) | 2,171 | 2,178 | py-psycopg (text-streamed) 926 | 2.3× | 27.8× |
| py-django-orm (text-streamed) | 1,756 | 145 | py-psycopg (text-streamed) 926 | 1.9× | 1.8× |
| java-jdbctemplate (text-streamed) | 36.4 | 36.8 | java-pgjdbc (text-streamed) 34.8 | 1.0× | 1.1× |
| java-jooq (text-streamed) | 72.8 | 73 | java-pgjdbc (text-streamed) 34.8 | 2.1× | 2.1× |
| java-hibernate (text-streamed) | 1,093 | 200 | java-pgjdbc (text-streamed) 34.8 | 31.4× | 5.7× |
| go-sqlx (binary-streamed) | 226 | 225 | go-pgx-stdlib (binary-streamed) 124 | 1.8× | 1.8× |
| go-gorm (binary-streamed) | 976 | 982 | go-pgx-stdlib (binary-streamed) 124 | 7.9× | 7.9× |
| node-knex (text-streamed) | 393 | – | node-pg (text-streamed) 336 | 1.2× | – |
| node-typeorm (text-streamed) | 433 | 420 | node-pg (text-streamed) 336 | 1.3× | 1.3× |
| dotnet-dapper (binary-streamed) | 62.4 | 62.5 | dotnet-npgsql (binary-streamed) 61.9 | 1.0× | 1.0× |
| dotnet-efcore (binary-streamed) | 961 | 95.7 | dotnet-npgsql (binary-streamed) 61.9 | 15.5× | 1.5× |
| php-doctrine-orm (text-streamed) | 4,097 | 55.6 | php-pdo-pgsql (text-streamed) 133 | 30.8× | 0.5× |
| php-eloquent (text-streamed) | 535 | 534 | php-pdo-pgsql (text-streamed) 133 | 4.0× | 4.7× |
| rb-sequel (text-streamed) | 238 | 130 | rb-pg (text-streamed) 195 | 1.2× | 0.7× |
| rb-activerecord (text-streamed) | 651 | 104 | rb-pg (text-streamed) 195 | 3.3× | 0.5× |
| rust-seaorm (binary-streamed) | 272 | 220 | rust-sqlx (binary-streamed) 198 | 1.4× | 1.1× |
| rust-diesel (binary-streamed) | 58.4 | 30.8 | c-libpq (binary-streamed) 61.1 | 1.0× | 1.8× |

### 10,000 × 100 mixed-type columns — ns/cell, PG 18

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (mix-text) | 92.9 | 92.3 | py-psycopg (mix-text) 91.8 | 1.0× | 1.0× |
| py-sqlalchemy-orm (mix-text) | 345 | 284 | py-psycopg (mix-text) 91.8 | 3.8× | 3.1× |
| py-django-orm (mix-text) | 277 | 109 | py-psycopg (mix-text) 91.8 | 3.0× | 1.2× |
| java-jdbctemplate (mix-text) | 66.4 | 89.2 | java-pgjdbc (mix-text) 63.4 | 1.0× | 1.4× |
| java-jooq (mix-text) | 86.2 | 87.2 | java-pgjdbc (mix-text) 63.4 | 1.4× | 1.4× |
| java-hibernate (mix-text) | 73.9 | 74 | java-pgjdbc (mix-text) 63.4 | 1.2× | 1.2× |
| go-sqlx (mix-binary) | 144 | 143 | go-pgx-stdlib (mix-binary) 75.9 | 1.9× | 1.9× |
| go-gorm (mix-binary) | 241 | 241 | go-pgx-stdlib (mix-binary) 75.9 | 3.2× | 3.2× |
| node-knex (mix-text) | 268 | – | node-pg (mix-text) 268 | 1.0× | – |
| node-drizzle (mix-text) | 239 | 240 | node-pg (mix-text) 268 | 0.9× | 1.0× |
| node-sequelize (mix-text) | 469 | 269 | node-pg (mix-text) 268 | 1.7× | 1.2× |
| node-typeorm (mix-text) | 389 | 415 | node-pg (mix-text) 268 | 1.5× | 1.8× |
| node-prisma (mix-text) | 526 | 513 | node-pg (mix-text) 268 | 2.0× | 2.2× |
| dotnet-dapper (mix-binary) | 97.5 | 44.6 | dotnet-npgsql (mix-binary) 71.5 | 1.4× | 0.6× |
| dotnet-efcore (mix-binary) | 135 | 135 | dotnet-npgsql (mix-binary) 71.5 | 1.9× | 1.9× |
| php-dbal (mix-text) | 139 | 119 | php-pdo-pgsql (mix-text) 63.8 | 2.2× | 2.2× |
| php-doctrine-orm (mix-text) | 659 | 452 | php-pdo-pgsql (mix-text) 63.8 | 10.3× | 8.3× |
| php-eloquent (mix-text) | 810 | 140 | php-pdo-pgsql (mix-text) 63.8 | 12.7× | 2.6× |
| rb-sequel (mix-text) | 1,729 | 1,623 | rb-pg (mix-text) 113 | 15.3× | 18.8× |
| rb-activerecord (mix-text) | 805 | 474 | rb-pg (mix-text) 113 | 7.1× | 5.5× |
| rust-seaorm (mix-binary) | 81.4 | 81.3 | rust-sqlx (mix-binary) 73 | 1.1× | 1.1× |
| rust-diesel (mix-binary) | 67.4 | 67.1 | c-libpq (mix-binary) 25.3 | 2.7× | 2.7× |

### 1,000 × 10 KB bytea — ns/KB, PG 18

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (10k-doc_bin) | 1,918 | 1,918 | py-psycopg (10k-doc_bin) 1,904 | 1.0× | 1.0× |
| py-sqlalchemy-orm (10k-doc_bin) | 2,530 | 1,946 | py-psycopg (10k-doc_bin) 1,904 | 1.3× | 1.0× |
| py-django-orm (10k-doc_bin) | 2,060 | 1,917 | py-psycopg (10k-doc_bin) 1,904 | 1.1× | 1.0× |
| java-jdbctemplate (10k-doc_bin) | 394 | 389 | java-pgjdbc (10k-doc_bin) 1,444 | 0.3× | 0.3× |
| java-jooq (10k-doc_bin) | 427 | 427 | java-pgjdbc (10k-doc_bin) 1,444 | 0.3× | 0.3× |
| java-hibernate (10k-doc_bin) | 411 | 411 | java-pgjdbc (10k-doc_bin) 1,444 | 0.3× | 0.3× |
| go-sqlx (10k-doc_bin) | 716 | 716 | go-pgx-stdlib (10k-doc_bin) 681 | 1.1× | 1.1× |
| go-gorm (10k-doc_bin) | 736 | 734 | go-pgx-stdlib (10k-doc_bin) 681 | 1.1× | 1.1× |
| node-knex (10k-doc_bin) | 1,861 | – | node-pg (10k-doc_bin) 1,756 | 1.1× | – |
| node-drizzle (10k-doc_bin) | 1,905 | 1,882 | node-pg (10k-doc_bin) 1,756 | 1.1× | 1.1× |
| node-sequelize (10k-doc_bin) | 2,102 | 2,001 | node-pg (10k-doc_bin) 1,756 | 1.2× | 1.1× |
| node-typeorm (10k-doc_bin) | 1,920 | 1,899 | node-pg (10k-doc_bin) 1,756 | 1.1× | 1.1× |
| node-prisma (10k-doc_bin) | 2,711 | 2,672 | node-pg (10k-doc_bin) 1,756 | 1.5× | 1.5× |
| dotnet-dapper (10k-doc_bin) | 1,475 | 1,458 | dotnet-npgsql (10k-doc_bin) 1,409 | 1.0× | 1.0× |
| dotnet-efcore (10k-doc_bin) | 1,523 | 1,509 | dotnet-npgsql (10k-doc_bin) 1,409 | 1.1× | 1.1× |
| php-dbal (10k-doc_bin) | 2,263 | 2,257 | php-pdo-pgsql (10k-doc_bin) 2,411 | 0.9× | 0.9× |
| php-doctrine-orm (10k-doc_bin) | 2,278 | 2,288 | php-pdo-pgsql (10k-doc_bin) 2,411 | 0.9× | 0.9× |
| php-eloquent (10k-doc_bin) | 2,300 | 2,304 | php-pdo-pgsql (10k-doc_bin) 2,411 | 1.0× | 1.0× |
| rb-sequel (10k-doc_bin) | 2,497 | 2,252 | rb-pg (10k-doc_bin) 2,158 | 1.2× | 1.0× |
| rb-activerecord (10k-doc_bin) | 2,682 | 2,301 | rb-pg (10k-doc_bin) 2,158 | 1.2× | 1.1× |
| rust-seaorm (10k-doc_bin) | 392 | 422 | rust-sqlx (10k-doc_bin) 394 | 1.0× | 1.1× |
| rust-diesel (10k-doc_bin) | 915 | 536 | c-libpq (10k-doc_bin) 1,954 | 0.5× | 1.3× |

### Bulk insert, 1M rows — µs/1,000 rows, PG 18

| framework | default | tuned | driver baseline (variant) | default ÷ driver | tuned ÷ driver |
|---|---:|---:|---|---:|---:|
| py-sqlalchemy-core (batch) | 6,853 | 6,820 | py-psycopg (multiparam) 4,224 | 1.6× | 1.6× |
| py-sqlalchemy-orm (batch) | 19,070 | 8,146 | py-psycopg (multiparam) 4,224 | 4.5× | 1.9× |
| py-django-orm (batch) | 6,678 | 6,666 | py-psycopg (multiparam) 4,224 | 1.6× | 1.6× |
| java-jdbctemplate (batch) | 248 | 174 | java-pgjdbc (multiparam) 119 | 2.1× | 1.5× |
| java-jooq (batch) | 541 | 456 | java-pgjdbc (multiparam) 119 | 4.5× | 3.9× |
| java-hibernate (batch) | 5,425 | 375 | java-pgjdbc (multiparam) 119 | 45.5× | 3.2× |
| go-sqlx (batch) | 838 | 841 | go-pgx-stdlib (multiparam) 517 | 1.6× | 1.6× |
| go-gorm (batch) | 1,255 | 1,199 | go-pgx-stdlib (multiparam) 517 | 2.4× | 2.3× |
| node-knex (batch) | 851 | – | node-pg (multiparam) 405 | 2.1× | – |
| node-drizzle (batch) | 13,017 | 12,747 | node-pg (multiparam) 405 | 32.1× | 31.1× |
| node-sequelize (batch) | 3,752 | 608 | node-pg (multiparam) 405 | 9.3× | 1.5× |
| node-typeorm (batch) | 9,005 | 4,434 | node-pg (multiparam) 405 | 22.2× | 10.8× |
| node-prisma (batch) | 34,069 | 34,068 | node-pg (multiparam) 405 | 84.0× | 83.2× |
| dotnet-dapper (batch) | 20,768 | 13,443 | dotnet-npgsql (multiparam) 544 | 38.1× | 44.7× |
| dotnet-efcore (batch) | 5,407 | 4,964 | dotnet-npgsql (multiparam) 544 | 9.9× | 16.5× |
| php-dbal (batch) | 6,694 | 6,676 | php-pdo-pgsql (multiparam) 383 | 17.5× | 17.5× |
| php-doctrine-orm (batch) | 11,423 | 11,356 | php-pdo-pgsql (multiparam) 383 | 29.9× | 29.7× |
| php-eloquent (batch) | 1,726 | 1,717 | php-pdo-pgsql (multiparam) 383 | 4.5× | 4.5× |
| rb-sequel (batch) | 14,674 | 1,746 | rb-pg (multiparam) 742 | 19.8× | 2.4× |
| rb-activerecord (batch) | 27,917 | 5,623 | rb-pg (multiparam) 742 | 37.6× | 7.6× |
| rust-seaorm (batch) | 614 | 627 | rust-sqlx (multiparam) 146 | 4.2× | 4.3× |
| rust-diesel (batch) | 429 | 422 | c-libpq (multiparam) 93 | 4.6× | 4.5× |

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

## Tables


### T1 — client CPU, µs/connect (PG 18 / PG 19)

| stack | config | tcp | tls | tls-verify | socket | tls-direct | tcp@trust |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 2,191⁴²˒⁴³˒⁴⁴ / 2,204⁴²˒⁴³˒⁴⁴ | 2,903⁴²˒⁴³ / 2,905⁴²˒⁴³ | 3,041⁴²˒⁴³ / 3,038⁴²˒⁴³ | 2,127⁴²˒⁴³˒⁴⁴ / 2,109⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| py-sqlalchemy-core | tuned | 2,188⁴²˒⁴³˒⁴⁴ / 2,187⁴²˒⁴³˒⁴⁴ | 2,905⁴²˒⁴³ / 2,903⁴²˒⁴³ | 3,081⁴²˒⁴³ / 3,079⁴²˒⁴³ | 2,106⁴²˒⁴³˒⁴⁴ / 2,108⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| py-sqlalchemy-orm | default | 2,233⁴²˒⁴³˒⁴⁴ / 2,239⁴²˒⁴³˒⁴⁴ | 2,951⁴²˒⁴³ / 2,954⁴²˒⁴³ | 3,074⁴²˒⁴³ / 3,068⁴²˒⁴³ | 2,138⁴²˒⁴³˒⁴⁴ / 2,139⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| py-sqlalchemy-orm | tuned | 2,232⁴²˒⁴³˒⁴⁴ / 2,228⁴²˒⁴³˒⁴⁴ | 2,953⁴²˒⁴³ / 2,952⁴²˒⁴³ | 3,079⁴²˒⁴³ / 3,083⁴²˒⁴³ | 2,145⁴²˒⁴³˒⁴⁴ / 2,148⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| py-django-orm | default | 2,234⁴²˒⁴³˒⁴⁴ / 2,234⁴²˒⁴³˒⁴⁴ | 2,960⁴²˒⁴³ / 2,960⁴²˒⁴³ | 3,085⁴²˒⁴³ / 3,086⁴²˒⁴³ | 2,143⁴²˒⁴³˒⁴⁴ / 2,141⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| py-django-orm | tuned | 2,234⁴²˒⁴³˒⁴⁴ / 2,235⁴²˒⁴³˒⁴⁴ | 2,971⁴²˒⁴³ / 2,954⁴²˒⁴³ | 3,087⁴²˒⁴³ / 3,096⁴²˒⁴³ | 2,145⁴²˒⁴³˒⁴⁴ / 2,142⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| java-hibernate | default | 950¹⁵˒⁴²˒⁴⁴ / 907⁴²˒⁴⁴ | 2,042⁴² / 2,074⁴² | 2,193⁴² / 2,169⁴² | n/a⁴²˒⁴⁴ / n/a⁴²˒⁴⁴ | n/a⁴² / n/a⁴² | n/a⁴⁴ / n/a⁴⁴ |
| java-hibernate | tuned | 901¹⁵˒⁴²˒⁴⁴ / 897¹⁵˒⁴²˒⁴⁴ | 2,062⁴² / 2,035⁴² | 2,234⁴² / 2,173⁴² | n/a⁴²˒⁴⁴ / n/a⁴²˒⁴⁴ | n/a⁴² / n/a⁴² | n/a⁴⁴ / n/a⁴⁴ |
| rb-sequel | default | 2,292⁴²˒⁴³˒⁴⁴ / 2,289⁴²˒⁴³˒⁴⁴ | 3,011⁴²˒⁴³ / 3,011⁴²˒⁴³ | 3,131⁴²˒⁴³ / 3,130⁴²˒⁴³ | 2,206⁴²˒⁴³˒⁴⁴ / 2,216⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| rb-sequel | tuned | 2,290⁴²˒⁴³˒⁴⁴ / 2,298⁴²˒⁴³˒⁴⁴ | 3,007⁴²˒⁴³ / 3,010⁴²˒⁴³ | 3,132⁴²˒⁴³ / 3,135⁴²˒⁴³ | 2,203⁴²˒⁴³˒⁴⁴ / 2,206⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| rb-activerecord | default | 2,653⁴²˒⁴³˒⁴⁴ / 2,652⁴²˒⁴³˒⁴⁴ | 3,376⁴²˒⁴³ / 3,377⁴²˒⁴³ | 3,507⁴²˒⁴³ / 3,510⁴²˒⁴³ | 2,512⁴²˒⁴³˒⁴⁴ / 2,515⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| rb-activerecord | tuned | 2,643⁴²˒⁴³˒⁴⁴ / 2,646⁴²˒⁴³˒⁴⁴ | 3,374⁴²˒⁴³ / 3,374⁴²˒⁴³ | 3,510⁴²˒⁴³ / 3,508⁴²˒⁴³ | 2,516⁴²˒⁴³˒⁴⁴ / 2,518⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| rust-diesel | default | 2,081⁴²˒⁴³˒⁴⁴ / 2,097⁴²˒⁴³˒⁴⁴ | 2,662⁴²˒⁴³ / 2,708⁴²˒⁴³ | 2,790⁴²˒⁴³ / 2,825⁴²˒⁴³ | 2,029⁴²˒⁴³˒⁴⁴ / 2,039⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| rust-diesel | tuned | 2,073⁴²˒⁴³˒⁴⁴ / 2,087⁴²˒⁴³˒⁴⁴ | 2,667⁴²˒⁴³ / 2,713⁴²˒⁴³ | 2,790⁴²˒⁴³ / 2,828⁴²˒⁴³ | 2,030⁴²˒⁴³˒⁴⁴ / 2,047⁴²˒⁴³˒⁴⁴ | n/a⁴²˒⁴³ / n/a⁴²˒⁴³ | n/a⁴⁴ / n/a⁴⁴ |
| rust-seaorm | default | 779⁴²˒⁴⁴ / 780⁴²˒⁴⁴ | 1,210⁴² / 1,210⁴² | 1,277⁴² / 1,282⁴² | 767⁴²˒⁴⁴ / 768⁴²˒⁴⁴ | n/a⁴² / n/a⁴² | n/a⁴⁴ / n/a⁴⁴ |
| rust-seaorm | tuned | 780⁴²˒⁴⁴ / 780⁴²˒⁴⁴ | 1,209⁴² / 1,214⁴² | 1,279⁴² / 1,283⁴² | 766⁴²˒⁴⁴ / 768⁴²˒⁴⁴ | n/a⁴² / n/a⁴² | n/a⁴⁴ / n/a⁴⁴ |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
⁴² **SCRAM login on the client.** PostgreSQL's default SCRAM-SHA-256 login makes the client derive its key with 4,096 PBKDF2 (HMAC-SHA-256) rounds on every connect; the server stores derived keys and does not repeat it. Compare the tcp@trust variant (trust authentication) for the cost of the connect itself.  
⁴³ **libpq re-initializes HMAC in every PBKDF2 round.** libpq calls pg_hmac_init in each of the 4,096 rounds, and OpenSSL 3 looks up the SHA-256 implementation by name each time (EVP_MD_fetch): 77% of a libpq connect, of which only about 20% is SHA-256 itself. Drivers that keep the HMAC state (pgx, lib/pq, sqlx, pg8000) need about a third. (Validation report: reports/validation.md.)  
⁴⁴ **A server process per connection.** Each PostgreSQL connection forks a backend process: about 1.4 ms of server CPU per connect, with any authentication method.  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T2 — client CPU, µs/query (PG 18 / PG 19)

| stack | config | param | prepared | literal |
|---|---|---|---|---|
| py-sqlalchemy-core | default | 64 / 63.4 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 29.2 / 29.2 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 98.3 / 96.8 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 50.3 / 50.4 | n/a / n/a | n/a / n/a |
| py-django-orm | default | 114 / 114 | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 113 / 113 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 4.69 / 4.69 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 4.71 / 4.67 | n/a / n/a | n/a / n/a |
| java-jooq | default | 6.93 / 6.9 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 6.36 / 6.4 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 5.37 / 5.36 | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 5.24 / 5.24 | n/a / n/a | n/a / n/a |
| go-sqlx | default | 7.27 / 7.24 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 7.28 / 7.24 | n/a / n/a | n/a / n/a |
| go-gorm | default | 10 / 10 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 10.4 / 10.3 | n/a / n/a | n/a / n/a |
| node-knex | default | 15.4 / 15.2 | n/a / n/a | n/a / n/a |
| node-drizzle | default | 23.5 / 23.6 | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 10.1 / 10.1 | n/a / n/a | n/a / n/a |
| node-typeorm | default | 19.1⁵⁰ / 18.9⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-typeorm | tuned | 15.4⁵⁰ / 15.5⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-sequelize | default | 35.9 / 36.3 | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 32.6 / 32.1 | n/a / n/a | n/a / n/a |
| node-prisma | default | 36.4 / 36.2 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 35.6 / 36 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 21⁴⁵ / 20.9⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 13.8⁴⁵ / 14.2⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 28.9⁴⁵ / 29.4⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 16⁴⁵ / 16⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 7.38 / 7.44 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 5.67 / 5.74 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 14.1 / 14 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 14.6 / 14.5 | n/a / n/a | n/a / n/a |
| php-eloquent | default | 50.4 / 50.8 | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 21.4 / 21.5 | n/a / n/a | n/a / n/a |
| rb-sequel | default | 6.3 / 6.33 | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 6.36 / 6.31 | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 13.1 / 13.1 | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 13 / 13.1 | n/a / n/a | n/a / n/a |
| rust-diesel | default | 4.72 / 4.73 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 4.64 / 4.68 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 17.7 / 17.8 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 17.7 / 17.7 | n/a / n/a | n/a / n/a |

⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T3 — client CPU, ns/row (PG 18 / PG 19)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | n/a / n/a | n/a⁵² / n/a⁵² | 580 / 582 | 583 / 585 | 335⁵² / 336⁵² | 333⁵² / 338⁵² |
| py-sqlalchemy-core | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 582 / 579 | 583 / 586 | 332⁵² / 332⁵² | 334⁵² / 338⁵² |
| py-sqlalchemy-orm | default | n/a / n/a | n/a⁵² / n/a⁵² | 3,352 / 3,347 | 3,352 / 3,346 | 2,171⁵² / 2,176⁵² | 2,178⁵² / 2,177⁵² |
| py-sqlalchemy-orm | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 2,180 / 2,167 | 2,194 / 2,190 | 2,178⁵² / 2,190⁵² | 2,181⁵² / 2,167⁵² |
| py-django-orm | default | n/a / n/a | n/a⁵² / n/a⁵² | 2,111 / 2,114 | 2,117 / 2,112 | 1,756⁵² / 1,771⁵² | 1,766⁵² / 1,771⁵² |
| py-django-orm | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 304 / 305 | 307 / 311 | 145⁵² / 144⁵² | 148⁵² / 148⁵² |
| java-jdbctemplate | default | n/a / n/a | n/a / n/a | 38.8 / 37.2 | 41¹⁶ / 41.1¹⁶ | 36.4 / 36.3 | 43.3 / 43.5 |
| java-jdbctemplate | tuned | n/a / n/a | n/a / n/a | 36.6 / 36.6 | 42.4 / 43.2 | 36.8 / 36 | 43.4 / 43.3 |
| java-jooq | default | n/a / n/a | n/a / n/a | 79.4¹⁶ / 80¹⁶ | 84.4¹⁶ / 84¹⁶ | 72.8 / 72.7 | 78.3¹⁵ / 78.3 |
| java-jooq | tuned | n/a / n/a | n/a / n/a | 73 / 72.9 | 78.2 / 78.2 | 73 / 74 | 78 / 77.5 |
| java-hibernate | default | n/a / n/a | n/a / n/a | 613¹⁵˒¹⁶ / 471¹⁵˒¹⁶ | 862¹⁵˒¹⁶ / 876¹⁵˒¹⁶ | 1,093¹⁵˒¹⁶ / 1,101¹⁵˒¹⁶ | 1,457¹⁵˒¹⁶ / 1,373¹⁵˒¹⁶ |
| java-hibernate | tuned | n/a / n/a | n/a / n/a | 194 / 204 | 208 / 208 | 200 / 194 | 205 / 206 |
| go-sqlx | default | 249 / 248 | 226 / 225 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 251 / 248 | 225 / 222 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | default | 362 / 365 | 976 / 978 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 365 / 362 | 982 / 981 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-knex | default | n/a / n/a | n/a / n/a | 236¹⁶ / 247¹⁵˒¹⁶ | 239¹⁵˒¹⁶ / 253¹⁶ | 393 / 410 | 461 / 449 |
| node-drizzle | default | n/a / n/a | n/a / n/a | 378¹⁵˒¹⁶ / 374¹⁵˒¹⁶ | 385¹⁵˒¹⁶ / 364¹⁶ | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | n/a / n/a | n/a / n/a | 343¹⁵˒¹⁶ / 390¹⁵˒¹⁶ | 380¹⁶ / 358¹⁶ | n/a / n/a | n/a / n/a |
| node-typeorm | default | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 815¹⁶˒⁵⁰ / 808¹⁶˒⁵⁰ | 820¹⁵˒¹⁶˒⁵⁰ / 828¹⁶˒⁵⁰ | 433⁵⁰ / 429⁵⁰ | 466⁵⁰ / 467⁵⁰ |
| node-typeorm | tuned | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 243¹⁶˒⁵⁰ / 237¹⁶˒⁵⁰ | 253¹⁶˒⁵⁰ / 256¹⁶˒⁵⁰ | 420⁵⁰ / 417⁵⁰ | 464⁵⁰ / 459⁵⁰ |
| node-sequelize | default | n/a / n/a | n/a / n/a | 1,937¹⁶ / 1,959¹⁶ | 1,922¹⁶ / 1,942¹⁶ | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | n/a / n/a | n/a / n/a | 474¹⁶ / 488¹⁶ | 517¹⁵˒¹⁶ / 502¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | default | n/a / n/a | n/a / n/a | 687 / 689 | 685 / 682 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | n/a / n/a | n/a / n/a | 614 / 623¹⁶ | 615 / 636 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 62.8¹⁶˒⁴⁵ / 62.1⁴⁵ | 62.4⁴⁵ / 61.3¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 62.7⁴⁵ / 61.2¹⁵˒⁴⁵ | 62.5⁴⁵ / 60.8⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 1,046¹⁶˒⁴⁵ / 1,048¹⁶˒⁴⁵ | 961⁴⁵ / 965¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 231¹⁶˒⁴⁵ / 234¹⁶˒⁴⁵ | 95.7⁴⁵ / 97⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | n/a / n/a | n/a / n/a | 147 / 150 | 147 / 151 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 56.1⁵³ / 55.9⁵³ | 58.1⁵³ / 57.9⁵³ | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ |
| php-doctrine-orm | default | n/a / n/a | n/a / n/a | 3,975 / 3,915 | 3,993 / 3,943 | 4,097 / 4,057 | 4,110 / 4,053 |
| php-doctrine-orm | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 55.5⁵³ / 55.5⁵³ | 57.9⁵³ / 57.8⁵³ | 55.6⁵³ / 55.4⁵³ | 57.6⁵³ / 57.3⁵³ |
| php-eloquent | default | n/a / n/a | n/a / n/a | 4,728 / 4,801 | 4,727 / 4,752 | 535 / 538 | 539 / 539 |
| php-eloquent | tuned | n/a / n/a | n/a / n/a | 203 / 202 | 206 / 205 | 534 / 534 | 538 / 538 |
| rb-sequel | default | n/a / n/a | n/a / n/a | 230 / 230 | 239¹⁵ / 236 | 238 / 240 | 244 / 246 |
| rb-sequel | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 162⁵³ / 158⁵³ | 166⁵³ / 165⁵³ | 130⁵³ / 132⁵³ | 136⁵³ / 141⁵³ |
| rb-activerecord | default | n/a / n/a | n/a / n/a | 456¹⁶ / 459¹⁶ | 461¹⁶ / 461¹⁶ | 651 / 645 | 653 / 652 |
| rb-activerecord | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 74¹⁶˒⁵³ / 74.4¹⁶˒⁵³ | 76.5¹⁶˒⁵³ / 76.9¹⁶˒⁵³ | 104⁵³ / 105⁵³ | 112⁵³ / 111⁵³ |
| rust-diesel | default | 60.9 / 61.1 | 58.4 / 57.6 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 32 / 31.8 | 30.8 / 30.7 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 271 / 271 | 272 / 335¹⁵ | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 218 / 219 | 220 / 219 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
⁵² **Frameworks stream in chunks.** SQLAlchemy and Django stream through a server-side cursor read in chunks (fetchmany); psycopg's own stream() reads one row per libpq result by default (its tuned cell uses size=1000). A cheaper driver API, not lower framework overhead. (Validation report: reports/validation.md.)  
⁵³ **Whole results read in C.** The tuned framework APIs read whole columns inside the driver's C code (PDO fetchAll; pg gem column values for pluck/select_map), while the driver runners fetch row by row from PHP or Ruby. (Validation report: reports/validation.md.)  

### T4 — client CPU, ns/cell (PG 18 / PG 19)

| stack | config | int-binary | mix-binary | int-text | mix-text |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | n/a / n/a | n/a / n/a | 68.8 / 68.9 | 92.9 / 92 |
| py-sqlalchemy-core | tuned | n/a / n/a | n/a / n/a | 69.3 / 69.4 | 92.3 / 91.8 |
| py-sqlalchemy-orm | default | n/a / n/a | n/a / n/a | 275 / 274 | 345 / 346 |
| py-sqlalchemy-orm | tuned | n/a / n/a | n/a / n/a | 252 / 253 | 284 / 284 |
| py-django-orm | default | n/a / n/a | n/a / n/a | 194 / 195 | 277 / 278 |
| py-django-orm | tuned | n/a / n/a | n/a / n/a | 74.7 / 74.2 | 109 / 108 |
| java-jdbctemplate | default | n/a / n/a | n/a / n/a | 54.6¹⁶ / 53.2¹⁶ | 66.4¹⁶ / 66.4¹⁶ |
| java-jdbctemplate | tuned | n/a / n/a | n/a / n/a | 63.7 / 63.6 | 89.2¹⁵˒¹⁶ / 81.2¹⁵˒¹⁶ |
| java-jooq | default | n/a / n/a | n/a / n/a | 90.9 / 91.8 | 86.2¹⁶ / 85¹⁶ |
| java-jooq | tuned | n/a / n/a | n/a / n/a | 90.6 / 92.4 | 87.2¹⁶ / 84.8¹⁶ |
| java-hibernate | default | n/a / n/a | n/a / n/a | 39¹⁵ / 39.1 | 73.9 / 75 |
| java-hibernate | tuned | n/a / n/a | n/a / n/a | 39¹⁵ / 39.2¹⁵ | 74 / 72.8 |
| go-sqlx | default | 93.9 / 94.4 | 144 / 145 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 93.6 / 94.1 | 143 / 144 | n/a / n/a | n/a / n/a |
| go-gorm | default | 152 / 151 | 241 / 240 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 153 / 152 | 241 / 240 | n/a / n/a | n/a / n/a |
| node-knex | default | n/a / n/a | n/a / n/a | 112 / 112 | 268¹⁶ / 267¹⁶ |
| node-drizzle | default | n/a / n/a | n/a / n/a | 143¹⁶ / 141¹⁶ | 239¹⁶ / 241 |
| node-drizzle | tuned | n/a / n/a | n/a / n/a | 141¹⁶ / 142¹⁶ | 240 / 237 |
| node-typeorm | default | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 205⁵⁰ / 205⁵⁰ | 389¹⁶˒⁵⁰ / 385¹⁶˒⁵⁰ |
| node-typeorm | tuned | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 239¹⁶˒⁵⁰ / 238⁵⁰ | 415⁵⁰ / 410¹⁶˒⁵⁰ |
| node-sequelize | default | n/a / n/a | n/a / n/a | 339 / 337 | 469 / 468 |
| node-sequelize | tuned | n/a / n/a | n/a / n/a | 153¹⁶ / 152¹⁶ | 269¹⁶ / 268¹⁶ |
| node-prisma | default | n/a / n/a | n/a / n/a | 237 / 238 | 526¹⁶ / 527¹⁶ |
| node-prisma | tuned | n/a / n/a | n/a / n/a | 237 / 231 | 513¹⁶ / 516¹⁶ |
| dotnet-dapper | default | 38.9¹⁵˒¹⁶˒⁴⁵ / 41.7¹⁵˒¹⁶˒⁴⁵ | 97.5¹⁶˒⁴⁵ / 97.8¹⁵˒¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 32.5¹⁵˒⁴⁵ / 32.4¹⁵˒⁴⁵ | 44.6¹⁵˒¹⁶˒⁴⁵ / 44.2¹⁵˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 67.7¹⁵˒¹⁶˒⁴⁵ / 67.6¹⁶˒⁴⁵ | 135¹⁶˒⁴⁵ / 136¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 39¹⁵˒¹⁶˒⁴⁵ / 37.7¹⁵˒¹⁶˒⁴⁵ | 135¹⁵˒¹⁶˒⁴⁵ / 101¹⁵˒¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | n/a / n/a | n/a / n/a | 81.9 / 82.1 | 139 / 138 |
| php-dbal | tuned | n/a / n/a | n/a / n/a | 68.4 / 68.6 | 119 / 115 |
| php-doctrine-orm | default | n/a / n/a | n/a / n/a | 341 / 339 | 659 / 652 |
| php-doctrine-orm | tuned | n/a / n/a | n/a / n/a | 173 / 171 | 452 / 452 |
| php-eloquent | default | n/a / n/a | n/a / n/a | 729 / 736 | 810 / 815 |
| php-eloquent | tuned | n/a / n/a | n/a / n/a | 86.7 / 87.1 | 140 / 142 |
| rb-sequel | default | n/a / n/a | n/a / n/a | 257¹⁶ / 257¹⁶ | 1,729 / 1,719 |
| rb-sequel | tuned | n/a / n/a | n/a / n/a | 154¹⁶ / 152¹⁶ | 1,623 / 1,628 |
| rb-activerecord | default | n/a / n/a | n/a / n/a | 302 / 301 | 805¹⁶ / 756¹⁶ |
| rb-activerecord | tuned | n/a / n/a | n/a / n/a | 78.4 / 78.6 | 474¹⁵˒¹⁶ / 476¹⁶ |
| rust-diesel | default | 36.9 / 36.5 | 67.4 / 67 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 37 / 36.5 | 67.1 / 67.1 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 43.8 / 43.5 | 81.4 / 81.9 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 43.7 / 43.6 | 81.3 / 82.1 | n/a / n/a | n/a / n/a |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T5 — client CPU, ns/KB (PG 18 / PG 19)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 367 / 367 | 529 / 530 | 1,474 / 1,474⁵⁴ | 686 / 690 | 1,918 / 1,932⁵⁴ | 1,331 / 1,324 | 2,556 / 2,395⁵⁴ | 578 / 588 | 1,628 / 1,621⁵⁴ | 4,221 / 4,247 |
| py-sqlalchemy-core | tuned | 367 / 368 | 530 / 531 | 1,473 / 1,474⁵⁴ | 685 / 690 | 1,918 / 1,926⁵⁴ | 1,332 / 1,326 | 2,552 / 2,394⁵⁴ | 579 / 590 | 1,628 / 1,620⁵⁴ | 4,201 / 4,214 |
| py-sqlalchemy-orm | default | 1,652 / 1,639 | 2,240 / 2,231 | 1,743 / 1,730⁵⁴ | 2,297 / 2,288 | 2,530 / 2,517⁵⁴ | 4,217 / 4,214 | 4,527 / 4,521⁵⁴ | 2,043 / 2,053 | 2,163 / 2,151⁵⁴ | 5,828 / 5,830 |
| py-sqlalchemy-orm | tuned | 442 / 430 | 608 / 599 | 1,438 / 1,434⁵⁴ | 648 / 649 | 1,946 / 1,939⁵⁴ | 1,334 / 1,335 | 2,559 / 2,408⁵⁴ | 578 / 578 | 1,625 / 1,616⁵⁴ | 4,188 / 4,198 |
| py-django-orm | default | 454 / 450 | 642 / 651 | 1,464 / 1,468⁵⁴ | 848 / 846 | 2,060 / 2,061⁵⁴ | 2,775 / 2,763 | 4,179 / 4,017⁵⁴ | 661 / 655 | 1,819 / 1,805⁵⁴ | 4,447 / 4,466 |
| py-django-orm | tuned | 439 / 440 | 606 / 621 | 1,519 / 1,519⁵⁴ | 676 / 675 | 1,917 / 1,914⁵⁴ | 999 / 1,002 | 2,233 / 2,080⁵⁴ | 452 / 449 | 1,587 / 1,574⁵⁴ | 4,246 / 4,285 |
| java-jdbctemplate | default | 507¹⁶ / 510¹⁵˒¹⁶ | 802¹⁶ / 709¹⁵˒¹⁶ | 141⁴⁷ / 141⁴⁷˒⁵⁴ | 424 / 427 | 394¹⁶˒⁴⁷ / 389¹⁶˒⁴⁷˒⁵⁴ | 495¹⁶ / 494¹⁶ | 405¹⁶˒⁴⁷ / 413¹⁶˒⁴⁷˒⁵⁴ | 294¹⁶ / 294 | 242¹⁶˒⁴⁷ / 238¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jdbctemplate | tuned | 434¹⁵˒¹⁶ / 510 | 751¹⁵˒¹⁶ / 769¹⁵˒¹⁶ | 141⁴⁷ / 142⁴⁷˒⁵⁴ | 425¹⁶ / 422 | 389¹⁶˒⁴⁷ / 389¹⁶˒⁴⁷˒⁵⁴ | 490¹⁶ / 491¹⁶ | 398¹⁶˒⁴⁷ / 410¹⁶˒⁴⁷˒⁵⁴ | 294¹⁶ / 295¹⁶ | 242¹⁶˒⁴⁷ / 239¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jooq | default | 424¹⁵˒¹⁶ / 383¹⁵˒¹⁶ | 832¹⁵˒¹⁶ / 843¹⁵˒¹⁶ | 151⁴⁷ / 152⁴⁷˒⁵⁴ | 455¹⁶ / 460¹⁶ | 427¹⁶˒⁴⁷ / 436¹⁶˒⁴⁷˒⁵⁴ | 659¹⁶ / 710¹⁶ | 670¹⁶˒⁴⁷ / 599¹⁶˒⁴⁷˒⁵⁴ | 329¹⁶ / 330¹⁶ | 277¹⁶˒⁴⁷ / 273¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jooq | tuned | 386¹⁵˒¹⁶ / 437¹⁵˒¹⁶ | 773¹⁵˒¹⁶ / 768¹⁵˒¹⁶ | 152⁴⁷ / 152⁴⁷˒⁵⁴ | 457¹⁶ / 456¹⁶ | 427¹⁶˒⁴⁷ / 433¹⁶˒⁴⁷˒⁵⁴ | 702¹⁵˒¹⁶ / 692¹⁵˒¹⁶ | 612¹⁶˒⁴⁷ / 619¹⁶˒⁴⁷˒⁵⁴ | 332¹⁶ / 330¹⁶ | 283¹⁶˒⁴⁷ / 272¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-hibernate | default | 462¹⁵˒¹⁶ / 484¹⁵˒¹⁶ | 693¹⁶ / 627¹⁵˒¹⁶ | 146⁴⁷ / 146⁴⁷˒⁵⁴ | 435¹⁶ / 440¹⁶ | 411¹⁶˒⁴⁷ / 421¹⁶˒⁴⁷˒⁵⁴ | 571¹⁶ / 575¹⁶ | 527¹⁶˒⁴⁷ / 516¹⁶˒⁴⁷˒⁵⁴ | 312¹⁶ / 314¹⁶ | 259¹⁶˒⁴⁷ / 255¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-hibernate | tuned | 385¹⁵˒¹⁶ / 443¹⁵˒¹⁶ | 690¹⁶ / 677¹⁵˒¹⁶ | 146⁴⁷ / 147⁴⁷˒⁵⁴ | 438¹⁶ / 439¹⁶ | 411¹⁶˒⁴⁷ / 419¹⁶˒⁴⁷˒⁵⁴ | 576¹⁶ / 569¹⁶ | 505¹⁵˒¹⁶˒⁴⁷ / 517¹⁶˒⁴⁷˒⁵⁴ | 314¹⁶ / 313¹⁶ | 256¹⁶˒⁴⁷ / 256¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| go-sqlx | default | 382 / 375 | 597 / 596 | 399 / 325⁵⁴ | 835 / 802 | 716 / 594⁵⁴ | 1,277 / 1,274 | 947 / 940⁵⁴ | 640 / 609 | 528 / 392⁵⁴ | 15,264 / 15,246 |
| go-sqlx | tuned | 378 / 376 | 607 / 604 | 407 / 324⁵⁴ | 831 / 796 | 716 / 593⁵⁴ | 1,278 / 1,276 | 936 / 938⁵⁴ | 648 / 608 | 530 / 392⁵⁴ | 15,231 / 15,168 |
| go-gorm | default | 389 / 380 | 599 / 600 | 407 / 327⁵⁴ | 871 / 823 | 736 / 596⁵⁴ | 1,309 / 1,306 | 938 / 943⁵⁴ | 646 / 622 | 537 / 398⁵⁴ | 15,247 / 15,124 |
| go-gorm | tuned | 394 / 388 | 599 / 590 | 411 / 326⁵⁴ | 892 / 824 | 734 / 602⁵⁴ | 1,329 / 1,321 | 943 / 935⁵⁴ | 654 / 632 | 541 / 404⁵⁴ | 15,193 / 15,213 |
| node-knex | default | 466¹⁶ / 471¹⁶ | 802¹⁶ / 797¹⁶ | 1,458 / 1,450¹⁵˒⁵⁴ | 832¹⁵ / 808¹⁶ | 1,861 / 1,357⁵⁴ | 881 / 873 | 2,186¹⁵˒¹⁶ / 2,161¹⁵˒¹⁶˒⁵⁴ | 556¹⁶ / 578¹⁵ | 1,603 / 1,480⁵⁴ | 2,873¹⁵ / 2,539¹⁶ |
| node-drizzle | default | 474¹⁶ / 469¹⁶ | 812¹⁶ / 803¹⁶ | 1,471 / 1,306⁵⁴ | 1,057 / 1,024 | 1,905 / 1,472¹⁶˒⁵⁴ | 1,722¹⁵˒¹⁶ / 1,722¹⁶ | 3,052¹⁶ / 3,016¹⁵˒¹⁶˒⁵⁴ | 817 / 815 | 1,686 / 1,541⁵⁴ | 3,020 / 2,999 |
| node-drizzle | tuned | 481¹⁶ / 465¹⁶ | 809¹⁶ / 810¹⁶ | 1,477 / 1,313⁵⁴ | 1,042 / 1,047 | 1,882 / 1,489⁵⁴ | 1,691¹⁶ / 1,723¹⁶ | 3,064¹⁵˒¹⁶ / 2,986⁵⁴ | 818 / 834¹⁵ | 1,674 / 1,542⁵⁴ | 2,999 / 2,982 |
| node-typeorm | default | 475¹⁶˒⁵⁰ / 472¹⁶˒⁵⁰ | 826¹⁶˒⁵⁰ / 825¹⁶˒⁵⁰ | 1,520⁵⁰ / 1,504¹⁵˒⁵⁰˒⁵⁴ | 1,002⁵⁰ / 988⁵⁰ | 1,920⁵⁰ / 1,401⁵⁰˒⁵⁴ | 1,221¹⁵˒¹⁶˒⁵⁰ / 1,478¹⁵˒¹⁶˒⁵⁰ | 2,044⁵⁰ / 2,089⁵⁰˒⁵⁴ | 787⁵⁰ / 759¹⁶˒⁵⁰ | 1,670⁵⁰ / 1,495⁵⁰˒⁵⁴ | 2,851⁵⁰ / 2,856⁵⁰ |
| node-typeorm | tuned | 476¹⁶˒⁵⁰ / 472¹⁶˒⁵⁰ | 825¹⁶˒⁵⁰ / 817¹⁶˒⁵⁰ | 1,518⁵⁰ / 1,502¹⁵˒⁵⁰˒⁵⁴ | 1,030⁵⁰ / 986⁵⁰ | 1,899⁵⁰ / 1,413¹⁶˒⁵⁰˒⁵⁴ | 1,269¹⁵˒¹⁶˒⁵⁰ / 1,233¹⁵˒¹⁶˒⁵⁰ | 2,080⁵⁰ / 2,068⁵⁰˒⁵⁴ | 790⁵⁰ / 773¹⁶˒⁵⁰ | 1,670⁵⁰ / 1,527⁵⁰˒⁵⁴ | 2,838⁵⁰ / 2,845⁵⁰ |
| node-sequelize | default | 505¹⁶ / 503¹⁶ | 893¹⁶ / 900¹⁶ | 1,618 / 1,604⁵⁴ | 1,054 / 1,020 | 2,102 / 1,507⁵⁴ | 1,995¹⁵ / 1,998 | 2,622 / 2,598⁵⁴ | 694¹⁵˒¹⁶ / 697¹⁶ | 1,921 / 1,796⁵⁴ | 2,713 / 2,703 |
| node-sequelize | tuned | 487¹⁶ / 481¹⁶ | 877¹⁶ / 881¹⁶ | 1,604 / 1,584⁵⁴ | 841¹⁶ / 805¹⁵˒¹⁶ | 2,001 / 1,372¹⁵˒¹⁶˒⁵⁴ | 991 / 1,014¹⁵ | 1,688¹⁵ / 1,501¹⁵˒¹⁶˒⁵⁴ | 515¹⁵˒¹⁶ / 510¹⁶ | 1,779 / 1,640⁵⁴ | 2,601 / 2,609 |
| node-prisma | default | 472¹⁶ / 479¹⁶ | 808¹⁶ / 800¹⁶ | 2,385 / 2,421⁵⁴ | 1,017 / 1,003 | 2,711 / 2,331⁵⁴ | 1,512¹⁶ / 1,554¹⁵˒¹⁶ | 3,946¹⁵ / 3,820¹⁶˒⁵⁴ | 827 / 815 | 2,573 / 2,434⁵⁴ | 2,863 / 2,868 |
| node-prisma | tuned | 482¹⁶ / 472¹⁶ | 806¹⁶ / 803¹⁶ | 2,388 / 2,427⁵⁴ | 1,029 / 1,002 | 2,672 / 2,321⁵⁴ | 1,508¹⁶ / 1,479¹⁶ | 3,829¹⁶ / 3,838⁵⁴ | 840 / 807¹⁶ | 2,575 / 2,431⁵⁴ | 2,855 / 2,878 |
| dotnet-dapper | default | 795¹⁶˒⁴⁵ / 792¹⁶˒⁴⁵ | 1,044¹⁶˒⁴⁵ / 1,025¹⁶˒⁴⁵ | 669¹⁶˒⁴⁵ / 381⁴⁵˒⁵⁴ | 3,385¹⁶˒⁴⁵ / 3,154⁴⁵ | 1,475¹⁶˒⁴⁵ / 868⁴⁵˒⁵⁴ | 4,053⁴⁵ / 3,425¹⁶˒⁴⁵ | 897¹⁵˒¹⁶˒⁴⁵ / 905⁴⁵˒⁵⁴ | 1,739¹⁶˒⁴⁵ / 1,648¹⁶˒⁴⁵ | 1,015¹⁵˒¹⁶˒⁴⁵ / 539⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 800¹⁶˒⁴⁵ / 828¹⁶˒⁴⁵ | 1,048¹⁶˒⁴⁵ / 1,033¹⁶˒⁴⁵ | 666¹⁶˒⁴⁵ / 379⁴⁵˒⁵⁴ | 3,326¹⁶˒⁴⁵ / 3,132¹⁶˒⁴⁵ | 1,458⁴⁵ / 845¹⁶˒⁴⁵˒⁵⁴ | 4,062⁴⁵ / 3,490¹⁶˒⁴⁵ | 823⁴⁵ / 899¹⁵˒¹⁶˒⁴⁵˒⁵⁴ | 1,811¹⁶˒⁴⁵ / 1,613¹⁶˒⁴⁵ | 888¹⁵˒¹⁶˒⁴⁵ / 540¹⁶˒⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 799¹⁶˒⁴⁵ / 835¹⁶˒⁴⁵ | 1,038¹⁶˒⁴⁵ / 1,016¹⁶˒⁴⁵ | 1,012¹⁵˒¹⁶˒⁴⁵ / 393⁴⁵˒⁵⁴ | 3,393¹⁶˒⁴⁵ / 3,129¹⁶˒⁴⁵ | 1,523⁴⁵ / 912⁴⁵˒⁵⁴ | 4,140¹⁶˒⁴⁵ / 3,579⁴⁵ | 1,051⁴⁵ / 1,058¹⁶˒⁴⁵˒⁵⁴ | 1,814¹⁶˒⁴⁵ / 1,757¹⁵˒¹⁶˒⁴⁵ | 937¹⁵˒¹⁶˒⁴⁵ / 610¹⁶˒⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 807¹⁶˒⁴⁵ / 830¹⁶˒⁴⁵ | 1,026¹⁶˒⁴⁵ / 1,038¹⁶˒⁴⁵ | 1,010¹⁵˒¹⁶˒⁴⁵ / 391⁴⁵˒⁵⁴ | 3,433¹⁶˒⁴⁵ / 3,119¹⁶˒⁴⁵ | 1,509⁴⁵ / 915¹⁶˒⁴⁵˒⁵⁴ | 4,222⁴⁵ / 3,584⁴⁵ | 1,051¹⁶˒⁴⁵ / 1,064⁴⁵˒⁵⁴ | 1,828¹⁶˒⁴⁵ / 1,718¹⁵˒¹⁶˒⁴⁵ | 1,075¹⁵˒¹⁶˒⁴⁵ / 602¹⁶˒⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 767 / 815 | 972 / 1,009 | 2,114 / 2,157⁵⁴ | 858 / 862 | 2,263 / 2,259⁵⁴ | 829 / 839 | 2,442 / 2,301⁵⁴ | 582 / 580 | 1,996 / 1,941⁵⁴ | n/a / n/a |
| php-dbal | tuned | 768 / 815 | 975 / 1,008 | 2,113 / 2,156⁵⁴ | 859 / 861 | 2,257 / 2,260⁵⁴ | 833 / 841 | 2,437 / 2,305⁵⁴ | 583 / 582 | 1,993 / 1,949⁵⁴ | n/a / n/a |
| php-doctrine-orm | default | 766 / 729 | 961 / 918 | 2,116 / 2,074⁵⁴ | 871 / 857 | 2,278 / 2,283⁵⁴ | 823 / 813 | 2,252 / 2,182⁵⁴ | 568 / 557 | 1,735 / 1,715⁵⁴ | n/a / n/a |
| php-doctrine-orm | tuned | 770 / 724 | 957 / 918 | 2,115 / 2,074⁵⁴ | 866 / 855 | 2,288 / 2,267⁵⁴ | 818 / 812 | 2,245 / 2,188⁵⁴ | 552 / 555 | 1,721 / 1,739⁵⁴ | n/a / n/a |
| php-eloquent | default | 736 / 733 | 882 / 901 | 2,090 / 2,111⁵⁴ | 737 / 722 | 2,300 / 2,247⁵⁴ | 914 / 908 | 2,301 / 2,235⁵⁴ | 617 / 589 | 2,022 / 1,955⁵⁴ | n/a / n/a |
| php-eloquent | tuned | 734 / 737 | 880 / 898 | 2,090 / 2,110⁵⁴ | 731 / 718 | 2,304 / 2,252⁵⁴ | 915 / 908 | 2,306 / 2,223⁵⁴ | 595 / 583 | 2,015 / 1,943⁵⁴ | n/a / n/a |
| rb-sequel | default | 1,936¹⁶ / 1,937¹⁶ | 2,507¹⁶ / 2,502¹⁶ | 2,073¹⁶ / 2,071¹⁶˒⁵⁴ | 2,324 / 2,316 | 2,497 / 2,505¹⁵˒⁵⁴ | 3,314 / 3,314 | 3,607 / 3,623⁵⁴ | 2,175 / 2,169¹⁶ | 2,335 / 2,328⁵⁴ | 4,465 / 4,477 |
| rb-sequel | tuned | 620¹⁶ / 617¹⁶ | 825¹⁶ / 825¹⁶ | 1,855¹⁵˒¹⁶ / 1,877¹⁶˒⁵⁴ | 769 / 768 | 2,252 / 2,231⁵⁴ | 1,019 / 1,019 | 2,799 / 2,733¹⁶˒⁵⁴ | 657 / 655 | 2,047 / 2,036¹⁵˒⁵⁴ | 2,751 / 2,753 |
| rb-activerecord | default | 1,108¹⁶ / 1,082¹⁶ | 1,691¹⁶ / 1,680¹⁶ | 2,343¹⁶ / 2,343¹⁶˒⁵⁴ | 1,350 / 1,337 | 2,682 / 2,670⁵⁴ | 2,276¹⁵ / 2,259 | 4,041 / 4,047⁵⁴ | 1,192 / 1,191 | 2,484 / 2,480⁵⁴ | 3,418 / 3,343¹⁵˒¹⁶ |
| rb-activerecord | tuned | 672¹⁶ / 673¹⁶ | 880¹⁶ / 879¹⁶ | 2,001¹⁶ / 2,002¹⁶˒⁵⁴ | 799 / 801 | 2,301 / 2,304⁵⁴ | 1,089 / 1,094 | 2,803 / 2,668¹⁵˒⁵⁴ | 677 / 681 | 2,108 / 2,099⁵⁴ | 3,570¹⁵ / 3,031¹⁵˒¹⁶ |
| rust-diesel | default | 597 / 625 | 1,372 / 1,397 | 655 / 687⁵⁴ | 834 / 835 | 915 / 912⁵⁴ | 867¹⁵ / 870¹⁵ | 963¹⁵ / 956⁵⁴ | 737 / 695 | 801 / 762⁵⁴ | 5,157 / 5,161 |
| rust-diesel | tuned | 531 / 533 | 682 / 704 | 537 / 537⁵⁴ | 647 / 612 | 536 / 529⁵⁴ | 742¹⁵ / 674 | 462 / 460⁵⁴ | 502 / 477 | 330 / 329⁵⁴ | 4,741 / 4,730 |
| rust-seaorm | default | n/a⁵¹ / n/a⁵¹ | n/a⁵¹ / n/a⁵¹ | 264⁵¹ / 256¹⁵˒⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 392⁵¹ / 377⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 703⁵¹ / 708⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 263⁵¹ / 261⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ |
| rust-seaorm | tuned | n/a⁵¹ / n/a⁵¹ | n/a⁵¹ / n/a⁵¹ | 337¹⁵˒⁵¹ / 322¹⁵˒⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 422¹⁵˒⁵¹ / 413⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 530⁵¹ / 534⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 241⁵¹ / 246⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁷ **Prepared statements switch to binary transfer.** pgjdbc sends a PreparedStatement in binary format after prepareThreshold (5) executions, so bytea arrives raw. The frameworks read through prepared statements; the pgjdbc driver cell uses a plain Statement (text format, hex decoding), which is why the frameworks cost less here. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
⁵¹ **SeaORM and jsonb.** SeaORM 2.0.4 cannot read a jsonb column as String (mismatched types); only as Json, which parses every value. The text-document cells are n/a, as on MySQL.  
⁵⁴ **PG 19 sends bytea faster.** PostgreSQL 19 spends about a third of PG 18's server CPU sending bytea values (100 KB, binary format: 355 vs 1,050 ns/KB). Client CPU is unchanged except for drivers whose CPU follows server timing (Npgsql).  

### T6 — client CPU, µs/1000-row stmt (PG 18 / PG 19)

| stack | config | batch | multiparam | sqltext | copy |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 6,853 / 6,806 | 30,065 / 30,081 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 6,820 / 6,821 | 29,915 / 29,945 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 19,070 / 19,169 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 8,146 / 8,086 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-django-orm | default | 6,678 / 6,678 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 6,666 / 6,699 | n/a / n/a | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 248 / 248 | 157 / 157 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 174 / 174 | 157 / 158 | n/a / n/a | n/a / n/a |
| java-jooq | default | 541 / 546 | 908¹⁵ / 949 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 456¹⁵ / 451 | 941 / 968 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 5,425 / 5,430 | n/a / n/a | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 375 / 368 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | default | 838 / 838 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 841 / 839 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | default | 1,255 / 1,258 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 1,199 / 1,198 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-knex | default | 851 / 853 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-drizzle | default | 13,017 / 12,122 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 12,747 / 12,839 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-typeorm | default | 9,005⁵⁰ / 8,999⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-typeorm | tuned | 4,434⁵⁰ / 4,426⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-sequelize | default | 3,752 / 3,807 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 608 / 611 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | default | 34,069 / 34,009 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 34,068 / 34,042 | n/a / n/a | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 20,768⁴⁵ / 20,943⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 13,443⁴⁵ / 13,580⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 5,407⁴⁵ / 5,418⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 4,964⁴⁵ / 4,939⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 6,694 / 6,619 | 969 / 940 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 6,676 / 6,616 | 965 / 939 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 11,423 / 11,261 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 11,356 / 11,410 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-eloquent | default | 1,726 / 1,725 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 1,717 / 1,731 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-sequel | default | 14,674 / 14,757 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 1,746 / 1,746 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 27,917 / 27,800 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 5,623 / 5,645 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | default | 429 / 420 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 422 / 421 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 614 / 614 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 627 / 625 | n/a / n/a | n/a / n/a | n/a / n/a |

¹⁵ **Higher run-to-run spread.** The 5 processes for this result differ by more than 5% (coefficient of variation). Small differences against it are not meaningful.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T3 — memory for the work, MB (PG 18 / PG 19)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | n/a / n/a | n/a⁵² / n/a⁵² | 54.2 / 54.2 | 54.2 / 54.2 | 0⁵² / 0⁵² | 0⁵² / 0⁵² |
| py-sqlalchemy-core | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 54.2 / 54.2 | 54.2 / 54.2 | 0⁵² / 0⁵² | 0⁵² / 0⁵² |
| py-sqlalchemy-orm | default | n/a / n/a | n/a⁵² / n/a⁵² | 1,184 / 1,184 | 1,184 / 1,184 | 0⁵² / 0⁵² | 0⁵² / 0⁵² |
| py-sqlalchemy-orm | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 0 / 0 | 0 / 0 | 0⁵² / 0⁵² | 0⁵² / 0⁵² |
| py-django-orm | default | n/a / n/a | n/a⁵² / n/a⁵² | 302 / 302 | 302 / 302 | 0⁵² / 0⁵² | 0⁵² / 0⁵² |
| py-django-orm | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 117 / 117 | 117 / 117 | 0⁵² / 0⁵² | 0⁵² / 0⁵² |
| java-jdbctemplate | default | n/a / n/a | n/a / n/a | 0 / 0 | 0¹⁶ / 0¹⁶ | 0 / 0 | 0 / 0 |
| java-jdbctemplate | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| java-jooq | default | n/a / n/a | n/a / n/a | 0¹⁶ / 0¹⁶ | 0¹⁶ / 0 | 0 / 0 | 0 / 0 |
| java-jooq | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| java-hibernate | default | n/a / n/a | n/a / n/a | 220¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶ | 7.3¹⁶ / 0 | 0¹⁶ / 269¹⁶ |
| java-hibernate | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| go-sqlx | default | 10.8 / 6.71 | 0.0664 / 0 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 7.27 / 9.75 | 0.0664 / 0.129 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | default | 3.48 / 6.81 | 2.71 / 1.54 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 14.3 / 14.2 | 0 / 0.348 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-knex | default | n/a / n/a | n/a / n/a | 29¹⁶ / 28.1¹⁶ | 28.3¹⁶ / 27.2¹⁶ | 0 / 0 | 0.156 / 0.16 |
| node-drizzle | default | n/a / n/a | n/a / n/a | 36.9¹⁶ / 36.1¹⁶ | 12.8 / 28.6¹⁶ | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | n/a / n/a | n/a / n/a | 35.9¹⁶ / 36.4¹⁶ | 36.8 / 10.3 | n/a / n/a | n/a / n/a |
| node-typeorm | default | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 108¹⁶˒⁵⁰ / 108¹⁶˒⁵⁰ | 112¹⁶˒⁵⁰ / 109¹⁶˒⁵⁰ | 0.168⁵⁰ / 0.168⁵⁰ | 0.164⁵⁰ / 0.16⁵⁰ |
| node-typeorm | tuned | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 27.5¹⁶˒⁵⁰ / 28.2⁵⁰ | 28.4¹⁶˒⁵⁰ / 27.5⁵⁰ | 0.16⁵⁰ / 0.156⁵⁰ | 0.195⁵⁰ / 0.172⁵⁰ |
| node-sequelize | default | n/a / n/a | n/a / n/a | 41.1¹⁶ / 39.3¹⁶ | 40.6¹⁶ / 38.3¹⁶ | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | n/a / n/a | n/a / n/a | 29.5 / 40.3 | 11.4¹⁶ / 17.9¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | default | n/a / n/a | n/a / n/a | 42.4 / 44.5 | 43 / 43.2 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | n/a / n/a | n/a / n/a | 43.2 / 50.9 | 42.9 / 42.5 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 56.6¹⁶˒⁴⁵ / 83.2⁴⁵ | 4.64¹⁶˒⁴⁵ / 93.1⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 6.76¹⁶˒⁴⁵ / 10.2¹⁶˒⁴⁵ | 0¹⁶˒⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | n/a / n/a | n/a / n/a | 46.6 / 46.6 | 46.5 / 46.5 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 46.7⁵³ / 46.7⁵³ | 46.7⁵³ / 46.7⁵³ | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ |
| php-doctrine-orm | default | n/a / n/a | n/a / n/a | 239 / 239 | 239 / 239 | 185 / 185 | 185 / 185 |
| php-doctrine-orm | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 46.7⁵³ / 46.7⁵³ | 46.7⁵³ / 46.7⁵³ | 46.7⁵³ / 46.7⁵³ | 46.7⁵³ / 46.7⁵³ |
| php-eloquent | default | n/a / n/a | n/a / n/a | 70.4 / 70.4 | 70.4 / 70.4 | 54.4 / 54.4 | 54.2 / 54.2 |
| php-eloquent | tuned | n/a / n/a | n/a / n/a | 46.6 / 46.6 | 46.6 / 46.6 | 54.4 / 54.4 | 54.2 / 54.2 |
| rb-sequel | default | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| rb-sequel | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 0⁵³ / 0⁵³ | 0⁵³ / 0⁵³ | 0⁵³ / 0⁵³ | 0⁵³ / 0⁵³ |
| rb-activerecord | default | n/a / n/a | n/a / n/a | 0.0625¹⁶ / 0¹⁶ | 0.0586¹⁶ / 0.0586¹⁶ | 0 / 0 | 0 / 0 |
| rb-activerecord | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 0¹⁶˒⁵³ / 0¹⁶˒⁵³ | 0¹⁶˒⁵³ / 0¹⁶˒⁵³ | 0⁵³ / 0⁵³ | 0⁵³ / 0⁵³ |
| rust-diesel | default | 62 / 62 | 54.4 / 54.4 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 32.9 / 32.9 | 30.6 / 30.6 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 68.6 / 69 | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 68.6 / 68.6 | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
⁵² **Frameworks stream in chunks.** SQLAlchemy and Django stream through a server-side cursor read in chunks (fetchmany); psycopg's own stream() reads one row per libpq result by default (its tuned cell uses size=1000). A cheaper driver API, not lower framework overhead. (Validation report: reports/validation.md.)  
⁵³ **Whole results read in C.** The tuned framework APIs read whole columns inside the driver's C code (PDO fetchAll; pg gem column values for pluck/select_map), while the driver runners fetch row by row from PHP or Ruby. (Validation report: reports/validation.md.)  

### T4 — memory for the work, MB (PG 18 / PG 19)

| stack | config | int-binary | mix-binary | int-text | mix-text |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| py-sqlalchemy-core | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0 |
| py-sqlalchemy-orm | default | n/a / n/a | n/a / n/a | 58.2 / 58.2 | 81.2 / 81.2 |
| py-sqlalchemy-orm | tuned | n/a / n/a | n/a / n/a | 2.56 / 2.66 | 0 / 0.688 |
| py-django-orm | default | n/a / n/a | n/a / n/a | 34.3 / 34.3 | 13.7 / 14.7 |
| py-django-orm | tuned | n/a / n/a | n/a / n/a | 27.4 / 27.4 | 10.7 / 11.6 |
| java-jdbctemplate | default | n/a / n/a | n/a / n/a | 54.7¹⁶ / 54.7¹⁶ | 0¹⁶ / 0¹⁶ |
| java-jdbctemplate | tuned | n/a / n/a | n/a / n/a | 23.3 / 23.3 | 31.7 / 31.7 |
| java-jooq | default | n/a / n/a | n/a / n/a | 51.1 / 47.9 | 0¹⁶ / 0¹⁶ |
| java-jooq | tuned | n/a / n/a | n/a / n/a | 47.9 / 47.9 | 0¹⁶ / 0¹⁶ |
| java-hibernate | default | n/a / n/a | n/a / n/a | 57.2 / 57.2 | 0 / 0 |
| java-hibernate | tuned | n/a / n/a | n/a / n/a | 57.2 / 57.2 | 0 / 0 |
| go-sqlx | default | 0 / 4.64 | 3.43 / 5.9 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 0.57 / 1.56 | 8.29 / 6.21 | n/a / n/a | n/a / n/a |
| go-gorm | default | 0 / 0.605 | 1.18 / 2.4 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 0 / 2 | 1.49 / 3.41 | n/a / n/a | n/a / n/a |
| node-knex | default | n/a / n/a | n/a / n/a | 0.625 / 0 | 1.25¹⁶ / 0.156 |
| node-drizzle | default | n/a / n/a | n/a / n/a | 4.15¹⁶ / 16.6 | 0.875 / 0.879 |
| node-drizzle | tuned | n/a / n/a | n/a / n/a | 1.69 / 16.6 | 1.13 / 0.941¹⁶ |
| node-typeorm | default | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 3⁵⁰ / 2.38⁵⁰ | 0⁵⁰ / 1.32¹⁶˒⁵⁰ |
| node-typeorm | tuned | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 2.25⁵⁰ / 2.2⁵⁰ | 0.188⁵⁰ / 0.191⁵⁰ |
| node-sequelize | default | n/a / n/a | n/a / n/a | 3.38 / 3.82 | 0 / 0 |
| node-sequelize | tuned | n/a / n/a | n/a / n/a | 4.25 / 4.69¹⁶ | 0.125¹⁶ / 0.773 |
| node-prisma | default | n/a / n/a | n/a / n/a | 0 / 0 | 0 / 0¹⁶ |
| node-prisma | tuned | n/a / n/a | n/a / n/a | 0.0586 / 0 | 0¹⁶ / 0 |
| dotnet-dapper | default | 2.51¹⁶˒⁴⁵ / 0.812¹⁶˒⁴⁵ | 15¹⁶˒⁴⁵ / 8.52¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 7.8⁴⁵ / 0⁴⁵ | 13.8¹⁶˒⁴⁵ / 9.97¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 0⁴⁵ / 0⁴⁵ | 10.3¹⁶˒⁴⁵ / 4.04¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | n/a / n/a | n/a / n/a | 45.1 / 45.1 | 57.9 / 57.9 |
| php-dbal | tuned | n/a / n/a | n/a / n/a | 22 / 22 | 33.5 / 33.5 |
| php-doctrine-orm | default | n/a / n/a | n/a / n/a | 14.1 / 14.1 | 34.4 / 34.4 |
| php-doctrine-orm | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 33.8 / 33.8 |
| php-eloquent | default | n/a / n/a | n/a / n/a | 22 / 22 | 33.5 / 33.5 |
| php-eloquent | tuned | n/a / n/a | n/a / n/a | 22 / 22 | 33.5 / 33.5 |
| rb-sequel | default | n/a / n/a | n/a / n/a | 0.625 / 0.625 | 1.58 / 2.58 |
| rb-sequel | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 2.45 / 2.27 |
| rb-activerecord | default | n/a / n/a | n/a / n/a | 0 / 0 | 11¹⁶ / 0¹⁶ |
| rb-activerecord | tuned | n/a / n/a | n/a / n/a | 0 / 0 | 9.31¹⁶ / 7.9¹⁶ |
| rust-diesel | default | 27.1 / 27.1 | 34.2 / 34.2 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 27.1 / 27.1 | 34.2 / 34.2 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T5 — memory for the work, MB (PG 18 / PG 19)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.1 / 32.1 | 39 / 39⁵⁴ | 2.93 / 2.93 | 0 / 0⁵⁴ | 26.2 / 26.2 | 5.8 / 5.8⁵⁴ | 32.1 / 32.1 |
| py-sqlalchemy-core | tuned | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.1 / 32.1 | 39 / 39⁵⁴ | 2.93 / 2.93 | 0 / 0⁵⁴ | 26.2 / 26.2 | 5.8 / 5.8⁵⁴ | 32.1 / 32.1 |
| py-sqlalchemy-orm | default | 624 / 624 | 624 / 624 | 609 / 609⁵⁴ | 61.8 / 61.8 | 60.8 / 60.7⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0.605 / 0.605 | 3.93 / 3.93⁵⁴ | 61.8 / 61.8 |
| py-sqlalchemy-orm | tuned | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.1 / 32.1 | 39 / 39⁵⁴ | 2.93 / 2.93 | 0 / 0⁵⁴ | 26.2 / 26.2 | 2.3 / 2.36⁵⁴ | 32.1 / 32.1 |
| py-django-orm | default | 118 / 118 | 322 / 322 | 101 / 101⁵⁴ | 11.6 / 11.6 | 7.94 / 7.94⁵⁴ | 0.586 / 0.586 | 0 / 0⁵⁴ | 9.6 / 9.6 | 0.691 / 0.691⁵⁴ | 11.7 / 11.7 |
| py-django-orm | tuned | 322 / 322 | 322 / 322 | 390 / 390⁵⁴ | 11.6 / 11.6 | 38.9 / 38.9⁵⁴ | 0.59 / 0.59 | 0 / 0⁵⁴ | 9.58 / 9.58 | 2.74 / 2.75⁵⁴ | 11.7 / 11.7 |
| java-jdbctemplate | default | 333¹⁶ / 675¹⁶ | 564 / 440¹⁶ | 0⁴⁷ / 0⁴⁷˒⁵⁴ | 0 / 0¹⁶ | 8.99⁴⁷ / 8.98⁴⁷˒⁵⁴ | 0 / 0¹⁶ | 0¹⁶˒⁴⁷ / 0¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0 | 4.4¹⁶˒⁴⁷ / 4.41¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jdbctemplate | tuned | 513¹⁶ / 555¹⁶ | 754 / 388¹⁶ | 0⁴⁷ / 0⁴⁷˒⁵⁴ | 0 / 0¹⁶ | 9.28¹⁶˒⁴⁷ / 8.98⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0¹⁶˒⁴⁷ / 0¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0 | 4.47⁴⁷ / 4.5⁴⁷˒⁵⁴ | n/a / n/a |
| java-jooq | default | 476¹⁶ / 513¹⁶ | 18.7¹⁶ / 345¹⁶ | 0.0938⁴⁷ / 0.0898⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 9.89¹⁶˒⁴⁷ / 9.89¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0¹⁶˒⁴⁷ / 0¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 5.27¹⁶˒⁴⁷ / 5.61¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jooq | tuned | 508¹⁶ / 367¹⁶ | 390 / 268 | 0.0938⁴⁷ / 0.0859⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 9.53¹⁶˒⁴⁷ / 9.53¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0¹⁶˒⁴⁷ / 0¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 4.89¹⁶˒⁴⁷ / 5.29¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-hibernate | default | 442¹⁶ / 328¹⁶ | 498¹⁶ / 678¹⁶ | 0.25⁴⁷ / 0.32⁴⁷˒⁵⁴ | 0.0625¹⁶ / 0¹⁶ | 10.1¹⁶˒⁴⁷ / 10.3⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0¹⁶˒⁴⁷ / 0¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 4.38¹⁶˒⁴⁷ / 4.04¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-hibernate | tuned | 186¹⁶ / 504 | 385¹⁶ / 302¹⁶ | 0⁴⁷ / 0.336⁴⁷˒⁵⁴ | 0 / 0¹⁶ | 9.91¹⁶˒⁴⁷ / 10.5¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 0¹⁶˒⁴⁷ / 0¹⁶˒⁴⁷˒⁵⁴ | 0¹⁶ / 0¹⁶ | 4.37¹⁶˒⁴⁷ / 4.36¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| go-sqlx | default | 55.4 / 72.9 | 59.7 / 44.1 | 77.3 / 75.3⁵⁴ | 8.71 / 9.03 | 0.785 / 5.86⁵⁴ | 0.633 / 0.59 | 0 / 0⁵⁴ | 8.11 / 7.47 | 5.9 / 1.11⁵⁴ | 3.59 / 2.32 |
| go-sqlx | tuned | 52.7 / 82.2 | 71.4 / 84.3 | 68.5 / 49⁵⁴ | 9.15 / 9.57 | 5.32 / 7.27⁵⁴ | 0.145 / 0.457 | 0 / 0⁵⁴ | 4.36 / 6.91 | 5.36 / 0.637⁵⁴ | 4.48 / 3.35 |
| go-gorm | default | 74.2 / 45.7 | 71.1 / 69.6 | 71 / 79.9⁵⁴ | 8.49 / 9.41 | 4.32 / 8.8⁵⁴ | 0.504 / 0.719 | 0 / 0⁵⁴ | 7.36 / 6.97 | 1.87 / 0.945⁵⁴ | 3.92 / 2.92 |
| go-gorm | tuned | 78.7 / 81.1 | 47 / 80.4 | 58.1 / 68.5⁵⁴ | 6.91 / 8.01 | 6.22 / 6.43⁵⁴ | 0.637 / 0.266 | 0 / 0⁵⁴ | 7.92 / 6.05 | 5.33 / 0.793⁵⁴ | 4.35 / 2.07 |
| node-knex | default | 3.27¹⁶ / 3.38¹⁶ | 1.61¹⁶ / 0.805¹⁶ | 10.5 / 13.2⁵⁴ | 3.19¹⁶ / 0¹⁶ | 4.27 / 8.5⁵⁴ | 0.25 / 0 | 0¹⁶ / 0⁵⁴ | 0.246 / 0.367 | 7.57 / 9.15⁵⁴ | 0.871 / 22.1 |
| node-drizzle | default | 28.9¹⁶ / 40.7¹⁶ | 39¹⁶ / 46.1¹⁶ | 10.8 / 13⁵⁴ | 4.37 / 1.96 | 2.12 / 4⁵⁴ | 0.816¹⁶ / 0.684¹⁶ | 0¹⁶ / 0.699⁵⁴ | 2.3¹⁶ / 1.37 | 10.5 / 1.72⁵⁴ | 0.0703 / 9.21 |
| node-drizzle | tuned | 31.8¹⁶ / 9.91¹⁶ | 4.26¹⁶ / 25¹⁶ | 21.1 / 13.6⁵⁴ | 2.62 / 4.12 | 3.18 / 7.25⁵⁴ | 0.441¹⁶ / 0.0586¹⁶ | 0.566 / 0.734⁵⁴ | 1.81 / 1.75 | 7.77 / 8.66⁵⁴ | 0 / 0.289 |
| node-typeorm | default | 5.82¹⁶˒⁵⁰ / 2.37¹⁶˒⁵⁰ | 1.68¹⁶˒⁵⁰ / 7.85¹⁶˒⁵⁰ | 14.7⁵⁰ / 17⁵⁰˒⁵⁴ | 1.88⁵⁰ / 2.06⁵⁰ | 3.77⁵⁰ / 0.996⁵⁰˒⁵⁴ | 0¹⁶˒⁵⁰ / 0¹⁶˒⁵⁰ | 0⁵⁰ / 0⁵⁰˒⁵⁴ | 1.33⁵⁰ / 1.15¹⁶˒⁵⁰ | 5.82⁵⁰ / 4.49⁵⁰˒⁵⁴ | 0.285⁵⁰ / 1.82⁵⁰ |
| node-typeorm | tuned | 38.7¹⁶˒⁵⁰ / 40.9¹⁶˒⁵⁰ | 3.57¹⁶˒⁵⁰ / 1.96¹⁶˒⁵⁰ | 6.11⁵⁰ / 16⁵⁰˒⁵⁴ | 1.99⁵⁰ / 4.75⁵⁰ | 5.8⁵⁰ / 0⁵⁰˒⁵⁴ | 0¹⁶˒⁵⁰ / 0¹⁶˒⁵⁰ | 0⁵⁰ / 0⁵⁰˒⁵⁴ | 0.996⁵⁰ / 1.5⁵⁰ | 11.2⁵⁰ / 3.45⁵⁰˒⁵⁴ | 0⁵⁰ / 2.38⁵⁰ |
| node-sequelize | default | 7.15¹⁶ / 37.3¹⁶ | 17¹⁶ / 4.88¹⁶ | 13.7 / 31.6⁵⁴ | 3.68 / 1.43 | 0 / 0¹⁶˒⁵⁴ | 1.23 / 1.24 | 1.75 / 1.1¹⁶˒⁵⁴ | 0.402¹⁶ / 4.89¹⁶ | 2.33 / 9.66⁵⁴ | 0.0781 / 0 |
| node-sequelize | tuned | 66.1¹⁶ / 1.46 | 4.04¹⁶ / 4.89¹⁶ | 14.7 / 23.1⁵⁴ | 4.32 / 0 | 2.71 / 0¹⁶˒⁵⁴ | 0 / 0 | 0 / 0.695⁵⁴ | 0.672¹⁶ / 0.168¹⁶ | 9.61 / 6.53⁵⁴ | 0 / 0.0898 |
| node-prisma | default | 3.63¹⁶ / 4.11¹⁶ | 2.93¹⁶ / 2.01¹⁶ | 27.7 / 77.6⁵⁴ | 0 / 0 | 6.74 / 0⁵⁴ | 0¹⁶ / 0¹⁶ | 0.0625 / 0⁵⁴ | 0.207 / 1.1 | 4.98 / 5⁵⁴ | 0 / 0 |
| node-prisma | tuned | 42.2¹⁶ / 2.88 | 1.52¹⁶ / 5.87¹⁶ | 24.9 / 64.7⁵⁴ | 0.254 / 0.145 | 0.0938 / 0⁵⁴ | 0¹⁶ / 0¹⁶ | 0.0547 / 0⁵⁴ | 1.25 / 1.01 | 6.09 / 5.14⁵⁴ | 0 / 0 |
| dotnet-dapper | default | 114¹⁶˒⁴⁵ / 30.8¹⁶˒⁴⁵ | 127¹⁶˒⁴⁵ / 335¹⁶˒⁴⁵ | 1.5¹⁶˒⁴⁵ / 29⁴⁵˒⁵⁴ | 20.2¹⁶˒⁴⁵ / 32⁴⁵ | 3.86⁴⁵ / 0.0508⁴⁵˒⁵⁴ | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0¹⁶˒⁴⁵˒⁵⁴ | 15.6¹⁶˒⁴⁵ / 11.6¹⁶˒⁴⁵ | 19.6¹⁶˒⁴⁵ / 11.7⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 30.3¹⁶˒⁴⁵ / 64.4¹⁶˒⁴⁵ | 161¹⁶˒⁴⁵ / 64.4¹⁶˒⁴⁵ | 59.2¹⁶˒⁴⁵ / 28⁴⁵˒⁵⁴ | 23.8⁴⁵ / 31⁴⁵ | 3.94⁴⁵ / 1.78¹⁶˒⁴⁵˒⁵⁴ | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵˒⁵⁴ | 39.2¹⁶˒⁴⁵ / 34.2¹⁶˒⁴⁵ | 25.1¹⁶˒⁴⁵ / 21.9⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 14.8¹⁶˒⁴⁵ / 43.4¹⁶˒⁴⁵ | 96.2¹⁶˒⁴⁵ / 161¹⁶˒⁴⁵ | 0¹⁶˒⁴⁵ / 63.4⁴⁵˒⁵⁴ | 22.5¹⁶˒⁴⁵ / 23⁴⁵ | 1.76⁴⁵ / 3.79⁴⁵˒⁵⁴ | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0⁴⁵˒⁵⁴ | 9.36¹⁶˒⁴⁵ / 23.2¹⁶˒⁴⁵ | 14.3¹⁶˒⁴⁵ / 19.9⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 290¹⁶˒⁴⁵ / 15.3¹⁶˒⁴⁵ | 46.1¹⁶˒⁴⁵ / 227¹⁶˒⁴⁵ | 34.6¹⁶˒⁴⁵ / 30.3⁴⁵˒⁵⁴ | 29.2¹⁶˒⁴⁵ / 33.2⁴⁵ | 3.81⁴⁵ / 7.79⁴⁵˒⁵⁴ | 0⁴⁵ / 0⁴⁵ | 0⁴⁵ / 0¹⁶˒⁴⁵˒⁵⁴ | 31.2¹⁶˒⁴⁵ / 26.8¹⁶˒⁴⁵ | 12.2¹⁶˒⁴⁵ / 12⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 215 / 215 | 215 / 215 | 286 / 286⁵⁴ | 20.8 / 20.8 | 19.4 / 19.4⁵⁴ | 0.875 / 0.875 | 1.75 / 1.75⁵⁴ | 8.5 / 8.5 | 15.8 / 15.8⁵⁴ | n/a / n/a |
| php-dbal | tuned | 215 / 215 | 215 / 215 | 286 / 286⁵⁴ | 20.8 / 20.8 | 19.4 / 19.4⁵⁴ | 0.875 / 0.875 | 1.75 / 1.75⁵⁴ | 8.5 / 8.5 | 15.8 / 15.8⁵⁴ | n/a / n/a |
| php-doctrine-orm | default | 216 / 216 | 216 / 216 | 294 / 294⁵⁴ | 18.8 / 18.8 | 19.4 / 19.4⁵⁴ | 0.613 / 0.613 | 0 / 0⁵⁴ | 6.49 / 6.49 | 0 / 0⁵⁴ | n/a / n/a |
| php-doctrine-orm | tuned | 216 / 216 | 216 / 216 | 294 / 294⁵⁴ | 18.8 / 18.8 | 19.4 / 19.4⁵⁴ | 0.613 / 0.613 | 0 / 0⁵⁴ | 6.49 / 6.49 | 0 / 0⁵⁴ | n/a / n/a |
| php-eloquent | default | 201 / 201 | 201 / 201 | 278 / 278⁵⁴ | 10.6 / 10.6 | 19.4 / 19.4⁵⁴ | 0.875 / 0.875 | 0 / 0⁵⁴ | 8.5 / 8.5 | 15.8 / 15.8⁵⁴ | n/a / n/a |
| php-eloquent | tuned | 201 / 201 | 201 / 201 | 278 / 278⁵⁴ | 10.6 / 10.6 | 19.4 / 19.4⁵⁴ | 0.875 / 0.875 | 0 / 0⁵⁴ | 8.5 / 8.5 | 15.8 / 15.8⁵⁴ | n/a / n/a |
| rb-sequel | default | 1.67¹⁶ / 1.99¹⁶ | 1.38¹⁶ / 0¹⁶ | 0.848¹⁶ / 1.12¹⁶˒⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 11.7 / 12.1 |
| rb-sequel | tuned | 0¹⁶ / 0¹⁶ | 96.2¹⁶ / 0¹⁶ | 0¹⁶ / 0¹⁶˒⁵⁴ | 0.0977 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 12.3 / 12.7 |
| rb-activerecord | default | 63.4¹⁶ / 64.5¹⁶ | 0.0625¹⁶ / 0.898¹⁶ | 64.4¹⁶ / 64¹⁶˒⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 |
| rb-activerecord | tuned | 1.48¹⁶ / 0.48¹⁶ | 0¹⁶ / 1.01¹⁶ | 12.8¹⁶ / 6.88¹⁶˒⁵⁴ | 0 / 0 | 4.48 / 4.45⁵⁴ | 0 / 0 | 0 / 0¹⁶˒⁵⁴ | 0 / 0 | 0 / 0⁵⁴ | 0 / 0 |
| rust-diesel | default | 192 / 192 | 410 / 410 | 192 / 192⁵⁴ | 15.1 / 15.1 | 15.1 / 15.1⁵⁴ | 1.38 / 1.38 | 1.38 / 1.38⁵⁴ | 15.6 / 15.6 | 15.6 / 15.6⁵⁴ | 9.77 / 9.77 |
| rust-diesel | tuned | 215 / 215 | 215 / 215 | 195 / 195⁵⁴ | 21.4 / 21.4 | 15.1 / 15.1⁵⁴ | 2 / 2 | 0.75 / 0.75⁵⁴ | 17.4 / 17.4 | 7.62 / 7.62⁵⁴ | 4.94 / 4.94 |
| rust-seaorm | default | n/a⁵¹ / n/a⁵¹ | n/a⁵¹ / n/a⁵¹ | 7.88⁵¹ / 35.4⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 0⁵¹ / 0⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 0.0508⁵¹ / 0⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 0⁵¹ / 0.262⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ |
| rust-seaorm | tuned | n/a⁵¹ / n/a⁵¹ | n/a⁵¹ / n/a⁵¹ | 83.5⁵¹ / 89.5⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 0⁵¹ / 0⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 0⁵¹ / 0.0859⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 0⁵¹ / 0⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁷ **Prepared statements switch to binary transfer.** pgjdbc sends a PreparedStatement in binary format after prepareThreshold (5) executions, so bytea arrives raw. The frameworks read through prepared statements; the pgjdbc driver cell uses a plain Statement (text format, hex decoding), which is why the frameworks cost less here. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
⁵¹ **SeaORM and jsonb.** SeaORM 2.0.4 cannot read a jsonb column as String (mismatched types); only as Json, which parses every value. The text-document cells are n/a, as on MySQL.  
⁵⁴ **PG 19 sends bytea faster.** PostgreSQL 19 spends about a third of PG 18's server CPU sending bytea values (100 KB, binary format: 355 vs 1,050 ns/KB). Client CPU is unchanged except for drivers whose CPU follows server timing (Npgsql).  

### T6 — memory for the work, MB (PG 18 / PG 19)

| stack | config | batch | multiparam | sqltext | copy |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-django-orm | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| java-jooq | default | 0 / 0 | 0 / 0.125 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 0.0703 / 0.0898 | n/a / n/a | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | default | 0.434 / 0.379 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 0.379 / 0.535 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-knex | default | 0.441 / 0.434 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-drizzle | default | 3.05 / 4.36 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 4.07 / 4.46 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-typeorm | default | 5.03⁵⁰ / 7.11⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-typeorm | tuned | 7.37⁵⁰ / 7.7⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-sequelize | default | 4.55 / 7.95 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 0.203 / 0.211 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | default | 20 / 7.46 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 17 / 77.4 | n/a / n/a | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 0⁴⁵ / 0⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 2.02⁴⁵ / 2.79⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 1.43⁴⁵ / 1.45⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 0 / 0 | 0 / 0 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-eloquent | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-sequel | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | default | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 0 / 0 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 0 / 0.168 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 0 / 0.168 | n/a / n/a | n/a / n/a | n/a / n/a |

⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T3 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | binary-buffered | binary-streamed | text-buffered | text-buffered+tls | text-streamed | text-streamed+tls |
|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | n/a / n/a | n/a⁵² / n/a⁵² | 54.5 / 54.5 | 54.5 / 54.5 | 0.305⁵² / 0.309⁵² | 0.305⁵² / 0.305⁵² |
| py-sqlalchemy-core | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 54.5 / 54.5 | 54.5 / 54.5 | 0.305⁵² / 0.305⁵² | 0.312⁵² / 0.312⁵² |
| py-sqlalchemy-orm | default | n/a / n/a | n/a⁵² / n/a⁵² | 1,252 / 1,252 | 1,252 / 1,252 | 3.82⁵² / 3.83⁵² | 3.83⁵² / 3.83⁵² |
| py-sqlalchemy-orm | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 3.82 / 3.82 | 3.82 / 3.83 | 3.82⁵² / 3.82⁵² | 3.84⁵² / 3.83⁵² |
| py-django-orm | default | n/a / n/a | n/a⁵² / n/a⁵² | 370 / 370 | 370 / 370 | 0.742⁵² / 0.742⁵² | 0.785⁵² / 0.785⁵² |
| py-django-orm | tuned | n/a / n/a | n/a⁵² / n/a⁵² | 186 / 186 | 186 / 186 | 0.738⁵² / 0.734⁵² | 0.781⁵² / 0.781⁵² |
| java-jdbctemplate | default | n/a / n/a | n/a / n/a | 2,025 / 2,027 | 1,985¹⁶ / 1,982¹⁶ | 35.3 / 34.1 | 27.3 / 35.7 |
| java-jdbctemplate | tuned | n/a / n/a | n/a / n/a | 35.7 / 34.5 | 27.1 / 33.8 | 35.1 / 33.5 | 29.2 / 32.3 |
| java-jooq | default | n/a / n/a | n/a / n/a | 1,844¹⁶ / 1,844¹⁶ | 2,007¹⁶ / 2,006 | 46.5 / 44.9 | 45 / 35.7 |
| java-jooq | tuned | n/a / n/a | n/a / n/a | 46.2 / 47.2 | 45.3 / 37 | 46.5 / 47.2 | 36.5 / 36.8 |
| java-hibernate | default | n/a / n/a | n/a / n/a | 1,504¹⁶ / 1,555¹⁶ | 1,604¹⁶ / 1,613¹⁶ | 1,474¹⁶ / 1,671 | 1,559¹⁶ / 1,462¹⁶ |
| java-hibernate | tuned | n/a / n/a | n/a / n/a | 13 / 6.98 | 12.6 / 12.1 | 10.7 / 12.4 | 14.9 / 15.2 |
| go-sqlx | default | 77.6 / 82.4 | 6.01 / 5.88 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 74.3 / 81.1 | 5.63 / 5.79 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | default | 75.4 / 84.8 | 29.7 / 7.4 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 85.3 / 78 | 5.84 / 28.9 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| node-knex | default | n/a / n/a | n/a / n/a | 434¹⁶ / 426¹⁶ | 389¹⁶ / 380¹⁶ | 60 / 57.6 | 31.5 / 30.6 |
| node-drizzle | default | n/a / n/a | n/a / n/a | 539¹⁶ / 543¹⁶ | 493 / 599¹⁶ | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | n/a / n/a | n/a / n/a | 602¹⁶ / 541¹⁶ | 568 / 568 | n/a / n/a | n/a / n/a |
| node-typeorm | default | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 1,091¹⁶˒⁵⁰ / 1,088¹⁶˒⁵⁰ | 1,058¹⁶˒⁵⁰ / 1,086¹⁶˒⁵⁰ | 28.5⁵⁰ / 28.4⁵⁰ | 26.6⁵⁰ / 26.8⁵⁰ |
| node-typeorm | tuned | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 466¹⁶˒⁵⁰ / 465⁵⁰ | 396¹⁶˒⁵⁰ / 365⁵⁰ | 28.4⁵⁰ / 28.3⁵⁰ | 27.4⁵⁰ / 28⁵⁰ |
| node-sequelize | default | n/a / n/a | n/a / n/a | 1,360¹⁶ / 1,366¹⁶ | 1,388¹⁶ / 1,383¹⁶ | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | n/a / n/a | n/a / n/a | 643 / 651 | 404¹⁶ / 608¹⁶ | n/a / n/a | n/a / n/a |
| node-prisma | default | n/a / n/a | n/a / n/a | 627 / 699 | 456 / 460 | n/a / n/a | n/a / n/a |
| node-prisma | tuned | n/a / n/a | n/a / n/a | 625 / 607 | 466 / 464 | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 31.2⁴⁵ / 29.7⁴⁵ | 21.6⁴⁵ / 21.5⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 22.4⁴⁵ / 22.3⁴⁵ | 23.1⁴⁵ / 21.2⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 563¹⁶˒⁴⁵ / 597⁴⁵ | 547¹⁶˒⁴⁵ / 543⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 91.4¹⁶˒⁴⁵ / 102¹⁶˒⁴⁵ | 22¹⁶˒⁴⁵ / 19.4⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | n/a / n/a | n/a / n/a | 410 / 410 | 410 / 410 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 47.8⁵³ / 47.8⁵³ | 47.8⁵³ / 47.8⁵³ | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ |
| php-doctrine-orm | default | n/a / n/a | n/a / n/a | 1,082 / 1,082 | 1,082 / 1,082 | 1,003 / 1,003 | 1,003 / 1,003 |
| php-doctrine-orm | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 51.1⁵³ / 51.1⁵³ | 51.1⁵³ / 51.1⁵³ | 51.1⁵³ / 51.1⁵³ | 51.1⁵³ / 51.1⁵³ |
| php-eloquent | default | n/a / n/a | n/a / n/a | 1,227 / 1,227 | 1,227 / 1,227 | 57.3 / 57.3 | 57.2 / 57.2 |
| php-eloquent | tuned | n/a / n/a | n/a / n/a | 457 / 457 | 457 / 457 | 57.3 / 57.3 | 57.2 / 57.2 |
| rb-sequel | default | n/a / n/a | n/a / n/a | 56.4 / 56.4 | 56.4 / 56.4 | 1.99 / 2 | 1.98 / 1.98 |
| rb-sequel | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 125⁵³ / 127⁵³ | 121⁵³ / 125⁵³ | 2.55⁵³ / 2.54⁵³ | 2.48⁵³ / 2.55⁵³ |
| rb-activerecord | default | n/a / n/a | n/a / n/a | 1,589¹⁶ / 1,589¹⁶ | 1,588¹⁶ / 1,588¹⁶ | 12.3 / 12.3 | 12.3 / 12.3 |
| rb-activerecord | tuned | n/a⁵³ / n/a⁵³ | n/a⁵³ / n/a⁵³ | 126¹⁶˒⁵³ / 126¹⁶˒⁵³ | 126¹⁶˒⁵³ / 126¹⁶˒⁵³ | 5.04⁵³ / 5⁵³ | 5.01⁵³ / 5⁵³ |
| rust-diesel | default | 62.3 / 62.3 | 54.7 / 54.7 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 34.7 / 34.7 | 30.9 / 30.9 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 124 / 127 | 0.121 / 0.125 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 114 / 114 | 0.125 / 0.125 | n/a / n/a | n/a / n/a | n/a / n/a | n/a / n/a |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
⁵² **Frameworks stream in chunks.** SQLAlchemy and Django stream through a server-side cursor read in chunks (fetchmany); psycopg's own stream() reads one row per libpq result by default (its tuned cell uses size=1000). A cheaper driver API, not lower framework overhead. (Validation report: reports/validation.md.)  
⁵³ **Whole results read in C.** The tuned framework APIs read whole columns inside the driver's C code (PDO fetchAll; pg gem column values for pluck/select_map), while the driver runners fetch row by row from PHP or Ruby. (Validation report: reports/validation.md.)  

### T4 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | int-binary | mix-binary | int-text | mix-text |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | n/a / n/a | n/a / n/a | 22.8 / 22.8 | 34.3 / 34.3 |
| py-sqlalchemy-core | tuned | n/a / n/a | n/a / n/a | 22.8 / 22.8 | 34.3 / 34.3 |
| py-sqlalchemy-orm | default | n/a / n/a | n/a / n/a | 107 / 107 | 139 / 139 |
| py-sqlalchemy-orm | tuned | n/a / n/a | n/a / n/a | 19.7 / 19.7 | 26.1 / 25.9 |
| py-django-orm | default | n/a / n/a | n/a / n/a | 75.2 / 75.2 | 98.4 / 98.4 |
| py-django-orm | tuned | n/a / n/a | n/a / n/a | 61.6 / 61.6 | 93.8 / 93.8 |
| java-jdbctemplate | default | n/a / n/a | n/a / n/a | 1,747¹⁶ / 1,748¹⁶ | 1,954¹⁶ / 1,953¹⁶ |
| java-jdbctemplate | tuned | n/a / n/a | n/a / n/a | 721 / 766 | 955 / 1,131 |
| java-jooq | default | n/a / n/a | n/a / n/a | 1,156 / 994 | 1,962¹⁶ / 1,966¹⁶ |
| java-jooq | tuned | n/a / n/a | n/a / n/a | 1,146 / 1,335 | 1,986¹⁶ / 1,957¹⁶ |
| java-hibernate | default | n/a / n/a | n/a / n/a | 1,863 / 1,877 | 1,987 / 1,984 |
| java-hibernate | tuned | n/a / n/a | n/a / n/a | 1,878 / 1,850 | 1,984 / 1,990 |
| go-sqlx | default | 41.5 / 42.5 | 83.3 / 85.3 | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 43.5 / 41 | 103 / 94.2 | n/a / n/a | n/a / n/a |
| go-gorm | default | 41 / 40.4 | 92.8 / 98.8 | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 38.4 / 44.5 | 89.5 / 101 | n/a / n/a | n/a / n/a |
| node-knex | default | n/a / n/a | n/a / n/a | 143 / 145 | 284¹⁶ / 320 |
| node-drizzle | default | n/a / n/a | n/a / n/a | 123¹⁶ / 293 | 234 / 237 |
| node-drizzle | tuned | n/a / n/a | n/a / n/a | 357 / 312 | 236 / 233¹⁶ |
| node-typeorm | default | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 410⁵⁰ / 397⁵⁰ | 508⁵⁰ / 427¹⁶˒⁵⁰ |
| node-typeorm | tuned | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | 158⁵⁰ / 159⁵⁰ | 237⁵⁰ / 426⁵⁰ |
| node-sequelize | default | n/a / n/a | n/a / n/a | 136 / 136 | 272 / 271 |
| node-sequelize | tuned | n/a / n/a | n/a / n/a | 152 / 152¹⁶ | 276¹⁶ / 281 |
| node-prisma | default | n/a / n/a | n/a / n/a | 190 / 135 | 491 / 601¹⁶ |
| node-prisma | tuned | n/a / n/a | n/a / n/a | 166 / 167 | 582¹⁶ / 452 |
| dotnet-dapper | default | 41.8¹⁶˒⁴⁵ / 39.2¹⁶˒⁴⁵ | 125¹⁶˒⁴⁵ / 133¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 26.2⁴⁵ / 27.7⁴⁵ | 29.4⁴⁵ / 29.8⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 77.8⁴⁵ / 77.5⁴⁵ | 145¹⁶˒⁴⁵ / 142¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 34.6⁴⁵ / 31.2⁴⁵ | 112¹⁶˒⁴⁵ / 107¹⁶˒⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | n/a / n/a | n/a / n/a | 151 / 151 | 198 / 198 |
| php-dbal | tuned | n/a / n/a | n/a / n/a | 73 / 73 | 116 / 116 |
| php-doctrine-orm | default | n/a / n/a | n/a / n/a | 157 / 157 | 265 / 265 |
| php-doctrine-orm | tuned | n/a / n/a | n/a / n/a | 130 / 130 | 238 / 238 |
| php-eloquent | default | n/a / n/a | n/a / n/a | 140 / 140 | 184 / 184 |
| php-eloquent | tuned | n/a / n/a | n/a / n/a | 130 / 130 | 174 / 174 |
| rb-sequel | default | n/a / n/a | n/a / n/a | 84.8 / 84.8 | 188 / 188 |
| rb-sequel | tuned | n/a / n/a | n/a / n/a | 48.2 / 48.2 | 192 / 158 |
| rb-activerecord | default | n/a / n/a | n/a / n/a | 173 / 173 | 367¹⁶ / 290¹⁶ |
| rb-activerecord | tuned | n/a / n/a | n/a / n/a | 56 / 47.3 | 238¹⁶ / 277¹⁶ |
| rust-diesel | default | 27.4 / 27.4 | 71.5 / 71.5 | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 27.4 / 27.4 | 71.5 / 71.5 | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 32.5 / 32.5 | 61.6 / 61.6 | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 32.5 / 32.5 | 61.6 / 61.6 | n/a / n/a | n/a / n/a |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  

### T5 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | 100k-doc | 100k-doc+tls | 100k-doc_bin | 10k-doc | 10k-doc_bin | 1k-doc | 1k-doc_bin | mix-doc | mix-doc_bin | 10k-doc-parse |
|---|---|---|---|---|---|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 322 / 322 | 323 / 322 | 391 / 391⁵⁴ | 32.4 / 32.4 | 39.2 / 39.2⁵⁴ | 3.25 / 3.25 | 4.02 / 4.02⁵⁴ | 26.6 / 26.6 | 32.6 / 32.7⁵⁴ | 32.5 / 32.5 |
| py-sqlalchemy-core | tuned | 323 / 323 | 323 / 323 | 391 / 391⁵⁴ | 32.4 / 32.4 | 39.2 / 39.2⁵⁴ | 3.25 / 3.25 | 4.02 / 4.02⁵⁴ | 26.6 / 26.6 | 32.7 / 32.7⁵⁴ | 32.5 / 32.5 |
| py-sqlalchemy-orm | default | 627 / 627 | 627 / 627 | 612 / 612⁵⁴ | 64.3 / 64.1 | 63.1 / 63.1⁵⁴ | 8.42 / 8.42 | 8.34 / 8.35⁵⁴ | 53.2 / 53.2 | 52.5 / 52.5⁵⁴ | 64.3 / 64.3 |
| py-sqlalchemy-orm | tuned | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.4 / 32.4 | 39.2 / 39.2⁵⁴ | 3.28 / 3.28 | 4.04 / 4.04⁵⁴ | 26.6 / 26.6 | 32.6 / 32.7⁵⁴ | 32.4 / 32.4 |
| py-django-orm | default | 323 / 323 | 323 / 323 | 392 / 392⁵⁴ | 32.6 / 32.6 | 39.5 / 39.5⁵⁴ | 3.51 / 3.49 | 4.22 / 4.24⁵⁴ | 26.9 / 26.9 | 32.9 / 32.9⁵⁴ | 32.7 / 32.7 |
| py-django-orm | tuned | 322 / 322 | 322 / 322 | 391 / 391⁵⁴ | 32.4 / 32.3 | 39.1 / 39.1⁵⁴ | 3.25 / 3.25 | 3.95 / 3.95⁵⁴ | 26.6 / 26.6 | 32.7 / 32.7⁵⁴ | 32.4 / 32.4 |
| java-jdbctemplate | default | 1,576¹⁶ / 1,614¹⁶ | 1,523 / 1,529¹⁶ | 2,002⁴⁷ / 2,004⁴⁷˒⁵⁴ | 1,937 / 1,935¹⁶ | 672⁴⁷ / 672⁴⁷˒⁵⁴ | 33.2 / 33.7¹⁶ | 31.4¹⁶˒⁴⁷ / 32.3¹⁶˒⁴⁷˒⁵⁴ | 1,935¹⁶ / 1,966 | 297¹⁶˒⁴⁷ / 302¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jdbctemplate | tuned | 1,563¹⁶ / 1,561¹⁶ | 1,491 / 1,528¹⁶ | 2,003⁴⁷ / 2,003⁴⁷˒⁵⁴ | 1,934 / 1,926¹⁶ | 675¹⁶˒⁴⁷ / 682⁴⁷˒⁵⁴ | 34¹⁶ / 32.9¹⁶ | 32.5¹⁶˒⁴⁷ / 31.6¹⁶˒⁴⁷˒⁵⁴ | 1,938¹⁶ / 1,953 | 311⁴⁷ / 299⁴⁷˒⁵⁴ | n/a / n/a |
| java-jooq | default | 1,604¹⁶ / 1,515¹⁶ | 1,466¹⁶ / 1,556¹⁶ | 2,039⁴⁷ / 2,041⁴⁷˒⁵⁴ | 1,955¹⁶ / 1,951¹⁶ | 605¹⁶˒⁴⁷ / 600¹⁶˒⁴⁷˒⁵⁴ | 48.3¹⁶ / 49.6¹⁶ | 45.8¹⁶˒⁴⁷ / 45¹⁶˒⁴⁷˒⁵⁴ | 1,947¹⁶ / 1,942¹⁶ | 286¹⁶˒⁴⁷ / 291¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-jooq | tuned | 1,624¹⁶ / 1,543¹⁶ | 1,553 / 1,567 | 2,038⁴⁷ / 2,038⁴⁷˒⁵⁴ | 1,958¹⁶ / 1,952¹⁶ | 620¹⁶˒⁴⁷ / 622¹⁶˒⁴⁷˒⁵⁴ | 47¹⁶ / 47.8¹⁶ | 46.5¹⁶˒⁴⁷ / 45.9¹⁶˒⁴⁷˒⁵⁴ | 1,961¹⁶ / 1,940¹⁶ | 319¹⁶˒⁴⁷ / 310¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-hibernate | default | 1,605¹⁶ / 1,754¹⁶ | 1,664¹⁶ / 1,563¹⁶ | 1,987⁴⁷ / 1,986⁴⁷˒⁵⁴ | 1,903¹⁶ / 1,888¹⁶ | 610¹⁶˒⁴⁷ / 596⁴⁷˒⁵⁴ | 16.6¹⁶ / 15.1¹⁶ | 18.9¹⁶˒⁴⁷ / 17.1¹⁶˒⁴⁷˒⁵⁴ | 1,890¹⁶ / 1,907¹⁶ | 299¹⁶˒⁴⁷ / 301¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| java-hibernate | tuned | 1,565¹⁶ / 1,571 | 1,581¹⁶ / 1,510¹⁶ | 1,991⁴⁷ / 1,990⁴⁷˒⁵⁴ | 1,887 / 1,893¹⁶ | 593¹⁶˒⁴⁷ / 592¹⁶˒⁴⁷˒⁵⁴ | 9.48¹⁶ / 14.4¹⁶ | 13.9¹⁶˒⁴⁷ / 21.7¹⁶˒⁴⁷˒⁵⁴ | 1,906¹⁶ / 1,900¹⁶ | 299¹⁶˒⁴⁷ / 301¹⁶˒⁴⁷˒⁵⁴ | n/a / n/a |
| go-sqlx | default | 218 / 220 | 216 / 218 | 205 / 211⁵⁴ | 26.5 / 26.5 | 22.8 / 28.1⁵⁴ | 5.72 / 5.56 | 6.21 / 6.05⁵⁴ | 22.4 / 21.8 | 19.7 / 22.7⁵⁴ | 37.6 / 37.8 |
| go-sqlx | tuned | 218 / 219 | 220 / 220 | 206 / 222⁵⁴ | 26.6 / 26.8 | 22.8 / 30.5⁵⁴ | 5.61 / 5.57 | 6.16 / 6.1⁵⁴ | 21.7 / 21.8 | 19.8 / 22⁵⁴ | 45.4 / 37.3 |
| go-gorm | default | 218 / 219 | 220 / 220 | 203 / 227⁵⁴ | 27 / 26.9 | 23 / 28.1⁵⁴ | 5.86 / 6.05 | 6.16 / 6.19⁵⁴ | 22 / 22.7 | 20.4 / 22.9⁵⁴ | 38.8 / 38 |
| go-gorm | tuned | 219 / 219 | 219 / 220 | 205 / 222⁵⁴ | 26.9 / 26.6 | 22.5 / 25.6⁵⁴ | 5.82 / 5.88 | 6.11 / 6.02⁵⁴ | 22.4 / 21.9 | 19.9 / 21.9⁵⁴ | 45.3 / 37.6 |
| node-knex | default | 519¹⁶ / 523¹⁶ | 268¹⁶ / 314¹⁶ | 287 / 301⁵⁴ | 137¹⁶ / 125¹⁶ | 144 / 162⁵⁴ | 81.2 / 81.8 | 97.5¹⁶ / 99⁵⁴ | 141 / 140 | 133 / 155⁵⁴ | 214 / 204 |
| node-drizzle | default | 502¹⁶ / 540¹⁶ | 366¹⁶ / 387¹⁶ | 341 / 330⁵⁴ | 152 / 133 | 137 / 160⁵⁴ | 89.6¹⁶ / 102¹⁶ | 104¹⁶ / 99.4⁵⁴ | 187¹⁶ / 187 | 138 / 157⁵⁴ | 212 / 212 |
| node-drizzle | tuned | 512¹⁶ / 543¹⁶ | 382¹⁶ / 373¹⁶ | 347 / 336⁵⁴ | 153 / 155 | 143 / 152⁵⁴ | 95.1¹⁶ / 108¹⁶ | 99.3 / 103⁵⁴ | 183 / 182 | 139 / 161⁵⁴ | 140 / 212 |
| node-typeorm | default | 542¹⁶˒⁵⁰ / 516¹⁶˒⁵⁰ | 359¹⁶˒⁵⁰ / 295¹⁶˒⁵⁰ | 321⁵⁰ / 250⁵⁰˒⁵⁴ | 163⁵⁰ / 163⁵⁰ | 139⁵⁰ / 148⁵⁰˒⁵⁴ | 114¹⁶˒⁵⁰ / 116¹⁶˒⁵⁰ | 126⁵⁰ / 115⁵⁰˒⁵⁴ | 183⁵⁰ / 216¹⁶˒⁵⁰ | 138⁵⁰ / 160⁵⁰˒⁵⁴ | 121⁵⁰ / 132⁵⁰ |
| node-typeorm | tuned | 541¹⁶˒⁵⁰ / 573¹⁶˒⁵⁰ | 307¹⁶˒⁵⁰ / 287¹⁶˒⁵⁰ | 334⁵⁰ / 298⁵⁰˒⁵⁴ | 162⁵⁰ / 182⁵⁰ | 139⁵⁰ / 151⁵⁰˒⁵⁴ | 118¹⁶˒⁵⁰ / 114¹⁶˒⁵⁰ | 116⁵⁰ / 108⁵⁰˒⁵⁴ | 213⁵⁰ / 206⁵⁰ | 135⁵⁰ / 157⁵⁰˒⁵⁴ | 123⁵⁰ / 216⁵⁰ |
| node-sequelize | default | 581¹⁶ / 529¹⁶ | 316¹⁶ / 290¹⁶ | 330 / 244⁵⁴ | 122 / 125 | 149 / 149¹⁶˒⁵⁴ | 83.2 / 82.1 | 61 / 97.5¹⁶˒⁵⁴ | 144¹⁶ / 146¹⁶ | 128 / 156⁵⁴ | 116 / 119 |
| node-sequelize | tuned | 572¹⁶ / 604 | 297¹⁶ / 316¹⁶ | 323 / 242⁵⁴ | 129 / 122 | 149 / 146¹⁶˒⁵⁴ | 73.6 / 77.3 | 118 / 106⁵⁴ | 149¹⁶ / 155¹⁶ | 130 / 150⁵⁴ | 119 / 119 |
| node-prisma | default | 511¹⁶ / 548¹⁶ | 341¹⁶ / 314¹⁶ | 512 / 606⁵⁴ | 156 / 159 | 198 / 194⁵⁴ | 107¹⁶ / 112¹⁶ | 132 / 127⁵⁴ | 172 / 206 | 177 / 164⁵⁴ | 120 / 121 |
| node-prisma | tuned | 539¹⁶ / 517 | 316¹⁶ / 329¹⁶ | 499 / 549⁵⁴ | 160 / 179 | 205 / 196⁵⁴ | 110¹⁶ / 110¹⁶ | 134 / 134⁵⁴ | 174 / 216 | 177 / 171⁵⁴ | 120 / 135 |
| dotnet-dapper | default | 2,078¹⁶˒⁴⁵ / 1,954¹⁶˒⁴⁵ | 2,081¹⁶˒⁴⁵ / 2,079¹⁶˒⁴⁵ | 933¹⁶˒⁴⁵ / 968⁴⁵˒⁵⁴ | 129¹⁶˒⁴⁵ / 135⁴⁵ | 61.3⁴⁵ / 68.3⁴⁵˒⁵⁴ | 37.3⁴⁵ / 37.5⁴⁵ | 30.7⁴⁵ / 30.8¹⁶˒⁴⁵˒⁵⁴ | 154¹⁶˒⁴⁵ / 152¹⁶˒⁴⁵ | 84.5¹⁶˒⁴⁵ / 84⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 1,916¹⁶˒⁴⁵ / 2,014¹⁶˒⁴⁵ | 2,016¹⁶˒⁴⁵ / 2,048¹⁶˒⁴⁵ | 931¹⁶˒⁴⁵ / 963⁴⁵˒⁵⁴ | 134⁴⁵ / 135⁴⁵ | 71.2⁴⁵ / 69¹⁶˒⁴⁵˒⁵⁴ | 36.5⁴⁵ / 37.3⁴⁵ | 30.7⁴⁵ / 30.7⁴⁵˒⁵⁴ | 183¹⁶˒⁴⁵ / 182¹⁶˒⁴⁵ | 83.1¹⁶˒⁴⁵ / 83⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 2,115¹⁶˒⁴⁵ / 2,078¹⁶˒⁴⁵ | 2,080¹⁶˒⁴⁵ / 2,043¹⁶˒⁴⁵ | 934¹⁶˒⁴⁵ / 929⁴⁵˒⁵⁴ | 125¹⁶˒⁴⁵ / 128⁴⁵ | 68.3⁴⁵ / 56.5⁴⁵˒⁵⁴ | 29.3⁴⁵ / 29.3⁴⁵ | 27.8⁴⁵ / 24.8⁴⁵˒⁵⁴ | 162¹⁶˒⁴⁵ / 153¹⁶˒⁴⁵ | 77.1¹⁶˒⁴⁵ / 76.5⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 2,074¹⁶˒⁴⁵ / 2,018¹⁶˒⁴⁵ | 2,078¹⁶˒⁴⁵ / 2,077¹⁶˒⁴⁵ | 926¹⁶˒⁴⁵ / 964⁴⁵˒⁵⁴ | 129¹⁶˒⁴⁵ / 122⁴⁵ | 67.7⁴⁵ / 64.6⁴⁵˒⁵⁴ | 29.6⁴⁵ / 29.5⁴⁵ | 24.9⁴⁵ / 24.6¹⁶˒⁴⁵˒⁵⁴ | 158¹⁶˒⁴⁵ / 177¹⁶˒⁴⁵ | 79.6¹⁶˒⁴⁵ / 77.1⁴⁵˒⁵⁴ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 217 / 217 | 217 / 217 | 296 / 296⁵⁴ | 22.5 / 22.5 | 33.1 / 33.1⁵⁴ | 2.18 / 2.18 | 3.08 / 3.08⁵⁴ | 18.3 / 18.3 | 25.8 / 25.8⁵⁴ | n/a / n/a |
| php-dbal | tuned | 217 / 217 | 217 / 217 | 296 / 296⁵⁴ | 22.5 / 22.5 | 33.1 / 33.1⁵⁴ | 2.18 / 2.18 | 3.08 / 3.08⁵⁴ | 18.3 / 18.3 | 25.8 / 25.8⁵⁴ | n/a / n/a |
| php-doctrine-orm | default | 219 / 219 | 219 / 219 | 298 / 298⁵⁴ | 24.6 / 24.6 | 35.2 / 35.2⁵⁴ | 4.75 / 4.75 | 5.67 / 5.67⁵⁴ | 20.6 / 20.6 | 28.2 / 28.2⁵⁴ | n/a / n/a |
| php-doctrine-orm | tuned | 219 / 219 | 219 / 219 | 298 / 298⁵⁴ | 24.6 / 24.6 | 35.2 / 35.2⁵⁴ | 4.75 / 4.75 | 5.67 / 5.67⁵⁴ | 20.6 / 20.6 | 28.2 / 28.2⁵⁴ | n/a / n/a |
| php-eloquent | default | 219 / 219 | 219 / 219 | 298 / 298⁵⁴ | 24.4 / 24.4 | 35.2 / 35.2⁵⁴ | 3.92 / 3.92 | 4.9 / 4.9⁵⁴ | 20.5 / 20.5 | 27.9 / 28⁵⁴ | n/a / n/a |
| php-eloquent | tuned | 219 / 219 | 219 / 219 | 298 / 298⁵⁴ | 24.4 / 24.4 | 35.2 / 35.2⁵⁴ | 3.92 / 3.92 | 4.9 / 4.9⁵⁴ | 20.5 / 20.5 | 28 / 28⁵⁴ | n/a / n/a |
| rb-sequel | default | 645¹⁶ / 641¹⁶ | 644¹⁶ / 643¹⁶ | 644¹⁶ / 645¹⁶˒⁵⁴ | 87.9 / 88.1 | 87.8 / 87.7⁵⁴ | 15.1 / 13.8 | 15.1 / 14.9⁵⁴ | 81.6 / 81 | 80.8 / 81.5⁵⁴ | 152 / 151 |
| rb-sequel | tuned | 313¹⁶ / 312¹⁶ | 312¹⁶ / 313¹⁶ | 459¹⁶ / 467¹⁶˒⁵⁴ | 81.6 / 81.1 | 110 / 110⁵⁴ | 17.1 / 17.1 | 22.5 / 22.5⁵⁴ | 90.8 / 90.9 | 104 / 104⁵⁴ | 108 / 107 |
| rb-activerecord | default | 984¹⁶ / 986¹⁶ | 984¹⁶ / 987¹⁶ | 1,250¹⁶ / 1,249¹⁶˒⁵⁴ | 110 / 110 | 113 / 124⁵⁴ | 22.3 / 22.3 | 26.7 / 26.7⁵⁴ | 89.4 / 89.4 | 99.9 / 99.8⁵⁴ | 239 / 223 |
| rb-activerecord | tuned | 316¹⁶ / 315¹⁶ | 421¹⁶ / 314¹⁶ | 605¹⁶ / 605¹⁶˒⁵⁴ | 93.9 / 89.2 | 115 / 115⁵⁴ | 18.2 / 18.2 | 29.5 / 29.5¹⁶˒⁵⁴ | 73.2 / 67.9 | 123 / 111⁵⁴ | 75.5 / 75.6 |
| rust-diesel | default | 411 / 411 | 411 / 411 | 411 / 411⁵⁴ | 41.5 / 41.5 | 41.5 / 41.5⁵⁴ | 4.84 / 4.84 | 4.84 / 4.84⁵⁴ | 34.6 / 34.6 | 34.6 / 34.6⁵⁴ | 41.5 / 41.5 |
| rust-diesel | tuned | 215 / 215 | 215 / 215 | 196 / 196⁵⁴ | 21.7 / 21.7 | 19.8 / 19.8⁵⁴ | 2.3 / 2.3 | 2.06 / 2.06⁵⁴ | 17.8 / 17.8 | 16.3 / 16.3⁵⁴ | 21.7 / 21.7 |
| rust-seaorm | default | n/a⁵¹ / n/a⁵¹ | n/a⁵¹ / n/a⁵¹ | 168⁵¹ / 164⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 13.2⁵¹ / 13.2⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 2.26⁵¹ / 2.36⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 12.4⁵¹ / 12.4⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ |
| rust-seaorm | tuned | n/a⁵¹ / n/a⁵¹ | n/a⁵¹ / n/a⁵¹ | 167⁵¹ / 144⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 13.1⁵¹ / 13.1⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 2.23⁵¹ / 2.1⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ | 12.3⁵¹ / 12.4⁵¹˒⁵⁴ | n/a⁵¹ / n/a⁵¹ |

¹⁶ **Warm-up did not fully settle.** In at least one of the 5 processes the per-iteration cost never came within 5% for 3 iterations in a row before the 40-iteration cap, usually because of garbage collection. The figure is the median of steady-state iterations, but treat small differences as approximate.  
⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁴⁷ **Prepared statements switch to binary transfer.** pgjdbc sends a PreparedStatement in binary format after prepareThreshold (5) executions, so bytea arrives raw. The frameworks read through prepared statements; the pgjdbc driver cell uses a plain Statement (text format, hex decoding), which is why the frameworks cost less here. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
⁵¹ **SeaORM and jsonb.** SeaORM 2.0.4 cannot read a jsonb column as String (mismatched types); only as Json, which parses every value. The text-document cells are n/a, as on MySQL.  
⁵⁴ **PG 19 sends bytea faster.** PostgreSQL 19 spends about a third of PG 18's server CPU sending bytea values (100 KB, binary format: 355 vs 1,050 ns/KB). Client CPU is unchanged except for drivers whose CPU follows server timing (Npgsql).  

### T6 — memory growth since connect, MB (PG 18 / PG 19)

| stack | config | batch | multiparam | sqltext | copy |
|---|---|---|---|---|---|
| py-sqlalchemy-core | default | 1.21 / 1.21 | 5.84 / 5.81 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-core | tuned | 1.21 / 1.21 | 5.83 / 5.81 | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | default | 4.65 / 4.65 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-sqlalchemy-orm | tuned | 1.7 / 1.7 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-django-orm | default | 1.44 / 1.43 | n/a / n/a | n/a / n/a | n/a / n/a |
| py-django-orm | tuned | 1.42 / 1.42 | n/a / n/a | n/a / n/a | n/a / n/a |
| java-jdbctemplate | default | 42.2 / 41.7 | 40.4 / 41.3 | n/a / n/a | n/a / n/a |
| java-jdbctemplate | tuned | 45.8 / 42.1 | 41.1 / 42.5 | n/a / n/a | n/a / n/a |
| java-jooq | default | 51.9 / 52.2 | 54.9 / 53.9 | n/a / n/a | n/a / n/a |
| java-jooq | tuned | 52.8 / 53 | 52.9 / 57.6 | n/a / n/a | n/a / n/a |
| java-hibernate | default | 30.5 / 29.2 | n/a / n/a | n/a / n/a | n/a / n/a |
| java-hibernate | tuned | 9.71 / 10.7 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | default | 6.16 / 5.99 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-sqlx | tuned | 6.18 / 6.28 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | default | 5.09 / 5.09 | n/a / n/a | n/a / n/a | n/a / n/a |
| go-gorm | tuned | 5.03 / 4.97 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-knex | default | 68.4 / 68.2 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-drizzle | default | 112 / 79 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-drizzle | tuned | 111 / 114 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-typeorm | default | 139⁵⁰ / 137⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-typeorm | tuned | 118⁵⁰ / 116⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ | n/a⁵⁰ / n/a⁵⁰ |
| node-sequelize | default | 107 / 106 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-sequelize | tuned | 58.1 / 57.1 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | default | 522 / 524 | n/a / n/a | n/a / n/a | n/a / n/a |
| node-prisma | tuned | 521 / 526 | n/a / n/a | n/a / n/a | n/a / n/a |
| dotnet-dapper | default | 33.9⁴⁵ / 32.8⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-dapper | tuned | 32.3⁴⁵ / 33.1⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | default | 38.1⁴⁵ / 45.3⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| dotnet-efcore | tuned | 38.2⁴⁵ / 39.8⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ | n/a⁴⁵ / n/a⁴⁵ |
| php-dbal | default | 0 / 0 | 1.17 / 1.17 | n/a / n/a | n/a / n/a |
| php-dbal | tuned | 0 / 0 | 1.17 / 1.17 | n/a / n/a | n/a / n/a |
| php-doctrine-orm | default | 3.73 / 3.73 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-doctrine-orm | tuned | 3.73 / 3.73 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-eloquent | default | 3.98 / 3.98 | n/a / n/a | n/a / n/a | n/a / n/a |
| php-eloquent | tuned | 3.98 / 3.98 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-sequel | default | 3.51 / 3.52 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-sequel | tuned | 2.34 / 2.34 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-activerecord | default | 15.4 / 15.2 | n/a / n/a | n/a / n/a | n/a / n/a |
| rb-activerecord | tuned | 6.25 / 6.23 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | default | 0.809 / 0.809 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-diesel | tuned | 0.809 / 0.809 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | default | 1.46 / 1.44 | n/a / n/a | n/a / n/a | n/a / n/a |
| rust-seaorm | tuned | 1.33 / 1.45 | n/a / n/a | n/a / n/a | n/a / n/a |

⁴⁵ **Npgsql's CPU follows the server's timing.** Npgsql's synchronous API runs on .NET's async socket engine: a completed receive is handed from the socket thread to a thread-pool worker and back, and the waiting threads spin (sched_yield) before sleeping. Client CPU is therefore about equal to wall time and grows with server latency; results vary between servers and runs more than for other drivers. (Validation report: reports/validation.md.)  
⁵⁰ **TypeORM and pg-native.** TypeORM switches to node-postgres's native (libpq) client whenever pg-native is installed; that client ignores ssl: false and negotiates TLS. Measured with nativeDriver: false, on the JavaScript client like the other Node.js frameworks.  
