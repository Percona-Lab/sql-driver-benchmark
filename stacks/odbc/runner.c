/* ODBC runner (Tier 3): MySQL Connector/ODBC and MariaDB Connector/ODBC through unixODBC, ANSI API.
 * Same CLI/env contract as the other runners (SPEC.md section 5); harness: ../c/bench.h.
 * --driver mysql|mariadb selects the driver library (ODBC_MYSQL / ODBC_MARIADB env, set by build.sh's run script).
 *
 * default config: the usual ODBC loop (bound columns, one SQLFetch per row); tuned: block fetch (SQL_ATTR_ROW_ARRAY_SIZE
 * = 1000 rows per SQLFetch). T2 literal = SQLExecDirect with the id in the text; param = SQLPrepare once + SQLExecute
 * (both drivers prepare on the server by default). T3/T4 text = SQLExecDirect, binary = SQLPrepare/SQLExecute;
 * streamed = the driver's no-cache option (NO_CACHE=1) with a forward-only cursor. T6 batch = parameter arrays
 * (SQL_ATTR_PARAMSET_SIZE = 1000), ODBC's batch API.
 * PostgreSQL (--driver psqlodbc, SPEC-PG.md): psqlODBC (ANSI driver, on libpq). Results are text (T3/T4 binary: n/a);
 * streamed = UseDeclareFetch=1 (a cursor read 1,000 rows at a time); T6 copy: no COPY API in ODBC (n/a).
 */
#include "../c/bench.h"
#include <sql.h>
#include <sqlext.h>

static const char *E(const char *k, const char *d) { const char *v = getenv(k); return v && *v ? v : d; }
static const char *g_driver = "mysql", *g_test = "T0", *g_variant = "", *g_config = "default", *g_server = "ps", *g_out = NULL;
static int g_warmup = 2, g_iters = 5, g_tuned = 0;
static char g_tls[96] = "", g_lib[160] = "";
static SQLHENV g_env; static SQLHDBC g_dbc;
static long long g_ops;
static int *g_ids, g_nids;

static void die_odbc(SQLSMALLINT type, SQLHANDLE h, const char *what) {
  SQLCHAR state[8], msg[512]; SQLINTEGER native; SQLSMALLINT len;
  if (SQLGetDiagRec(type, h, 1, state, &native, msg, sizeof msg, &len) == SQL_SUCCESS) b_die("%s: [%s] %s", what, state, msg);
  b_die("%s failed", what);
}
#define OK(rc, type, h, what) do { SQLRETURN _r = (rc); if (_r != SQL_SUCCESS && _r != SQL_SUCCESS_WITH_INFO && _r != SQL_NO_DATA) die_odbc(type, h, what); } while (0)

enum { TLS_OFF, TLS_ON, TLS_VERIFY, TLS_DIRECT };
static int is_maria(void) { return !strcmp(g_driver, "mariadb"); }
static int is_pg(void) { return !strcmp(g_driver, "psqlodbc"); }

static SQLHDBC db_connect(int tls, int sock, int nocache) {
  char cs[1024]; int n;
  if (is_pg()) {
    n = snprintf(cs, sizeof cs, "DRIVER=%s;Server=%s;Port=%s;Database=%s;Uid=%s;", E("ODBC_PSQL", ""),
                 sock ? E("DB_SOCKET", "/var/run/postgresql") : E("DB_HOST", "127.0.0.1"), E("DB_PORT", "5432"), E("DB_NAME", "bench"), E("DB_USER", "bench"));
    if (*E("DB_PASS", "")) n += snprintf(cs + n, sizeof cs - n, "Pwd=%s;", E("DB_PASS", ""));
    n += snprintf(cs + n, sizeof cs - n, "SSLmode=%s;", tls == TLS_OFF ? "disable" : tls == TLS_VERIFY ? "verify-full" : "require");
    if (tls == TLS_VERIFY) n += snprintf(cs + n, sizeof cs - n, "pqopt={sslrootcert=%s};", E("DB_CA", ""));
    if (tls == TLS_DIRECT) n += snprintf(cs + n, sizeof cs - n, "pqopt={sslnegotiation=direct};");
    if (nocache) n += snprintf(cs + n, sizeof cs - n, "UseDeclareFetch=1;Fetch=1000;");
    goto connect;
  }
  const char *lib = is_maria() ? E("ODBC_MARIADB", "") : E("ODBC_MYSQL", "");
  n = snprintf(cs, sizeof cs, "DRIVER=%s;DATABASE=%s;UID=%s;PWD=%s;", lib, E("DB_NAME", "bench"), E("DB_USER", "bench"), E("DB_PASS", "bench"));
  if (sock) n += snprintf(cs + n, sizeof cs - n, "SERVER=localhost;SOCKET=%s;", E("DB_SOCKET", ""));
  else n += snprintf(cs + n, sizeof cs - n, "SERVER=%s;PORT=%s;", E("DB_HOST", "127.0.0.1"), E("DB_PORT", "3306"));
  if (is_maria()) {   /* Connector/C 3.4 underneath uses TLS by default unless verification is off */
    if (tls == TLS_OFF) n += snprintf(cs + n, sizeof cs - n, "SSLVERIFY=0;");
    else if (tls == TLS_ON) n += snprintf(cs + n, sizeof cs - n, "FORCETLS=1;SSLVERIFY=0;");
    else n += snprintf(cs + n, sizeof cs - n, "FORCETLS=1;SSLVERIFY=1;SSLCA=%s;", E("DB_CA", ""));
  } else {
    /* like Connector/C++: the driver cannot find its client plugins (mysql_native_password for MariaDB) on its own */
    n += snprintf(cs + n, sizeof cs - n, "PLUGIN_DIR=%s;", E("ODBC_MYSQL_PLUGINS", "/opt/oracle/usr/lib/x86_64-linux-gnu/mysql/libmyodbc26/plugin"));
    if (tls == TLS_OFF) n += snprintf(cs + n, sizeof cs - n, "SSLMODE=DISABLED;");
    else if (tls == TLS_ON) n += snprintf(cs + n, sizeof cs - n, "SSLMODE=REQUIRED;");
    else n += snprintf(cs + n, sizeof cs - n, "SSLMODE=VERIFY_IDENTITY;SSLCA=%s;", E("DB_CA", ""));
  }
  if (nocache) n += snprintf(cs + n, sizeof cs - n, "NO_CACHE=1;");
connect:;
  SQLHDBC dbc;
  OK(SQLAllocHandle(SQL_HANDLE_DBC, g_env, &dbc), SQL_HANDLE_ENV, g_env, "alloc dbc");
  SQLRETURN rc = SQLDriverConnect(dbc, NULL, (SQLCHAR *)cs, SQL_NTS, NULL, 0, NULL, SQL_DRIVER_NOPROMPT);
  if (rc != SQL_SUCCESS && rc != SQL_SUCCESS_WITH_INFO) die_odbc(SQL_HANDLE_DBC, dbc, "connect");
  return dbc;
}
static void db_close(SQLHDBC dbc) { SQLDisconnect(dbc); SQLFreeHandle(SQL_HANDLE_DBC, dbc); }

static SQLHSTMT stmt(SQLHDBC dbc) {
  SQLHSTMT s; OK(SQLAllocHandle(SQL_HANDLE_STMT, dbc, &s), SQL_HANDLE_DBC, dbc, "alloc stmt");
  SQLSetStmtAttr(s, SQL_ATTR_CURSOR_TYPE, (SQLPOINTER)SQL_CURSOR_FORWARD_ONLY, 0);
  return s;
}
static void exec_direct(SQLHDBC dbc, const char *sql) {
  SQLHSTMT s = stmt(dbc); OK(SQLExecDirect(s, (SQLCHAR *)sql, SQL_NTS), SQL_HANDLE_STMT, s, sql); SQLFreeHandle(SQL_HANDLE_STMT, s);
}
static void record_tls(SQLHDBC dbc) {
  SQLHSTMT s = stmt(dbc); char v[96] = ""; SQLLEN ind;
  if (is_pg()) {
    OK(SQLExecDirect(s, (SQLCHAR *)"SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), '')", SQL_NTS), SQL_HANDLE_STMT, s, "cipher");
    if (SQLFetch(s) == SQL_SUCCESS) SQLGetData(s, 1, SQL_C_CHAR, v, sizeof v, &ind);
  } else {
    OK(SQLExecDirect(s, (SQLCHAR *)"SHOW SESSION STATUS LIKE 'Ssl_cipher'", SQL_NTS), SQL_HANDLE_STMT, s, "cipher");
    if (SQLFetch(s) == SQL_SUCCESS) SQLGetData(s, 2, SQL_C_CHAR, v, sizeof v, &ind);
  }
  snprintf(g_tls, sizeof g_tls, "%s", *v ? v : "none");
  SQLFreeHandle(SQL_HANDLE_STMT, s);
}

/* ------------------------------------------------------------------ tests */
static int t1_tls(void) {
  return !strncmp(g_variant, "tls-verify", 10) ? TLS_VERIFY : !strcmp(g_variant, "tls-direct") ? TLS_DIRECT : !strncmp(g_variant, "tls", 3) ? TLS_ON : TLS_OFF;
}
static void t1(char *ck) {
  int n = t1_tls() == TLS_OFF ? 5000 : 2000;
  if (is_pg()) n = t1_tls() == TLS_OFF && !strcmp(E("DB_USER", ""), "bench_trust") ? 5000 : 2000;   /* SCRAM ~2 ms */
  for (int i = 0; i < n; i++) db_close(db_connect(t1_tls(), !strcmp(g_variant, "socket"), 0));
  g_ops = n; snprintf(ck, 96, "%d", n);
}
static void t2(char *ck) {
  long long s = 0; SQLBIGINT v; SQLLEN ind;
  if (!strcmp(g_variant, "literal")) {
    char sql[96];
    for (int i = 0; i < g_nids; i++) {
      SQLHSTMT h = stmt(g_dbc);
      snprintf(sql, sizeof sql, "SELECT v FROM t_int WHERE id = %d", g_ids[i]);
      OK(SQLExecDirect(h, (SQLCHAR *)sql, SQL_NTS), SQL_HANDLE_STMT, h, "select");
      SQLBindCol(h, 1, SQL_C_SBIGINT, &v, 0, &ind);
      OK(SQLFetch(h), SQL_HANDLE_STMT, h, "fetch"); s += v;
      SQLFreeHandle(SQL_HANDLE_STMT, h);
    }
  } else if (!strcmp(g_variant, "param")) {
    SQLHSTMT h = stmt(g_dbc); SQLINTEGER id;
    OK(SQLPrepare(h, (SQLCHAR *)"SELECT v FROM t_int WHERE id = ?", SQL_NTS), SQL_HANDLE_STMT, h, "prepare");
    SQLBindParameter(h, 1, SQL_PARAM_INPUT, SQL_C_SLONG, SQL_INTEGER, 0, 0, &id, 0, NULL);
    SQLBindCol(h, 1, SQL_C_SBIGINT, &v, 0, &ind);
    for (int i = 0; i < g_nids; i++) {
      id = g_ids[i];
      OK(SQLExecute(h), SQL_HANDLE_STMT, h, "execute");
      OK(SQLFetch(h), SQL_HANDLE_STMT, h, "fetch"); s += v;
      SQLFreeStmt(h, SQL_CLOSE);
    }
    SQLFreeHandle(SQL_HANDLE_STMT, h);
  } else b_na("ODBC prepares through SQLPrepare (variant: param)");
  g_ops = g_nids; snprintf(ck, 96, "%lld", s);
}
static SQLHSTMT run_query(SQLHDBC dbc, const char *sql, int binary) {
  if (binary && is_pg()) b_na("psqlODBC reads results in text format only");
  SQLHSTMT h = stmt(dbc);
  if (g_tuned) SQLSetStmtAttr(h, SQL_ATTR_ROW_ARRAY_SIZE, (SQLPOINTER)1000, 0);
  if (binary) { OK(SQLPrepare(h, (SQLCHAR *)sql, SQL_NTS), SQL_HANDLE_STMT, h, "prepare"); OK(SQLExecute(h), SQL_HANDLE_STMT, h, "execute"); }
  else OK(SQLExecDirect(h, (SQLCHAR *)sql, SQL_NTS), SQL_HANDLE_STMT, h, sql);
  return h;
}
static SQLHDBC g_streamdbc;   /* second connection with NO_CACHE=1 for streamed variants */
static void t3(char *ck) {
  int streamed = strstr(g_variant, "streamed") != NULL, binary = !strncmp(g_variant, "binary", 6);
  SQLHSTMT h = run_query(streamed ? g_streamdbc : g_dbc, "SELECT v FROM t_int", binary);
  long long s = 0;
  if (g_tuned) {
    static SQLBIGINT v[1000]; static SQLLEN ind[1000]; SQLULEN got = 0;
    SQLSetStmtAttr(h, SQL_ATTR_ROWS_FETCHED_PTR, &got, 0);
    SQLBindCol(h, 1, SQL_C_SBIGINT, v, 0, ind);
    while (SQLFetch(h) != SQL_NO_DATA) for (SQLULEN i = 0; i < got; i++) s += v[i];
  } else {
    SQLBIGINT v; SQLLEN ind;
    SQLBindCol(h, 1, SQL_C_SBIGINT, &v, 0, &ind);
    while (SQLFetch(h) != SQL_NO_DATA) s += v;
  }
  SQLFreeHandle(SQL_HANDLE_STMT, h);
  g_ops = 1000000; snprintf(ck, 96, "%lld", s);
}
static int is_int(SQLSMALLINT t) { return t == SQL_INTEGER || t == SQL_SMALLINT || t == SQL_TINYINT || t == SQL_BIGINT; }
static int is_str(SQLSMALLINT t) { return t == SQL_VARCHAR || t == SQL_CHAR || t == SQL_WVARCHAR || t == SQL_WCHAR || t == SQL_LONGVARCHAR; }
static void t4(char *ck) {
  SQLHSTMT h = run_query(g_dbc, !strncmp(g_variant, "int", 3) ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix", strstr(g_variant, "binary") != NULL);
  SQLSMALLINT nc; SQLNumResultCols(h, &nc);
  int R = g_tuned ? 1000 : 1;
  SQLSMALLINT *type = calloc(nc + 1, sizeof *type);
  void **buf = calloc(nc + 1, sizeof *buf); SQLLEN **ind = calloc(nc + 1, sizeof *ind);
  for (SQLSMALLINT c = 1; c <= nc; c++) {   /* bind by column type: integers, doubles, everything else as text */
    SQLCHAR name[64]; SQLSMALLINT nl, dec, nul; SQLULEN sz;
    SQLDescribeCol(h, c, name, sizeof name, &nl, &type[c], &sz, &dec, &nul);
    ind[c] = calloc(R, sizeof(SQLLEN));
    if (is_int(type[c])) { buf[c] = calloc(R, 8); SQLBindCol(h, c, SQL_C_SBIGINT, buf[c], 8, ind[c]); }
    else if (type[c] == SQL_DOUBLE || type[c] == SQL_FLOAT || type[c] == SQL_REAL) { buf[c] = calloc(R, 8); SQLBindCol(h, c, SQL_C_DOUBLE, buf[c], 8, ind[c]); }
    else { buf[c] = calloc(R, 272); SQLBindCol(h, c, SQL_C_CHAR, buf[c], 272, ind[c]); }
  }
  SQLULEN got = 1; if (g_tuned) SQLSetStmtAttr(h, SQL_ATTR_ROWS_FETCHED_PTR, &got, 0);
  long long nn = 0, isum = 0, slen = 0, rows = 0;
  while (SQLFetch(h) != SQL_NO_DATA) {
    for (SQLULEN r = 0; r < got; r++) {
      rows++;
      for (SQLSMALLINT c = 2; c <= nc; c++) {   /* column 1 is id, not part of the checksum */
        if (ind[c][r] == SQL_NULL_DATA) continue;
        nn++;
        if (is_int(type[c])) isum += ((SQLBIGINT *)buf[c])[r];
        else if (is_str(type[c])) slen += ind[c][r];
      }
    }
  }
  SQLFreeHandle(SQL_HANDLE_STMT, h);
  for (SQLSMALLINT c = 1; c <= nc; c++) { free(buf[c]); free(ind[c]); }
  free(buf); free(ind); free(type);
  g_ops = rows * 100; snprintf(ck, 96, "%lld", nn + isum + slen);
}
static void t5(char *ck) {
  char cls[16], col[16], sql[128];
  if (sscanf(g_variant, "%15[^-]-%15s", cls, col) != 2) b_die("bad variant");
  if (!strcmp(col, "doc-parse")) b_na("C has no standard JSON library");
  snprintf(sql, sizeof sql, "SELECT %s FROM t_blob WHERE size_class = '%s' ORDER BY id", col, cls);
  static unsigned char *v; if (!v) v = malloc(1 << 20);
  int bin = strstr(col, "_bin") != NULL;
  long long ck1 = 0, bytes = 0;
  for (int rep = 0; rep < 20; rep++) {
    long long c = 0;
    SQLHSTMT h = stmt(g_dbc);
    OK(SQLExecDirect(h, (SQLCHAR *)sql, SQL_NTS), SQL_HANDLE_STMT, h, sql);
    while (SQLFetch(h) != SQL_NO_DATA) {
      SQLLEN len; OK(SQLGetData(h, 1, bin ? SQL_C_BINARY : SQL_C_CHAR, v, 1 << 20, &len), SQL_HANDLE_STMT, h, "getdata");
      c += len; bytes += len;
      for (SQLLEN i = 0; i < len; i += 64) c += v[i];
    }
    SQLFreeHandle(SQL_HANDLE_STMT, h);
    ck1 = c;
  }
  g_ops = bytes / 1024; snprintf(ck, 96, "%lld", ck1);
}
#define T6_ROWS 1000000
#define T6_BATCH 1000
static void row_b(int i, char *buf) { sprintf(buf, i % 10 == 0 ? "o'k-%d" : "name-%d", i); }
static void t6(char *ck) {
  char b[48];
  if (!strcmp(g_variant, "sqltext")) {   /* ODBC has no escaping function: the application escapes (as in Rust) */
    char *sql = malloc(T6_BATCH * 96 + 64);
    for (int st = 1; st <= T6_ROWS; st += T6_BATCH) {
      int n = sprintf(sql, "INSERT INTO t_bulk (id,a,b,c) VALUES ");
      for (int i = st; i < st + T6_BATCH; i++) {
        row_b(i, b); char eb[64]; int k = 0;
        for (char *p = b; *p; p++) {
          if (is_pg()) { if (*p == '\'') eb[k++] = '\''; }   /* PostgreSQL: double the quote (standard_conforming_strings) */
          else if (*p == '\'' || *p == '\\') eb[k++] = '\\';
          eb[k++] = *p;
        }
        eb[k] = 0;
        n += sprintf(sql + n, "%s(%d,%d,'%s',%.17g)", i > st ? "," : "", i, i * 3, eb, i * 0.5);
      }
      exec_direct(g_dbc, sql);
    }
    free(sql);
  } else if (!strcmp(g_variant, "multiparam")) {
    char *sql = malloc(T6_BATCH * 10 + 64); int n = sprintf(sql, "INSERT INTO t_bulk (id,a,b,c) VALUES ");
    for (int i = 0; i < T6_BATCH; i++) n += sprintf(sql + n, "%s(?,?,?,?)", i ? "," : "");
    SQLHSTMT h = stmt(g_dbc); OK(SQLPrepare(h, (SQLCHAR *)sql, SQL_NTS), SQL_HANDLE_STMT, h, "prepare");
    static SQLINTEGER id[T6_BATCH], a[T6_BATCH]; static char bs[T6_BATCH][32]; static SQLLEN bl[T6_BATCH]; static double c[T6_BATCH];
    for (int i = 0; i < T6_BATCH; i++) {
      SQLBindParameter(h, 4 * i + 1, SQL_PARAM_INPUT, SQL_C_SLONG, SQL_INTEGER, 0, 0, &id[i], 0, NULL);
      SQLBindParameter(h, 4 * i + 2, SQL_PARAM_INPUT, SQL_C_SLONG, SQL_INTEGER, 0, 0, &a[i], 0, NULL);
      SQLBindParameter(h, 4 * i + 3, SQL_PARAM_INPUT, SQL_C_CHAR, SQL_VARCHAR, 32, 0, bs[i], 32, &bl[i]);
      SQLBindParameter(h, 4 * i + 4, SQL_PARAM_INPUT, SQL_C_DOUBLE, SQL_DOUBLE, 0, 0, &c[i], 0, NULL);
    }
    for (int st = 1; st <= T6_ROWS; st += T6_BATCH) {
      for (int i = 0; i < T6_BATCH; i++) { id[i] = st + i; a[i] = (st + i) * 3; row_b(st + i, bs[i]); bl[i] = SQL_NTS; c[i] = (st + i) * 0.5; }
      OK(SQLExecute(h), SQL_HANDLE_STMT, h, "execute");
    }
    SQLFreeHandle(SQL_HANDLE_STMT, h); free(sql);
  } else if (!strcmp(g_variant, "copy")) {
    b_na("ODBC has no COPY API");
  } else {   /* batch: parameter arrays */
    SQLHSTMT h = stmt(g_dbc);
    OK(SQLPrepare(h, (SQLCHAR *)"INSERT INTO t_bulk (id,a,b,c) VALUES (?,?,?,?)", SQL_NTS), SQL_HANDLE_STMT, h, "prepare");
    static SQLINTEGER id[T6_BATCH], a[T6_BATCH]; static char bs[T6_BATCH][32]; static SQLLEN bl[T6_BATCH]; static double c[T6_BATCH];
    SQLSetStmtAttr(h, SQL_ATTR_PARAM_BIND_TYPE, SQL_PARAM_BIND_BY_COLUMN, 0);
    SQLSetStmtAttr(h, SQL_ATTR_PARAMSET_SIZE, (SQLPOINTER)T6_BATCH, 0);
    SQLBindParameter(h, 1, SQL_PARAM_INPUT, SQL_C_SLONG, SQL_INTEGER, 0, 0, id, 0, NULL);
    SQLBindParameter(h, 2, SQL_PARAM_INPUT, SQL_C_SLONG, SQL_INTEGER, 0, 0, a, 0, NULL);
    SQLBindParameter(h, 3, SQL_PARAM_INPUT, SQL_C_CHAR, SQL_VARCHAR, 32, 0, bs, 32, bl);
    SQLBindParameter(h, 4, SQL_PARAM_INPUT, SQL_C_DOUBLE, SQL_DOUBLE, 0, 0, c, 0, NULL);
    for (int st = 1; st <= T6_ROWS; st += T6_BATCH) {
      for (int i = 0; i < T6_BATCH; i++) { id[i] = st + i; a[i] = (st + i) * 3; row_b(st + i, bs[i]); bl[i] = SQL_NTS; c[i] = (st + i) * 0.5; }
      OK(SQLExecute(h), SQL_HANDLE_STMT, h, "execute");
    }
    SQLFreeHandle(SQL_HANDLE_STMT, h);
  }
  g_ops = T6_ROWS / T6_BATCH; snprintf(ck, 96, "%s", "");
}

int main(int argc, char **argv) {
  for (int i = 1; i < argc; i++) {
    const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : "";
    if (!strcmp(a, "--driver")) g_driver = v, i++;
    else if (!strcmp(a, "--test")) g_test = v, i++;
    else if (!strcmp(a, "--variant")) g_variant = v, i++;
    else if (!strcmp(a, "--config")) g_config = v, i++;
    else if (!strcmp(a, "--server")) g_server = v, i++;
    else if (!strcmp(a, "--warmup")) g_warmup = atoi(v), i++;
    else if (!strcmp(a, "--iters")) g_iters = atoi(v), i++;
    else if (!strcmp(a, "--out")) g_out = v, i++;
    else if (!strcmp(a, "--floor")) b_na("floor measured in the C runner");
    else b_die("unknown arg %s", a);
  }
  g_tuned = !strcmp(g_config, "tuned");
  if (g_tuned && strcmp(g_test, "T3") && strcmp(g_test, "T4")) b_na("tuned (block fetch) applies to large results");
  const char *stack = is_pg() ? "odbc-psqlodbc" : is_maria() ? "odbc-mariadb" : "odbc-mysql";
  SQLAllocHandle(SQL_HANDLE_ENV, SQL_NULL_HANDLE, &g_env);
  SQLSetEnvAttr(g_env, SQL_ATTR_ODBC_VERSION, (SQLPOINTER)SQL_OV_ODBC3, 0);
  SQLSetEnvAttr(g_env, SQL_ATTR_CONNECTION_POOLING, (SQLPOINTER)SQL_CP_OFF, 0);
  int tls = !strcmp(E("DB_TLS", "off"), "verify") ? TLS_VERIFY : !strcmp(E("DB_TLS", "off"), "on") ? TLS_ON : TLS_OFF;
  iter_t *its = calloc(g_iters, sizeof *its); char extra[512] = "";
  if (!strcmp(g_test, "T0")) {
    long long rss0 = b_status_kb("VmRSS:");
    b_perf_open(); b_begin();
    g_dbc = db_connect(tls, 0, 0); exec_direct(g_dbc, "SELECT 1");
    b_end(&its[0]); record_tls(g_dbc); strcpy(its[0].checksum, "1");
    SQLCHAR dn[64] = "", dv[64] = ""; SQLGetInfo(g_dbc, SQL_DRIVER_NAME, dn, sizeof dn, NULL); SQLGetInfo(g_dbc, SQL_DRIVER_VER, dv, sizeof dv, NULL);
    snprintf(g_lib, sizeof g_lib, "%s %s (unixODBC)", dn, dv);
    snprintf(extra, sizeof extra, "\"rss_start_kb\":%lld", rss0);
    b_write(g_out, stack, g_lib, g_test, g_variant, g_config, g_server, g_tls, 1, 0, its, 1, extra);
    return 0;
  }
  if (!strcmp(g_test, "T1") && strstr(g_variant, "resume")) b_na("ODBC exposes no TLS session resumption");
  g_dbc = db_connect(tls, 0, 0);
  { SQLCHAR dn[64] = "", dv[64] = ""; SQLGetInfo(g_dbc, SQL_DRIVER_NAME, dn, sizeof dn, NULL); SQLGetInfo(g_dbc, SQL_DRIVER_VER, dv, sizeof dv, NULL);
    snprintf(g_lib, sizeof g_lib, "%s %s (unixODBC)", dn, dv); }
  record_tls(g_dbc);
  if (!strcmp(g_test, "T1")) { SQLHDBC d2 = db_connect(t1_tls(), !strcmp(g_variant, "socket"), 0); record_tls(d2); db_close(d2); }
  if (!strcmp(g_test, "T3") && strstr(g_variant, "streamed")) g_streamdbc = db_connect(tls, 0, 1);
  if (!strcmp(g_test, "T2")) {
    char path[512]; snprintf(path, sizeof path, "%s/ids_200k.txt", E("DATA_DIR", "/root/bench/data"));
    FILE *f = fopen(path, "r"); if (!f) b_die("open %s", path);
    g_ids = malloc(200000 * sizeof(int)); while (g_nids < 200000 && fscanf(f, "%d", &g_ids[g_nids]) == 1) g_nids++;
    fclose(f);
  }
  void (*fn)(char *) = !strcmp(g_test, "T1") ? t1 : !strcmp(g_test, "T2") ? t2 : !strcmp(g_test, "T3") ? t3 :
      !strcmp(g_test, "T4") ? t4 : !strcmp(g_test, "T5") ? t5 : !strcmp(g_test, "T6") ? t6 : NULL;
  if (!fn) b_die("unknown test %s", g_test);
  long long rss_base = b_status_kb("VmRSS:");
  snprintf(extra, sizeof extra, "\"rss_baseline_kb\":%lld", rss_base);
  b_perf_open(); iter_t scratch;
  for (int i = 0; i < g_warmup + g_iters; i++) {
    iter_t *it = i < g_warmup ? &scratch : &its[i - g_warmup];
    if (!strcmp(g_test, "T6")) exec_direct(g_dbc, "TRUNCATE TABLE t_bulk");
    if (i < g_warmup) { char ck[96]; fn(ck); continue; }
    b_begin(); fn(it->checksum); b_end(it);
    if (!strcmp(g_test, "T6")) {
      SQLHSTMT h = stmt(g_dbc); char c1[32], c2[32], c3[32]; SQLLEN l;
      OK(SQLExecDirect(h, (SQLCHAR *)"SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk", SQL_NTS), SQL_HANDLE_STMT, h, "verify");
      SQLFetch(h); SQLGetData(h, 1, SQL_C_CHAR, c1, 32, &l); SQLGetData(h, 2, SQL_C_CHAR, c2, 32, &l); SQLGetData(h, 3, SQL_C_CHAR, c3, 32, &l);
      snprintf(it->checksum, sizeof it->checksum, "%s:%s:%s", c1, c2, c3); SQLFreeHandle(SQL_HANDLE_STMT, h);
    }
  }
  b_write(g_out, stack, g_lib, g_test, g_variant, g_config, g_server, g_tls, g_ops, g_warmup, its, g_iters, extra);
  db_close(g_dbc);
  return 0;
}
