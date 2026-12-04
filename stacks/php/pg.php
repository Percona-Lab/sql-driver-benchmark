<?php
// PHP runner for PostgreSQL (SPEC-PG.md): the pgsql extension and PDO_pgsql, both on libpq. Same CLI, harness and
// touch rules as runner.php. default config: associative rows (pg_fetch_assoc) / PDO::FETCH_BOTH; tuned: numeric
// arrays (pg_fetch_row / PDO::FETCH_NUM).
// Variants: T2 param = pg_query_params (unnamed statement) / PDO prepare() once (PDO_pgsql prepares on the server by
// default, so its "prepared" variant is the same: n/a); prepared = pg_prepare + pg_execute. T3 streamed = chunked
// rows (pgsql: pg_set_chunked_rows_size, 1,000 rows) / lazy fetching (PDO::ATTR_PREFETCH = 0, single-row mode).
// Both read text results (binary: n/a). T5 bytea: pgsql returns the hex text (decoded with pg_unescape_bytea);
// PDO_pgsql returns a stream (read with stream_get_contents). T6 copy = pg_copy_from / Pdo\Pgsql::copyFromArray;
// no batch API (n/a).
error_reporting(E_ALL & ~E_DEPRECATED);
$rssStart = statusKb("VmRSS:");
$A = ["driver" => "pgsql", "test" => "T0", "variant" => "", "config" => "default", "server" => "pg18", "out" => null,
      "warmup" => 2, "iters" => 5, "floor" => false];
for ($i = 1; $i < $argc; $i++) {
    $k = substr($argv[$i], 2);
    if ($k === "floor") $A["floor"] = true; else $A[$k] = $argv[++$i];
}
$V = $A["variant"]; $TUNED = $A["config"] === "tuned";
class NA extends Exception {}
function E($k, $d = null) { $v = getenv($k); return $v === false || $v === "" ? $d : $v; }

// ------------------------------------------------------------------ harness (as runner.php)
function statusKb($key) {
    foreach (file("/proc/self/status") as $l) if (str_starts_with($l, $key)) return (int)preg_split('/\s+/', $l)[1];
    return -1;
}
function srvTicks() {   // PostgreSQL: service cgroup (one backend per connection)
    $cg = getenv("SRV_CPU_FILE"); if (!$cg) return -1;
    $s = @file_get_contents($cg); if ($s === false) return -1;
    return intdiv((int)preg_split('/\s+/', $s)[1], 10000);
}
$CTL = $ACK = null;
function perfOpen() { global $CTL, $ACK; if (getenv("PERF_CTL") && getenv("PERF_ACK")) { $CTL = fopen(getenv("PERF_CTL"), "w"); $ACK = fopen(getenv("PERF_ACK"), "r"); } }
function perf($cmd) { global $CTL, $ACK; if (!$CTL) return; fwrite($CTL, $cmd); fflush($CTL); fgets($ACK); }
function cpuNs() { $r = getrusage(); return ($r["ru_utime.tv_sec"] + $r["ru_stime.tv_sec"]) * 1000000000 + ($r["ru_utime.tv_usec"] + $r["ru_stime.tv_usec"]) * 1000; }
class Meter {
    function begin() { file_put_contents("/proc/self/clear_refs", "5"); $this->rss = statusKb("VmRSS:"); $this->gc = gc_status()["runs"]; $this->srv = srvTicks(); perf("enable\n"); $this->wall = hrtime(true); $this->cpu = cpuNs(); }
    function end($ck) {
        $cpu = cpuNs(); $wall = hrtime(true); perf("disable\n"); $s = srvTicks();
        return ["cpu_ns" => $cpu - $this->cpu, "wall_ns" => $wall - $this->wall, "srv_ticks" => ($s >= 0 && $this->srv >= 0) ? $s - $this->srv : -1,
                "rss_start_kb" => $this->rss, "rss_peak_kb" => statusKb("VmHWM:"), "rss_end_kb" => statusKb("VmRSS:"), "checksum" => (string)$ck,
                "gc_count" => gc_status()["runs"] - $this->gc, "php_mem_peak" => memory_get_peak_usage()];
    }
}

function conninfo($tls, $sock) {
    $mode = ["off" => "disable", "on" => "require", "direct" => "require", "verify" => "verify-full"][$tls];
    $s = "host=" . ($sock ? E("DB_SOCKET", "/var/run/postgresql") : E("DB_HOST", "127.0.0.1")) . " port=" . E("DB_PORT", "5432")
       . " user=" . E("DB_USER", "bench") . " dbname=" . E("DB_NAME", "bench") . " sslmode=$mode";
    if (E("DB_PASS")) $s .= " password=" . E("DB_PASS");
    if ($tls === "verify") $s .= " sslrootcert=" . E("DB_CA");
    if ($tls === "direct") $s .= " sslnegotiation=direct";
    return $s;
}
const CIPHER_SQL = "SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')";
const INT_OID = [20, 21, 23]; const STR_OID = [1043, 25, 1042];
const PDO_INT = ["int2", "int4", "int8"]; const PDO_STR = ["varchar", "text", "bpchar"];

class Pgsql_ {
    public $name = "php-pgsql";
    function lib() { return "pgsql ext / libpq " . PGSQL_LIBPQ_VERSION . " (PHP " . PHP_VERSION . ")"; }
    function connect($tls = "off", $sock = false) {
        $c = pg_connect(conninfo($tls, $sock), PGSQL_CONNECT_FORCE_NEW);
        if (!$c) throw new Exception("connect failed");
        return $c;
    }
    function close($c) { pg_close($c); }
    function exec($c, $sql) { pg_free_result(pg_query($c, $sql)); }
    function run($c, $sql, $streamed = false, $binary = false) {   // [handle, kind, column types, column names]
        global $TUNED;
        if ($binary) throw new NA("the pgsql extension reads results in text format only");
        if ($streamed) {
            pg_send_query($c, $sql); pg_set_chunked_rows_size($c, 1000);
            return [$c, $TUNED ? "pg_chunk_row" : "pg_chunk_assoc", [], []];
        }
        $r = pg_query($c, $sql); $n = pg_num_fields($r); $t = $nm = [];
        for ($i = 0; $i < $n; $i++) { $t[] = pg_field_type_oid($r, $i); $nm[] = pg_field_name($r, $i); }
        return [$r, $TUNED ? "pg_row" : "pg_assoc", $t, $nm];
    }
    function done($c, $h, $kind) { if (!str_starts_with($kind, "pg_chunk")) pg_free_result($h); }
    function intType($t) { return in_array($t, INT_OID, true); }
    function strType($t) { return in_array($t, STR_OID, true); }
    function lookup($c, $variant, $ids) {
        $s = 0;
        if ($variant === "literal") { foreach ($ids as $id) $s += (int)pg_fetch_row(pg_query($c, "SELECT v FROM t_int WHERE id = $id"))[0]; }
        elseif ($variant === "param") { foreach ($ids as $id) $s += (int)pg_fetch_row(pg_query_params($c, 'SELECT v FROM t_int WHERE id = $1', [$id]))[0]; }
        else {
            pg_prepare($c, "s2", 'SELECT v FROM t_int WHERE id = $1');
            foreach ($ids as $id) $s += (int)pg_fetch_row(pg_execute($c, "s2", [$id]))[0];
            pg_query($c, "DEALLOCATE s2");
        }
        return $s;
    }
    function docs($c, $sql, $bin) {   // T5: values as PHP strings (bytea hex text decoded, as an application must)
        $r = pg_query($c, $sql); $out = [];
        if ($bin) { while ($x = pg_fetch_row($r)) $out[] = pg_unescape_bytea($x[0]); }
        else { while ($x = pg_fetch_row($r)) $out[] = $x[0]; }
        pg_free_result($r); return $out;
    }
    function escape($c, $s) { return pg_escape_literal($c, $s); }
    function multiparam($c, $sql, $paramsFn) { for ($start = 1; $start <= 1000000; $start += 1000) pg_free_result(pg_query_params($c, $sql, $paramsFn($start))); }
    function copy($c, $rows) { if (!pg_copy_from($c, "t_bulk (id,a,b,c)", $rows)) throw new Exception(pg_last_error($c)); }
    function cipher($c) { return pg_fetch_row(pg_query($c, CIPHER_SQL))[0]; }
    function rows($c, $sql) { return pg_fetch_all(pg_query($c, $sql), PGSQL_NUM); }
}

class PdoPg_ {
    public $name = "php-pdo-pgsql";
    function lib() { return "PDO_pgsql " . (new ReflectionExtension("pdo_pgsql"))->getVersion() . " / libpq (PHP " . PHP_VERSION . ")"; }
    function connect($tls = "off", $sock = false) {
        global $TUNED;
        $o = [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION];
        if ($TUNED) $o[PDO::ATTR_DEFAULT_FETCH_MODE] = PDO::FETCH_NUM;
        return new Pdo\Pgsql("pgsql:" . str_replace(" ", ";", conninfo($tls, $sock)), null, null, $o);   // PHP 8.4+ driver subclass
    }
    function close($c) { $c = null; }
    function exec($c, $sql) { $c->exec($sql); }
    function run($c, $sql, $streamed = false, $binary = false) {
        if ($binary) throw new NA("PDO_pgsql reads results in text format only");
        $st = $streamed ? $c->prepare($sql, [PDO::ATTR_PREFETCH => 0]) : $c->prepare($sql);
        $st->execute();
        $types = [];   // column metadata fails in lazy (single-row) mode, and T3 does not need it
        if (!$streamed) for ($i = 0; $i < $st->columnCount(); $i++) $types[] = $st->getColumnMeta($i)["native_type"] ?? "";
        return [$st, "pdo", $types, []];
    }
    function done($c, $h, $kind) { $h->closeCursor(); }
    function intType($t) { return in_array($t, PDO_INT, true); }
    function strType($t) { return in_array($t, PDO_STR, true); }
    function lookup($c, $variant, $ids) {
        $s = 0;
        if ($variant === "literal") { foreach ($ids as $id) $s += (int)$c->query("SELECT v FROM t_int WHERE id = $id")->fetch()[0]; }
        elseif ($variant === "param") {
            $st = $c->prepare("SELECT v FROM t_int WHERE id = ?");
            foreach ($ids as $id) { $st->execute([$id]); $s += (int)$st->fetch()[0]; $st->closeCursor(); }
        } else throw new NA("PDO_pgsql prepares statements on the server by default (see param)");
        return $s;
    }
    function docs($c, $sql, $bin) {
        $st = $c->query($sql); $out = [];
        if ($bin) { while ($x = $st->fetch(PDO::FETCH_NUM)) $out[] = stream_get_contents($x[0]); }
        else { while ($x = $st->fetch(PDO::FETCH_NUM)) $out[] = $x[0]; }
        return $out;
    }
    function escape($c, $s) { return $c->quote($s); }
    function multiparam($c, $sql, $paramsFn) {
        $st = $c->prepare(preg_replace('/\$\d+/', '?', $sql));   // PDO placeholders
        for ($start = 1; $start <= 1000000; $start += 1000) $st->execute($paramsFn($start));
    }
    function copy($c, $rows) { $c->copyFromArray("t_bulk", $rows, "\t", "\\\\N", "id,a,b,c"); }
    function cipher($c) { return $c->query(CIPHER_SQL)->fetch(PDO::FETCH_NUM)[0]; }
    function rows($c, $sql) { return $c->query($sql)->fetchAll(PDO::FETCH_NUM); }
}

$D = $A["driver"] === "pdo" ? new PdoPg_() : new Pgsql_();
$ops = 0;

function t1mode() { global $V; return str_starts_with($V, "tls-verify") ? "verify" : ($V === "tls-direct" ? "direct" : (str_starts_with($V, "tls") ? "on" : "off")); }
function t1($c) { global $D, $V, $ops; $tls = t1mode(); $n = ($tls === "off" && E("DB_USER") === "bench_trust") ? 5000 : 2000;
    for ($i = 0; $i < $n; $i++) $D->close($D->connect($tls, $V === "socket")); $ops = $n; return $n; }
function t2($c) { global $D, $V, $ops, $IDS; $ops = count($IDS); return $D->lookup($c, $V, $IDS); }
function t3($c) {
    global $D, $V, $ops;
    [$h, $k] = $D->run($c, "SELECT v FROM t_int", str_contains($V, "streamed"), str_starts_with($V, "binary"));
    $s = 0;
    if ($k === "pdo") { while ($x = $h->fetch()) $s += (int)$x[0]; }
    elseif ($k === "pg_row") { while ($x = pg_fetch_row($h)) $s += (int)$x[0]; }
    elseif ($k === "pg_assoc") { while ($x = pg_fetch_assoc($h)) $s += (int)$x["v"]; }
    else { while ($r = pg_get_result($h)) {   // chunks of up to 1,000 rows, then the final empty result
        if ($k === "pg_chunk_row") { while ($x = pg_fetch_row($r)) $s += (int)$x[0]; } else { while ($x = pg_fetch_assoc($r)) $s += (int)$x["v"]; }
        pg_free_result($r); } }
    $D->done($c, $h, $k); $ops = 1000000; return $s;
}
function t4($c) {
    global $D, $V, $ops;
    [$h, $k, $types, $names] = $D->run($c, str_starts_with($V, "int") ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix", false, str_ends_with($V, "binary"));
    $n = count($types); $isInt = []; $isStr = [];
    for ($i = 0; $i < $n; $i++) { $isInt[$i] = $D->intType($types[$i]); $isStr[$i] = $D->strType($types[$i]); }
    $nn = $isum = $slen = $cnt = 0;
    if ($k === "pg_assoc") {
        while ($x = pg_fetch_assoc($h)) {
            $cnt++;
            for ($i = 1; $i < $n; $i++) {
                $v = $x[$names[$i]]; if ($v === null) continue; $nn++;
                if ($isInt[$i]) $isum += (int)$v; elseif ($isStr[$i]) $slen += strlen($v);
            }
        }
    } else {
        while ($x = ($k === "pdo" ? $h->fetch() : pg_fetch_row($h))) {
            $cnt++;
            for ($i = 1; $i < $n; $i++) {
                $v = $x[$i]; if ($v === null) continue; $nn++;
                if ($isInt[$i]) $isum += (int)$v; elseif ($isStr[$i]) $slen += strlen($v);
            }
        }
    }
    $D->done($c, $h, $k); $ops = $cnt * 100; return $nn + $isum + $slen;
}
function touch_($v) { $n = strlen($v); $c = $n; for ($i = 0; $i < $n; $i += 64) $c += ord($v[$i]); return $c; }
function t5sql() { global $V; [$cls, $col] = explode("-", $V, 2); $parse = str_ends_with($col, "-parse");
    $col = preg_replace('/-parse$/', "", $col); return ["SELECT $col FROM t_blob WHERE size_class = '$cls' ORDER BY id", $parse, $col === "doc_bin"]; }
function t5($c) {
    global $D, $ops; [$sql, $parse, $bin] = t5sql(); $ck = $bytes = 0;
    for ($rep = 0; $rep < 20; $rep++) {
        $ck = 0;
        foreach ($D->docs($c, $sql, $bin) as $v) { $ck += touch_($v); $bytes += strlen($v); if ($parse) json_decode($v); }
    }
    $ops = intdiv($bytes, 1024); return $ck;
}
function rowB($i) { return ($i % 10 === 0 ? "o'k-" : "name-") . $i; }
function t6($c) {
    global $D, $V, $ops;
    if ($V === "sqltext") {
        for ($start = 1; $start <= 1000000; $start += 1000) {
            $p = [];
            for ($i = $start; $i < $start + 1000; $i++) $p[] = "($i," . ($i * 3) . "," . $D->escape($c, rowB($i)) . "," . ($i * 0.5) . ")";
            $D->exec($c, "INSERT INTO t_bulk (id,a,b,c) VALUES " . implode(",", $p));
        }
    } elseif ($V === "multiparam") {
        $ph = []; for ($k = 0; $k < 1000; $k++) $ph[] = '($' . (4 * $k + 1) . ',$' . (4 * $k + 2) . ',$' . (4 * $k + 3) . ',$' . (4 * $k + 4) . ')';
        $D->multiparam($c, "INSERT INTO t_bulk (id,a,b,c) VALUES " . implode(",", $ph),
            function ($start) { $p = []; for ($i = $start; $i < $start + 1000; $i++) array_push($p, $i, $i * 3, rowB($i), $i * 0.5); return $p; });
    } elseif ($V === "copy") {
        for ($start = 1; $start <= 1000000; $start += 1000) {
            $rows = []; for ($i = $start; $i < $start + 1000; $i++) $rows[] = "$i\t" . ($i * 3) . "\t" . rowB($i) . "\t" . ($i * 0.5);
            $D->copy($c, $rows);
        }
    } else throw new NA("no batch API in PHP's PostgreSQL drivers");
    $ops = 1000; return "";
}

function main() {
    global $A, $D, $V, $IDS, $ops, $rssStart;
    $meta = ["stack" => $D->name, "lib" => $D->lib(), "test" => $A["test"], "variant" => $V, "config" => $A["config"], "server" => $A["server"]];
    $write = function ($iters) use (&$meta, $A) { $s = json_encode($meta + ["iters" => $iters]); if ($A["out"]) file_put_contents($A["out"], $s); else echo $s, "\n"; };
    if ($A["floor"]) throw new NA("floor measured in runner.php (same language loop)");
    $tlsEnv = E("DB_TLS", "off") === "on" ? "on" : "off";
    if ($A["test"] === "T0") {
        perfOpen(); $m = new Meter(); $m->begin(); $c = $D->connect($tlsEnv); $D->rows($c, "SELECT 1");
        $r = $m->end(1); $meta += ["tls" => $D->cipher($c), "ops_per_iter" => 1, "warmup" => 0, "rss_start_kb" => $rssStart]; $write([$r]); return;
    }
    $c = null;
    if ($A["test"] === "T1") { $c2 = $D->connect(t1mode(), $V === "socket"); $meta["tls"] = $D->cipher($c2); $D->close($c2); }
    else { $c = $D->connect($tlsEnv); $meta["tls"] = $D->cipher($c); }
    if ($A["test"] === "T2") $IDS = array_map("intval", file(E("DATA_DIR", "/root/bench/data") . "/ids_200k.txt", FILE_IGNORE_NEW_LINES));
    $meta["rss_baseline_kb"] = statusKb("VmRSS:");
    $fn = ["T1" => "t1", "T2" => "t2", "T3" => "t3", "T4" => "t4", "T5" => "t5", "T6" => "t6"][$A["test"]];
    perfOpen(); $iters = [];
    for ($i = 0; $i < $A["warmup"] + $A["iters"]; $i++) {
        if ($A["test"] === "T6") $D->exec($c, "TRUNCATE TABLE t_bulk");
        if ($i < $A["warmup"]) { $fn($c); continue; }
        $m = new Meter(); $m->begin(); $ck = $fn($c); $r = $m->end($ck);
        if ($A["test"] === "T6") $r["checksum"] = implode(":", array_map(fn($v) => (string)(int)$v, $D->rows($c, "SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk")[0]));
        $iters[] = $r;
    }
    $meta += ["ops_per_iter" => $ops, "warmup" => (int)$A["warmup"]]; $write($iters);
}
try { main(); }
catch (NA $e) { fwrite(STDERR, "n/a: " . $e->getMessage() . "\n"); exit(3); }
catch (Throwable $e) { fwrite(STDERR, get_class($e) . ": " . $e->getMessage() . "\n"); exit(1); }
