package bench.r2;

// R2DBC runner (Tier 3): r2dbc-mysql (asyncer) and r2dbc-mariadb, on Project Reactor / Netty.
// Same CLI/env contract and harness as bench.Runner; each test is a reactive pipeline that is blocked on once per
// iteration (the measured unit is the same as for JDBC). Process CPU includes the drivers' Netty event-loop threads.
//
// Variants: T2 literal = SQL text per query; param = bound parameter (client-side by default in both drivers);
// prepared = server-side prepared statements (driver option). T3/T4 text = plain statement, binary = server-side
// prepared; buffered = rows collected into a list first, streamed = rows consumed as they arrive. T6 batch =
// Statement.add() (R2DBC's batch API), multiparam = one statement with 4,000 bound values.

import static bench.Runner.*;

import io.r2dbc.spi.*;
import java.nio.ByteBuffer;
import java.nio.file.*;
import java.time.Duration;
import java.util.*;
import java.util.function.Function;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

public class R2 {
    static String drvName = "mysql";
    static boolean maria;
    static ConnectionFactory factory(String tls, boolean sock, boolean serverPrep) {
        String host = env("DB_HOST", "127.0.0.1"); int port = Integer.parseInt(env("DB_PORT", "3306"));
        if (!maria) {
            var b = io.asyncer.r2dbc.mysql.MySqlConnectionConfiguration.builder()
                .user(env("DB_USER", "bench")).password(env("DB_PASS", "bench")).database(env("DB_NAME", "bench"));
            b = sock ? b.unixSocket(env("DB_SOCKET", "")) : b.host(host).port(port);
            b = b.sslMode(switch (tls) { case "off" -> io.asyncer.r2dbc.mysql.constant.SslMode.DISABLED;
                case "on" -> io.asyncer.r2dbc.mysql.constant.SslMode.REQUIRED; default -> io.asyncer.r2dbc.mysql.constant.SslMode.VERIFY_IDENTITY; });
            if (tls.equals("verify")) b = b.sslCa(env("DB_CA", ""));
            if (serverPrep) b = b.useServerPrepareStatement(sql -> true);   // every statement through the binary protocol
            return io.asyncer.r2dbc.mysql.MySqlConnectionFactory.from(b.build());
        }
        var b = org.mariadb.r2dbc.MariadbConnectionConfiguration.builder()
            .username(env("DB_USER", "bench")).password(env("DB_PASS", "bench")).database(env("DB_NAME", "bench"));
        b = sock ? b.socket(env("DB_SOCKET", "")) : b.host(host).port(port);
        b = b.sslMode(switch (tls) { case "off" -> org.mariadb.r2dbc.SslMode.DISABLE; case "on" -> org.mariadb.r2dbc.SslMode.TRUST;
            default -> org.mariadb.r2dbc.SslMode.VERIFY_FULL; });
        if (tls.equals("verify")) b = b.serverSslCert(env("DB_CA", ""));
        if (serverPrep) b = b.useServerPrepStmts(true);
        // Percona's caching_sha2_password over plain TCP: r2dbc-mariadb always asks for the RSA key (no fast-auth path),
        // and refuses to fetch it unless allowed; needed to connect at all (MariaDB Connector/J connects without it)
        b = b.allowPublicKeyRetrieval(true);
        return new org.mariadb.r2dbc.MariadbConnectionFactory(b.build());
    }
    static Connection open(ConnectionFactory f) { return Mono.from(f.create()).block(); }
    static void close(Connection c) { Mono.from(c.close()).block(); }
    static <T> Flux<T> query(Connection c, String sql, BiFunctionRow<T> map, Object... binds) {
        Statement s = c.createStatement(sql);
        for (int i = 0; i < binds.length; i++) s.bind(i, binds[i]);
        return Flux.from(s.execute()).concatMap(r -> r.map((row, md) -> map.apply(row, md)));
    }
    interface BiFunctionRow<T> { T apply(Row r, RowMetadata m); }
    static void exec(Connection c, String sql) { Flux.from(c.createStatement(sql).execute()).concatMap(Result::getRowsUpdated).blockLast(); }
    static String cipher(Connection c) {
        String v = query(c, "SHOW SESSION STATUS LIKE 'Ssl_cipher'", (r, m) -> r.get(1, String.class)).blockFirst();
        return v == null || v.isEmpty() ? "none" : v;
    }

    // ------------------------------------------------------------ tests
    static Connection C; static ConnectionFactory F; static int[] IDS;
    static String t1mode() { return variant.startsWith("tls-verify") ? "verify" : variant.startsWith("tls") ? "on" : "off"; }
    static String t1() {
        ConnectionFactory f = factory(t1mode(), variant.equals("socket"), false);
        int n = t1mode().equals("off") ? 5000 : 2000;
        for (int i = 0; i < n; i++) close(open(f));
        ops = n; return Integer.toString(n);
    }
    static String t2() {
        long s = 0;
        if (variant.equals("literal")) for (int id : IDS) s += query(C, "SELECT v FROM t_int WHERE id = " + id, (r, m) -> r.get(0, Long.class)).blockFirst();
        else for (int id : IDS) s += query(C, "SELECT v FROM t_int WHERE id = ?", (r, m) -> r.get(0, Long.class), id).blockFirst();
        ops = IDS.length; return Long.toString(s);
    }
    static String t3() {
        Flux<Long> f = query(C, "SELECT v FROM t_int", (r, m) -> r.get(0, Long.class));
        long s = 0;
        if (variant.contains("streamed")) s = f.reduce(0L, Long::sum).block();
        else for (long v : f.collectList().block()) s += v;
        ops = 1_000_000; return Long.toString(s);
    }
    static long[] touchRow(Row r, RowMetadata m) {   // {nn, isum, slen} for columns after id (same rule as JDBC)
        long nn = 0, isum = 0, slen = 0; int n = m.getColumnMetadatas().size();
        for (int i = 1; i < n; i++) {
            Object v = r.get(i);
            if (v == null) continue;
            nn++;
            if (v instanceof Long || v instanceof Integer || v instanceof Short || v instanceof Byte) isum += ((Number) v).longValue();
            else if (v instanceof String sv) slen += sv.length();
        }
        return new long[]{nn, isum, slen};
    }
    static String t4() {
        List<long[]> rows = query(C, variant.startsWith("int") ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix", R2::touchRow).collectList().block();
        long t = 0; for (long[] x : rows) t += x[0] + x[1] + x[2];
        ops = rows.size() * 100L; return Long.toString(t);
    }
    static long touchBytes(ByteBuffer b) { int n = b.remaining(), p = b.position(); long c = n; for (int i = 0; i < n; i += 64) c += b.get(p + i) & 0xff; return c; }
    static String t5() {
        String[] p = t5parts(); boolean bin = p[1].equals("doc_bin");
        long ck = 0, bytes = 0;
        for (int rep = 0; rep < 20; rep++) {
            ck = 0;
            List<long[]> l = query(C, p[0], (r, m) -> {
                if (bin) { ByteBuffer b = r.get(0, ByteBuffer.class); return new long[]{touchBytes(b), b.remaining()}; }
                String s = r.get(0, String.class); return new long[]{touch(s), s.length()};
            }).collectList().block();
            for (long[] x : l) { ck += x[0]; bytes += x[1]; }
        }
        ops = bytes / 1024; return Long.toString(ck);
    }
    static String t6() {
        if (variant.equals("sqltext")) {
            for (int st = 1; st <= 1_000_000; st += 1000) {
                StringBuilder sb = new StringBuilder(64 * 1024).append("INSERT INTO t_bulk (id,a,b,c) VALUES ");
                for (int i = st; i < st + 1000; i++) sb.append(i > st ? "," : "").append('(').append(i).append(',').append(i * 3).append(",'").append(esc(rowB(i))).append("',").append(i * 0.5).append(')');
                exec(C, sb.toString());
            }
        } else if (variant.equals("multiparam")) {
            String sql = "INSERT INTO t_bulk (id,a,b,c) VALUES " + String.join(",", Collections.nCopies(1000, "(?,?,?,?)"));
            for (int st = 1; st <= 1_000_000; st += 1000) {
                Statement s = C.createStatement(sql); int k = 0;
                for (int i = st; i < st + 1000; i++) { s.bind(k++, i); s.bind(k++, i * 3); s.bind(k++, rowB(i)); s.bind(k++, i * 0.5); }
                Flux.from(s.execute()).concatMap(Result::getRowsUpdated).blockLast();
            }
        } else {   // batch: Statement.add()
            for (int st = 1; st <= 1_000_000; st += 1000) {
                Statement s = C.createStatement("INSERT INTO t_bulk (id,a,b,c) VALUES (?,?,?,?)");
                for (int i = st; i < st + 1000; i++) {
                    s.bind(0, i).bind(1, i * 3).bind(2, rowB(i)).bind(3, i * 0.5);
                    if (i < st + 999) s.add();
                }
                Flux.from(s.execute()).concatMap(Result::getRowsUpdated).blockLast();
            }
        }
        ops = 1000; return "";
    }
    static String step() {
        return switch (test) { case "T1" -> t1(); case "T2" -> t2(); case "T3" -> t3(); case "T4" -> t4(); case "T5" -> t5(); case "T6" -> t6();
            default -> throw new IllegalArgumentException(test); };
    }

    public static void main(String[] a) throws Exception {
        long rssStart = statusKb("VmRSS:");
        for (int i = 0; i < a.length; i++) {
            switch (a[i]) {
                case "--r2dbc" -> drvName = a[++i];
                case "--test" -> test = a[++i]; case "--variant" -> variant = a[++i]; case "--config" -> config = a[++i];
                case "--server" -> server = a[++i]; case "--warmup" -> warmup = Integer.parseInt(a[++i]);
                case "--iters" -> iters = Integer.parseInt(a[++i]); case "--out" -> out = a[++i];
                case "--floor" -> { System.err.println("n/a: floor measured in the JDBC runner"); System.exit(3); }
                default -> throw new IllegalArgumentException(a[i]);
            }
        }
        try { run(rssStart); System.exit(0); }
        catch (NA e) { System.err.println("n/a: " + e.getMessage()); System.exit(3); }
    }

    static void run(long rssStart) throws Exception {
        maria = drvName.equals("mariadb");
        if (!config.equals("default")) throw new NA("R2DBC driver options are covered by the explicit variants");
        if (test.equals("T1") && variant.contains("resume")) throw new NA("R2DBC drivers expose no TLS session resumption control");
        if (!maria && env("DB_USER", "").equals("bench_ed")) throw new NA("r2dbc-mysql has no ed25519 authentication");
        if (maria && server.equals("ps") && test.equals("T1") && variant.equals("socket"))
            throw new NA("r2dbc-mariadb 1.3.0 is refused over the Unix socket for a caching_sha2_password user (Access denied; TCP works)");
        String stack = maria ? "java-r2dbc-mariadb" : "java-r2dbc-mysql";
        Package pk = (maria ? org.mariadb.r2dbc.MariadbConnectionFactory.class : io.asyncer.r2dbc.mysql.MySqlConnectionFactory.class).getPackage();
        String lib = (maria ? "r2dbc-mariadb " : "r2dbc-mysql ") + pk.getImplementationVersion() + " (Reactor " + reactor.core.publisher.Flux.class.getPackage().getImplementationVersion() + ", Java " + Runtime.version() + ")";
        String tls = env("DB_TLS", "off");
        boolean serverPrep = variant.equals("prepared") || variant.startsWith("binary") || variant.endsWith("binary");
        StringBuilder meta = new StringBuilder(String.format("{\"stack\":\"%s\",\"lib\":\"%s\",\"test\":\"%s\",\"variant\":\"%s\",\"config\":\"%s\",\"server\":\"%s\"",
            stack, lib, test, variant, config, server));
        List<String> recs = new ArrayList<>();
        F = factory(tls, false, serverPrep);
        if (test.equals("T0")) {
            perfOpen(); begin();
            C = open(F); exec(C, "SELECT 1");
            recs.add(end("1"));
            meta.append(String.format(",\"tls\":\"%s\",\"ops_per_iter\":1,\"warmup\":0,\"rss_start_kb\":%d", cipher(C), rssStart));
            write(meta, recs); return;
        }
        String tlsName = null;
        if (test.equals("T1")) { Connection c2 = open(factory(t1mode(), variant.equals("socket"), false)); tlsName = cipher(c2); close(c2); }
        C = open(F);
        if (tlsName == null) tlsName = cipher(C);
        if (test.equals("T2")) IDS = Files.readAllLines(Path.of(env("DATA_DIR", "/root/bench/data"), "ids_200k.txt")).stream().mapToInt(Integer::parseInt).toArray();
        long rssBase = statusKb("VmRSS:");
        perfOpen();
        boolean stable = true;
        if (System.getenv("ADAPTIVE_WARMUP") != null) {   // same rule as bench.Runner
            List<Long> w = new ArrayList<>(); long t0 = System.nanoTime();
            int cap = Integer.parseInt(env("WARMUP_CAP", "40")); long capNs = Long.parseLong(env("WARMUP_CAP_S", "120")) * 1_000_000_000L;
            while (true) {
                if (test.equals("T6")) exec(C, "TRUNCATE TABLE t_bulk");
                long t = cpuNs(); step(); w.add(cpuNs() - t);
                int n = w.size();
                if (n >= Math.max(3, warmup)) {
                    List<Long> l3 = new ArrayList<>(w.subList(n - 3, n)); Collections.sort(l3);
                    if ((l3.get(2) - l3.get(0)) <= 0.05 * l3.get(1)) break;
                }
                if (n >= cap || System.nanoTime() - t0 > capNs) { stable = false; break; }
            }
            warmup = w.size(); adaptive = true; warmStable = stable;
        }
        for (int i = adaptive ? warmup : 0; i < warmup + iters; i++) {
            if (test.equals("T6")) exec(C, "TRUNCATE TABLE t_bulk");
            if (i < warmup) { step(); continue; }
            begin(); String ck = step(); String rec = end(ck);
            if (test.equals("T6")) {
                String v = query(C, "SELECT COUNT(*), CAST(SUM(a) AS SIGNED), CAST(SUM(CHAR_LENGTH(b)) AS SIGNED) FROM t_bulk",
                    (r, m) -> r.get(0, Long.class) + ":" + r.get(1, Long.class) + ":" + r.get(2, Long.class)).blockFirst();
                rec = rec.replace("\"checksum\":\"\"", "\"checksum\":\"" + v + "\"");
            }
            recs.add(rec);
        }
        meta.append(String.format(",\"tls\":\"%s\",\"ops_per_iter\":%d,\"warmup\":%d,\"rss_baseline_kb\":%d,\"warmup_adaptive\":%b,\"warmup_stable\":%b", tlsName, ops, warmup, rssBase, adaptive, warmStable));
        write(meta, recs);
        close(C);
    }
}
