// MySQL X Protocol from Node.js (Tier 3): @mysql/xdevapi 8.0.35 (the last published release), Percona Server only.
// Only TLS cells are measured: over plain TCP the client's SHA256_MEMORY authentication is refused by Percona Server 9.7
// for a caching_sha2_password user (Python's mysqlx authenticates the same way successfully), and the server no longer
// offers mysql_native_password. Same harness and touch rules as runner.mjs.
import fs from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const mysqlx = require("@mysql/xdevapi");
const pkgVersion = name => JSON.parse(fs.readFileSync(new URL(`./node_modules/${name}/package.json`, import.meta.url), "utf8")).version;

const rssStartKb = statusKb("VmRSS:");
const A = { test: "T0", variant: "", config: "default", server: "ps", out: null, warmup: 2, iters: 5 };
for (let i = 2; i < process.argv.length; i++) {
  const k = process.argv[i].replace(/^--/, "");
  if (k === "floor") A.floor = true; else A[k] = ["warmup", "iters"].includes(k) ? +process.argv[++i] : process.argv[++i];
}
const V = A.variant, E = (k, d) => process.env[k] || d;
function na(m) { process.stderr.write(`n/a: ${m}\n`); process.exit(3); }

function statusKb(key) {
  for (const l of fs.readFileSync("/proc/self/status", "utf8").split("\n")) if (l.startsWith(key)) return +l.split(/\s+/)[1];
  return -1;
}
function srvTicks() {
  const pid = process.env.MYSQLD_PID; if (!pid) return -1;
  try { const s = fs.readFileSync(`/proc/${pid}/stat`, "utf8"); const f = s.slice(s.lastIndexOf(")") + 2).split(" "); return +f[11] + +f[12]; }
  catch { return -1; }
}
let ctl = null, ack = null;
function perfOpen() { if (process.env.PERF_CTL && process.env.PERF_ACK) { ctl = fs.openSync(process.env.PERF_CTL, "w"); ack = fs.openSync(process.env.PERF_ACK, "r"); } }
function perf(cmd) { if (ctl === null) return; fs.writeSync(ctl, cmd); fs.readSync(ack, Buffer.alloc(8)); }
const cpuNs = () => { const u = process.cpuUsage(); return (u.user + u.system) * 1000; };
class Meter {
  begin() { fs.writeFileSync("/proc/self/clear_refs", "5"); this.rss = statusKb("VmRSS:"); this.srv = srvTicks(); perf("enable\n"); this.wall = process.hrtime.bigint(); this.cpu = cpuNs(); }
  end(ck) {
    const cpu = cpuNs(), wall = process.hrtime.bigint(); perf("disable\n"); const s = srvTicks();
    return { cpu_ns: cpu - this.cpu, wall_ns: Number(wall - this.wall), srv_ticks: s >= 0 && this.srv >= 0 ? s - this.srv : -1,
      rss_start_kb: this.rss, rss_peak_kb: statusKb("VmHWM:"), rss_end_kb: statusKb("VmRSS:"), checksum: String(ck) };
  }
}

if (A.server !== "ps") na("MariaDB has no X Protocol");
if (A.config !== "default") na("X DevAPI options are covered by the explicit variants");
if (A.floor) na("floor measured in runner.mjs");
const tlsEnv = E("DB_TLS", "off");
const t1mode = V.startsWith("tls-verify") ? "verify" : V.startsWith("tls") ? "on" : "off";
const tlsUsed = A.test === "T1" ? t1mode : tlsEnv;
if (tlsUsed === "off") na("@mysql/xdevapi 8.0.35 cannot authenticate a caching_sha2_password user over plain TCP (SHA256_MEMORY refused); only TLS cells are measured");

async function connect(tls, sock = false) {
  const o = { user: E("DB_USER", "bench"), password: E("DB_PASS", "bench"), schema: E("DB_NAME", "bench"), auth: "PLAIN" };
  if (sock) o.socket = E("DB_XSOCKET", "/var/run/mysqld/mysqlx.sock"); else { o.host = E("DB_HOST", "127.0.0.1"); o.port = +E("DB_XPORT", "33060"); }
  o.tls = tls === "verify" ? { enabled: true, ca: E("DB_CA") } : { enabled: true };
  return mysqlx.getSession(o);
}
const sql = (s, q, ...b) => { let st = s.sql(q); if (b.length) st = st.bind(...b); return st.execute(); };
async function cipher(s) { const r = (await sql(s, "SHOW SESSION STATUS LIKE 'Mysqlx_ssl_cipher'")).fetchOne(); return r && r[1] ? r[1] : "none"; }

let ops = 0;
const tests = {
  async T1() { const n = 2000; for (let i = 0; i < n; i++) await (await connect(t1mode, V === "socket")).close(); ops = n; return n; },
  async T3(s) {
    if (V.startsWith("binary")) na("X Protocol has one row encoding (protobuf)");
    let t = 0;
    if (V.includes("streamed")) await s.sql("SELECT v FROM t_int").execute(row => { t += row[0]; });   // row callback: rows as they arrive
    else for (const r of (await sql(s, "SELECT v FROM t_int")).fetchAll()) t += r[0];
    ops = 1e6; return t;
  },
  async T5(s) {
    const [cls, col0] = V.split(/-(.*)/s); const parse = col0.endsWith("-parse"); const col = col0.replace(/-parse$/, "");
    if (col === "doc") na("@mysql/xdevapi returns JSON columns already parsed into objects (the text is not available), so the read is not comparable");
    const q = `SELECT ${col} FROM t_blob WHERE size_class = '${cls}' ORDER BY id`;
    let ck = 0, b = 0;
    for (let k = 0; k < 20; k++) {
      ck = 0;
      for (const [v0] of (await sql(s, q)).fetchAll()) {
        const v = v0;
        const n = v.length; let c = n;
        if (Buffer.isBuffer(v)) { for (let i = 0; i < n; i += 64) c += v[i]; } else { for (let i = 0; i < n; i += 64) c += v.charCodeAt(i); }
        ck += c; b += n; if (parse) JSON.parse(v);
      }
    }
    ops = Math.floor(b / 1024); return ck;
  },
};

async function main() {
  const meta = { stack: "node-xdevapi", lib: `@mysql/xdevapi ${pkgVersion("@mysql/xdevapi")} (node ${process.version})`, test: A.test, variant: V, config: A.config, server: A.server };
  const write = iters => { const j = JSON.stringify({ ...meta, iters }); if (A.out) fs.writeFileSync(A.out, j); else process.stdout.write(j + "\n"); };
  if (A.test === "T0") {
    perfOpen(); const m = new Meter(); m.begin(); const s = await connect(tlsEnv); await sql(s, "SELECT 1"); const r = m.end(1);
    Object.assign(meta, { tls: await cipher(s), ops_per_iter: 1, warmup: 0, rss_start_kb: rssStartKb }); write([r]); await s.close(); return;
  }
  const fn = tests[A.test]; if (!fn) na(`${A.test} runs over plain TCP (see header)`);
  if (A.test === "T1" && V.includes("resume")) na("the X DevAPI exposes no TLS session resumption");
  let s;
  if (A.test === "T1") { const s2 = await connect(t1mode, V === "socket"); meta.tls = await cipher(s2); await s2.close(); s = await connect("on"); }
  else { s = await connect(tlsEnv); meta.tls = await cipher(s); }
  meta.rss_baseline_kb = statusKb("VmRSS:");
  perfOpen(); const iters = []; let start = 0;
  if (process.env.ADAPTIVE_WARMUP) {   // same rule as runner.mjs
    const w = [], t0 = Date.now(), cap = +E("WARMUP_CAP", "40"), capMs = 1000 * +E("WARMUP_CAP_S", "120");
    meta.warmup_stable = true;
    for (;;) {
      const a = cpuNs(); await fn(s); w.push(cpuNs() - a);
      if (w.length >= Math.max(3, A.warmup)) { const l = w.slice(-3).sort((x, y) => x - y); if (l[2] - l[0] <= 0.05 * l[1]) break; }
      if (w.length >= cap || Date.now() - t0 > capMs) { meta.warmup_stable = false; break; }
    }
    A.warmup = w.length; start = w.length; meta.warmup_adaptive = true;
  }
  for (let i = start; i < A.warmup + A.iters; i++) {
    if (i < A.warmup) { await fn(s); continue; }
    const m = new Meter(); m.begin(); const ck = await fn(s); iters.push(m.end(ck));
  }
  Object.assign(meta, { ops_per_iter: ops, warmup: A.warmup }); write(iters); await s.close();
}
main().catch(e => { process.stderr.write(String(e && e.stack || e) + "\n"); process.exit(1); });
