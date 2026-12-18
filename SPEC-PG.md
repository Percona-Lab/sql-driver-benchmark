# PostgreSQL driver overhead benchmark — specification

Same goal, host, harness, tests, touch rules, steady-state rules and reporting as the MySQL/MariaDB benchmark
([SPEC.md](SPEC.md)); this file lists only what differs for PostgreSQL. Results share one data model, so the same
framework or the same kind of driver can be compared across MySQL and PostgreSQL on identical hardware.

## 1. Servers

| Item | Value |
|---|---|
| Servers | Percona Distribution for PostgreSQL 18.7.1 (`pg18`, port 5432) and 19.0.1 (`pg19`, port 5433), apt, one cluster each; only one database server of any kind runs at a time (`dbctl.sh start pg18\|pg19`). CPUs 1–3 (systemd `CPUAffinity`) like mysqld |
| Server config | `shared_buffers=16GB` (all data in memory), `synchronous_commit=off` (MySQL: `innodb_flush_log_at_trx_commit=2`), `wal_level=minimal`, `max_wal_senders=0` (MySQL: binlog off), `max_wal_size=64GB`, `checkpoint_timeout=30min`, everything else default ([host/06-postgres.sh](host/06-postgres.sh)). Identical for every stack |
| Auth | `bench`: SCRAM-SHA-256 (the default, 4,096 iterations) over TCP and the Unix socket; `bench_trust`: trust (T1 `@trust` variant) |
| TLS | the same ECDSA P-256 certificate and CA as the MySQL servers; TLS 1.3 negotiated |
| Server CPU | every connection has its own backend process, so server CPU per iteration is read from the service cgroup (`cpu.stat` `usage_usec`) instead of the server PID |
| Client library | libpq 19.0.1 (PPG 19) for every libpq-based stack |

## 2. Data

[orchestrator/load_pg.py](orchestrator/load_pg.py) creates the same tables with the same rows and values. Type
mapping: `INT`→`integer`, `BIGINT`→`bigint`, `DECIMAL(15,2)`→`numeric(15,2)`, `DOUBLE`→`double precision`,
`VARCHAR(n)`→`varchar(n)`, `DATETIME(6)`→`timestamp(6)`, `DATE`→`date`, `TINYINT`→`smallint`, `JSON`→`jsonb`
(stored binary and converted to text on every read, like MySQL's JSON; the text it returns is 10% larger than the
stored document because of added spaces), `LONGBLOB`→`bytea`. Tables are vacuumed and frozen after loading.

## 3. Test variants

| Test | PostgreSQL variants |
|---|---|
| T1 | `tcp`, `tls` (`sslmode=require`), `tls-verify` (`verify-full` with the CA), `tls-direct` (`sslnegotiation=direct`, PostgreSQL 17+: TLS starts at once, without the SSLRequest round trip), `socket`, `tcp@trust` (trust authentication). No TLS session resumption: the server disables session caching and tickets. |
| T2 | `literal` = simple query protocol with the id in the SQL text; `param` = the driver's parameter API (extended protocol with an unnamed statement in most drivers, client-side interpolation where that is the driver's default); `prepared` = a named server-side prepared statement, prepared once |
| T3, T4 | `text`/`binary` = result format of the extended protocol (where a driver offers no choice, the variant it cannot do is n/a); `buffered` = the whole result before the first row; `streamed` = rows handed over as they arrive (libpq single-row or chunked mode, or the driver's documented streaming API, e.g. JDBC `fetchSize` in a transaction, a server-side cursor in psycopg) |
| T5 | `doc` = `jsonb`, `doc_bin` = `bytea` (hex-encoded in text format and decoded by the driver or application; raw in binary format) |
| T6 | `sqltext`, `multiparam` (one statement with 4,000 parameters; PostgreSQL allows 65,535), `batch` (the driver's batch API: pipeline mode, `executemany`, JDBC batches, …), `copy` (`COPY t_bulk FROM STDIN` through the driver's copy API, 1,000 rows per COPY) |

The touch rules, checksums, iteration counts, warm-up rules and the `default`/`tuned` split (driver and framework
options only) are those of the MySQL benchmark.

## 4. Drivers

| Language | Drivers (stack) |
|---|---|
| C / C++ | libpq 19 (`c-libpq`), libpqxx 8.0 (`cpp-libpqxx`, built from source: Ubuntu's 7.10.0 package double-frees at exit) |
| Python | psycopg2 2.9 (`py-psycopg2`), psycopg 3.3 C implementation (`py-psycopg`) and pure Python (`py-psycopg-pure`, same libpq), pg8000 1.31 (`py-pg8000`) |
| Go | pgx v5 native API (`go-pgx`) and through `database/sql` (`go-pgx-stdlib`), lib/pq (`go-lib-pq`) |
| Java | pgjdbc 42.7 (`java-pgjdbc`) |
| Node.js | node-postgres (`node-pg`), node-postgres with its libpq binding (`node-pg-native`), postgres.js (`node-postgres-js`) |
| PHP | pgsql extension (`php-pgsql`), PDO_pgsql (`php-pdo-pgsql`), both on libpq |
| Ruby | pg gem 1.7, built from source against libpq 19 (`rb-pg`; the precompiled gem bundles its own libpq 18) |
| .NET | Npgsql 10.0.4 (`dotnet-npgsql`; 10.x is the newest whose EF Core provider runs on .NET 10 LTS) |
| Rust | postgres crate 0.19 (`rust-postgres`), sqlx 0.9 PostgreSQL driver (`rust-sqlx`, same library as on MySQL) |
| Tier 3 | asyncpg (`py-asyncpg`), psycopg async (`py-psycopg-async`), tokio-postgres (`rust-tokio-postgres`), r2dbc-postgresql (`java-r2dbc-postgresql`), DBD::Pg 3.21 (`perl-dbd-pg`), psqlODBC (`odbc-psqlodbc`) |

Driver-specific choices are listed at the top of each runner (stacks/*/pg.*): which call each variant uses, what is
n/a and why. jsonb: drivers that parse jsonb into objects by default are given their text decoder for T5 (the touch
rule reads the text); the `-parse` variant then parses with the language's JSON library, as on MySQL.

## 5. Frameworks

The same 22 frameworks and the same code paths as on MySQL, each on a PostgreSQL driver measured above, which is its
driver for the framework-tax comparison:

| Framework | PostgreSQL driver underneath |
|---|---|
| SQLAlchemy Core/ORM, Django ORM | psycopg 3 (`postgresql+psycopg`; Django's backend uses psycopg 3 when installed) |
| Hibernate, jOOQ, JdbcTemplate | pgjdbc |
| sqlx (Go), GORM | pgx through `database/sql` (what gorm.io/driver/postgres uses) |
| Knex, Sequelize, TypeORM, Drizzle, Prisma | node-postgres (Prisma through `@prisma/adapter-pg`) |
| Doctrine DBAL/ORM, Eloquent | PDO_pgsql |
| ActiveRecord, Sequel | pg gem |
| Dapper, EF Core | Npgsql (EF Core 10 with Npgsql.EntityFrameworkCore.PostgreSQL 10) |
| Diesel, SeaORM | libpq (Diesel's postgres backend), sqlx PostgreSQL driver |

Streaming reads that MySQL drivers do with a single option need a transaction and a fetch size with pgjdbc (the Java
frameworks' streamed reads run in a transaction) and a cursor in Sequel (`use_cursor`; `stream` needs sequel_pg).
COPY is a driver API: frameworks are measured on their bulk-insert path (T6 batch) as on MySQL.

## 6. Run notes

Timed runs 2026-12-04 → 2026-12-13, profiling pass (PG 18, one process per cell, `perf record` as for MySQL) 2026-12-14.
Ubuntu's unattended upgrades restarted PostgreSQL once during the run (the cells it interrupted were rerun) and applied
patch releases of glibc, PHP and the .NET runtime; they were disabled on the host afterwards. Validation and the runner
fixes it led to: [reports/validation.md](reports/validation.md#postgresql).
