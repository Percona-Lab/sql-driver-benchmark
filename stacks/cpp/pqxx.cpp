// C++ runner for PostgreSQL (SPEC-PG.md): libpqxx 8.0 on libpq. Uses the shared C harness (stacks/c/bench.h).
// Work runs in a pqxx::nontransaction (autocommit). T2 literal = exec, param = exec(sql, params) (unnamed statement),
// prepared = connection::prepare + exec(prepped). T3 streamed = transaction::stream<int>() (libpqxx streams through
// COPY ... TO STDOUT); no binary result format (n/a). T5 bytea: as<pqxx::bytes>() decodes the hex text.
// T6 batch = pqxx::pipeline (1,000 single-row INSERTs in flight, text only); copy = pqxx::stream_to.
extern "C" {
#include "../c/bench.h"
}
#include <pqxx/pqxx>
#include <libpq-fe.h>
#include <charconv>
#include <fstream>
#include <string>
#include <vector>

#define STACK "cpp-libpqxx"
static const char* E(const char* k, const char* d) { const char* v = getenv(k); return v && *v ? v : d; }
static std::string g_test = "T0", g_variant, g_config = "default", g_server = "pg18";
static const char* g_out = nullptr;
static int g_warmup = 2, g_iters = 5;
static long long g_ops;
struct NA { std::string why; };

static std::string conninfo(const std::string& tls, bool sock) {
  std::string mode = tls == "off" ? "disable" : tls == "verify" ? "verify-full" : "require";
  std::string s = std::string("host=") + (sock ? E("DB_SOCKET", "/var/run/postgresql") : E("DB_HOST", "127.0.0.1")) +
                  " port=" + E("DB_PORT", "5432") + " user=" + E("DB_USER", "bench") + " dbname=" + E("DB_NAME", "bench") + " sslmode=" + mode;
  if (*E("DB_PASS", "")) s += std::string(" password=") + E("DB_PASS", "");
  if (tls == "verify") s += std::string(" sslrootcert=") + E("DB_CA", "");
  if (tls == "direct") s += " sslnegotiation=direct";
  return s;
}
static std::string cipher(pqxx::connection& c) {
  pqxx::nontransaction tx{c};
  return tx.query_value<std::string>("SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')");
}
static std::vector<int> g_ids;
static std::string t1_mode() {
  return g_variant.rfind("tls-verify", 0) == 0 ? "verify" : g_variant == "tls-direct" ? "direct" : g_variant.rfind("tls", 0) == 0 ? "on" : "off";
}
static std::string t1(pqxx::connection*) {
  std::string m = t1_mode(); int n = m == "off" && std::string(E("DB_USER", "")) == "bench_trust" ? 5000 : 2000;
  std::string ci = conninfo(m, g_variant == "socket");
  for (int i = 0; i < n; i++) { pqxx::connection c{ci}; }
  g_ops = n; return std::to_string(n);
}
static std::string t2(pqxx::connection* c) {
  long long s = 0;
  if (g_variant == "prepared") { static bool done; if (!done) { c->prepare("s2", "SELECT v FROM t_int WHERE id = $1"); done = true; } }
  pqxx::nontransaction tx{*c};
  for (int id : g_ids) {
    pqxx::result r = g_variant == "literal" ? tx.exec("SELECT v FROM t_int WHERE id = " + std::to_string(id))
                   : g_variant == "param" ? tx.exec("SELECT v FROM t_int WHERE id = $1", pqxx::params{id})
                   : tx.exec(pqxx::prepped{"s2"}, pqxx::params{id});
    s += r[0][0].as<long long>();
  }
  g_ops = (long long)g_ids.size(); return std::to_string(s);
}
static std::string t3(pqxx::connection* c) {
  if (g_variant.rfind("binary", 0) == 0) throw NA{"libpqxx reads results in text format only"};
  long long s = 0; pqxx::nontransaction tx{*c};
  if (g_variant.find("streamed") != std::string::npos) { for (auto [v] : tx.stream<int>("SELECT v FROM t_int")) s += v; }
  else { for (auto row : tx.exec("SELECT v FROM t_int")) s += row[0].as<int>(); }
  g_ops = 1000000; return std::to_string(s);
}
static std::string t4(pqxx::connection* c) {
  if (g_variant.find("binary") != std::string::npos) throw NA{"libpqxx reads results in text format only"};
  pqxx::nontransaction tx{*c};
  pqxx::result r = tx.exec(g_variant.rfind("int", 0) == 0 ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix");
  int n = r.columns(); std::vector<char> kind(n);
  for (int i = 0; i < n; i++) { auto t = r.column_type(i); kind[i] = t == 20 || t == 21 || t == 23 ? 'i' : t == 1043 || t == 25 || t == 1042 ? 's' : 'o'; }
  long long nn = 0, isum = 0, slen = 0;
  for (auto row : r)
    for (int i = 1; i < n; i++) {
      auto f = row[i]; if (f.is_null()) continue;
      nn++;
      if (kind[i] == 'i') isum += f.as<long long>(); else if (kind[i] == 's') slen += f.view().size();
    }
  g_ops = (long long)r.size() * 100; return std::to_string(nn + isum + slen);
}
static std::string t5(pqxx::connection* c) {
  auto d = g_variant.find('-'); std::string cls = g_variant.substr(0, d), col = g_variant.substr(d + 1);
  if (col == "doc-parse") throw NA{"C++ has no standard JSON library"};
  bool bin = col == "doc_bin";
  std::string sql = "SELECT " + col + " FROM t_blob WHERE size_class = '" + cls + "' ORDER BY id";
  long long ck = 0, bytes = 0; pqxx::nontransaction tx{*c};
  for (int rep = 0; rep < 20; rep++) {
    ck = 0;
    for (auto row : tx.exec(sql)) {
      if (bin) {
        auto v = row[0].as<pqxx::bytes>(); ck += v.size(); bytes += v.size();
        for (size_t k = 0; k < v.size(); k += 64) ck += (unsigned char)v[k];
      } else {
        auto v = row[0].view(); ck += v.size(); bytes += v.size();
        for (size_t k = 0; k < v.size(); k += 64) ck += (unsigned char)v[k];
      }
    }
  }
  g_ops = bytes / 1024; return std::to_string(ck);
}
static std::string row_b(int i) { return (i % 10 == 0 ? "o'k-" : "name-") + std::to_string(i); }
static void put_double(std::string& s, double v) { char b[32]; auto r = std::to_chars(b, b + sizeof b, v); s.append(b, r.ptr); }
static std::string t6(pqxx::connection* c) {
  pqxx::nontransaction tx{*c};
  if (g_variant == "sqltext") {
    std::string sql; sql.reserve(64 * 1024);
    for (int s0 = 1; s0 <= 1000000; s0 += 1000) {
      sql = "INSERT INTO t_bulk (id,a,b,c) VALUES ";
      for (int i = s0; i < s0 + 1000; i++) {
        if (i > s0) sql += ',';
        sql += '('; sql += std::to_string(i); sql += ','; sql += std::to_string(i * 3); sql += ','; sql += tx.quote(row_b(i)); sql += ',';
        put_double(sql, i * 0.5); sql += ')';
      }
      tx.exec(sql);
    }
  } else if (g_variant == "multiparam") {
    std::string sql = "INSERT INTO t_bulk (id,a,b,c) VALUES ";
    for (int k = 0; k < 1000; k++) sql += (k ? ",($" : "($") + std::to_string(4 * k + 1) + ",$" + std::to_string(4 * k + 2) + ",$" + std::to_string(4 * k + 3) + ",$" + std::to_string(4 * k + 4) + ")";
    for (int s0 = 1; s0 <= 1000000; s0 += 1000) {
      pqxx::params p; p.reserve(4000);
      for (int i = s0; i < s0 + 1000; i++) { p.append(i); p.append(i * 3); p.append(row_b(i)); p.append(i * 0.5); }
      tx.exec(sql, p);
    }
  } else if (g_variant == "batch") {
    for (int s0 = 1; s0 <= 1000000; s0 += 1000) {
      pqxx::pipeline pl{tx};
      for (int i = s0; i < s0 + 1000; i++) {
        std::string q = "INSERT INTO t_bulk (id,a,b,c) VALUES (" + std::to_string(i) + "," + std::to_string(i * 3) + "," + tx.quote(row_b(i)) + ",";
        put_double(q, i * 0.5); q += ")"; pl.insert(q);
      }
      pl.complete();
    }
  } else {
    for (int s0 = 1; s0 <= 1000000; s0 += 1000) {
      auto st = pqxx::stream_to::table(tx, {"t_bulk"}, {"id", "a", "b", "c"});
      for (int i = s0; i < s0 + 1000; i++) st.write_values(i, i * 3, row_b(i), i * 0.5);
      st.complete();
    }
  }
  g_ops = 1000; return "";
}

int main(int argc, char** argv) {
  long long rss0 = b_status_kb("VmRSS:");
  for (int i = 1; i < argc; i++) {
    std::string a = argv[i]; const char* v = i + 1 < argc ? argv[i + 1] : "";
    if (a == "--test") g_test = v, i++; else if (a == "--variant") g_variant = v, i++; else if (a == "--config") g_config = v, i++;
    else if (a == "--server") g_server = v, i++; else if (a == "--warmup") g_warmup = atoi(v), i++; else if (a == "--iters") g_iters = atoi(v), i++;
    else if (a == "--out") g_out = v, i++; else if (a == "--floor") b_na("floor: see the C runner (native code, same loops)");
  }
  try {
    if (g_config != "default") throw NA{"libpqxx options are covered by the explicit variants"};
    std::string lib = std::string("libpqxx ") + PQXX_VERSION + " / libpq " + std::to_string(PQlibVersion() / 10000) + "." + std::to_string(PQlibVersion() % 100);
    std::string tls = std::string(E("DB_TLS", "off")) == "on" ? "on" : "off";
    std::vector<iter_t> its(g_iters); std::string tls_name;
    if (g_test == "T0") {
      b_perf_open(); b_begin();
      pqxx::connection c{conninfo(tls, false)}; { pqxx::nontransaction tx{c}; tx.exec("SELECT 1"); }
      b_end(&its[0]); strcpy(its[0].checksum, "1");
      char extra[64]; snprintf(extra, sizeof extra, "\"rss_start_kb\":%lld", rss0);
      b_write(g_out, STACK, lib.c_str(), g_test.c_str(), g_variant.c_str(), g_config.c_str(), g_server.c_str(), cipher(c).c_str(), 1, 0, its.data(), 1, extra);
      return 0;
    }
    if (g_test == "T1") { pqxx::connection c2{conninfo(t1_mode(), g_variant == "socket")}; tls_name = cipher(c2); }
    pqxx::connection c{conninfo(tls, false)};
    if (g_test != "T1") tls_name = cipher(c);
    if (g_test == "T2") { std::ifstream f(std::string(E("DATA_DIR", "/root/bench/data")) + "/ids_200k.txt"); int x; while (f >> x) g_ids.push_back(x); }
    std::string (*fn)(pqxx::connection*) = g_test == "T1" ? t1 : g_test == "T2" ? t2 : g_test == "T3" ? t3 : g_test == "T4" ? t4 : g_test == "T5" ? t5 : t6;
    char extra[64]; snprintf(extra, sizeof extra, "\"rss_baseline_kb\":%lld", b_status_kb("VmRSS:"));
    b_perf_open();
    for (int i = 0; i < g_warmup + g_iters; i++) {
      if (g_test == "T6") { pqxx::nontransaction tx{c}; tx.exec("TRUNCATE TABLE t_bulk"); }
      if (i < g_warmup) { fn(&c); continue; }
      iter_t* it = &its[i - g_warmup];
      b_begin(); std::string ck = fn(&c); b_end(it);
      snprintf(it->checksum, sizeof it->checksum, "%s", ck.c_str());
      if (g_test == "T6") {
        pqxx::nontransaction tx{c}; auto r = tx.exec("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk");
        snprintf(it->checksum, sizeof it->checksum, "%s:%s:%s", r[0][0].c_str(), r[0][1].c_str(), r[0][2].c_str());
      }
    }
    b_write(g_out, STACK, lib.c_str(), g_test.c_str(), g_variant.c_str(), g_config.c_str(), g_server.c_str(), tls_name.c_str(), g_ops, g_warmup, its.data(), g_iters, extra);
  } catch (NA& e) { fprintf(stderr, "n/a: %s\n", e.why.c_str()); return 3; }
  catch (std::exception& e) { fprintf(stderr, "%s\n", e.what()); return 1; }
  return 0;
}
