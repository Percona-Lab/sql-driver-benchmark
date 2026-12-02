# Validation — anomalies checked and explained

> **AI-generated results.** This benchmark was designed, run and analyzed with an AI assistant (Claude). Results and
> findings have been spot-checked by a person, but not every number and explanation has been verified in detail, and some
> may be wrong. The code and raw data are published so you can verify anything here; please report problems as
> [issues](https://github.com/Percona-Lab/sql-driver-benchmark/issues).

Pass of 2026-11-29 → 2026-12-02. Two rules were checked across every result on both servers:

1. **A framework should not use less client CPU than the driver it is built on**, unless it does different work.
2. **A driver should not beat the lower-level library it shares code with**, or the same library from another language,
   unless the work differs.

Every cell breaking a rule was investigated. Experiments ran on a separate temporary machine (8-vCPU dedicated VM, same
OS, servers, data and code as the benchmark host) as A/B comparisons on that machine only; all published numbers come
from the benchmark host. Fixes were rerun there and the scan repeated on the fresh data.

## Measurement problems found and fixed

| Problem | Effect | Fix |
|---|---|---|
| **JIT plateau before tier-up.** .NET tiered compilation and Ruby YJIT optimize a method after about 30 calls; the runner's test function is called once per iteration, so a short warm-up measured unoptimized driver code on a flat plateau that the stability check cannot see. Frameworks call their per-row code thousands of times and were optimized at once. | .NET/Ruby frameworks appeared cheaper than their driver. MySqlConnector wide rows: 245 ns/cell before the 30th call, 62 after. | All JIT stacks rerun for T3, T4, T5 with a minimum warm-up: 40 for .NET and Ruby, 20 for Node.js, 10 for Java ([SPEC](../SPEC.md) section 6). |
| **Java: same plateau, smaller.** Connector/J 1 KB documents on MariaDB: 1,532 published, about 600 ns/KB once warm. | Hibernate looked cheaper than Connector/J on documents. | Covered by the rerun. |
| **Java short document iterations.** 1k, 10k and mixed-document iterations take 7–60 ms; background JIT-compiler and GC threads add 2–4× spikes to single iterations (they count as process CPU). | Large spread between processes in those cells. | Rerun with a minimum warm-up of 40 and 15 measured iterations per process: cells with more than 5% spread between processes fell from 143 to 57 of 216; the rest keep the "higher run-to-run spread" note. |
| **PHP driver runner did extra work:** a generator call per row, PDO's default `FETCH_BOTH` rows rebuilt into numeric arrays in PHP, mysqli rows copied. | Doctrine DBAL/ORM appeared cheaper than PDO/mysqli. | Inline fetch loops as an application writes them; PHP T3–T5 rerun. |
| **App-built INSERT text was built slowly** in C (`sprintf("%.17g")`), C++, Go (`fmt`) and Rust (`format!` per row). | Node.js beat C on "App builds the SQL text"; the comparison measured string formatting, not the driver. | C: hand-written integers + Ryu for doubles; C++ `std::to_chars`; Go `strconv.Append*` into a reused buffer; Rust one reused `String`. Rerun. |
| **Ruby mysql2 tuned prepared statements printed a warning on every execute** (an option the prepared-statement API rejects): 200,000 lines per measured iteration. | Tuned point selects slower than default. | Option removed for prepared statements; rerun. Every result now records `stderr_bytes`: no other cell prints more than a one-time start-up banner (Hibernate/jOOQ ~1.5 KB, R2DBC 445 B). |
| **go-sql-driver tuned app-built INSERT** was not rerun with the new builder at first (258 vs 113 µs per 1,000 rows default). | | Rerun: 113 µs. |
| **Python mysqlx app-built INSERT** was marked n/a for lacking an escaping function, while the Rust, JDBC and ODBC runners escape in application code. | | Now measured with application-side escaping. |

## Real differences (noted under the tables)

| Observation | Cause |
|---|---|
| Node.js cheaper than C on TLS connects without a CA | libmysqlclient, Connector/C and the drivers built on them load and parse the whole system CA bundle on every connect although they verify nothing. Node does not. |
| Dapper and EF Core cheaper than MySqlConnector on 100 KB JSON | The driver runner streams and drops each 100 KB string at once; .NET returns that Large Object Heap memory to the OS and faults it in again (page faults: 53% of the driver profile vs 16%). Dapper keeps the list (about 100 MB more memory) and avoids the churn. |
| JdbcTemplate and jOOQ tuned bulk insert slower than default | They re-prepare the 4,000-parameter statement on every call: Connector/J's statement cache skips SQL longer than `prepStmtCacheSqlLimit` (256 characters by default) and this statement is about 36 KB. A real configuration trap. |
| JdbcTemplate tuned cheaper than Connector/J tuned on documents | Tuned sets `setFetchSize(Integer.MIN_VALUE)`, so it streams every result: each value is dropped after use and the GC has far less live data than with the buffered driver cell. |
| MariaDB Connector/J tuned connect slower than default | The driver parses its connection options by reflection on every connect; more options cost more. |
| MySql.Data connects to MariaDB at 2.3× the cost of Percona | It runs 7 statements per connect on both servers, including `SHOW COLLATION`. MariaDB 12.3 returns 71.6 KB for it, Percona 15.5 KB, and MySql.Data parses it every time. MySqlConnector caches this. |
| Django and SQLAlchemy cheaper than their driver on streamed rows | They fetch in chunks (`fetchmany`); the driver runner uses the plain cursor iterator, one call per row. A cheaper driver API, not lower overhead. |
| GORM and sqlx cheaper than go-sql-driver on JSON parsing | The bare driver process keeps almost no live heap, so Go's GC (triggered when the heap doubles) runs 868 times per iteration against 203 in the frameworks. |
| Diesel cheaper than the C baseline on documents | Diesel reads through server-side prepared statements (binary protocol); the C baseline uses text. |
| Doctrine DBAL, Doctrine ORM and Eloquent about 15% cheaper than PDO on mixed-size documents | They read the whole result with one `fetchAll()` call inside PDO's C code (`fetchFirstColumn`, `pluck`); the driver runner calls `fetch()` from PHP once per row, which shows when a result has many small values. A cheaper PDO API, not lower framework overhead. On rows and wide rows, after the runner fix, the frameworks cost more than PDO as expected. |
| Drizzle's iterator 8× its buffered read | Per row it pauses and resumes the stream and races three promises. |
| MariaDB Connector/ODBC 1.4× costlier on Percona than on MariaDB (1 KB values) | Page faults inside Connector/C's result buffering occur only against Percona through the ODBC driver; Connector/C used directly shows no difference. Not traced further. |
| Java wide rows: Connector/J runner vs JdbcTemplate | Both profiles show the same driver work. The gap is JIT code shape: moving per-row work into its own method recovers about a third of it. Partly explained. |
| EF Core tuned bulk insert | No gain from tuning; within noise. |
| Non-C drivers cheaper than C on some row tests | MariaDB Connector/J decodes values lazily (only on access); C `mysql_store_result` copies the whole 100 KB-value result into its own buffers before the application sees a row. |
