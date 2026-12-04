/* C runner for libpq (PostgreSQL). Implements T0-T6 of SPEC.md with the PostgreSQL variants of SPEC-PG.md.
 *
 * Variants: T2 literal = PQexec (simple query protocol), param = PQexecParams (extended protocol, unnamed statement),
 * prepared = PQprepare once + PQexecPrepared. T3 text/binary = result format 0/1 of the extended protocol (text
 * buffered uses PQexec); streamed = single-row mode (tuned: chunked rows mode, 1,000 rows per PGresult, libpq 17+).
 * T5: bytea arrives hex-encoded in text format and is decoded with PQunescapeBytea (tuned: binary result format).
 * T6 batch = pipeline mode: 1,000 single-row INSERTs (prepared) per pipeline sync, one implicit transaction per sync;
 * copy = COPY FROM STDIN, 1,000 rows per COPY.
 *
 * usage: run-libpq --test T3 --variant text-buffered [--config default] [--server pg18] [--warmup 2] [--iters 5]
 *                  [--floor] [--out file.json]
 * connection from env: DB_HOST DB_PORT DB_SOCKET (directory) DB_USER DB_PASS DB_NAME DB_CA DB_TLS(off|on) DATA_DIR
 */
#include "bench.h"
#include "ryu/ryu.h"
#include <libpq-fe.h>
#include <arpa/inet.h>

#define STACK "c-libpq"
static const char *E(const char *k, const char *d) { const char *v = getenv(k); return v && *v ? v : d; }
static const char *g_test = "T0", *g_variant = "", *g_config = "default", *g_server = "pg18", *g_out = NULL;
static int g_warmup = 2, g_iters = 5, g_floor = 0, g_tuned = 0;
static char g_tls[96] = "";
static PGconn *g_c;
static int *g_ids; static int g_nids;
static long long g_ops;

/* ------------------------------------------------------------------ connections */
enum { TLS_OFF, TLS_ON, TLS_VERIFY, TLS_DIRECT };
static PGconn *db_connect(int tls, int use_socket) {
  char ci[1024];
  const char *mode = tls == TLS_OFF ? "disable" : tls == TLS_VERIFY ? "verify-full" : "require";
  int n = snprintf(ci, sizeof ci, "host=%s port=%s user=%s dbname=%s sslmode=%s",
                   use_socket ? E("DB_SOCKET", "/var/run/postgresql") : E("DB_HOST", "127.0.0.1"),
                   E("DB_PORT", "5432"), E("DB_USER", "bench"), E("DB_NAME", "bench"), mode);
  if (*E("DB_PASS", "")) n += snprintf(ci + n, sizeof ci - n, " password=%s", E("DB_PASS", ""));
  if (tls == TLS_VERIFY) n += snprintf(ci + n, sizeof ci - n, " sslrootcert=%s", E("DB_CA", ""));
  if (tls == TLS_DIRECT) n += snprintf(ci + n, sizeof ci - n, " sslnegotiation=direct");
  PGconn *c = PQconnectdb(ci);
  if (PQstatus(c) != CONNECTION_OK) b_die("connect: %s", PQerrorMessage(c));
  return c;
}
static int tls_mode(void) { return !strcmp(E("DB_TLS", "off"), "on") ? TLS_ON : TLS_OFF; }
static int t1_tls(void) {
  return !strncmp(g_variant, "tls-verify", 10) ? TLS_VERIFY : !strcmp(g_variant, "tls-direct") ? TLS_DIRECT
       : !strncmp(g_variant, "tls", 3) ? TLS_ON : TLS_OFF;
}
static void record_tls(PGconn *c) {
  const char *ci = PQsslInUse(c) ? PQsslAttribute(c, "cipher") : NULL;
  snprintf(g_tls, sizeof g_tls, "%s", ci && *ci ? ci : "none");
}
static PGresult *ok(PGresult *r, const char *what) {
  ExecStatusType s = PQresultStatus(r);
  if (s != PGRES_TUPLES_OK && s != PGRES_COMMAND_OK && s != PGRES_SINGLE_TUPLE && s != PGRES_TUPLES_CHUNK && s != PGRES_COPY_IN)
    b_die("%s: %s", what, PQresultErrorMessage(r));
  return r;
}
static void q(PGconn *c, const char *sql) { PQclear(ok(PQexec(c, sql), sql)); }
static int be32(const char *p) { uint32_t v; memcpy(&v, p, 4); return (int)ntohl(v); }
static long long be64(const char *p) { uint64_t v; memcpy(&v, p, 8); return (long long)be64toh(v); }

/* streamed results: single-row mode (default) or chunked rows mode (tuned) */
static void stream_mode(PGconn *c) {
  if (g_tuned ? !PQsetChunkedRowsMode(c, 1000) : !PQsetSingleRowMode(c)) b_die("row mode");
}

/* ------------------------------------------------------------------ tests */
static void t1(char *ck) {
  int sock = !strcmp(g_variant, "socket"), tls = t1_tls();
  int n = tls == TLS_OFF ? 5000 : 2000;
  for (int i = 0; i < n; i++) PQfinish(db_connect(tls, sock));
  g_ops = n; snprintf(ck, 96, "%d", n);
}

static void t2(char *ck) {
  long long sum = 0; char sql[96], idb[16]; const char *pv[1] = {idb};
  if (!strcmp(g_variant, "prepared")) {
    static int done; if (!done) { PQclear(ok(PQprepare(g_c, "s2", "SELECT v FROM t_int WHERE id = $1", 1, NULL), "prepare")); done = 1; }
  }
  for (int i = 0; i < g_nids; i++) {
    PGresult *r;
    if (!strcmp(g_variant, "literal")) {
      snprintf(sql, sizeof sql, "SELECT v FROM t_int WHERE id = %d", g_ids[i]); r = PQexec(g_c, sql);
    } else {
      snprintf(idb, sizeof idb, "%d", g_ids[i]);
      r = !strcmp(g_variant, "param") ? PQexecParams(g_c, "SELECT v FROM t_int WHERE id = $1", 1, NULL, pv, NULL, NULL, 0)
                                      : PQexecPrepared(g_c, "s2", 1, pv, NULL, NULL, 0);
    }
    ok(r, "t2"); sum += strtol(PQgetvalue(r, 0, 0), NULL, 10); PQclear(r);
  }
  g_ops = g_nids; snprintf(ck, 96, "%lld", sum);
}

static void t3(char *ck) {
  long long sum = 0; int bin = !strncmp(g_variant, "binary", 6);
  if (!strstr(g_variant, "streamed")) {
    PGresult *r = bin ? PQexecParams(g_c, "SELECT v FROM t_int", 0, NULL, NULL, NULL, NULL, 1) : PQexec(g_c, "SELECT v FROM t_int");
    ok(r, "t3"); int n = PQntuples(r);
    for (int i = 0; i < n; i++) sum += bin ? be32(PQgetvalue(r, i, 0)) : strtol(PQgetvalue(r, i, 0), NULL, 10);
    PQclear(r);
  } else {
    if (!(bin ? PQsendQueryParams(g_c, "SELECT v FROM t_int", 0, NULL, NULL, NULL, NULL, 1) : PQsendQuery(g_c, "SELECT v FROM t_int")))
      b_die("%s", PQerrorMessage(g_c));
    stream_mode(g_c); PGresult *r;
    while ((r = PQgetResult(g_c))) {
      ok(r, "t3"); int n = PQntuples(r);
      for (int i = 0; i < n; i++) sum += bin ? be32(PQgetvalue(r, i, 0)) : strtol(PQgetvalue(r, i, 0), NULL, 10);
      PQclear(r);
    }
  }
  g_ops = 1000000; snprintf(ck, 96, "%lld", sum);
}

static int is_int(Oid t) { return t == 20 || t == 21 || t == 23; }
static int is_str(Oid t) { return t == 1043 || t == 25 || t == 1042; }
static void t4(char *ck) {
  const char *sql = !strncmp(g_variant, "int", 3) ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix";
  int bin = strstr(g_variant, "binary") != NULL;
  PGresult *r = bin ? PQexecParams(g_c, sql, 0, NULL, NULL, NULL, NULL, 1) : PQexec(g_c, sql);
  ok(r, "t4");
  long long nn = 0, isum = 0, slen = 0; int rows = PQntuples(r), nf = PQnfields(r);
  Oid ty[128]; for (int c = 0; c < nf; c++) ty[c] = PQftype(r, c);
  for (int i = 0; i < rows; i++)
    for (int c = 1; c < nf; c++) {
      if (PQgetisnull(r, i, c)) continue;
      nn++; const char *v = PQgetvalue(r, i, c);
      if (is_int(ty[c])) isum += bin ? (ty[c] == 20 ? be64(v) : ty[c] == 23 ? be32(v) : (short)ntohs(*(uint16_t *)v)) : strtoll(v, NULL, 10);
      else if (is_str(ty[c])) slen += PQgetlength(r, i, c);
    }
  PQclear(r);
  g_ops = (long long)rows * 100; snprintf(ck, 96, "%lld", nn + isum + slen);
}

static void t5(char *ck) {
  char cls[16], col[16], sql[128];
  if (sscanf(g_variant, "%15[^-]-%15s", cls, col) != 2) b_die("bad variant");
  if (!strcmp(col, "doc-parse")) b_na("C has no standard JSON library");
  int bytea = !strcmp(col, "doc_bin");
  snprintf(sql, sizeof sql, "SELECT %s FROM t_blob WHERE size_class = '%s' ORDER BY id", col, cls);
  long long ck1 = 0, bytes = 0;
  for (int rep = 0; rep < 20; rep++) {
    long long c = 0;
    PGresult *r = g_tuned ? PQexecParams(g_c, sql, 0, NULL, NULL, NULL, NULL, 1) : PQexec(g_c, sql);
    ok(r, "t5"); int n = PQntuples(r);
    for (int i = 0; i < n; i++) {
      const unsigned char *p = (const unsigned char *)PQgetvalue(r, i, 0); size_t len = PQgetlength(r, i, 0);
      unsigned char *dec = NULL;
      if (g_tuned) { if (!bytea) { p++; len--; } }          /* binary jsonb: version byte + text */
      else if (bytea) { dec = PQunescapeBytea(p, &len); p = dec; }
      c += len; bytes += len;
      for (size_t k = 0; k < len; k += 64) c += p[k];
      if (dec) PQfreemem(dec);
    }
    PQclear(r); ck1 = c;
  }
  g_ops = bytes / 1024; snprintf(ck, 96, "%lld", ck1);
}

#define T6_ROWS 1000000
#define T6_BATCH 1000
static char *put_int(char *p, long long v) {
  char t[24]; int n = 0; int neg = v < 0; unsigned long long u = neg ? -(unsigned long long)v : (unsigned long long)v;
  do { t[n++] = '0' + u % 10; u /= 10; } while (u);
  if (neg) *p++ = '-';
  while (n) *p++ = t[--n];
  return p;
}
static size_t row_b(int i, char *buf) {
  char *p = buf;
  if (i % 10 == 0) { memcpy(p, "o'k-", 4); p += 4; } else { memcpy(p, "name-", 5); p += 5; }
  p = put_int(p, i); *p = 0; return p - buf;
}
static void t6(char *ck) {
  if (!strcmp(g_variant, "sqltext")) {
    char *sql = malloc(T6_BATCH * 160 + 64), b[32], eb[72]; int err;
    static const char head[] = "INSERT INTO t_bulk (id,a,b,c) VALUES ";
    for (int start = 1; start <= T6_ROWS; start += T6_BATCH) {
      char *p = sql; memcpy(p, head, sizeof head - 1); p += sizeof head - 1;
      for (int i = start; i < start + T6_BATCH; i++) {
        size_t bl = row_b(i, b), el = PQescapeStringConn(g_c, eb, b, bl, &err);
        if (i > start) *p++ = ',';
        *p++ = '('; p = put_int(p, i); *p++ = ','; p = put_int(p, i * 3); *p++ = ','; *p++ = '\'';
        memcpy(p, eb, el); p += el; *p++ = '\''; *p++ = ',';
        p += d2s_buffered_n(i * 0.5, p); *p++ = ')';
      }
      *p = 0; q(g_c, sql);
    }
    free(sql);
  } else if (!strcmp(g_variant, "multiparam") || !strcmp(g_variant, "batch")) {
    int multi = !strcmp(g_variant, "multiparam"), np = multi ? 4 * T6_BATCH : 4;
    static int prepared;   /* the statement lives as long as the connection */
    if (!prepared) {
      char *sql = malloc(64 + T6_BATCH * 32), *p = sql + sprintf(sql, "INSERT INTO t_bulk (id,a,b,c) VALUES ");
      for (int k = 0; k < (multi ? T6_BATCH : 1); k++) p += sprintf(p, "%s($%d,$%d,$%d,$%d)", k ? "," : "", 4 * k + 1, 4 * k + 2, 4 * k + 3, 4 * k + 4);
      PQclear(ok(PQprepare(g_c, "s6", sql, 0, NULL), "prepare")); free(sql); prepared = 1;
    }
    char *buf = malloc(T6_BATCH * 64); const char **pv = malloc(np * sizeof *pv);
    if (!multi && !PQenterPipelineMode(g_c)) b_die("pipeline");
    for (int start = 1; start <= T6_ROWS; start += T6_BATCH) {
      char *p = buf;
      for (int k = 0; k < T6_BATCH; k++) {   /* text parameters, as libpq applications pass them */
        int i = start + k, o = multi ? 4 * k : 0;
        pv[o] = p; p = put_int(p, i); *p++ = 0;
        pv[o + 1] = p; p = put_int(p, i * 3); *p++ = 0;
        pv[o + 2] = p; p += row_b(i, p) + 1;
        pv[o + 3] = p; p += d2s_buffered_n(i * 0.5, p); *p++ = 0;
        if (!multi && !PQsendQueryPrepared(g_c, "s6", 4, pv, NULL, NULL, 0)) b_die("%s", PQerrorMessage(g_c));
        if (!multi) p = buf;
      }
      if (multi) { PQclear(ok(PQexecPrepared(g_c, "s6", np, pv, NULL, NULL, 0), "insert")); continue; }
      if (!PQpipelineSync(g_c)) b_die("%s", PQerrorMessage(g_c));
      for (int k = 0; k < T6_BATCH; k++) { PGresult *r; while ((r = PQgetResult(g_c))) PQclear(ok(r, "batch")); }
      PGresult *r = PQgetResult(g_c); if (PQresultStatus(r) != PGRES_PIPELINE_SYNC) b_die("sync"); PQclear(r);
    }
    if (!multi && !PQexitPipelineMode(g_c)) b_die("exit pipeline: %s", PQerrorMessage(g_c));
    free(buf); free(pv);
  } else {   /* copy */
    char *buf = malloc(T6_BATCH * 64);
    for (int start = 1; start <= T6_ROWS; start += T6_BATCH) {
      PQclear(ok(PQexec(g_c, "COPY t_bulk (id,a,b,c) FROM STDIN"), "copy"));
      char *p = buf;
      for (int i = start; i < start + T6_BATCH; i++) {   /* text format: no tab, newline or backslash in the values */
        p = put_int(p, i); *p++ = '\t'; p = put_int(p, i * 3); *p++ = '\t'; p += row_b(i, p); *p++ = '\t';
        p += d2s_buffered_n(i * 0.5, p); *p++ = '\n';
      }
      if (PQputCopyData(g_c, buf, p - buf) != 1 || PQputCopyEnd(g_c, NULL) != 1) b_die("%s", PQerrorMessage(g_c));
      PGresult *r; while ((r = PQgetResult(g_c))) PQclear(ok(r, "copy end"));
    }
    free(buf);
  }
  g_ops = T6_ROWS / T6_BATCH; ck[0] = 0;
}

/* ------------------------------------------------------------------ language floor */
static void floor_run(char *ck) {
  static int *ints; static unsigned char **docs; static size_t *dl; static int nd;
  long long c = 0;
  if (!strcmp(g_test, "T3")) {
    if (!ints) { ints = malloc(sizeof(int) * 1000000); for (int i = 0; i < 1000000; i++) ints[i] = ((i + 1) * 7919LL) % 1000003; }
    for (int i = 0; i < 1000000; i++) c += ints[i];
    g_ops = 1000000;
  } else if (!strcmp(g_test, "T5")) {
    if (!docs) {
      char cls[16], col[16], sql[128]; sscanf(g_variant, "%15[^-]-%15s", cls, col);
      snprintf(sql, sizeof sql, "SELECT %s FROM t_blob WHERE size_class = '%s' ORDER BY id", col, cls);
      PGresult *r = ok(PQexecParams(g_c, sql, 0, NULL, NULL, NULL, NULL, 1), "floor"); nd = PQntuples(r);
      docs = malloc(nd * sizeof *docs); dl = malloc(nd * sizeof *dl);
      for (int i = 0; i < nd; i++) { dl[i] = PQgetlength(r, i, 0); docs[i] = malloc(dl[i]); memcpy(docs[i], PQgetvalue(r, i, 0), dl[i]); }
      PQclear(r);
    }
    long long bytes = 0;
    for (int rep = 0; rep < 20; rep++) {
      c = 0;
      for (int i = 0; i < nd; i++) { c += dl[i]; bytes += dl[i]; for (size_t k = 0; k < dl[i]; k += 64) c += docs[i][k]; }
    }
    g_ops = bytes / 1024;
  } else b_na("floor implemented for T3 and T5 in C");
  snprintf(ck, 96, "%lld", c);
}

int main(int argc, char **argv) {
  for (int i = 1; i < argc; i++) {
    const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : "";
    if (!strcmp(a, "--test")) g_test = v, i++;
    else if (!strcmp(a, "--variant")) g_variant = v, i++;
    else if (!strcmp(a, "--config")) g_config = v, i++;
    else if (!strcmp(a, "--server")) g_server = v, i++;
    else if (!strcmp(a, "--warmup")) g_warmup = atoi(v), i++;
    else if (!strcmp(a, "--iters")) g_iters = atoi(v), i++;
    else if (!strcmp(a, "--out")) g_out = v, i++;
    else if (!strcmp(a, "--floor")) g_floor = 1;
    else b_die("unknown arg %s", a);
  }
  g_tuned = !strcmp(g_config, "tuned");
  if (g_tuned && !(strstr(g_variant, "streamed") || !strcmp(g_test, "T5")))
    b_na("libpq options are covered by the explicit variants (tuned: chunked rows for streamed results, binary format for documents)");
  char lib[32]; snprintf(lib, sizeof lib, "libpq %d.%d", PQlibVersion() / 10000, PQlibVersion() % 100);
  iter_t *its = calloc(g_iters, sizeof *its); char extra[512] = "";

  if (!strcmp(g_test, "T0")) {
    long long rss0 = b_status_kb("VmRSS:");
    b_perf_open(); b_begin();
    g_c = db_connect(tls_mode(), 0); q(g_c, "SELECT 1");
    b_end(&its[0]); record_tls(g_c);
    snprintf(extra, sizeof extra, "\"rss_start_kb\":%lld", rss0); strcpy(its[0].checksum, "1");
    b_write(g_out, STACK, lib, g_test, g_variant, g_config, g_server, g_tls, 1, 0, its, 1, extra);
    return 0;
  }
  if (!strcmp(g_test, "T1")) { PGconn *c = db_connect(t1_tls(), !strcmp(g_variant, "socket")); record_tls(c); PQfinish(c); }
  else { g_c = db_connect(tls_mode(), 0); record_tls(g_c); }
  if (!strcmp(g_test, "T2")) {
    char path[512]; snprintf(path, sizeof path, "%s/ids_200k.txt", E("DATA_DIR", "/root/bench/data"));
    FILE *f = fopen(path, "r"); if (!f) b_die("open %s", path);
    g_ids = malloc(200000 * sizeof(int)); while (g_nids < 200000 && fscanf(f, "%d", &g_ids[g_nids]) == 1) g_nids++;
    fclose(f);
  }
  void (*fn)(char *) = g_floor ? floor_run :
      !strcmp(g_test, "T1") ? t1 : !strcmp(g_test, "T2") ? t2 : !strcmp(g_test, "T3") ? t3 :
      !strcmp(g_test, "T4") ? t4 : !strcmp(g_test, "T5") ? t5 : !strcmp(g_test, "T6") ? t6 : NULL;
  if (!fn) b_die("unknown test %s", g_test);
  snprintf(extra, sizeof extra, "\"rss_baseline_kb\":%lld", b_status_kb("VmRSS:"));
  b_perf_open();
  iter_t scratch;
  for (int i = 0; i < g_warmup + g_iters; i++) {
    iter_t *it = i < g_warmup ? &scratch : &its[i - g_warmup];
    if (!strcmp(g_test, "T6")) q(g_c, "TRUNCATE TABLE t_bulk");
    if (i < g_warmup) { char ck[96]; fn(ck); continue; }
    b_begin(); fn(it->checksum); b_end(it);
    if (!strcmp(g_test, "T6") && !g_floor) {
      PGresult *r = ok(PQexec(g_c, "SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk"), "check");
      snprintf(it->checksum, sizeof it->checksum, "%s:%s:%s", PQgetvalue(r, 0, 0), PQgetvalue(r, 0, 1), PQgetvalue(r, 0, 2));
      PQclear(r);
    }
  }
  b_write(g_out, STACK, lib, g_test, g_variant, g_config, g_server, g_tls, g_ops, g_warmup, its, g_iters, extra);
  if (g_c) PQfinish(g_c);
  return 0;
}
