# MySQL compared with PostgreSQL — the same kind of driver, the same frameworks

> **AI-generated results.** This benchmark was designed, run and analyzed with an AI assistant (Claude). Results and findings have been spot-checked by a person, but not every number and explanation has been verified in detail, and some may be wrong. The code and raw data are published so you can verify anything here; please report problems as [issues](https://github.com/Percona-Lab/sql-driver-benchmark/issues).

Client CPU of comparable drivers and of the same frameworks against **Percona Server for MySQL 9.7** and **PostgreSQL 18**
(Percona Distribution), on the same host, with the same data, tests and method ([SPEC.md](../SPEC.md),
[SPEC-PG.md](../SPEC-PG.md)). MariaDB 12.3 and PostgreSQL 19 give the same picture (see the per-database reports:
[MySQL drivers](phase1.md), [frameworks](phase3.md), [PostgreSQL drivers](pg-drivers.md), [PostgreSQL frameworks](pg-frameworks.md)).

"Comparable" pairs drivers of the same kind in each language (the C client library with the C client library, JDBC with
JDBC, the pure-JavaScript driver with the pure-JavaScript driver); sqlx and the frameworks are the same library on both
databases. Where a pair's drivers read different result formats, the variant each one used is named in the cell.

## Key findings

- **Connecting costs 2–86× more client CPU on PostgreSQL (median 24× over the pairs below)**, because of the SCRAM-SHA-256 login (PBKDF2 on the client)
  and libpq's slow implementation of it: libmysqlclient 23.9 µs (caching_sha2_password fast
  path) vs libpq 2,060 µs; JDBC 71.6 vs 894 µs. The server
  side differs as much: a PostgreSQL connection starts a backend process (1,370 µs of server CPU), a MySQL
  connection a thread (46 µs). With TLS the gap narrows, since the TLS handshake costs both
  (727 vs 2,765 µs verified). Connection pooling matters more on
  PostgreSQL.
- **Point selects cost about the same:** prepared statements PostgreSQL ÷ MySQL 0.73–2.6× across the pairs (median
  0.97×); the C libraries 4.23 vs 4.22 µs. With each driver's
  default parameter API, 9 of 16 PostgreSQL drivers are cheaper than their MySQL counterpart (several MySQL
  drivers prepare and close a statement per query, or interpolate on the client). The expensive outliers come from driver
  design: Npgsql's synchronous API and the Rust `postgres` crate's extra round trip ([pg-drivers.md](pg-drivers.md)).
- **Reading many rows is often cheaper on PostgreSQL:** libpq 27.9 vs libmysqlclient
  37.1 ns/row; pgjdbc 32 vs Connector/J
  161; psycopg2 67.9 vs mysqlclient
  218. Wide rows go the other way for the C libraries (14.5
  vs 24.9 ns/cell).
- **Documents cost more on PostgreSQL:** both servers convert their binary JSON to text on every read, and PostgreSQL's
  `jsonb` text is 10% larger than the stored document; client CPU for 10 KB JSON: libmysqlclient
  218 vs libpq 471 ns/KB; libpq's extra cost is kernel work (it polls before each receive, maps and unmaps
  memory for each result and takes more page faults; the PostgreSQL server is also slower to produce the text,
  3,727 vs 2,136 ns/KB of server CPU, so libpq waits more). Binary columns are much more expensive in
  PostgreSQL's text format (hex `bytea`: libpq 1,954 vs libmysqlclient 230
  ns/KB) and similar in binary format (407).
- **Bulk insert:** PostgreSQL's COPY is the cheapest way to load rows in this benchmark on either database (libpq
  56 µs per 1,000 rows; MySQL's LOAD DATA was not measured). Multi-row INSERTs with bound parameters cost
  libpq 93 vs libmysqlclient 65.9 µs.
- **The same framework on both:** framework overhead follows the framework, not the database (tables below): Hibernate,
  Eloquent, Doctrine ORM and Prisma are expensive on both; Dapper, JdbcTemplate, sqlx and Diesel are thin on both.

## Client and server CPU per operation, C client libraries

Server CPU is the database's CPU per operation over the same measured iterations (MySQL: the server process; PostgreSQL:
all backend processes of the service, since each connection has its own). It is measured in 10 ms clock ticks, so small
values are approximate.

| work | unit | client: libmysqlclient → Percona | client: libpq → PG 18 | server: Percona | server: PG 18 | server: PG 19 |
|---|---|---:|---:|---:|---:|---:|
| connect | µs | 23.9 | 2,060 | 46 | 1,370 | 1,434 |
| TLS connect | µs | 3,598 | 2,648 | 385 | 1,870 | 1,925 |
| point select (prepared) | µs | 4.23 | 4.22 | 9.1 | 7.6 | 7.55 |
| 1M rows (per row) | ns | 37.1 | 27.9 | 80 | 60 | 60 |
| 10 KB JSON (per KB) | ns | 218 | 471 | 2,136 | 3,727 | 3,136 |
| 10 KB blob (per KB) | ns | 230 | 1,954 | 350 | 1,952 | 1,101 |
| bulk insert (per 1,000 rows) | µs | 65.9 | 93 | 1,650 | 1,330 | 1,340 |

## Comparable drivers (Percona / PG 18), client CPU

| kind | MySQL driver / PostgreSQL driver | connect, µs | verified TLS connect, µs | point select, µs | 1M rows, ns/row | wide rows, ns/cell | 10 KB JSON, ns/KB | bulk insert, µs/1,000 rows |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| C client library | c-libmysqlclient / c-libpq | 23.9 / 2,060 | 727 / 2,765 | 4.23 / 4.26 (prepared / param) | 37.1 / 27.9 | 14.5 / 24.9 | 218 / 471 | 65.9 / 93 |
| C++ | cpp-mysql-connector / cpp-libpqxx | 45.1 / 2,049 | 762 / 2,772 | 5.14 / 4.61 (prepared / param) | 55 / 30.7 | 63.8 / 26.3 | 233 / 493 | 185 / 182 |
| JDBC | java-connector-j / java-pgjdbc | 71.6 / 894 | 4,233 / 2,212 | 6.11 / 4.46 | 161 / 32 | 88.6 / 63.4 | 290 / 412 | 397 / 119 |
| Go, database/sql | go-sql-driver / go-pgx-stdlib | 31.6 / 702 | 395 / 1,077 | 13.4 / 6.75 | 101 / 140 | 61.9 / 99.3 | 332 / 817 | 312 / 517 |
| Go, native API | go-mysql / go-pgx | 39.4 / 688 | 452 / 1,060 | 13.2 / 5.97 | 83.4 / 65.1 (text-buffered / text-streamed) | 25.6 / 56.7 | 349 / 608 | 277 / 437 |
| Python, C-based | py-mysqlclient / py-psycopg2 | 46.6 / 2,124 | 816 / 2,834 | 6.99 / 5.71 | 218 / 67.9 | 197 / 119 | 463 / 544 | 1,811 / 2,230 |
| Python, pure | py-pymysql / py-pg8000 | 64.4 / 655 | 873 / 1,472 | 13.3 / 40 | 1,125 / 1,235 | 504 / 976 | 531 / 705 | 1,613 / 2,885 |
| Node.js, pure JS | node-mysql2 / node-pg | 317 / 709 | 1,361 / 1,680 | 8.86 / 9.51 | 102 / 239 | 130 / 268 | 557 / 968 | 196 / 405 |
| PHP, native ext | php-mysqli / php-pgsql | 25.5 / 2,068 | 742 / 2,793 | 11.4 / 4.47 | 111 / 84.2 | 48.7 / 75.2 | 554 / 876 | 267 / 285 |
| PHP, PDO | php-pdo-mysql / php-pdo-pgsql | 25.6 / 2,059 | 746 / 2,785 | 4.98 / 4.5 | 107 / 78.6 | 53.9 / 63.8 | 566 / 864 | 467 / 383 |
| Ruby | rb-mysql2 / rb-pg | 31.7 / 2,178 | 788 / 2,996 | 6.71 / 5.63 (prepared / param) | 244 / 165 | 259 / 113 | 559 / 771 | 351 / 742 |
| .NET | dotnet-mysqlconnector / dotnet-npgsql | 80.2 / 743 | 1,336 / 1,930 | 5.38 / 20.8 | 113 / 61.9 (text-streamed / binary-streamed) | 32.9 / 71.5 (mix-text / mix-binary) | 249 / 3,269 | 405 / 544 |
| Rust, sync | rust-mysql / rust-postgres | 34.1 / 960 | 243 / 1,431 | 4.6 / 15.7 | 89.4 / 143 | 36.9 / 29.8 | 301 / 394 | 75.9 / 92.4 |
| Rust, sqlx (same library) | rust-sqlx / rust-sqlx | 29.4 / 703 | 239 / 888 | 12.6 / 10.1 | 270 / 209 | 75.5 / 87.5 | 202 / 386 | 87.6 / 146 |
| Python asyncio | py-asyncmy / py-asyncpg | 156 / 722 | 1,168 / 1,649 | 11.4 / 15.7 | 134 / 145 (text-buffered / binary-buffered) | 95.8 / 179 (mix-text / mix-binary) | 618 / 670 | 1,057 / 1,587 |
| Rust async | rust-mysql-async / rust-tokio-postgres | 31.2 / 966 | 263 / 4,405 | 5.78 / 14.1 | 247 / 148 | 37.2 / 34 (mix-text / mix-binary) | 339 / 379 | 77.7 / 97.4 |
| R2DBC | java-r2dbc-mysql / java-r2dbc-postgresql | 69.9 / 1,198 | 1,634 / 2,488 | 10.5 / 10.9 | 336 / 328 | 98.6 / 187 | 325 / 450 | 449 / 1,519 |
| Perl DBI | perl-dbd-mysql / perl-dbd-pg | 49.2 / 2,087 | 851 / 2,868 | 5.15 / 4.95 | 155 / 151 | 140 / 164 | 1,260 / 1,424 | 971 / 1,040 |
| ODBC | odbc-mysql / odbc-psqlodbc | 157 / 2,165 | 944 / 2,945 | 5.51 / 5 | 127 / 154 | 54.1 / 201 | 240 / 861 | 424 / 418 |

## The same frameworks (Percona / PG 18), client CPU, default configuration

| framework | point select, µs (MySQL / PG) | 1M rows, ns/row (MySQL / PG) | wide rows, ns/cell (MySQL / PG) | bulk insert, µs/1,000 rows (MySQL / PG) |
|---|---:|---:|---:|---:|
| py-sqlalchemy-core | 45.3 / 64 | 483 / 580 | 205 / 92.9 | 3,225 / 6,853 |
| py-sqlalchemy-orm | 76.7 / 98.3 | 3,397 / 3,352 | 449 / 345 | 15,389 / 19,070 |
| py-django-orm | 98.4 / 114 | 1,987 / 2,111 | 366 / 277 | 8,014 / 6,678 |
| java-jdbctemplate | 7.75 / 4.69 | 165 / 38.8 | 63.9 / 66.4 | 5,661 / 248 |
| java-jooq | 9.58 / 6.93 | 306 / 79.4 | 184 / 86.2 | 6,097 / 541 |
| java-hibernate | 10.2 / 5.37 | 1,552 / 613 | 192 / 73.9 | 8,118 / 5,425 |
| go-sqlx | 14.2 / 7.27 | 222 / 249 | 127 / 144 | 466 / 838 |
| go-gorm | 17.7 / 10 | 323 / 362 | 222 / 241 | 619 / 1,255 |
| node-knex | 12.9 / 15.4 | 102 / 236 | 129 / 268 | 379 / 851 |
| node-drizzle | 21.4 / 23.5 | 216 / 378 | 288 / 239 | 6,648 / 13,017 |
| node-sequelize | 36.9 / 35.9 | 1,636 / 1,937 | 499 / 469 | 2,833 / 3,752 |
| node-typeorm | 18.5 / 19.1 | 641 / 815 | 278 / 389 | 8,163 / 9,005 |
| node-prisma | 44.6 / 36.4 | 763 / 687 | 875 / 526 | 33,744 / 34,069 |
| dotnet-dapper | 6.07 / 21 | 160 / 62.8 | 97.5 / 97.5 | 5,613 / 20,768 |
| dotnet-efcore | 11.9 / 28.9 | 1,140 / 1,046 | 132 / 135 | 3,252 / 5,407 |
| php-dbal | 7.52 / 7.38 | 170 / 147 | 124 / 139 | 6,241 / 6,694 |
| php-doctrine-orm | 14 / 14.1 | 3,982 / 3,975 | 640 / 659 | 11,009 / 11,423 |
| php-eloquent | 48.8 / 50.4 | 4,576 / 4,728 | 802 / 810 | 1,600 / 1,726 |
| rb-sequel | 10.1 / 6.3 | 249 / 230 | 324 / 1,729 | 27,909 / 14,674 |
| rb-activerecord | 14 / 13.1 | 601 / 456 | 556 / 805 | 26,285 / 27,917 |
| rust-seaorm | 18.8 / 17.7 | 325 / 271 | 145 / 81.4 | 316 / 614 |
| rust-diesel | 5.29 / 4.72 | 71.4 / 60.9 | 53.7 / 67.4 | 1,137 / 429 |

