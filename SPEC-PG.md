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
