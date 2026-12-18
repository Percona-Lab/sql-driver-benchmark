// Node.js runner for PostgreSQL (SPEC-PG.md): node-postgres "pg" (pure JavaScript), pg with its native binding
// ("pg-native", libpq through the libpq addon) and postgres.js ("postgres"). Same CLI, harness and touch rules as runner.mjs.
//
// Driver notes kept in the variants:
// - pg: T2 param = query(text, values) (unnamed extended-protocol statement), prepared = query({name, text, values});
//   T3 streamed = pg-query-stream (a portal read 100 rows at a time, the project's companion package); binary = n/a
//   (pg parses text results); T6 batch = n/a (no batch API, queries are sent one at a time); copy = pg-copy-streams.
//   tuned = rowMode "array" (rows as arrays instead of objects).
// - pg-native: same API on libpq; no streaming, binary or COPY support (n/a).
// - postgres.js: every tagged-template query is prepared and cached (param = prepared: "prepared" n/a); T3 streamed =
//   forEach (rows handed over as they arrive, nothing kept); binary = n/a; T6 batch = the multi-row insert helper
//   sql`INSERT ... ${sql(rows, cols)}`; copy = writable(). tuned = .values() (rows as arrays).
// - jsonb: all three parse it into objects by default; T5 installs a text parser for jsonb (the -parse variant then
//   parses with JSON.parse, as runner.mjs does).
import fs from "node:fs";
import path from "node:path";
import { PerformanceObserver } from "node:perf_hooks";
import { createRequire } from "node:module";
import { pipeline } from "node:stream/promises";
import { Readable } from "node:stream";
const require = createRequire(import.meta.url);
const pkgVersion = name => JSON.parse(fs.readFileSync(new URL(`./node_modules/${name}/package.json`, import.meta.url), "utf8")).version;

const rssStartKb = statusKb("VmRSS:");
const A = { driver: "pg", test: "T0", variant: "", config: "default", server: "pg18", out: null, warmup: 2, iters: 5, floor: false };
for (let i = 2; i < process.argv.length; i++) {
  const k = process.argv[i].replace(/^--/, "");
  if (k === "floor") A.floor = true; else A[k] = ["warmup", "iters"].includes(k) ? +process.argv[++i] : process.argv[++i];
}
const V = A.variant, E = (k, d) => process.env[k] ?? d, tuned = A.config === "tuned";
class NA extends Error {}

// ------------------------------------------------------------------ harness (as runner.mjs)
function statusKb(key) {
  for (const l of fs.readFileSync("/proc/self/status", "utf8").split("\n")) if (l.startsWith(key)) return +l.split(/\s+/)[1];
  return -1;
}
function srvTicks() {   // PostgreSQL: service cgroup (one backend per connection)
  const cg = process.env.SRV_CPU_FILE; if (!cg) return -1;
  try { return Math.floor(+fs.readFileSync(cg, "utf8").split(/\s+/)[1] / 10000); } catch { return -1; }
}
let ctl = null, ack = null;
function perfOpen() { if (process.env.PERF_CTL && process.env.PERF_ACK) { ctl = fs.openSync(process.env.PERF_CTL, "w"); ack = fs.openSync(process.env.PERF_ACK, "r"); } }
function perf(cmd) { if (ctl === null) return; fs.writeSync(ctl, cmd); fs.readSync(ack, Buffer.alloc(8)); }
let gcCount = 0, gcMs = 0;
new PerformanceObserver(l => { for (const e of l.getEntries()) { gcCount++; gcMs += e.duration; } }).observe({ entryTypes: ["gc"] });
const cpuNs = () => { const u = process.cpuUsage(); return (u.user + u.system) * 1000; };
class Meter {
  begin() { fs.writeFileSync("/proc/self/clear_refs", "5"); this.rss = statusKb("VmRSS:"); this.gc = gcCount; this.gcMs = gcMs; this.srv = srvTicks(); perf("enable\n"); this.wall = process.hrtime.bigint(); this.cpu = cpuNs(); }
  end(ck) {
    const cpu = cpuNs(), wall = process.hrtime.bigint(); perf("disable\n"); const s = srvTicks();
    return { cpu_ns: cpu - this.cpu, wall_ns: Number(wall - this.wall), srv_ticks: s >= 0 && this.srv >= 0 ? s - this.srv : -1,
      rss_start_kb: this.rss, rss_peak_kb: statusKb("VmHWM:"), rss_end_kb: statusKb("VmRSS:"), checksum: String(ck), gc_count: gcCount - this.gc, gc_ms: Math.round(gcMs - this.gcMs) };
  }
}

// ------------------------------------------------------------------ adapters
const INT_T = new Set([20, 21, 23]), STR_T = new Set([1043, 25, 1042]);
const sockDir = () => E("DB_SOCKET", "/var/run/postgresql");
function tlsOpt(tls) {
  if (tls === "off") return false;
  if (tls === "on" || tls === "direct") return { rejectUnauthorized: false };
  return { ca: fs.readFileSync(E("DB_CA")), rejectUnauthorized: true };
}
const jsonbText = A.test === "T5";

function pgAdapter(native) {
  const mod = () => require("pg");
  return {
    name: native ? "node-pg-native" : "node-pg",
    lib: () => `pg ${pkgVersion("pg")}${native ? " native (pg-native " + pkgVersion("pg-native") + ", libpq addon)" : ""} (node ${process.version})`,
    async connect(tls = "off", sock = false) {
      const pg = mod();
      if (tls === "direct" && !native) throw new NA("node-postgres has no direct TLS negotiation");
      const o = { user: E("DB_USER", "bench"), database: E("DB_NAME", "bench"), port: +E("DB_PORT", "5432"),
                  host: sock ? sockDir() : E("DB_HOST", "127.0.0.1") };
      if (E("DB_PASS", "")) o.password = E("DB_PASS");
      if (jsonbText) o.types = { getTypeParser: (oid, fmt) => oid === 3802 ? (x => x) : pg.types.getTypeParser(oid, fmt) };
      if (native) {   // libpq connection string semantics
        o.ssl = undefined;
        const mode = { off: "disable", on: "require", direct: "require", verify: "verify-full" }[tls];
        let cs = `host=${o.host} port=${o.port} user=${o.user} dbname=${o.database} sslmode=${mode}`;
        if (o.password) cs += ` password=${o.password}`;
        if (tls === "verify") cs += ` sslrootcert=${E("DB_CA")}`;
        if (tls === "direct") cs += " sslnegotiation=direct";
        const c = new pg.native.Client(o);
        c.connectionParameters.getLibpqConnectionString = cb => cb(null, cs);
        await c.connect(); return c;
      }
      o.ssl = tlsOpt(tls);
      const c = new pg.Client(o); await c.connect(); return c;
    },
    close: c => c.end(),
    async query(c, sql, p) { return (await c.query(tuned ? { text: sql, values: p, rowMode: "array" } : { text: sql, values: p })).rows; },
    async named(c, name, sql, p) { return (await c.query({ name, text: sql, values: p, rowMode: tuned ? "array" : undefined })).rows; },
    async queryMeta(c, sql, binary) {
      if (binary) throw new NA("node-postgres parses text results (no binary result format)");
      const r = await c.query(tuned ? { text: sql, rowMode: "array" } : sql);
      return [r.rows, r.fields.map(f => f.dataTypeID), r.fields.map(f => f.name)];
    },
    stream(c, sql, binary) {
      if (native) throw new NA("pg-native has no streaming (pg-query-stream needs the JavaScript client)");
      if (binary) throw new NA("node-postgres parses text results (no binary result format)");
      const QS = require("pg-query-stream");
      return c.query(new QS(sql, [], tuned ? { rowMode: "array" } : {}));   // async-iterable, iterated directly
    },
    escape: (c, s) => mod().escapeLiteral(s),   // pg's escaping function (the native client has no method for it)
    multiSQL: "INSERT INTO t_bulk (id,a,b,c) VALUES " + Array.from({ length: 1000 }, (_, k) => `($${4 * k + 1},$${4 * k + 2},$${4 * k + 3},$${4 * k + 4})`).join(","),
    batch() { throw new NA("node-postgres has no batch API (queries are sent one at a time)"); },
    async copy(c, text) {
      if (native) throw new NA("pg-native has no COPY support in the pg API");
      const { from } = require("pg-copy-streams");
      await pipeline(Readable.from([text]), c.query(from("COPY t_bulk (id,a,b,c) FROM STDIN")));
    },
  };
}

const PostgresJS = {
  name: "node-postgres-js", lib: () => `postgres ${pkgVersion("postgres")} (node ${process.version})`,
  async connect(tls = "off", sock = false) {
    if (tls === "direct") throw new NA("postgres.js has no direct TLS negotiation");
    const m = require("postgres"), postgres = m.default ?? m;
    const o = { user: E("DB_USER", "bench"), database: E("DB_NAME", "bench"), port: +E("DB_PORT", "5432"), max: 1,
                host: sock ? sockDir() : E("DB_HOST", "127.0.0.1"), ssl: tlsOpt(tls), onnotice: () => {} };
    if (sock) { o.path = path.join(sockDir(), `.s.PGSQL.${o.port}`); }
    if (E("DB_PASS", "")) o.pass = E("DB_PASS");
    if (jsonbText) o.types = { jsonb: { to: 3802, from: [3802], serialize: x => x, parse: x => x } };
    const sql = postgres(o);
    const r = await sql.reserve(); r.release();   // connects (postgres.js connects lazily)
    return sql;
  },
  close: sql => sql.end({ timeout: 0 }),
  async query(sql, text, p) { const q = sql.unsafe(text, p); return tuned ? await q.values() : await q; },
  named() { throw new NA("postgres.js prepares and caches every parameterized query (see param)"); },
  async queryMeta(sql, text, binary) {
    if (binary) throw new NA("postgres.js parses text results (no binary result format)");
    const q = sql.unsafe(text); const r = tuned ? await q.values() : await q;
    return [r, r.columns.map(c => c.type), r.columns.map(c => c.name)];
  },
  stream(sql, text, binary) {
    if (binary) throw new NA("postgres.js parses text results (no binary result format)");
    return { pgjsForEach: fn => { const q = sql.unsafe(text); return tuned ? q.values().forEach(fn) : q.forEach(fn); } };
  },
  escape: (sql, s) => "'" + s.replaceAll("'", "''") + "'",   // no escaping function: the application escapes
  multiSQL: "INSERT INTO t_bulk (id,a,b,c) VALUES " + Array.from({ length: 1000 }, (_, k) => `($${4 * k + 1},$${4 * k + 2},$${4 * k + 3},$${4 * k + 4})`).join(","),
  async batch(sql, rows) { await sql`INSERT INTO t_bulk ${sql(rows, "id", "a", "b", "c")}`; },
  async copy(sql, text) {
    const w = await sql`COPY t_bulk (id,a,b,c) FROM STDIN`.writable();
    await pipeline(Readable.from([text]), w);
  },
};

const D = { pg: pgAdapter(false), "pg-native": pgAdapter(true), postgres: PostgresJS }[A.driver];
let ops = 0;

// ------------------------------------------------------------------ tests
const t1mode = () => V.startsWith("tls-verify") ? "verify" : V === "tls-direct" ? "direct" : V.startsWith("tls") ? "on" : "off";
const val0 = r => Array.isArray(r) ? r[0] : r.v;
async function t1() {
  const tls = t1mode(), n = tls === "off" && E("DB_USER") === "bench_trust" ? 5000 : 2000;   // SCRAM: ~2 ms per connect
  for (let i = 0; i < n; i++) await D.close(await D.connect(tls, V === "socket"));
  ops = n; return n;
}
async function t2(c) {
  let s = 0;
  if (V === "literal") for (const id of IDS) s += val0((await D.query(c, "SELECT v FROM t_int WHERE id = " + id))[0]);
  else if (V === "param") for (const id of IDS) s += val0((await D.query(c, "SELECT v FROM t_int WHERE id = $1", [id]))[0]);
  else for (const id of IDS) s += val0((await D.named(c, "s2", "SELECT v FROM t_int WHERE id = $1", [id]))[0]);
  ops = IDS.length; return s;
}
async function t3(c) {
  const binary = V.startsWith("binary"), sql = "SELECT v FROM t_int"; let s = 0;
  if (V.includes("streamed")) {
    const st = D.stream(c, sql, binary);
    // postgres.js: its own forEach (rows as they arrive). Not st.forEach: Node's Readable streams have a forEach()
    // operator too (a promise per row), so node-postgres's stream is iterated with for await.
    if (st.pgjsForEach) await st.pgjsForEach(r => { s += val0(r); });
    else for await (const r of st) s += val0(r);
  } else { const [rows] = await D.queryMeta(c, sql, binary); for (const r of rows) s += val0(r); }
  ops = 1e6; return s;
}
async function t4(c) {
  const [rows, types, names] = await D.queryMeta(c, V.startsWith("int") ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix", V.endsWith("binary"));
  let nn = 0, isum = 0, slen = 0; const n = types.length, arr = rows.length && Array.isArray(rows[0]);
  for (const r of rows) {
    for (let i = 1; i < n; i++) {
      const v = arr ? r[i] : r[names[i]];
      if (v === null || v === undefined) continue;
      nn++;
      if (INT_T.has(types[i])) isum += typeof v === "string" ? +v : Number(v); else if (STR_T.has(types[i])) slen += v.length;
    }
  }
  ops = rows.length * 100; return nn + isum + slen;
}
function touch(v) {
  let c = v.length;
  if (typeof v === "string") for (let i = 0; i < v.length; i += 64) c += v.charCodeAt(i);
  else for (let i = 0; i < v.length; i += 64) c += v[i];
  return c;
}
function t5sql() {
  const [cls, ...rest] = V.split("-"); let col = rest.join("-"); const parse = col.endsWith("-parse");
  col = col.replace(/-parse$/, "");
  return [`SELECT ${col} FROM t_blob WHERE size_class = '${cls}' ORDER BY id`, parse];
}
async function t5(c) {
  const [sql, parse] = t5sql(); let ck = 0, bytes = 0;
  for (let rep = 0; rep < 20; rep++) {
    ck = 0;
    for (const r of await D.query(c, sql)) {
      const v = Array.isArray(r) ? r[0] : r.doc ?? r.doc_bin;
      ck += touch(v); bytes += v.length;
      if (parse) JSON.parse(v);
    }
  }
  ops = Math.floor(bytes / 1024); return ck;
}
const rowB = i => (i % 10 === 0 ? "o'k-" : "name-") + i;
async function t6(c) {
  for (let start = 1; start <= 1e6; start += 1000) {
    if (V === "sqltext") {
      const parts = new Array(1000);
      for (let k = 0; k < 1000; k++) { const i = start + k; parts[k] = `(${i},${i * 3},${D.escape(c, rowB(i))},${i * 0.5})`; }
      await D.query(c, "INSERT INTO t_bulk (id,a,b,c) VALUES " + parts.join(","));
    } else if (V === "multiparam") {
      const p = new Array(4000);
      for (let k = 0; k < 1000; k++) { const i = start + k; p[4 * k] = i; p[4 * k + 1] = i * 3; p[4 * k + 2] = rowB(i); p[4 * k + 3] = i * 0.5; }
      await D.query(c, D.multiSQL, p);
    } else if (V === "batch") {
      const rows = new Array(1000);
      for (let k = 0; k < 1000; k++) { const i = start + k; rows[k] = { id: i, a: i * 3, b: rowB(i), c: i * 0.5 }; }
      await D.batch(c, rows);
    } else {
      let t = "";
      for (let i = start; i < start + 1000; i++) t += `${i}\t${i * 3}\t${rowB(i)}\t${i * 0.5}\n`;
      await D.copy(c, t);
    }
  }
  ops = 1000; return "";
}

// ------------------------------------------------------------------ main
async function cipher(c) {
  const r = await D.query(c, "SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none') AS v");
  return val0(r[0]);
}
let IDS;
async function main() {
  const meta = { stack: D.name, lib: D.lib(), test: A.test, variant: V, config: A.config, server: A.server };
  const write = iters => { const s = JSON.stringify({ ...meta, iters }); A.out ? fs.writeFileSync(A.out, s) : console.log(s); };
  if (A.floor) throw new NA("floor measured in runner.mjs (same language loop)");
  if (A.test === "T0") {
    perfOpen(); const m = new Meter(); m.begin();
    const c = await D.connect(E("DB_TLS", "off") === "on" ? "on" : "off"); await D.query(c, "SELECT 1");
    const r = m.end(1); Object.assign(meta, { tls: await cipher(c), ops_per_iter: 1, warmup: 0, rss_start_kb: rssStartKb });
    write([r]); await D.close(c); return;
  }
  let c = null;
  if (A.test === "T1") { const c2 = await D.connect(t1mode(), V === "socket"); meta.tls = await cipher(c2); await D.close(c2); }
  else { c = await D.connect(E("DB_TLS", "off") === "on" ? "on" : "off"); meta.tls = await cipher(c); }
  if (A.test === "T2") IDS = fs.readFileSync(path.join(E("DATA_DIR", "/root/bench/data"), "ids_200k.txt"), "utf8").trim().split("\n").map(Number);
  meta.rss_baseline_kb = statusKb("VmRSS:");
  const fn = { T1: t1, T2: t2, T3: t3, T4: t4, T5: t5, T6: t6 }[A.test];
  perfOpen();
  const iters = [];
  let start = 0;
  if (process.env.ADAPTIVE_WARMUP) {   // as runner.mjs (SPEC.md section 6)
    const w = [], t0 = Date.now(), cap = +E("WARMUP_CAP", "40"), capMs = 1000 * +E("WARMUP_CAP_S", "120");
    meta.warmup_stable = true;
    for (;;) {
      if (A.test === "T6") await D.query(c, "TRUNCATE TABLE t_bulk");
      const a = cpuNs(); await fn(c); w.push(cpuNs() - a);
      if (w.length >= Math.max(3, A.warmup)) { const l = w.slice(-3).sort((x, y) => x - y); if (l[2] - l[0] <= 0.05 * l[1]) break; }
      if (w.length >= cap || Date.now() - t0 > capMs) { meta.warmup_stable = false; break; }
    }
    A.warmup = w.length; start = w.length; meta.warmup_adaptive = true;
  }
  for (let i = start; i < A.warmup + A.iters; i++) {
    if (A.test === "T6") await D.query(c, "TRUNCATE TABLE t_bulk");
    if (i < A.warmup) { await fn(c); continue; }
    const m = new Meter(); m.begin(); const ck = await fn(c); const r = m.end(ck);
    if (A.test === "T6") {
      const x = (await D.query(c, "SELECT COUNT(*) AS n, SUM(a) AS a, SUM(CHAR_LENGTH(b)) AS b FROM t_bulk"))[0];
      r.checksum = (Array.isArray(x) ? x : Object.values(x)).map(v => String(Number(v))).join(":");
    }
    iters.push(r);
  }
  Object.assign(meta, { ops_per_iter: ops, warmup: A.warmup });
  write(iters); if (c) await D.close(c);
}
main().then(() => process.exit(0)).catch(e => {
  if (e instanceof NA) { console.error("n/a: " + e.message); process.exit(3); }
  console.error(e && e.stack || e); process.exit(1);
});
