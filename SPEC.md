# MySQL / MariaDB driver overhead benchmark — specification

Goal: measure the **client-side cost** (CPU time, memory) of MySQL and MariaDB
drivers and of the frameworks built on them, across programming languages.
This is not a database benchmark: the server configuration is fixed and the
same for every stack; only driver/framework options vary.

## 1. Fixed environment

| Item | Value |
|---|---|
| Host | Vultr bare metal vbm-6c-32gb-amd (EPYC 4245P Zen 5, 6C, 32 GB, 2× Samsung PM9A3 NVMe), ewr, Ubuntu 26.04.1 (upgraded in place from 24.04; Vultr has no 26.04 image for this plan), kernel 7.0. `tcp_max_tw_buckets=4096` so TIME_WAIT sockets from earlier connects do not slow later ones |
| CPU | `nosmt`, boost off, `performance` governor with min = max = 3.9 GHz (verified under load); applied at boot by `dbbench-cpu.service` |
| Pinning | client on CPU 5 (`isolcpus=5`; not `nohz_full`, whose context tracking adds +14% to a TCP connect); mysqld `CPUAffinity=1 2 3`; CPUs 0 and 4 for OS, orchestrator, profilers |
| Servers | Percona Server for MySQL 9.7.2-3 LTS (`ps`, apt, port 3306), MariaDB 12.3.4 LTS (`maria`, official bintar in /opt/mariadb, port 3307); only one running at a time (`dbctl.sh start ps\|maria`). Users: `bench` (caching_sha2 on ps, native on maria), `bench_ed` (ed25519, maria) |
| Transport | TCP 127.0.0.1 (default); Unix socket as a T1/T2 variant |
| TLS | TLS 1.3, one ECDSA P-256 server cert used by both servers; client verifies CA in `tls-verify` variant |
| Server config | buffer pool 16 GB (all data in memory), binlog off, `innodb_flush_log_at_trx_commit=2`, `max_allowed_packet=256M`, everything else default. Identical for every stack, never tuned per stack. |
| Runtimes | Java 25 LTS, Python 3.14, Go 1.27.4, Node 26 LTS, PHP 8.5, Ruby 4.0.9 (built with YJIT + frame pointers), .NET 10 LTS, Rust stable, GCC; Oracle libmysqlclient 9.7 LTS, MariaDB Connector/C (distro). Exact versions in `versions.txt` |

## 2. Data set (created once per server by `orchestrator/load.py`)

| Table | Shape | Notes |
|---|---|---|
| `t_int` | `id INT PK, v INT NOT NULL`, 1,000,000 rows | `v = (id * 7919) % 1000003` |
| `t_wide_int` | `id INT PK, c001..c100 INT NOT NULL`, 10,000 rows | |
| `t_wide_mix` | `id INT PK` + 100 columns, 10,000 rows | 10-type pattern repeated 10×: `INT`, `BIGINT`, `DECIMAL(15,2)`, `DOUBLE`, `VARCHAR(32)`, `DATETIME(6)`, `DATE`, `TINYINT`, `VARCHAR(255) NULL` (~10% NULL), `INT NULL` (~10% NULL) |
| `t_blob` | `id INT PK, size_class VARCHAR(8), doc JSON, doc_bin LONGBLOB` | 1,000 rows each of `1k`, `10k`, `100k`, `mix` (70% 1K / 25% 10K / 5% 100K). ASCII-only JSON, so char length = byte length. `doc_bin` holds the same bytes. |
| `t_bulk` | `id INT PK, a INT, b VARCHAR(32), c DOUBLE` | Emptied (`TRUNCATE`) before each measured iteration, outside the timing. |

Expected checksums are computed by the loader and stored in `data/expected.json`.
Point-select ids: `data/ids_200k.txt` (seeded, same for all stacks), read by the
runner before timing.

## 3. Tests

All single-threaded. Every test verifies a checksum; a mismatch invalidates the run.

TLS: T2–T6 run with TLS explicitly **off** for every stack (several drivers default to TLS-preferred, which
would otherwise mix crypto cost into the driver comparison); `+tls` variants (T3, T5) turn it on. Every runner
reports the negotiated cipher of the connection under test. caching_sha2_password: the orchestrator fills the
server's auth cache after every restart, so T1 measures the fast-auth path.

| Test | Work in one measured iteration | Variants | Reported unit |
|---|---|---|---|
| **T0 footprint** | Start, load driver, open 1 connection, run `SELECT 1` | — | RSS after load, RSS delta per connection, startup CPU |
| **T1 connect** | 2,000 × (connect, authenticate, `COM_QUIT`/close). No pooling: pooling is disabled even where it is the default (.NET, ORMs use null pools) | `tcp`, `tls`, `tls-verify`, `tls-resume` (where supported), `socket`; auth: `caching_sha2` (ps), `native` + `ed25519` (maria) | client CPU µs/connect, wall µs |
| **T2 point select** | 200,000 × `SELECT v FROM t_int WHERE id = ?` | `literal` (id in SQL text), `param` (driver's parameter API, client-side if that is the default), `prepared` (server prepare once, execute N) | client CPU µs/query |
| **T3 1M ints** | `SELECT v FROM t_int`, sum `v` on the client | `text`/`binary` protocol × `buffered`/`streamed` result | client ns/row, peak RSS |
| **T4 wide** | `SELECT * FROM t_wide_int` / `t_wide_mix`, touch every cell | `int`, `mix` × `text`/`binary` | client ns/cell, peak RSS |
| **T5 blob** | `SELECT doc FROM t_blob WHERE size_class = ?` (1,000 rows), 20 repetitions in one process, touch each value | `1k`, `10k`, `100k`, `mix` × `json`/`blob` column; extra `parse` variant (parse JSON with the language's standard library) | client ns/KB, peak RSS, RSS after, GC/alloc counts |
| **T6 bulk insert** | 1,000,000 rows into `t_bulk`, 1,000 rows per statement, `COMMIT` per statement; row values generated in the runner (part of the measured cost) | `sqltext` (app builds multi-row INSERT text, using the driver's escaping function), `multiparam` (one statement with 1,000 × 4 placeholders), `batch` (driver's native batch API: `rewriteBatchedStatements`, `executemany`, MariaDB bulk execute, …) | client µs/statement, ns/row |

Touch rules (same everywhere):
- **T3**: add `v` to a 64-bit sum.
- **T4**: read every cell with the driver's natural typed accessor (the default type mapping; e.g. `getBigDecimal` for DECIMAL in JDBC, whatever object the Python driver returns). Checksum = number of non-NULL cells + sum of all integer-family values + sum of string lengths. DECIMAL, DOUBLE, DATE and DATETIME are touched (accessed, NULL-checked) but not summed, so no app-side conversion is added.
- **T5**: checksum = sum over values of (length + sum of the code units at positions 0, 64, 128, …). The stride of 64 reads every cache line without making a language loop over every byte.
- **T6 rows**: `id = i`, `a = i * 3`, `b = "name-" + i`, with an apostrophe (`"o'k-" + i`) on every 10th row so escaping is exercised, `c = i * 0.5`.

Language floor: each runner also runs the same touch loop over equivalent
in-memory data (`--floor`), so the driver cost can be reported net of the
language's own iteration cost.

## 4. Configurations (driver/framework tuning only)

- `default`: the library's defaults, plus only what is needed to run the test (credentials, TLS settings, pooling off for T1).
- `tuned`: the best-known **driver or framework options** for that test (listed per stack in `stacks.yaml`). No server-side changes. A tuned option may change the returned types (e.g. raw bytes), but the app must still compute the same checksum, and the conversion counts as measured cost.

## 5. Runner contract

One runner per stack, in its own directory `stacks/<lang>/<stack>/`, built by `build.sh`.

```
run --test T3 --variant text-buffered --config default \
    --server ps --host 127.0.0.1 --port 3306 [--socket PATH] \
    --warmup N --iters K [--floor] --out result.json
```

- Unsupported test/variant: exit 3 with a one-line reason (it is recorded as `n/a` with that reason).
- Each measured iteration lasts ≥ 1 s (iteration counts above are scaled up by the orchestrator if needed).
- Per iteration, the runner records:
  - `cpu_ns`: process CPU (user + sys) from the best ns/µs source (`CLOCK_PROCESS_CPUTIME_ID`, `getProcessCpuTime`, `process.cpuUsage`, …). Process CPU, not thread CPU, so GC and JIT threads are counted. They share the client's one pinned core.
  - `wall_ns`: monotonic clock.
  - `srv_ticks`: mysqld utime + stime from `/proc/<pid>/stat` (pid in `$MYSQLD_PID`).
  - `rss_peak_kb`: write `5` to `/proc/self/clear_refs` before the iteration, read `VmHWM` after.
  - `rss_end_kb`.
  - `checksum`.
  - Runtime counters where available: `alloc_bytes`, `gc_count`, `gc_ns`.
- Output JSON: stack, driver and runtime versions, options used, warmup and iterations, per-iteration records.
- Hardware counters: the runner writes `enable` / `disable` to the FIFO in `$PERF_CTL` (if set) around each
  measured iteration and waits for `ack` on `$PERF_ACK`. The orchestrator wraps the runner in
  `perf stat -D -1 --control fifo:$PERF_CTL,$PERF_ACK`, so only measured iterations are counted, for any language
  (it is just two file writes).

## 5a. Hardware counters (separate processes)

Hardware counters are **not** collected in timed runs. Counting hardware events adds cost to every context
switch (measured: +26% CPU on a TCP connect, ~+2% on a point select), which would penalise drivers in
proportion to their system calls. Each cell therefore runs 5 timed processes with no `perf` attached, plus
two counter processes (`cA`, `cB`) wrapped in `perf stat` with one event set each. Counter processes are used
only for per-op counter ratios (instructions, IPC, misses), never for CPU time. Each set has ≤ 6 hardware
events so the AMD PMU never multiplexes; the kernel NMI watchdog is off.

| Set | Events | Derived metrics |
|---|---|---|
| A (`cA`) | cycles, instructions, branch-misses, context-switches, page-faults, task-clock | cycles/op, instructions/op, **IPC**, branch-miss %, minor faults/op (allocation churn) |
| B (`cB`) | cycles, instructions, L1-dcache-load-misses, LLC misses (`cache-misses`), dTLB-load-misses, iTLB-load-misses | L1/LLC misses per op and per 1k instructions, TLB misses (large heaps, big code footprint of JIT/interpreters) |

With boost off, cycles track CPU time closely; **instructions per op** is the most stable metric and is used to confirm
small differences that CPU time alone cannot resolve. Kernel cycles show the syscall/network share. Exact AMD Zen 5
event names are fixed after `perf list` on the box and recorded in the results.

Per-function counter attribution (e.g. which functions take the cache misses) comes from the profiling pass:
`perf record -e cycles,cache-misses` (AMD IBS `ibs_op//` for precise data-cache attribution) on C/C++/Rust/Go stacks and
on the native parts of the others.

## 6. Run protocol

- Orchestrator (`orchestrator/run.py`) runs each (stack, server, test, variant, config) as **5 fresh processes**; median of the per-process medians is reported.
- Warm-up: results are **steady state**. Native and interpreted stacks (C, C++, Rust, Go, CPython, PHP without JIT) get 2
  warm-up iterations; their per-iteration CPU varies by under 1% within a process. JIT runtimes (JVM, .NET, Node/V8,
  Ruby YJIT) warm up adaptively: iterations continue until the last 3 agree within 5% of their median (minimum 3, cap
  40 iterations or 120 s), then 2 more measured iterations than the native stacks. Each result records the warm-up
  count and whether it stabilised (`warmup`, `warmup_adaptive`, `warmup_stable`); an unstable one gets a note.
  **Plateau check (added 2026-11-26).** Three equal iterations can be a plateau of not-yet-optimized code (.NET ran
  streamed reads at ~600 ms per iteration for several iterations, then ~120 ms once tier-1 code arrived). After each timed
  JIT process the orchestrator checks the measured iterations; if the first is more than 10% above the median of the last
  three, the process is rerun with twice the minimum warm-up (10, 20, 40). Cells from earlier runs whose reported median
  was more than 5% above the median of their last three iterations (90 of the JIT cells) were rerun this way with a
  minimum warm-up of 10 (`run.py --min-warmup 10`); each result records `min_warmup`.
  **Minimum warm-up per runtime (validation, 2026-11-29 → 12-02).** A plateau can also be flat from the first iteration,
  which no check on the measured iterations can see: .NET tiered compilation and Ruby YJIT optimize a method only after
  about 30 calls, and the runner's test function is called once per iteration (MySqlConnector wide rows: 245 ns/cell
  before the 30th call, 62 after). All short-iteration JIT cells (T3, T4, T5) were therefore rerun with a minimum warm-up
  of 40 for .NET and Ruby, 20 for Node.js and 10 for Java (whose on-stack replacement optimizes a running loop). Java T5
  cells with 1k, 10k and mixed documents take 7–60 ms per iteration, and background JIT-compiler and GC threads add
  2–4× spikes to single iterations; they were rerun with a minimum warm-up of 40 and 15 measured iterations per process
  (`run.py --iters 15`).
  Introduced 2026-11-19 after the first Java run showed 26–45% spread within a process with a fixed 5-iteration
  warm-up; Java, .NET and Node were rerun with it.
- A cell is accepted when the coefficient of variation across the 5 processes is ≤ 3%; otherwise it is re-run once and flagged if still noisy.
- CPU frequency, temperature and steal-free state are checked before each batch.

## 7. Profiling pass (separate from timed runs)

For every stack, server `ps`, `tuned` config, one variant per test:

| Language | CPU profile | Allocation profile |
|---|---|---|
| C / C++ / Rust | `perf record -g` (frame pointers, DWARF fallback) | heaptrack; malloc uprobe counts (eBPF) |
| Go | perf + pprof | pprof alloc |
| Java | async-profiler (cpu) | async-profiler (alloc) |
| Python | perf with `-X perf`; `py-spy --native` | memray |
| Node.js | perf + `--perf-basic-prof`; `--cpu-prof` | V8 heap sampling |
| .NET | perf + `DOTNET_PerfMapEnabled=1` | dotnet-trace GC events |
| PHP | perf (mysqlnd is C) + phpspy | — |
| Ruby | perf + YJIT perf map; rbspy | — |
| Perl | perf + NYTProf | — |

Outputs:
- Flame graph (SVG) per stack × test.
- **Category breakdown**: collapsed stacks are mapped by per-language regex rules (`profiling/categories/<lang>.yaml`) to: `net-syscall`, `tls-crypto`, `protocol-parse`, `type-conversion`, `alloc-gc`, `runtime-interp`, `framework`, `app-touch`, `other`. Each rule file is checked by hand against one profile before use.
- eBPF extras: syscall counts per operation (all tests), off-CPU time (T1, T2).

## 8. Results layout

```
results/<server>/<stack>/<test>-<variant>-<config>-<n>.json
profiles/<server>/<stack>/<test>-<variant>.{svg,folded,categories.json}
```

A report generator builds per-test tables and charts: absolute values, multiple of
the C floor, and for wrappers the **wrapper tax** over the same underlying driver.

## Profiling pass (2026-11-26)

`run.py --profile` runs one process per cell under `perf record -F 2999 --call-graph fp`, gated by the runner's control
fifo so only the measured iterations are sampled (warm-up and start-up are not). JIT runtimes write perf maps
(`JAVA_TOOL_OPTIONS=-XX:+PreserveFramePointer -XX:+UnlockDiagnosticVMOptions -XX:+DumpPerfMapAtExit`,
`NODE_OPTIONS=--perf-basic-prof --interpreted-frames-native-stack`, `PYTHONPERFSUPPORT=1`, `DOTNET_PerfMapEnabled=1` with
`DOTNET_EnableWriteXorExecute=0` so JIT code is not hidden behind a memfd double mapping, `RUBYOPT=--yjit-perf`); Rust is
profiled from a frame-pointer build of the same code. Native libraries are symbolized with debug symbols (Oracle
`libmysqlclient24-dbgsym` 9.7.4 matching the measured build ID, Ubuntu ddebs for libc/OpenSSL/libstdc++, `python3.14-dbg`,
PHP 8.5 dbgsym from Launchpad). `collapse_perf.py` folds stacks keeping each frame's library; `profile_report.py` classifies
samples by kind of work (leaf frame, kernel samples by the system call or fault that entered the kernel) and by owner
(innermost driver / framework / benchmark frame). Sampling adds overhead: profiles give shares, the timed runs give costs.

## Application-side code in runners (2026-11-29)

Work the runner does on behalf of the application (building SQL text, looping over rows, touching values) must be
written the way an efficient application in that language would write it, so that it does not hide or inflate the
driver's cost. Corrections made after the validation pass of 2026-11-29: app-built INSERT text is now built without
printf/fmt in C (hand-written integer formatting, Ryu for doubles), C++ (std::to_chars), Go (strconv.Append*) and Rust
(one reused String); the PHP driver runner fetches rows inline (no generator per row, no copying of PDO's FETCH_BOTH
or mysqli's associative rows); the Node.js driver runner iterates the driver's stream directly (2026-11-26).

## Validation pass (2026-11-29 → 12-02)

Every cell where a framework used less client CPU than the driver it is built on, or where a driver beat a lower-level
library it shares code with, was explained or fixed; results are in [reports/validation.md](reports/validation.md).
Each timed result now also records `stderr_bytes`: a runner or driver that prints during the measured iterations is
doing extra work (this found a Ruby mysql2 warning printed 200,000 times per iteration).
