# Where the client CPU goes — PostgreSQL profiles

> **AI-generated results.** Profiles were collected, classified and summarized with an AI assistant (Claude); the classification rules are heuristics over function and library names (`orchestrator/profile_report.py`). Spot-check anything that matters against the flame graphs.

Same method as the [MySQL profiles](profiles.md): one steady-state process per cell, `perf record` of the measured iterations only, on PostgreSQL 18 with the default configuration; libpq is resolved with Percona's `libpq5-dbgsym` matching the measured build. The column *scram* is the client side of the SCRAM-SHA-256 login (every sample under a PBKDF2/HMAC/SCRAM frame, including SHA-256 inlined into other code). Other columns as in the MySQL report.

## Findings

- **libpq's SCRAM login:** 96.3% of a libpq connect is `scram_SaltedPassword`; 77.4% is `pg_hmac_init`, called in each of the 4,096 PBKDF2 rounds, and 52.4% is OpenSSL 3 looking up SHA-256 by name inside it (`EVP_MD_fetch`); SHA-256 itself is 19.9%. pgx spends 91.6% of a much cheaper connect in the same PBKDF2.
- **Npgsql:** in a point select, 51.4% of samples are on .NET thread-pool workers and 11.9% on the socket engine thread; 36.2% is `sched_yield` (threads spinning before they sleep). The synchronous API waits through the async socket engine.
- **bytea in text format:** `PQunescapeBytea` is 64.2% of libpq's CPU when it reads 100 KB values.

## Plain connect (SCRAM-SHA-256 login)

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (tcp) | 1 |  |  |  | 97 |  | 0 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/c-libpq/T1-tcp-default-0.svg) |
| cpp-libpqxx (tcp) | 1 |  |  |  | 97 |  | 0 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T1-tcp-default-0.svg) |
| dotnet-npgsql (tcp) | 6 |  | 0 |  | 66 | 0 | 1 | 1 |  |  | 13 | 12 | 73 |  | 5 | 21 | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T1-tcp-default-0.svg) |
| go-lib-pq (tcp) | 2 |  |  |  | 91 |  | 1 | 1 |  |  | 2 | 3 | 97 |  |  | 3 | [svg](../results/profiles/svg/pg18/go-lib-pq/T1-tcp-default-0.svg) |
| go-pgx (tcp) | 3 |  | 1 |  | 89 |  | 2 | 1 |  |  | 2 | 3 | 96 |  |  | 4 | [svg](../results/profiles/svg/pg18/go-pgx/T1-tcp-default-0.svg) |
| go-pgx-stdlib (tcp) | 3 |  | 1 |  | 89 |  | 1 | 1 |  |  | 2 | 3 | 96 |  |  | 4 | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T1-tcp-default-0.svg) |
| java-pgjdbc (tcp) | 2 |  |  |  | 94 |  | 1 | 1 |  |  |  | 1 | 99 |  |  | 1 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T1-tcp-default-0.svg) |
| java-r2dbc-postgresql (tcp) | 21 |  | 2 |  | 71 |  | 2 | 1 |  |  | 1 | 2 | 90 |  |  | 10 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T1-tcp-default-0.svg) |
| node-pg (tcp) | 3 |  | 2 | 11 | 72 | 1 | 2 | 2 |  |  | 3 | 4 | 12 |  | 0 | 87 | [svg](../results/profiles/svg/pg18/node-pg/T1-tcp-default-0.svg) |
| node-pg-native (tcp) | 1 |  | 1 | 1 | 95 |  | 1 |  |  |  |  | 1 | 99 |  |  | 1 | [svg](../results/profiles/svg/pg18/node-pg-native/T1-tcp-default-0.svg) |
| node-postgres-js (tcp) | 10 |  | 15 | 52 |  | 2 | 5 | 4 |  |  | 3 | 9 | 61 |  | 2 | 37 | [svg](../results/profiles/svg/pg18/node-postgres-js/T1-tcp-default-0.svg) |
| odbc-psqlodbc (tcp) | 4 |  | 1 |  | 92 |  | 1 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T1-tcp-default-0.svg) |
| perl-dbd-pg (tcp) | 2 |  |  |  | 95 |  | 0 |  |  |  |  | 1 | 99 |  |  | 1 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T1-tcp-default-0.svg) |
| php-pdo-pgsql (tcp) | 1 |  |  |  | 97 |  | 1 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T1-tcp-default-0.svg) |
| php-pgsql (tcp) | 1 |  |  |  | 97 |  | 0 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/php-pgsql/T1-tcp-default-0.svg) |
| py-asyncpg (tcp) | 5 |  | 1 | 14 | 72 |  | 2 | 2 |  |  | 1 | 4 | 90 |  | 9 | 1 | [svg](../results/profiles/svg/pg18/py-asyncpg/T1-tcp-default-0.svg) |
| py-pg8000 (tcp) | 2 |  | 1 | 8 | 84 |  | 2 | 1 |  |  |  | 2 | 15 |  | 85 |  | [svg](../results/profiles/svg/pg18/py-pg8000/T1-tcp-default-0.svg) |
| py-psycopg (tcp) | 1 |  | 1 | 2 | 94 |  | 1 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/py-psycopg/T1-tcp-default-0.svg) |
| py-psycopg-async (tcp) | 2 |  | 1 | 3 | 92 |  |  |  |  |  |  | 1 | 99 |  | 1 |  | [svg](../results/profiles/svg/pg18/py-psycopg-async/T1-tcp-default-0.svg) |
| py-psycopg-pure (tcp) | 3 |  | 1 | 5 | 89 |  | 1 | 0 |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T1-tcp-default-0.svg) |
| py-psycopg2 (tcp) | 1 |  | 0 | 0 | 96 |  | 0 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/py-psycopg2/T1-tcp-default-0.svg) |
| rb-pg (tcp) | 3 |  | 1 | 2 | 92 |  | 1 |  |  |  |  | 1 | 97 |  | 2 |  | [svg](../results/profiles/svg/pg18/rb-pg/T1-tcp-default-0.svg) |
| rust-postgres (tcp) | 1 |  |  |  | 97 |  | 1 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rust-postgres/T1-tcp-default-0.svg) |
| rust-sqlx (tcp) | 24 |  |  |  | 69 |  | 2 | 1 |  |  | 1 | 3 | 74 |  | 26 |  | [svg](../results/profiles/svg/pg18/rust-sqlx/T1-tcp-default-0.svg) |
| rust-tokio-postgres (tcp) | 1 |  |  |  | 97 |  | 1 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T1-tcp-default-0.svg) |
| java-hibernate (tcp) | 3 |  |  |  | 94 |  | 1 | 1 |  |  |  | 1 | 99 | 1 |  | 1 | [svg](../results/profiles/svg/pg18/java-hibernate/T1-tcp-default-0.svg) |
| py-django-orm (tcp) | 3 |  | 1 | 4 | 89 |  | 1 |  |  |  |  | 1 | 99 | 1 |  |  | [svg](../results/profiles/svg/pg18/py-django-orm/T1-tcp-default-0.svg) |
| py-sqlalchemy-core (tcp) | 2 |  | 1 | 2 | 93 |  | 1 |  |  |  |  | 1 | 99 | 1 |  |  | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T1-tcp-default-0.svg) |
| py-sqlalchemy-orm (tcp) | 2 |  | 1 | 4 | 89 |  | 1 | 0 |  |  |  | 1 | 98 | 2 |  |  | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T1-tcp-default-0.svg) |
| rb-activerecord (tcp) | 9 |  | 4 | 6 | 76 |  | 2 | 1 |  |  | 0 | 2 | 89 | 7 | 4 |  | [svg](../results/profiles/svg/pg18/rb-activerecord/T1-tcp-default-0.svg) |
| rb-sequel (tcp) | 4 |  | 2 | 2 | 89 |  | 1 | 0 |  |  |  | 1 | 97 |  | 3 |  | [svg](../results/profiles/svg/pg18/rb-sequel/T1-tcp-default-0.svg) |
| rust-diesel (tcp) | 1 |  | 0 |  | 96 |  | 1 |  |  |  |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rust-diesel/T1-tcp-default-0.svg) |
| rust-seaorm (tcp) | 24 |  |  |  | 62 |  | 2 | 1 |  |  | 2 | 9 | 70 |  | 30 |  | [svg](../results/profiles/svg/pg18/rust-seaorm/T1-tcp-default-0.svg) |

## Verified TLS connect

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (tls-verify) | 5 |  | 2 |  | 74 | 15 | 1 | 0 |  |  |  | 2 | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/c-libpq/T1-tls-verify-default-0.svg) |
| cpp-libpqxx (tls-verify) | 5 |  | 2 |  | 74 | 15 | 1 | 0 |  |  |  | 2 | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T1-tls-verify-default-0.svg) |
| dotnet-npgsql (tls-verify) | 14 | 1 | 3 |  | 27 | 32 | 2 | 1 |  |  | 10 | 10 | 64 |  | 6 | 30 | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T1-tls-verify-default-0.svg) |
| go-lib-pq (tls-verify) | 12 |  | 2 |  | 59 | 20 | 2 | 1 |  |  | 2 | 3 | 88 |  |  | 12 | [svg](../results/profiles/svg/pg18/go-lib-pq/T1-tls-verify-default-0.svg) |
| go-pgx (tls-verify) | 12 |  | 2 |  | 59 | 20 | 2 | 1 |  |  | 2 | 2 | 87 |  |  | 13 | [svg](../results/profiles/svg/pg18/go-pgx/T1-tls-verify-default-0.svg) |
| go-pgx-stdlib (tls-verify) | 13 |  | 2 |  | 59 | 19 | 2 | 1 |  |  | 2 | 2 | 87 |  |  | 13 | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T1-tls-verify-default-0.svg) |
| java-pgjdbc (tls-verify) | 13 |  |  |  | 41 | 40 | 2 | 1 |  |  | 1 | 2 | 96 |  |  | 3 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T1-tls-verify-default-0.svg) |
| java-r2dbc-postgresql (tls-verify) | 27 |  | 1 |  | 34 | 33 | 2 | 1 |  |  | 1 | 2 | 59 |  |  | 41 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T1-tls-verify-default-0.svg) |
| node-pg (tls-verify) | 7 | 1 | 5 | 28 | 32 | 18 | 3 | 1 |  |  | 2 | 3 | 29 |  |  | 71 | [svg](../results/profiles/svg/pg18/node-pg/T1-tls-verify-default-0.svg) |
| node-pg-native (tls-verify) | 4 |  | 3 | 8 | 70 | 9 | 1 | 1 |  |  | 1 | 2 | 94 |  | 0 | 6 | [svg](../results/profiles/svg/pg18/node-pg-native/T1-tls-verify-default-0.svg) |
| node-postgres-js (tls-verify) | 11 | 1 | 11 | 44 |  | 23 | 4 | 2 |  |  | 1 | 4 | 60 |  |  | 40 | [svg](../results/profiles/svg/pg18/node-postgres-js/T1-tls-verify-default-0.svg) |
| odbc-psqlodbc (tls-verify) | 9 | 0 | 2 |  | 69 | 15 | 2 | 1 |  |  | 0 | 2 | 96 |  |  | 4 | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T1-tls-verify-default-0.svg) |
| perl-dbd-pg (tls-verify) | 7 |  | 2 |  | 72 | 15 | 1 | 1 |  |  |  | 2 | 94 |  |  | 6 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T1-tls-verify-default-0.svg) |
| php-pdo-pgsql (tls-verify) | 5 |  | 2 |  | 74 | 16 | 1 | 0 |  |  |  | 2 | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T1-tls-verify-default-0.svg) |
| php-pgsql (tls-verify) | 5 |  | 2 |  | 74 | 16 | 1 | 1 |  |  |  | 2 | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/php-pgsql/T1-tls-verify-default-0.svg) |
| py-asyncpg (tls-verify) | 12 | 1 | 4 | 15 | 33 | 28 | 3 | 1 |  |  | 1 | 3 | 49 |  | 42 | 9 | [svg](../results/profiles/svg/pg18/py-asyncpg/T1-tls-verify-default-0.svg) |
| py-pg8000 (tls-verify) | 11 | 1 | 2 | 5 | 47 | 28 | 1 | 2 |  |  |  | 2 | 38 |  | 58 | 5 | [svg](../results/profiles/svg/pg18/py-pg8000/T1-tls-verify-default-0.svg) |
| py-psycopg (tls-verify) | 6 | 0 | 2 | 3 | 69 | 15 | 1 | 1 |  |  | 0 | 2 | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/py-psycopg/T1-tls-verify-default-0.svg) |
| py-psycopg-async (tls-verify) | 6 | 0 | 2 | 5 | 67 | 14 | 1 | 1 |  |  | 0 | 2 | 93 |  | 2 | 4 | [svg](../results/profiles/svg/pg18/py-psycopg-async/T1-tls-verify-default-0.svg) |
| py-psycopg-pure (tls-verify) | 7 | 0 | 2 | 5 | 67 | 14 | 1 | 1 |  |  | 0 | 2 | 95 |  |  | 4 | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T1-tls-verify-default-0.svg) |
| py-psycopg2 (tls-verify) | 6 |  | 2 | 1 | 73 | 14 | 1 | 1 |  |  | 0 | 2 | 95 |  |  | 4 | [svg](../results/profiles/svg/pg18/py-psycopg2/T1-tls-verify-default-0.svg) |
| rb-pg (tls-verify) | 7 | 0 | 3 | 2 | 69 | 14 | 1 | 1 |  |  |  | 2 | 92 |  | 3 | 5 | [svg](../results/profiles/svg/pg18/rb-pg/T1-tls-verify-default-0.svg) |
| rust-postgres (tls-verify) | 6 |  | 2 |  | 64 | 22 | 2 | 1 |  |  | 0 | 2 | 91 |  |  | 9 | [svg](../results/profiles/svg/pg18/rust-postgres/T1-tls-verify-default-0.svg) |
| rust-sqlx (tls-verify) | 20 | 1 |  |  | 56 | 14 | 2 | 1 |  |  | 4 | 2 | 69 |  | 22 | 9 | [svg](../results/profiles/svg/pg18/rust-sqlx/T1-tls-verify-default-0.svg) |
| rust-tokio-postgres (tls-verify) | 14 | 2 | 11 |  | 22 | 48 | 1 | 1 |  |  |  | 1 | 37 |  | 60 | 3 | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T1-tls-verify-default-0.svg) |
| java-hibernate (tls-verify) | 17 |  |  |  | 39 | 38 | 2 | 1 |  |  | 1 | 2 | 91 | 1 |  | 8 | [svg](../results/profiles/svg/pg18/java-hibernate/T1-tls-verify-default-0.svg) |
| py-django-orm (tls-verify) | 7 | 0 | 2 | 4 | 66 | 15 | 2 | 1 |  |  | 1 | 2 | 94 | 1 |  | 5 | [svg](../results/profiles/svg/pg18/py-django-orm/T1-tls-verify-default-0.svg) |
| py-sqlalchemy-core (tls-verify) | 6 | 0 | 2 | 4 | 68 | 15 | 1 | 1 |  |  | 0 | 2 | 95 | 1 |  | 4 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T1-tls-verify-default-0.svg) |
| py-sqlalchemy-orm (tls-verify) | 7 | 0 | 2 | 4 | 67 | 15 | 1 | 1 |  |  | 0 | 2 | 93 | 2 |  | 5 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T1-tls-verify-default-0.svg) |
| rb-activerecord (tls-verify) | 11 | 1 | 4 | 5 | 60 | 13 | 2 | 1 |  |  | 1 | 2 | 87 | 6 | 3 | 4 | [svg](../results/profiles/svg/pg18/rb-activerecord/T1-tls-verify-default-0.svg) |
| rb-sequel (tls-verify) | 8 | 0 | 3 | 3 | 67 | 14 | 2 | 1 |  |  | 0 | 2 | 92 |  | 3 | 5 | [svg](../results/profiles/svg/pg18/rb-sequel/T1-tls-verify-default-0.svg) |
| rust-diesel (tls-verify) | 5 |  | 2 |  | 74 | 16 | 1 | 0 |  |  |  | 2 | 94 |  |  | 6 | [svg](../results/profiles/svg/pg18/rust-diesel/T1-tls-verify-default-0.svg) |
| rust-seaorm (tls-verify) | 21 | 1 | 1 |  | 39 | 27 | 2 | 1 |  |  | 3 | 5 | 59 |  | 19 | 22 | [svg](../results/profiles/svg/pg18/rust-seaorm/T1-tls-verify-default-0.svg) |

## Point select

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (literal) | 13 | 1 | 1 |  |  |  | 55 | 6 |  |  | 19 | 5 | 98 |  | 2 | 1 | [svg](../results/profiles/svg/pg18/c-libpq/T2-literal-default-0.svg) |
| cpp-libpqxx (literal) | 14 |  | 3 |  |  |  | 53 | 7 |  |  | 17 | 6 | 99 |  |  | 1 | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T2-literal-default-0.svg) |
| dotnet-npgsql (literal) | 14 |  |  |  |  |  | 10 | 2 |  |  | 50 | 24 | 27 |  | 3 | 70 | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T2-literal-default-0.svg) |
| go-lib-pq (literal) | 28 |  | 3 |  |  |  | 37 | 8 |  |  | 21 | 2 | 63 |  | 8 | 30 | [svg](../results/profiles/svg/pg18/go-lib-pq/T2-literal-default-0.svg) |
| go-pgx (literal) | 26 |  | 2 |  |  |  | 39 | 9 |  |  | 20 | 3 | 72 |  |  | 28 | [svg](../results/profiles/svg/pg18/go-pgx/T2-literal-default-0.svg) |
| go-pgx-stdlib (literal) | 27 |  | 2 |  |  |  | 36 | 8 |  |  | 22 | 4 | 67 |  | 2 | 30 | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T2-literal-default-0.svg) |
| java-pgjdbc (literal) | 23 |  |  |  |  |  | 47 | 10 |  |  | 15 | 4 | 98 |  | 0 | 1 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T2-literal-default-0.svg) |
| java-r2dbc-postgresql (literal) | 40 |  | 1 |  |  |  | 24 | 4 |  |  | 23 | 9 | 30 |  |  | 70 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T2-literal-default-0.svg) |
| node-pg (literal) | 10 |  | 6 | 39 |  |  | 28 | 4 |  |  | 12 | 2 | 60 |  | 3 | 38 | [svg](../results/profiles/svg/pg18/node-pg/T2-literal-default-0.svg) |
| node-pg-native (literal) | 14 | 0 | 2 | 35 |  |  | 25 | 4 |  |  | 10 | 10 | 63 |  | 3 | 35 | [svg](../results/profiles/svg/pg18/node-pg-native/T2-literal-default-0.svg) |
| node-postgres-js (literal) | 13 |  | 4 | 32 |  |  | 32 | 4 |  |  | 13 | 2 | 18 |  | 3 | 79 | [svg](../results/profiles/svg/pg18/node-postgres-js/T2-literal-default-0.svg) |
| odbc-psqlodbc (literal) | 36 | 2 | 7 |  |  |  | 36 | 4 |  |  | 12 | 4 | 99 |  | 1 |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T2-literal-default-0.svg) |
| perl-dbd-pg (literal) | 46 | 1 | 4 |  |  |  | 32 | 3 |  |  | 10 | 4 | 62 |  |  | 38 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T2-literal-default-0.svg) |
| php-pdo-pgsql (literal) | 13 | 1 | 2 | 2 |  |  | 54 | 6 |  |  | 18 | 5 | 96 |  |  | 4 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T2-literal-default-0.svg) |
| php-pgsql (literal) | 13 | 0 | 2 | 2 |  |  | 54 | 6 |  |  | 17 | 5 | 97 |  |  | 3 | [svg](../results/profiles/svg/pg18/php-pgsql/T2-literal-default-0.svg) |
| py-asyncpg (literal) | 18 |  | 4 | 35 |  |  | 13 | 1 | 5 | 15 | 6 | 2 | 50 |  | 46 | 4 | [svg](../results/profiles/svg/pg18/py-asyncpg/T2-literal-default-0.svg) |
| py-pg8000 (literal) | 12 | 1 | 7 | 49 |  |  | 20 | 8 |  |  |  | 2 | 98 |  | 2 |  | [svg](../results/profiles/svg/pg18/py-pg8000/T2-literal-default-0.svg) |
| py-psycopg (literal) | 14 |  | 5 | 42 |  |  | 23 | 3 |  |  | 9 | 2 | 96 |  | 2 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg/T2-literal-default-0.svg) |
| py-psycopg-async (literal) | 14 |  | 6 | 61 |  |  | 10 | 1 |  |  | 4 | 4 | 76 |  | 24 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg-async/T2-literal-default-0.svg) |
| py-psycopg-pure (literal) | 20 | 2 | 6 | 54 |  |  | 10 | 2 |  |  | 4 | 1 | 98 |  | 1 | 0 | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T2-literal-default-0.svg) |
| py-psycopg2 (literal) | 14 | 1 | 4 | 12 |  |  | 45 | 5 |  |  | 16 | 4 | 95 |  | 4 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg2/T2-literal-default-0.svg) |
| rb-pg (literal) | 19 |  | 8 | 4 |  |  | 42 | 8 |  |  | 15 | 4 | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/rb-pg/T2-literal-default-0.svg) |
| rust-postgres (literal) | 30 |  |  |  |  |  | 36 | 17 |  |  | 14 | 3 | 99 |  |  | 0 | [svg](../results/profiles/svg/pg18/rust-postgres/T2-literal-default-0.svg) |
| rust-sqlx (literal) | 29 | 1 | 1 |  |  |  | 43 | 8 |  |  | 14 | 4 | 75 |  | 24 | 1 | [svg](../results/profiles/svg/pg18/rust-sqlx/T2-literal-default-0.svg) |
| rust-tokio-postgres (literal) | 31 |  | 1 |  |  |  | 30 | 19 |  |  | 16 | 3 | 72 |  | 27 | 1 | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T2-literal-default-0.svg) |
| dotnet-dapper (param) | 17 |  |  |  |  |  | 12 | 2 |  |  | 46 | 22 | 31 | 1 | 3 | 64 | [svg](../results/profiles/svg/pg18/dotnet-dapper/T2-param-default-0.svg) |
| dotnet-efcore (param) | 32 |  |  | 0 |  |  | 8 | 1 |  |  | 37 | 21 | 22 | 18 | 5 | 56 | [svg](../results/profiles/svg/pg18/dotnet-efcore/T2-param-default-0.svg) |
| go-gorm (param) | 46 | 1 | 8 |  |  |  | 23 | 6 |  |  | 13 | 3 | 49 | 28 |  | 23 | [svg](../results/profiles/svg/pg18/go-gorm/T2-param-default-0.svg) |
| go-sqlx (param) | 38 |  | 4 |  |  |  | 33 | 7 |  |  | 16 | 2 | 63 | 12 |  | 25 | [svg](../results/profiles/svg/pg18/go-sqlx/T2-param-default-0.svg) |
| java-hibernate (param) | 29 |  |  | 1 |  |  | 41 | 10 |  |  | 14 | 4 | 82 | 16 |  | 2 | [svg](../results/profiles/svg/pg18/java-hibernate/T2-param-default-0.svg) |
| java-jdbctemplate (param) | 19 |  |  |  |  |  | 50 | 11 |  |  | 16 | 4 | 94 | 4 |  | 2 | [svg](../results/profiles/svg/pg18/java-jdbctemplate/T2-param-default-0.svg) |
| java-jooq (param) | 44 |  |  |  |  |  | 34 | 8 |  |  | 11 | 3 | 66 | 31 | 2 | 1 | [svg](../results/profiles/svg/pg18/java-jooq/T2-param-default-0.svg) |
| node-drizzle (param) | 17 |  | 2 | 62 |  |  | 11 | 2 |  |  | 4 | 1 | 29 | 53 | 1 | 17 | [svg](../results/profiles/svg/pg18/node-drizzle/T2-param-default-0.svg) |
| node-knex (param) | 17 |  | 3 | 53 |  |  | 17 | 2 |  |  | 7 | 1 | 40 | 28 | 6 | 26 | [svg](../results/profiles/svg/pg18/node-knex/T2-param-default-0.svg) |
| node-prisma (param) | 15 |  | 8 | 61 |  |  | 9 | 1 |  |  | 4 | 1 | 24 | 52 | 2 | 22 | [svg](../results/profiles/svg/pg18/node-prisma/T2-param-default-0.svg) |
| node-sequelize (param) | 16 |  | 2 | 66 |  |  | 9 | 1 |  |  | 4 | 1 | 18 | 48 | 18 | 17 | [svg](../results/profiles/svg/pg18/node-sequelize/T2-param-default-0.svg) |
| node-typeorm (param) | 18 |  | 4 | 55 |  |  | 14 | 2 |  |  | 6 | 1 | 32 | 47 | 2 | 20 | [svg](../results/profiles/svg/pg18/node-typeorm/T2-param-default-0.svg) |
| php-dbal (param) | 12 | 1 | 6 | 32 |  |  | 32 | 4 |  |  | 11 | 3 | 63 |  |  | 37 | [svg](../results/profiles/svg/pg18/php-dbal/T2-param-default-0.svg) |
| php-doctrine-orm (param) | 8 | 1 | 6 | 58 |  |  | 17 | 2 |  |  | 6 | 2 | 36 |  |  | 64 | [svg](../results/profiles/svg/pg18/php-doctrine-orm/T2-param-default-0.svg) |
| php-eloquent (param) | 5 | 1 | 5 | 64 |  |  | 16 | 2 |  |  | 5 | 2 | 30 |  |  | 70 | [svg](../results/profiles/svg/pg18/php-eloquent/T2-param-default-0.svg) |
| py-django-orm (param) | 15 | 0 | 7 | 71 |  |  | 4 |  |  |  | 2 | 1 | 22 | 77 | 1 |  | [svg](../results/profiles/svg/pg18/py-django-orm/T2-param-default-0.svg) |
| py-sqlalchemy-core (param) | 20 |  | 6 | 65 |  |  | 6 | 0 |  |  | 2 | 1 | 34 | 61 | 3 | 2 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T2-param-default-0.svg) |
| py-sqlalchemy-orm (param) | 19 |  | 6 | 68 |  |  | 5 |  |  |  | 2 | 1 | 26 | 70 | 3 | 1 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T2-param-default-0.svg) |
| rb-activerecord (param) | 41 | 1 | 6 | 24 |  |  | 18 | 3 |  |  | 6 | 2 | 40 | 48 | 10 | 2 | [svg](../results/profiles/svg/pg18/rb-activerecord/T2-param-default-0.svg) |
| rb-sequel (param) | 26 |  | 6 | 11 |  |  | 34 | 6 |  |  | 12 | 3 | 72 | 19 |  | 9 | [svg](../results/profiles/svg/pg18/rb-sequel/T2-param-default-0.svg) |
| rust-diesel (param) | 21 | 1 | 1 |  |  |  | 50 | 5 |  |  | 16 | 5 | 91 | 9 |  |  | [svg](../results/profiles/svg/pg18/rust-diesel/T2-param-default-0.svg) |
| rust-seaorm (param) | 29 | 4 | 2 |  |  |  | 38 | 7 |  |  | 15 | 5 | 64 | 8 | 26 | 1 | [svg](../results/profiles/svg/pg18/rust-seaorm/T2-param-default-0.svg) |

## 1M rows, buffered

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (text-buffered) | 62 | 9 | 1 |  |  |  |  | 5 | 14 | 3 | 5 | 2 | 71 |  | 28 | 2 | [svg](../results/profiles/svg/pg18/c-libpq/T3-text-buffered-default-0.svg) |
| cpp-libpqxx (text-buffered) | 66 | 6 | 2 |  |  |  |  | 3 | 14 | 2 | 6 | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T3-text-buffered-default-0.svg) |
| java-pgjdbc (text-buffered) | 70 | 0 | 7 |  |  |  |  | 4 | 14 |  | 3 | 2 | 65 |  | 25 | 10 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T3-text-buffered-default-0.svg) |
| java-r2dbc-postgresql (text-buffered) | 88 |  | 9 |  |  |  |  |  | 1 |  |  |  | 58 |  |  | 42 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T3-text-buffered-default-0.svg) |
| node-pg (text-buffered) | 24 |  | 18 | 53 |  |  |  | 1 | 3 | 1 |  |  | 74 |  | 2 | 24 | [svg](../results/profiles/svg/pg18/node-pg/T3-text-buffered-default-0.svg) |
| node-pg-native (text-buffered) | 20 | 1 | 28 | 46 |  |  |  | 2 | 1 |  | 1 |  | 59 |  | 5 | 36 | [svg](../results/profiles/svg/pg18/node-pg-native/T3-text-buffered-default-0.svg) |
| node-postgres-js (text-buffered) | 32 | 1 | 41 | 18 |  |  |  | 1 | 3 | 2 | 1 | 1 | 34 |  | 16 | 50 | [svg](../results/profiles/svg/pg18/node-postgres-js/T3-text-buffered-default-0.svg) |
| odbc-psqlodbc (text-buffered) | 65 | 3 | 24 |  |  |  |  | 1 | 5 | 1 |  | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T3-text-buffered-default-0.svg) |
| perl-dbd-pg (text-buffered) | 94 | 1 |  | 1 |  |  |  | 2 |  |  | 2 |  | 28 |  |  | 72 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T3-text-buffered-default-0.svg) |
| php-pdo-pgsql (text-buffered) | 42 | 4 | 5 | 40 |  |  |  | 1 | 5 | 1 | 2 |  | 41 |  |  | 59 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T3-text-buffered-default-0.svg) |
| php-pgsql (text-buffered) | 20 | 4 | 10 | 54 |  |  |  | 3 | 5 | 1 | 2 |  | 60 |  |  | 40 | [svg](../results/profiles/svg/pg18/php-pgsql/T3-text-buffered-default-0.svg) |
| py-asyncpg (binary-buffered) | 42 | 1 | 16 | 30 |  |  |  | 1 | 8 | 3 |  |  | 46 |  | 32 | 22 | [svg](../results/profiles/svg/pg18/py-asyncpg/T3-binary-buffered-default-0.svg) |
| py-pg8000 (text-buffered) | 14 | 1 | 12 | 70 |  |  |  |  | 2 | 0 |  |  | 96 |  | 4 |  | [svg](../results/profiles/svg/pg18/py-pg8000/T3-text-buffered-default-0.svg) |
| py-psycopg (text-buffered) | 18 | 1 | 4 | 73 |  |  |  | 1 | 2 |  | 1 |  | 85 |  | 14 |  | [svg](../results/profiles/svg/pg18/py-psycopg/T3-text-buffered-default-0.svg) |
| py-psycopg-async (text-buffered) | 21 | 3 | 20 | 37 |  |  |  | 2 | 10 | 4 | 2 | 1 | 63 |  | 36 |  | [svg](../results/profiles/svg/pg18/py-psycopg-async/T3-text-buffered-default-0.svg) |
| py-psycopg-pure (text-buffered) | 26 | 6 | 8 | 59 |  |  |  |  |  |  |  |  | 96 |  | 2 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T3-text-buffered-default-0.svg) |
| py-psycopg2 (text-buffered) | 38 | 3 | 6 | 37 |  |  |  | 5 | 7 | 1 | 2 | 1 | 70 |  | 29 |  | [svg](../results/profiles/svg/pg18/py-psycopg2/T3-text-buffered-default-0.svg) |
| rb-pg (text-buffered) | 49 | 3 | 15 | 28 |  |  |  | 2 |  |  | 1 |  | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rb-pg/T3-text-buffered-default-0.svg) |
| rust-postgres (text-buffered) | 87 |  | 2 |  |  |  |  | 2 | 8 | 2 |  |  | 90 |  | 10 |  | [svg](../results/profiles/svg/pg18/rust-postgres/T3-text-buffered-default-0.svg) |
| rust-sqlx (text-buffered) | 92 | 0 | 1 |  |  |  |  | 1 | 5 | 1 |  | 0 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rust-sqlx/T3-text-buffered-default-0.svg) |
| rust-tokio-postgres (text-buffered) | 85 | 1 | 2 |  |  |  |  | 1 | 8 | 2 |  |  | 91 |  | 9 |  | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T3-text-buffered-default-0.svg) |
| dotnet-dapper (binary-buffered) | 95 |  |  | 3 |  |  |  | 1 |  |  |  |  | 77 | 20 | 1 | 2 | [svg](../results/profiles/svg/pg18/dotnet-dapper/T3-binary-buffered-default-0.svg) |
| dotnet-efcore (binary-buffered) | 94 | 1 |  | 1 |  |  |  |  | 2 | 1 |  |  | 4 | 67 | 16 | 13 | [svg](../results/profiles/svg/pg18/dotnet-efcore/T3-binary-buffered-default-0.svg) |
| go-gorm (binary-buffered) | 87 | 2 | 6 |  |  | 1 |  | 1 | 3 | 1 |  |  | 42 | 57 |  | 1 | [svg](../results/profiles/svg/pg18/go-gorm/T3-binary-buffered-default-0.svg) |
| go-sqlx (binary-buffered) | 86 | 3 | 6 |  |  |  |  | 1 | 4 | 1 |  |  | 32 | 67 |  | 1 | [svg](../results/profiles/svg/pg18/go-sqlx/T3-binary-buffered-default-0.svg) |
| java-hibernate (text-buffered) | 46 | 1 | 46 | 3 |  |  |  | 0 | 3 |  |  |  | 5 | 44 | 1 | 50 | [svg](../results/profiles/svg/pg18/java-hibernate/T3-text-buffered-default-0.svg) |
| java-jdbctemplate (text-buffered) | 69 | 1 | 14 |  |  |  |  | 4 | 9 |  | 2 | 1 | 47 | 32 | 1 | 19 | [svg](../results/profiles/svg/pg18/java-jdbctemplate/T3-text-buffered-default-0.svg) |
| java-jooq (text-buffered) | 74 |  | 19 |  |  |  |  | 4 |  |  | 1 | 1 | 24 | 50 | 4 | 22 | [svg](../results/profiles/svg/pg18/java-jooq/T3-text-buffered-default-0.svg) |
| node-drizzle (text-buffered) | 18 |  | 33 | 44 |  |  |  | 0 | 2 | 1 |  |  | 45 | 13 | 0 | 41 | [svg](../results/profiles/svg/pg18/node-drizzle/T3-text-buffered-default-0.svg) |
| node-knex (text-buffered) | 21 | 0 | 21 | 53 |  |  |  | 1 | 2 | 1 |  | 0 | 73 |  | 1 | 26 | [svg](../results/profiles/svg/pg18/node-knex/T3-text-buffered-default-0.svg) |
| node-prisma (text-buffered) | 16 |  | 30 | 51 |  |  |  |  | 2 | 0 |  |  | 37 | 29 |  | 34 | [svg](../results/profiles/svg/pg18/node-prisma/T3-text-buffered-default-0.svg) |
| node-sequelize (text-buffered) | 12 |  | 27 | 57 |  |  |  |  | 1 |  | 1 | 1 | 12 | 52 |  | 35 | [svg](../results/profiles/svg/pg18/node-sequelize/T3-text-buffered-default-0.svg) |
| node-typeorm (text-buffered) | 15 | 1 | 13 | 67 |  |  |  |  | 2 | 1 |  |  | 35 | 46 |  | 19 | [svg](../results/profiles/svg/pg18/node-typeorm/T3-text-buffered-default-0.svg) |
| php-dbal (text-buffered) | 28 | 2 | 18 | 40 |  |  |  | 2 | 7 | 2 | 1 |  | 31 |  |  | 69 | [svg](../results/profiles/svg/pg18/php-dbal/T3-text-buffered-default-0.svg) |
| php-doctrine-orm (text-buffered) | 3 | 1 | 14 | 80 |  |  |  |  | 2 | 0 |  |  | 3 |  |  | 97 | [svg](../results/profiles/svg/pg18/php-doctrine-orm/T3-text-buffered-default-0.svg) |
| php-eloquent (text-buffered) | 1 | 2 | 13 | 82 |  |  |  |  | 0 |  |  |  | 1 |  |  | 99 | [svg](../results/profiles/svg/pg18/php-eloquent/T3-text-buffered-default-0.svg) |
| py-django-orm (text-buffered) | 15 | 1 | 11 | 70 |  |  |  |  | 2 | 1 |  |  | 10 | 82 | 8 |  | [svg](../results/profiles/svg/pg18/py-django-orm/T3-text-buffered-default-0.svg) |
| py-sqlalchemy-core (text-buffered) | 22 | 1 | 9 | 65 |  |  |  | 1 | 1 |  | 0 |  | 48 | 32 | 18 | 2 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T3-text-buffered-default-0.svg) |
| py-sqlalchemy-orm (text-buffered) | 19 | 0 | 6 | 67 |  |  |  |  | 5 | 1 |  |  | 2 | 92 | 5 |  | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T3-text-buffered-default-0.svg) |
| rb-activerecord (text-buffered) | 56 | 2 | 19 | 18 |  |  |  | 1 | 2 | 2 | 1 | 1 | 25 | 65 | 0 | 10 | [svg](../results/profiles/svg/pg18/rb-activerecord/T3-text-buffered-default-0.svg) |
| rb-sequel (text-buffered) | 43 | 2 | 10 | 42 |  |  |  | 2 |  |  | 1 |  | 30 | 38 | 1 | 30 | [svg](../results/profiles/svg/pg18/rb-sequel/T3-text-buffered-default-0.svg) |
| rust-diesel (binary-buffered) | 69 | 4 | 1 |  |  |  |  | 2 | 15 | 3 | 5 | 1 | 59 | 41 |  |  | [svg](../results/profiles/svg/pg18/rust-diesel/T3-binary-buffered-default-0.svg) |
| rust-seaorm (binary-buffered) | 92 | 1 | 1 |  |  |  |  | 1 | 4 | 1 |  |  | 97 | 3 |  |  | [svg](../results/profiles/svg/pg18/rust-seaorm/T3-binary-buffered-default-0.svg) |

## 1M rows, streamed

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (text-streamed) | 71 | 2 | 26 |  |  |  |  | 1 |  |  |  |  | 78 |  | 21 | 2 | [svg](../results/profiles/svg/pg18/c-libpq/T3-text-streamed-default-0.svg) |
| cpp-libpqxx (text-streamed) | 44 | 38 | 8 |  |  |  |  | 5 |  |  | 4 | 1 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T3-text-streamed-default-0.svg) |
| dotnet-npgsql (binary-streamed) | 98 |  |  |  |  |  |  | 1 |  |  |  |  | 96 |  | 3 |  | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T3-binary-streamed-default-0.svg) |
| go-lib-pq (text-streamed) | 85 | 1 | 13 |  |  |  |  | 1 |  |  |  |  | 43 |  | 57 |  | [svg](../results/profiles/svg/pg18/go-lib-pq/T3-text-streamed-default-0.svg) |
| go-pgx (text-streamed) | 68 | 1 | 26 |  |  |  |  | 2 |  |  | 1 |  | 70 |  | 29 | 1 | [svg](../results/profiles/svg/pg18/go-pgx/T3-text-streamed-default-0.svg) |
| go-pgx-stdlib (text-streamed) | 86 | 1 | 12 |  |  |  |  | 1 |  |  |  |  | 43 |  | 57 |  | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T3-text-streamed-default-0.svg) |
| java-pgjdbc (text-streamed) | 79 |  | 1 |  |  |  | 6 | 7 |  |  | 4 | 2 | 68 |  | 30 | 3 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T3-text-streamed-default-0.svg) |
| java-r2dbc-postgresql (text-streamed) | 98 |  | 1 |  |  |  |  | 0 |  |  |  |  | 33 |  |  | 67 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T3-text-streamed-default-0.svg) |
| node-pg (text-streamed) | 29 |  | 1 | 52 |  |  | 12 | 1 |  |  | 3 | 1 | 52 |  | 33 | 16 | [svg](../results/profiles/svg/pg18/node-pg/T3-text-streamed-default-0.svg) |
| node-postgres-js (text-streamed) | 77 |  | 1 | 12 |  |  |  | 4 |  |  | 4 | 1 | 84 |  |  | 16 | [svg](../results/profiles/svg/pg18/node-postgres-js/T3-text-streamed-default-0.svg) |
| odbc-psqlodbc (text-streamed) | 64 | 2 | 31 |  |  |  | 1 |  |  |  | 0 |  | 100 |  |  |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T3-text-streamed-default-0.svg) |
| php-pdo-pgsql (text-streamed) | 49 | 3 | 19 | 28 |  |  |  | 1 |  |  |  |  | 58 |  |  | 42 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T3-text-streamed-default-0.svg) |
| php-pgsql (text-streamed) | 25 | 4 | 10 | 60 |  |  |  | 1 |  |  |  | 0 | 59 |  |  | 41 | [svg](../results/profiles/svg/pg18/php-pgsql/T3-text-streamed-default-0.svg) |
| py-asyncpg (binary-streamed) | 18 |  | 13 | 66 |  |  | 0 |  | 0 | 1 |  |  | 66 |  | 30 | 4 | [svg](../results/profiles/svg/pg18/py-asyncpg/T3-binary-streamed-default-0.svg) |
| py-psycopg (text-streamed) | 25 | 1 | 15 | 58 |  |  |  |  |  |  |  |  | 92 |  | 6 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg/T3-text-streamed-default-0.svg) |
| py-psycopg-async (text-streamed) | 21 | 1 | 17 | 61 |  |  |  |  |  |  |  |  | 90 |  | 9 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg-async/T3-text-streamed-default-0.svg) |
| py-psycopg-pure (text-streamed) | 25 | 5 | 10 | 60 |  |  |  |  |  |  |  |  | 98 |  | 1 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T3-text-streamed-default-0.svg) |
| py-psycopg2 (text-streamed) | 38 | 4 | 8 | 40 |  |  | 2 | 4 |  |  | 3 | 1 | 74 |  | 26 |  | [svg](../results/profiles/svg/pg18/py-psycopg2/T3-text-streamed-default-0.svg) |
| rb-pg (text-streamed) | 35 | 3 | 46 | 15 |  |  |  |  |  |  |  |  | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rb-pg/T3-text-streamed-default-0.svg) |
| rust-postgres (binary-streamed) | 100 |  |  |  |  |  |  |  |  |  |  |  | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rust-postgres/T3-binary-streamed-default-0.svg) |
| rust-sqlx (text-streamed) | 99 |  |  |  |  |  |  | 1 |  |  |  | 0 | 100 |  | 0 |  | [svg](../results/profiles/svg/pg18/rust-sqlx/T3-text-streamed-default-0.svg) |
| rust-tokio-postgres (binary-streamed) | 99 |  |  |  |  |  |  | 1 |  |  |  |  | 99 |  | 1 |  | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T3-binary-streamed-default-0.svg) |
| dotnet-dapper (binary-streamed) | 89 |  |  | 9 |  |  |  | 1 |  |  | 0 |  | 72 | 23 | 0 | 4 | [svg](../results/profiles/svg/pg18/dotnet-dapper/T3-binary-streamed-default-0.svg) |
| dotnet-efcore (binary-streamed) | 94 | 1 |  | 1 |  |  |  |  | 2 | 1 |  | 1 | 4 | 65 | 16 | 15 | [svg](../results/profiles/svg/pg18/dotnet-efcore/T3-binary-streamed-default-0.svg) |
| go-gorm (binary-streamed) | 78 | 1 | 20 |  |  | 1 |  |  |  |  |  |  | 24 | 70 | 6 |  | [svg](../results/profiles/svg/pg18/go-gorm/T3-binary-streamed-default-0.svg) |
| go-sqlx (binary-streamed) | 88 | 1 | 9 |  |  |  |  | 1 |  |  |  |  | 39 | 40 | 20 |  | [svg](../results/profiles/svg/pg18/go-sqlx/T3-binary-streamed-default-0.svg) |
| java-hibernate (text-streamed) | 52 |  | 43 | 2 |  |  |  |  | 1 |  |  |  | 4 | 50 |  | 45 | [svg](../results/profiles/svg/pg18/java-hibernate/T3-text-streamed-default-0.svg) |
| java-jdbctemplate (text-streamed) | 79 |  |  | 0 |  |  | 6 | 8 |  |  | 5 | 2 | 63 | 30 |  | 7 | [svg](../results/profiles/svg/pg18/java-jdbctemplate/T3-text-streamed-default-0.svg) |
| java-jooq (text-streamed) | 90 |  | 0 |  |  |  | 2 | 4 |  |  | 3 | 1 | 33 | 60 | 1 | 6 | [svg](../results/profiles/svg/pg18/java-jooq/T3-text-streamed-default-0.svg) |
| node-knex (text-streamed) | 39 |  | 1 | 47 |  |  | 10 | 1 |  |  | 1 | 1 | 33 |  | 41 | 26 | [svg](../results/profiles/svg/pg18/node-knex/T3-text-streamed-default-0.svg) |
| node-typeorm (text-streamed) | 26 |  | 1 | 60 |  |  | 9 | 1 |  |  | 3 | 1 | 53 |  | 34 | 13 | [svg](../results/profiles/svg/pg18/node-typeorm/T3-text-streamed-default-0.svg) |
| php-doctrine-orm (text-streamed) | 3 | 1 | 12 | 83 |  |  |  |  | 1 |  |  |  | 2 |  |  | 98 | [svg](../results/profiles/svg/pg18/php-doctrine-orm/T3-text-streamed-default-0.svg) |
| php-eloquent (text-streamed) | 12 | 1 | 7 | 78 |  |  |  |  | 1 |  |  |  | 10 |  |  | 90 | [svg](../results/profiles/svg/pg18/php-eloquent/T3-text-streamed-default-0.svg) |
| py-django-orm (text-streamed) | 15 | 1 | 13 | 70 |  |  |  |  |  |  |  |  | 5 | 81 | 14 |  | [svg](../results/profiles/svg/pg18/py-django-orm/T3-text-streamed-default-0.svg) |
| py-sqlalchemy-core (text-streamed) | 28 | 1 | 13 | 55 |  |  | 1 | 1 |  |  | 1 |  | 19 | 53 | 25 | 3 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T3-text-streamed-default-0.svg) |
| py-sqlalchemy-orm (text-streamed) | 18 | 0 | 8 | 73 |  |  |  |  |  |  |  |  | 4 | 88 | 8 |  | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T3-text-streamed-default-0.svg) |
| rb-activerecord (text-streamed) | 60 | 1 | 12 | 24 |  |  | 1 | 1 |  |  | 1 |  | 13 | 78 | 1 | 8 | [svg](../results/profiles/svg/pg18/rb-activerecord/T3-text-streamed-default-0.svg) |
| rb-sequel (text-streamed) | 54 | 2 | 10 | 30 |  |  | 1 | 2 |  |  | 2 | 0 | 37 | 57 | 1 | 4 | [svg](../results/profiles/svg/pg18/rb-sequel/T3-text-streamed-default-0.svg) |
| rust-diesel (binary-streamed) | 74 | 5 | 1 |  |  |  |  | 2 | 12 | 2 | 4 | 1 | 63 | 37 |  |  | [svg](../results/profiles/svg/pg18/rust-diesel/T3-binary-streamed-default-0.svg) |
| rust-seaorm (binary-streamed) | 99 |  |  |  |  |  |  | 1 |  |  |  |  | 97 | 3 |  |  | [svg](../results/profiles/svg/pg18/rust-seaorm/T3-binary-streamed-default-0.svg) |

## 10,000 × 100 mixed columns

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (mix-text) | 54 | 7 | 2 |  |  |  |  | 3 | 18 | 5 | 10 | 2 | 83 |  | 15 | 2 | [svg](../results/profiles/svg/pg18/c-libpq/T4-mix-text-default-0.svg) |
| cpp-libpqxx (mix-text) | 58 | 6 | 2 |  |  |  |  | 2 | 16 | 4 | 8 | 3 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T4-mix-text-default-0.svg) |
| dotnet-npgsql (mix-binary) | 97 |  |  | 0 |  |  |  | 2 |  |  |  |  | 90 |  | 10 |  | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T4-mix-binary-default-0.svg) |
| go-lib-pq (mix-text) | 70 | 3 | 24 |  |  |  |  | 2 |  |  |  |  | 73 |  | 27 |  | [svg](../results/profiles/svg/pg18/go-lib-pq/T4-mix-text-default-0.svg) |
| go-pgx (mix-text) | 73 | 2 | 20 |  |  |  |  | 4 |  |  |  | 1 | 96 |  | 3 | 1 | [svg](../results/profiles/svg/pg18/go-pgx/T4-mix-text-default-0.svg) |
| go-pgx-stdlib (mix-text) | 74 | 3 | 20 |  |  |  |  | 2 |  |  |  | 1 | 94 |  | 5 | 1 | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T4-mix-text-default-0.svg) |
| java-pgjdbc (mix-text) | 71 | 0 | 16 |  |  |  |  | 3 | 3 |  | 4 | 1 | 60 |  | 19 | 21 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T4-mix-text-default-0.svg) |
| java-r2dbc-postgresql (mix-text) | 98 |  | 1 |  |  |  |  | 1 |  |  |  |  | 95 |  |  | 5 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T4-mix-text-default-0.svg) |
| node-pg (mix-text) | 12 | 1 | 14 | 71 |  |  |  | 1 |  |  |  | 1 | 32 |  | 50 | 18 | [svg](../results/profiles/svg/pg18/node-pg/T4-mix-text-default-0.svg) |
| node-pg-native (mix-text) | 18 | 1 | 11 | 67 |  |  |  | 2 |  |  | 1 |  | 36 |  | 48 | 16 | [svg](../results/profiles/svg/pg18/node-pg-native/T4-mix-text-default-0.svg) |
| node-postgres-js (mix-text) | 14 |  | 16 | 67 |  |  |  | 1 | 0 |  |  | 1 | 53 |  | 11 | 36 | [svg](../results/profiles/svg/pg18/node-postgres-js/T4-mix-text-default-0.svg) |
| odbc-psqlodbc (mix-text) | 50 | 41 | 6 |  |  |  |  | 2 |  |  | 0 |  | 99 |  |  |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T4-mix-text-default-0.svg) |
| perl-dbd-pg (mix-text) | 95 | 3 | 1 |  |  |  |  |  |  |  | 1 |  | 20 |  |  | 80 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T4-mix-text-default-0.svg) |
| php-pdo-pgsql (mix-text) | 31 | 4 | 6 | 43 |  |  |  | 1 | 7 | 2 | 4 | 2 | 48 |  |  | 52 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T4-mix-text-default-0.svg) |
| php-pgsql (mix-text) | 18 | 4 | 12 | 50 |  |  |  | 5 | 6 | 2 | 3 | 1 | 50 |  |  | 50 | [svg](../results/profiles/svg/pg18/php-pgsql/T4-mix-text-default-0.svg) |
| py-asyncpg (mix-binary) | 39 | 0 | 13 | 42 |  |  |  | 1 | 3 | 1 |  | 0 | 47 |  | 27 | 26 | [svg](../results/profiles/svg/pg18/py-asyncpg/T4-mix-binary-default-0.svg) |
| py-pg8000 (mix-text) | 19 | 1 | 10 | 69 |  |  |  |  | 1 |  |  |  | 95 |  | 5 |  | [svg](../results/profiles/svg/pg18/py-pg8000/T4-mix-text-default-0.svg) |
| py-psycopg (mix-text) | 31 | 3 | 12 | 44 |  |  |  | 4 | 3 | 1 | 2 | 1 | 59 |  | 40 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg/T4-mix-text-default-0.svg) |
| py-psycopg-async (mix-text) | 24 | 2 | 11 | 52 |  |  |  | 2 | 6 | 1 | 1 | 2 | 58 |  | 42 |  | [svg](../results/profiles/svg/pg18/py-psycopg-async/T4-mix-text-default-0.svg) |
| py-psycopg-pure (mix-text) | 30 | 7 | 9 | 53 |  |  |  |  |  |  |  |  | 96 |  | 2 | 2 | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T4-mix-text-default-0.svg) |
| py-psycopg2 (mix-text) | 33 | 2 | 12 | 49 |  |  |  | 0 |  |  | 2 | 1 | 66 |  | 32 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg2/T4-mix-text-default-0.svg) |
| rb-pg (mix-text) | 47 | 4 | 13 | 32 |  |  |  | 1 |  |  | 2 | 0 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/rb-pg/T4-mix-text-default-0.svg) |
| rust-postgres (mix-text) | 83 | 1 | 3 |  |  |  |  | 8 |  |  | 5 | 1 | 94 |  | 6 |  | [svg](../results/profiles/svg/pg18/rust-postgres/T4-mix-text-default-0.svg) |
| rust-sqlx (mix-text) | 93 | 1 | 2 |  |  |  |  | 2 |  |  | 3 | 0 | 85 |  | 15 |  | [svg](../results/profiles/svg/pg18/rust-sqlx/T4-mix-text-default-0.svg) |
| rust-tokio-postgres (mix-binary) | 81 | 1 | 4 |  |  |  |  | 7 |  |  | 6 | 2 | 85 |  | 15 |  | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T4-mix-binary-default-0.svg) |
| dotnet-dapper (mix-binary) | 90 |  |  | 7 |  |  |  | 1 | 1 | 0 |  |  | 83 | 0 | 11 | 5 | [svg](../results/profiles/svg/pg18/dotnet-dapper/T4-mix-binary-default-0.svg) |
| dotnet-efcore (mix-binary) | 90 |  |  | 6 |  |  |  | 1 | 2 | 1 |  | 1 | 32 | 33 | 17 | 17 | [svg](../results/profiles/svg/pg18/dotnet-efcore/T4-mix-binary-default-0.svg) |
| go-gorm (mix-binary) | 71 | 2 | 19 |  |  |  |  | 1 | 5 | 1 |  | 0 | 51 | 37 | 6 | 6 | [svg](../results/profiles/svg/pg18/go-gorm/T4-mix-binary-default-0.svg) |
| go-sqlx (mix-binary) | 64 | 3 | 22 |  |  |  |  | 1 | 7 | 2 |  | 1 | 50 | 30 | 13 | 7 | [svg](../results/profiles/svg/pg18/go-sqlx/T4-mix-binary-default-0.svg) |
| java-hibernate (mix-text) | 72 | 0 | 14 | 1 |  |  |  | 6 | 5 |  | 2 | 1 | 35 | 38 | 7 | 20 | [svg](../results/profiles/svg/pg18/java-hibernate/T4-mix-text-default-0.svg) |
| java-jdbctemplate (mix-text) | 75 |  | 8 |  |  |  |  | 8 | 5 |  | 3 | 1 | 39 |  | 49 | 12 | [svg](../results/profiles/svg/pg18/java-jdbctemplate/T4-mix-text-default-0.svg) |
| java-jooq (mix-text) | 61 | 0 | 24 |  |  |  |  | 3 | 10 |  | 1 |  | 26 | 44 | 2 | 27 | [svg](../results/profiles/svg/pg18/java-jooq/T4-mix-text-default-0.svg) |
| node-drizzle (mix-text) | 16 | 1 | 16 | 66 |  |  |  | 1 |  |  |  |  | 27 | 34 | 16 | 23 | [svg](../results/profiles/svg/pg18/node-drizzle/T4-mix-text-default-0.svg) |
| node-knex (mix-text) | 13 | 0 | 14 | 71 |  |  |  | 1 |  |  |  | 0 | 32 |  | 49 | 18 | [svg](../results/profiles/svg/pg18/node-knex/T4-mix-text-default-0.svg) |
| node-prisma (mix-text) | 11 | 0 | 20 | 67 |  |  |  |  |  |  |  |  | 15 | 52 | 6 | 26 | [svg](../results/profiles/svg/pg18/node-prisma/T4-mix-text-default-0.svg) |
| node-sequelize (mix-text) | 11 |  | 11 | 77 |  |  |  | 0 |  |  |  |  | 20 | 47 | 19 | 13 | [svg](../results/profiles/svg/pg18/node-sequelize/T4-mix-text-default-0.svg) |
| node-typeorm (mix-text) | 13 | 1 | 18 | 67 |  |  |  | 0 |  |  |  |  | 22 | 21 | 32 | 26 | [svg](../results/profiles/svg/pg18/node-typeorm/T4-mix-text-default-0.svg) |
| php-dbal (mix-text) | 16 | 2 | 6 | 65 |  |  |  | 1 | 6 | 2 | 1 | 0 | 24 |  |  | 76 | [svg](../results/profiles/svg/pg18/php-dbal/T4-mix-text-default-0.svg) |
| php-doctrine-orm (mix-text) | 11 | 4 | 9 | 73 |  |  |  | 1 | 1 |  |  |  | 6 |  |  | 94 | [svg](../results/profiles/svg/pg18/php-doctrine-orm/T4-mix-text-default-0.svg) |
| php-eloquent (mix-text) | 4 | 2 | 4 | 88 |  |  |  |  | 1 |  |  |  | 4 |  |  | 96 | [svg](../results/profiles/svg/pg18/php-eloquent/T4-mix-text-default-0.svg) |
| py-django-orm (mix-text) | 34 | 1 | 9 | 54 |  |  |  |  | 1 |  | 1 | 0 | 21 | 44 | 35 |  | [svg](../results/profiles/svg/pg18/py-django-orm/T4-mix-text-default-0.svg) |
| py-sqlalchemy-core (mix-text) | 30 | 2 | 12 | 49 |  |  |  | 4 |  |  | 2 | 1 | 53 | 7 | 39 | 1 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T4-mix-text-default-0.svg) |
| py-sqlalchemy-orm (mix-text) | 24 | 1 | 5 | 63 |  |  |  | 1 | 3 | 1 | 1 | 0 | 18 | 52 | 30 | 0 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T4-mix-text-default-0.svg) |
| rb-activerecord (mix-text) | 44 | 1 | 18 | 34 |  |  |  | 1 | 1 |  |  |  | 14 | 65 | 8 | 14 | [svg](../results/profiles/svg/pg18/rb-activerecord/T4-mix-text-default-0.svg) |
| rb-sequel (mix-text) | 34 | 2 | 20 | 44 |  |  |  |  |  |  |  |  | 18 | 73 | 4 | 4 | [svg](../results/profiles/svg/pg18/rb-sequel/T4-mix-text-default-0.svg) |
| rust-diesel (mix-binary) | 66 | 6 | 6 |  |  |  |  | 6 | 8 | 2 | 3 | 1 | 37 | 52 | 11 |  | [svg](../results/profiles/svg/pg18/rust-diesel/T4-mix-binary-default-0.svg) |
| rust-seaorm (mix-binary) | 82 | 5 | 8 |  |  |  |  | 2 |  |  | 3 | 1 | 79 | 12 | 9 |  | [svg](../results/profiles/svg/pg18/rust-seaorm/T4-mix-binary-default-0.svg) |

## 1,000 × 10 KB JSON documents

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (10k-doc) | 6 | 5 | 1 |  |  |  |  | 26 | 25 | 14 | 18 | 4 | 98 |  | 2 |  | [svg](../results/profiles/svg/pg18/c-libpq/T5-10k-doc-default-0.svg) |
| cpp-libpqxx (10k-doc) | 8 | 3 | 1 |  |  |  |  | 27 | 24 | 14 | 18 | 5 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T5-10k-doc-default-0.svg) |
| dotnet-npgsql (10k-doc) | 17 | 1 |  | 1 |  |  |  | 3 |  |  | 52 | 26 | 15 |  | 4 | 81 | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T5-10k-doc-default-0.svg) |
| go-lib-pq (10k-doc) | 39 | 2 | 14 |  |  |  |  | 15 |  |  | 25 | 5 | 31 |  | 5 | 64 | [svg](../results/profiles/svg/pg18/go-lib-pq/T5-10k-doc-default-0.svg) |
| go-pgx (10k-doc) | 34 | 2 | 9 |  |  |  |  | 20 |  |  | 30 | 4 | 37 |  | 4 | 59 | [svg](../results/profiles/svg/pg18/go-pgx/T5-10k-doc-default-0.svg) |
| go-pgx-stdlib (10k-doc) | 43 | 2 | 16 |  |  |  |  | 14 |  |  | 21 | 4 | 37 |  | 3 | 60 | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T5-10k-doc-default-0.svg) |
| java-pgjdbc (10k-doc) | 36 | 3 | 2 | 1 |  |  |  | 30 | 8 | 1 | 15 | 4 | 66 |  | 14 | 20 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T5-10k-doc-default-0.svg) |
| java-r2dbc-postgresql (10k-doc) | 55 |  | 2 | 1 |  |  |  | 27 |  |  | 14 | 2 | 9 |  |  | 91 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T5-10k-doc-default-0.svg) |
| node-pg (10k-doc) | 13 | 12 | 14 | 32 |  |  |  | 16 | 1 |  | 10 | 2 | 17 |  | 7 | 76 | [svg](../results/profiles/svg/pg18/node-pg/T5-10k-doc-default-0.svg) |
| node-pg-native (10k-doc) | 18 | 13 | 3 | 28 |  |  |  | 18 |  |  | 17 | 3 | 48 |  | 5 | 46 | [svg](../results/profiles/svg/pg18/node-pg-native/T5-10k-doc-default-0.svg) |
| node-postgres-js (10k-doc) | 16 | 7 | 4 | 33 |  |  |  | 23 |  |  | 15 | 2 | 22 |  | 7 | 71 | [svg](../results/profiles/svg/pg18/node-postgres-js/T5-10k-doc-default-0.svg) |
| odbc-psqlodbc (10k-doc) | 52 | 3 | 2 |  |  |  |  | 14 | 14 | 3 | 9 | 2 | 100 |  |  |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T5-10k-doc-default-0.svg) |
| perl-dbd-pg (10k-doc) | 79 | 3 | 1 |  |  |  |  | 9 |  |  | 6 | 2 | 22 |  |  | 78 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T5-10k-doc-default-0.svg) |
| php-pdo-pgsql (10k-doc) | 4 | 4 | 1 | 29 |  |  |  | 16 | 29 | 7 | 9 | 2 | 57 |  |  | 43 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T5-10k-doc-default-0.svg) |
| php-pgsql (10k-doc) | 4 | 4 | 1 | 28 |  |  |  | 16 | 28 | 7 | 9 | 3 | 68 |  |  | 32 | [svg](../results/profiles/svg/pg18/php-pgsql/T5-10k-doc-default-0.svg) |
| py-asyncpg (10k-doc) | 17 | 2 | 4 | 39 |  |  |  | 20 | 1 | 2 | 13 | 2 | 11 |  | 87 | 2 | [svg](../results/profiles/svg/pg18/py-asyncpg/T5-10k-doc-default-0.svg) |
| py-pg8000 (10k-doc) | 16 | 6 | 7 | 38 |  |  |  | 29 | 2 | 1 |  | 2 | 80 |  | 20 |  | [svg](../results/profiles/svg/pg18/py-pg8000/T5-10k-doc-default-0.svg) |
| py-psycopg (10k-doc) | 18 | 7 | 3 | 26 |  |  |  | 22 | 6 | 2 | 13 | 3 | 75 |  | 24 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg/T5-10k-doc-default-0.svg) |
| py-psycopg-async (10k-doc) | 14 | 2 | 5 | 56 |  |  |  | 5 | 5 | 1 | 7 | 5 | 58 |  | 41 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg-async/T5-10k-doc-default-0.svg) |
| py-psycopg-pure (10k-doc) | 19 | 6 | 5 | 43 |  |  |  | 11 | 3 | 1 | 9 | 2 | 82 |  | 16 | 3 | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T5-10k-doc-default-0.svg) |
| py-psycopg2 (10k-doc) | 14 | 8 | 4 | 25 |  |  |  | 23 | 4 | 1 | 16 | 5 | 71 |  | 29 |  | [svg](../results/profiles/svg/pg18/py-psycopg2/T5-10k-doc-default-0.svg) |
| rb-pg (10k-doc) | 29 | 11 | 5 | 25 |  |  |  | 17 |  |  | 10 | 2 | 99 |  |  | 1 | [svg](../results/profiles/svg/pg18/rb-pg/T5-10k-doc-default-0.svg) |
| rust-postgres (10k-doc) | 30 | 4 | 4 |  |  |  |  | 29 | 9 | 2 | 18 | 4 | 98 |  | 2 | 1 | [svg](../results/profiles/svg/pg18/rust-postgres/T5-10k-doc-default-0.svg) |
| rust-sqlx (10k-doc) | 28 | 3 | 3 |  |  |  |  | 33 | 6 | 1 | 23 | 4 | 63 |  | 37 |  | [svg](../results/profiles/svg/pg18/rust-sqlx/T5-10k-doc-default-0.svg) |
| rust-tokio-postgres (10k-doc) | 30 | 4 | 6 |  |  |  |  | 28 | 5 | 2 | 21 | 5 | 66 |  | 34 |  | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T5-10k-doc-default-0.svg) |
| dotnet-dapper (10k-doc) | 28 | 1 |  | 2 |  |  |  | 4 | 3 | 2 | 41 | 20 | 29 |  | 5 | 66 | [svg](../results/profiles/svg/pg18/dotnet-dapper/T5-10k-doc-default-0.svg) |
| dotnet-efcore (10k-doc) | 24 | 1 |  | 2 |  |  |  | 3 | 3 | 1 | 43 | 23 | 23 | 1 | 6 | 70 | [svg](../results/profiles/svg/pg18/dotnet-efcore/T5-10k-doc-default-0.svg) |
| go-gorm (10k-doc) | 32 | 4 | 7 |  |  |  |  | 14 | 14 | 4 | 21 | 4 | 49 | 4 | 3 | 44 | [svg](../results/profiles/svg/pg18/go-gorm/T5-10k-doc-default-0.svg) |
| go-sqlx (10k-doc) | 33 | 4 | 8 |  |  |  |  | 15 | 12 | 4 | 21 | 4 | 47 | 4 | 2 | 46 | [svg](../results/profiles/svg/pg18/go-sqlx/T5-10k-doc-default-0.svg) |
| java-hibernate (10k-doc) | 46 |  |  | 2 |  |  |  | 30 |  |  | 17 | 4 | 73 | 17 | 8 | 2 | [svg](../results/profiles/svg/pg18/java-hibernate/T5-10k-doc-default-0.svg) |
| java-jdbctemplate (10k-doc) | 33 | 2 | 4 | 1 |  |  |  | 23 | 20 | 1 | 13 | 4 | 60 | 16 | 5 | 19 | [svg](../results/profiles/svg/pg18/java-jdbctemplate/T5-10k-doc-default-0.svg) |
| java-jooq (10k-doc) | 40 | 3 | 4 | 3 |  |  |  | 22 | 11 | 1 | 13 | 3 | 52 | 15 | 5 | 28 | [svg](../results/profiles/svg/pg18/java-jooq/T5-10k-doc-default-0.svg) |
| node-drizzle (10k-doc) | 12 | 11 | 12 | 38 |  |  |  | 14 | 1 | 1 | 9 | 2 | 9 | 10 | 5 | 76 | [svg](../results/profiles/svg/pg18/node-drizzle/T5-10k-doc-default-0.svg) |
| node-knex (10k-doc) | 15 | 10 | 11 | 30 |  |  |  | 18 | 1 | 1 | 13 | 2 | 18 | 1 | 9 | 72 | [svg](../results/profiles/svg/pg18/node-knex/T5-10k-doc-default-0.svg) |
| node-prisma (10k-doc) | 13 | 12 | 12 | 36 |  |  |  | 15 |  |  | 10 | 2 | 15 | 3 | 6 | 76 | [svg](../results/profiles/svg/pg18/node-prisma/T5-10k-doc-default-0.svg) |
| node-sequelize (10k-doc) | 18 | 9 | 10 | 33 |  |  |  | 15 |  |  | 12 | 2 | 17 | 8 | 8 | 67 | [svg](../results/profiles/svg/pg18/node-sequelize/T5-10k-doc-default-0.svg) |
| node-typeorm (10k-doc) | 13 | 13 | 12 | 34 |  |  |  | 14 | 1 | 1 | 11 | 2 | 14 | 1 | 7 | 77 | [svg](../results/profiles/svg/pg18/node-typeorm/T5-10k-doc-default-0.svg) |
| php-dbal (10k-doc) | 4 | 4 |  | 29 |  |  |  | 15 | 29 | 6 | 9 | 2 | 56 |  |  | 44 | [svg](../results/profiles/svg/pg18/php-dbal/T5-10k-doc-default-0.svg) |
| php-doctrine-orm (10k-doc) | 4 | 5 | 1 | 30 |  |  |  | 16 | 27 | 5 | 10 | 3 | 58 |  |  | 42 | [svg](../results/profiles/svg/pg18/php-doctrine-orm/T5-10k-doc-default-0.svg) |
| php-eloquent (10k-doc) | 4 | 6 | 1 | 36 |  |  |  | 18 | 18 | 4 | 11 | 2 | 61 |  |  | 39 | [svg](../results/profiles/svg/pg18/php-eloquent/T5-10k-doc-default-0.svg) |
| py-django-orm (10k-doc) | 18 | 6 | 5 | 35 |  |  |  | 18 | 5 | 1 | 10 | 2 | 56 | 23 | 20 | 1 | [svg](../results/profiles/svg/pg18/py-django-orm/T5-10k-doc-default-0.svg) |
| py-sqlalchemy-core (10k-doc) | 15 | 6 | 2 | 31 |  |  |  | 19 | 7 | 2 | 13 | 3 | 71 | 5 | 23 | 1 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T5-10k-doc-default-0.svg) |
| py-sqlalchemy-orm (10k-doc) | 52 | 5 | 2 | 16 |  |  |  | 10 | 5 | 2 | 7 | 1 | 81 | 10 | 9 |  | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T5-10k-doc-default-0.svg) |
| rb-activerecord (10k-doc) | 25 | 17 | 9 | 18 |  |  |  | 19 |  |  | 10 | 2 | 63 | 5 | 31 | 1 | [svg](../results/profiles/svg/pg18/rb-activerecord/T5-10k-doc-default-0.svg) |
| rb-sequel (10k-doc) | 58 | 8 | 6 | 11 |  |  |  | 10 |  |  | 6 | 1 | 78 | 4 | 17 | 1 | [svg](../results/profiles/svg/pg18/rb-sequel/T5-10k-doc-default-0.svg) |
| rust-diesel (10k-doc) | 9 | 9 | 5 |  |  |  |  | 28 | 26 | 4 | 14 | 4 | 56 | 41 | 3 |  | [svg](../results/profiles/svg/pg18/rust-diesel/T5-10k-doc-default-0.svg) |

## Bulk insert, 1M rows

| stack (variant) | code | copy | alloc+GC | interp/VM | scram | crypto | k:send | k:recv | k:faults | k:mmap | k:wait | k:other | driver | framework | bench | runtime | flame graph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| c-libpq (multiparam) | 82 | 9 |  |  |  |  | 7 |  |  |  | 0 |  | 54 |  | 45 | 1 | [svg](../results/profiles/svg/pg18/c-libpq/T6-multiparam-default-0.svg) |
| cpp-libpqxx (multiparam) | 69 | 19 | 6 |  |  |  | 5 |  |  |  |  |  | 96 |  |  | 4 | [svg](../results/profiles/svg/pg18/cpp-libpqxx/T6-multiparam-default-0.svg) |
| dotnet-npgsql (multiparam) | 74 | 4 |  | 1 |  |  | 5 |  |  |  | 9 | 6 | 76 |  | 10 | 15 | [svg](../results/profiles/svg/pg18/dotnet-npgsql/T6-multiparam-default-0.svg) |
| go-lib-pq (multiparam) | 59 | 10 | 25 |  |  |  | 2 | 1 |  |  | 2 | 0 | 50 |  | 28 | 21 | [svg](../results/profiles/svg/pg18/go-lib-pq/T6-multiparam-default-0.svg) |
| go-pgx (multiparam) | 68 | 3 | 24 |  |  |  | 2 |  | 1 |  | 2 |  | 66 |  | 17 | 16 | [svg](../results/profiles/svg/pg18/go-pgx/T6-multiparam-default-0.svg) |
| go-pgx-stdlib (multiparam) | 69 | 3 | 25 |  |  |  | 1 |  |  |  | 1 |  | 60 |  | 15 | 25 | [svg](../results/profiles/svg/pg18/go-pgx-stdlib/T6-multiparam-default-0.svg) |
| java-pgjdbc (multiparam) | 83 |  | 0 |  |  |  | 15 | 0 |  |  | 1 | 1 | 51 |  | 44 | 5 | [svg](../results/profiles/svg/pg18/java-pgjdbc/T6-multiparam-default-0.svg) |
| java-r2dbc-postgresql (multiparam) | 86 |  | 13 |  |  |  | 0 |  |  |  |  |  | 65 |  |  | 35 | [svg](../results/profiles/svg/pg18/java-r2dbc-postgresql/T6-multiparam-default-0.svg) |
| node-pg (multiparam) | 25 | 1 | 2 | 69 |  |  | 2 |  |  |  | 1 |  | 74 |  | 5 | 20 | [svg](../results/profiles/svg/pg18/node-pg/T6-multiparam-default-0.svg) |
| node-pg-native (multiparam) | 20 | 1 | 36 | 39 |  |  | 2 |  |  |  |  | 0 | 24 |  | 70 | 6 | [svg](../results/profiles/svg/pg18/node-pg-native/T6-multiparam-default-0.svg) |
| node-postgres-js (multiparam) | 25 |  | 2 | 69 |  |  | 1 | 0 |  |  | 1 | 0 | 71 |  | 2 | 27 | [svg](../results/profiles/svg/pg18/node-postgres-js/T6-multiparam-default-0.svg) |
| odbc-psqlodbc (multiparam) | 67 | 17 | 12 |  |  |  | 3 |  |  |  | 1 |  | 94 |  | 6 |  | [svg](../results/profiles/svg/pg18/odbc-psqlodbc/T6-multiparam-default-0.svg) |
| perl-dbd-pg (multiparam) | 79 | 12 | 8 |  |  |  | 1 |  |  |  |  |  | 68 |  |  | 32 | [svg](../results/profiles/svg/pg18/perl-dbd-pg/T6-multiparam-default-0.svg) |
| php-pdo-pgsql (multiparam) | 30 | 16 | 11 | 39 |  |  | 3 |  |  |  |  |  | 24 |  |  | 76 | [svg](../results/profiles/svg/pg18/php-pdo-pgsql/T6-multiparam-default-0.svg) |
| php-pgsql (multiparam) | 16 | 21 | 14 | 44 |  |  | 5 |  |  |  | 1 |  | 62 |  |  | 38 | [svg](../results/profiles/svg/pg18/php-pgsql/T6-multiparam-default-0.svg) |
| py-asyncpg (multiparam) | 63 | 1 | 5 | 29 |  |  | 0 |  |  | 0 |  |  | 85 |  | 12 | 3 | [svg](../results/profiles/svg/pg18/py-asyncpg/T6-multiparam-default-0.svg) |
| py-pg8000 (multiparam) | 14 | 2 | 6 | 76 |  |  |  |  |  |  |  |  | 96 |  | 4 |  | [svg](../results/profiles/svg/pg18/py-pg8000/T6-multiparam-default-0.svg) |
| py-psycopg (multiparam) | 19 | 2 | 13 | 65 |  |  |  |  |  |  |  |  | 96 |  | 4 | 1 | [svg](../results/profiles/svg/pg18/py-psycopg/T6-multiparam-default-0.svg) |
| py-psycopg-async (multiparam) | 20 | 2 | 12 | 65 |  |  |  |  |  |  |  |  | 96 |  | 4 | 0 | [svg](../results/profiles/svg/pg18/py-psycopg-async/T6-multiparam-default-0.svg) |
| py-psycopg-pure (multiparam) | 20 | 2 | 9 | 68 |  |  |  |  |  |  |  |  | 98 |  | 2 |  | [svg](../results/profiles/svg/pg18/py-psycopg-pure/T6-multiparam-default-0.svg) |
| py-psycopg2 (multiparam) | 32 | 2 | 18 | 48 |  |  |  |  |  |  |  |  | 92 |  | 6 | 2 | [svg](../results/profiles/svg/pg18/py-psycopg2/T6-multiparam-default-0.svg) |
| rb-pg (multiparam) | 41 | 7 | 14 | 36 |  |  | 2 |  |  |  |  |  | 75 |  |  | 25 | [svg](../results/profiles/svg/pg18/rb-pg/T6-multiparam-default-0.svg) |
| rust-postgres (multiparam) | 76 | 9 | 10 |  |  |  | 4 | 0 |  |  | 1 |  | 54 |  | 46 |  | [svg](../results/profiles/svg/pg18/rust-postgres/T6-multiparam-default-0.svg) |
| rust-sqlx (multiparam) | 32 | 53 | 4 |  |  |  | 4 |  | 3 | 2 | 1 |  | 33 |  | 67 |  | [svg](../results/profiles/svg/pg18/rust-sqlx/T6-multiparam-default-0.svg) |
| rust-tokio-postgres (multiparam) | 76 | 5 | 14 |  |  |  | 4 |  |  |  | 1 |  | 50 |  | 50 |  | [svg](../results/profiles/svg/pg18/rust-tokio-postgres/T6-multiparam-default-0.svg) |
| dotnet-dapper (batch) | 17 |  |  |  |  |  | 12 | 2 |  |  | 43 | 26 | 31 | 1 | 3 | 65 | [svg](../results/profiles/svg/pg18/dotnet-dapper/T6-batch-default-0.svg) |
| dotnet-efcore (batch) | 86 | 2 |  | 1 |  |  | 1 |  | 1 | 0 | 4 | 4 | 17 | 72 | 4 | 7 | [svg](../results/profiles/svg/pg18/dotnet-efcore/T6-batch-default-0.svg) |
| go-gorm (batch) | 71 | 4 | 20 |  |  |  | 1 |  |  |  | 2 | 2 | 32 | 32 | 3 | 33 | [svg](../results/profiles/svg/pg18/go-gorm/T6-batch-default-0.svg) |
| go-sqlx (batch) | 70 | 4 | 22 |  |  |  | 1 |  | 1 |  | 1 |  | 41 | 35 | 4 | 19 | [svg](../results/profiles/svg/pg18/go-sqlx/T6-batch-default-0.svg) |
| java-hibernate (batch) | 29 |  |  |  |  |  | 43 | 9 |  |  | 14 | 4 | 83 | 14 |  | 2 | [svg](../results/profiles/svg/pg18/java-hibernate/T6-batch-default-0.svg) |
| java-jdbctemplate (multiparam) | 88 |  | 0 |  |  |  | 11 |  |  |  | 0 |  | 76 | 5 | 15 | 4 | [svg](../results/profiles/svg/pg18/java-jdbctemplate/T6-multiparam-default-0.svg) |
| java-jooq (multiparam) | 94 |  | 2 | 1 |  |  | 2 |  |  |  |  |  | 7 | 87 | 2 | 4 | [svg](../results/profiles/svg/pg18/java-jooq/T6-multiparam-default-0.svg) |
| node-drizzle (batch) | 15 |  | 1 | 83 |  |  |  |  |  |  |  |  |  | 96 |  | 4 | [svg](../results/profiles/svg/pg18/node-drizzle/T6-batch-default-0.svg) |
| node-knex (batch) | 23 | 1 | 2 | 73 |  |  | 1 |  |  |  |  |  | 41 | 49 | 1 | 9 | [svg](../results/profiles/svg/pg18/node-knex/T6-batch-default-0.svg) |
| node-prisma (batch) | 48 | 1 | 7 | 43 |  |  |  |  |  |  |  |  | 1 | 90 | 1 | 9 | [svg](../results/profiles/svg/pg18/node-prisma/T6-batch-default-0.svg) |
| node-sequelize (batch) | 19 |  | 4 | 76 |  |  |  |  |  |  |  |  | 11 | 76 | 6 | 6 | [svg](../results/profiles/svg/pg18/node-sequelize/T6-batch-default-0.svg) |
| node-typeorm (batch) | 16 | 1 | 8 | 74 |  |  | 0 |  |  |  |  |  | 11 | 73 |  | 16 | [svg](../results/profiles/svg/pg18/node-typeorm/T6-batch-default-0.svg) |
| php-dbal (multiparam) | 20 | 12 | 10 | 57 |  |  | 1 |  |  |  |  |  | 36 |  |  | 64 | [svg](../results/profiles/svg/pg18/php-dbal/T6-multiparam-default-0.svg) |
| php-doctrine-orm (batch) | 8 | 1 | 3 | 53 |  |  | 22 | 2 |  |  | 8 | 2 | 43 |  |  | 57 | [svg](../results/profiles/svg/pg18/php-doctrine-orm/T6-batch-default-0.svg) |
| php-eloquent (batch) | 11 | 8 | 9 | 71 |  |  | 1 |  |  |  |  |  | 21 |  |  | 79 | [svg](../results/profiles/svg/pg18/php-eloquent/T6-batch-default-0.svg) |
| py-django-orm (batch) | 15 | 1 | 8 | 76 |  |  |  |  |  |  |  |  | 25 | 67 | 7 |  | [svg](../results/profiles/svg/pg18/py-django-orm/T6-batch-default-0.svg) |
| py-sqlalchemy-core (multiparam) | 19 | 1 | 9 | 71 |  |  |  |  |  |  |  |  | 18 | 81 | 1 |  | [svg](../results/profiles/svg/pg18/py-sqlalchemy-core/T6-multiparam-default-0.svg) |
| py-sqlalchemy-orm (batch) | 17 | 1 | 6 | 65 |  |  | 9 |  |  |  | 2 | 1 | 30 | 66 | 3 | 1 | [svg](../results/profiles/svg/pg18/py-sqlalchemy-orm/T6-batch-default-0.svg) |
| rb-activerecord (batch) | 47 | 1 | 8 | 30 |  |  | 9 | 1 |  |  | 3 | 1 | 22 | 73 | 4 |  | [svg](../results/profiles/svg/pg18/rb-activerecord/T6-batch-default-0.svg) |
| rb-sequel (batch) | 39 | 1 | 9 | 26 |  |  | 15 | 3 |  |  | 6 | 2 | 35 | 54 | 1 | 10 | [svg](../results/profiles/svg/pg18/rb-sequel/T6-batch-default-0.svg) |
| rust-diesel (batch) | 72 | 7 | 16 |  |  |  | 2 |  | 1 | 1 |  |  | 20 | 73 | 8 |  | [svg](../results/profiles/svg/pg18/rust-diesel/T6-batch-default-0.svg) |
| rust-seaorm (batch) | 80 | 3 | 8 |  |  |  | 2 | 1 | 4 | 2 | 0 |  | 41 | 51 | 8 |  | [svg](../results/profiles/svg/pg18/rust-seaorm/T6-batch-default-0.svg) |

