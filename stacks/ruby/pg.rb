# Ruby runner for PostgreSQL (SPEC-PG.md): the pg gem (libpq), built from source against the measured libpq.
# default config: hashes of strings (the gem's default: no type casting); tuned: arrays (each_row / values).
# Variants: T2 literal = exec, param = exec_params (unnamed statement), prepared = prepare + exec_prepared.
# T3 streamed = single-row mode (stream_each); binary = exec_params with binary results decoded by
# PG::BasicTypeMapForResults. T5 bytea: hex text decoded with PG::Connection.unescape_bytea.
# T6 batch = pipeline mode (1,000 single-row INSERTs per pipeline sync); copy = copy_data + put_copy_data.
require_relative "harness"
require "pg"

class PgAd
  def name = "rb-pg"
  def lib = "pg #{PG::VERSION} / libpq #{PG.library_version / 10000}.#{PG.library_version % 100} (ruby #{RUBY_VERSION})"
  def connect(tls = "off", sock = false)
    o = { user: env("DB_USER", "bench"), dbname: env("DB_NAME", "bench"), port: env("DB_PORT", "5432").to_i,
          host: sock ? env("DB_SOCKET", "/var/run/postgresql") : env("DB_HOST", "127.0.0.1"),
          sslmode: { "off" => "disable", "on" => "require", "direct" => "require", "verify" => "verify-full" }[tls] }
    o[:password] = ENV["DB_PASS"] unless ENV["DB_PASS"].to_s.empty?
    o[:sslrootcert] = env("DB_CA") if tls == "verify"
    o[:sslnegotiation] = "direct" if tls == "direct"
    PG.connect(**o)
  end
  def close(c) = c.close
  def rows(r) = TUNED ? r.values : r.to_a   # arrays / hashes, as an application iterates them
  def each(r, &b) = TUNED ? r.each_row(&b) : r.each(&b)
  def exec(c, sql) = c.exec(sql)
  def cipher(c) = c.exec("SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')").getvalue(0, 0)
end
D = PgAd.new
$ops = 0

def t1mode = V.start_with?("tls-verify") ? "verify" : V == "tls-direct" ? "direct" : V.start_with?("tls") ? "on" : "off"
def val0(row) = row.is_a?(Array) ? row[0] : row["v"]   # single column "v" (Hash#first would allocate a pair per row)
def t1(_c)
  n = t1mode == "off" && env("DB_USER") == "bench_trust" ? 5000 : 2000   # SCRAM: ~2 ms per connect
  n.times { D.close(D.connect(t1mode, V == "socket")) }; $ops = n; n
end
def t2(c)
  s = 0
  case V
  when "literal" then $ids.each { |id| D.each(c.exec("SELECT v FROM t_int WHERE id = #{id}")) { |r| s += val0(r).to_i } }
  when "param" then $ids.each { |id| D.each(c.exec_params("SELECT v FROM t_int WHERE id = $1", [id])) { |r| s += val0(r).to_i } }
  else
    c.prepare("s2", "SELECT v FROM t_int WHERE id = $1")
    $ids.each { |id| D.each(c.exec_prepared("s2", [id])) { |r| s += val0(r).to_i } }
    c.exec("DEALLOCATE s2")
  end
  $ops = $ids.size; s
end
def result(c, sql, binary)
  return c.exec(sql) unless binary
  r = c.exec_params(sql, [], 1); r.type_map = ($btm ||= PG::BasicTypeMapForResults.new(c)); r
end
def t3(c)
  s = 0; binary = V.start_with?("binary")
  if V.include?("streamed")
    binary ? c.send_query_params("SELECT v FROM t_int", [], 1) : c.send_query("SELECT v FROM t_int")
    c.set_single_row_mode
    c.get_result.stream_each_row { |r| s += binary ? r[0].unpack1("l>") : r[0].to_i }
    c.get_result
  else
    D.each(result(c, "SELECT v FROM t_int", binary)) { |r| s += val0(r).to_i }
  end
  $ops = 1_000_000; s
end
def t4(c)
  r = result(c, V.start_with?("int") ? "SELECT * FROM t_wide_int" : "SELECT * FROM t_wide_mix", V.end_with?("binary"))
  kind = (0...r.nfields).map { |i| t = r.ftype(i); [20, 21, 23].include?(t) ? :i : [1043, 25, 1042].include?(t) ? :s : :o }
  nn = isum = slen = n = 0
  D.each(r) do |row|
    n += 1; a = row.is_a?(Array) ? row : row.values
    1.upto(a.size - 1) do |i|
      v = a[i]; next if v.nil?
      nn += 1
      case kind[i] when :i then isum += v.to_i when :s then slen += v.size end
    end
  end
  $ops = n * 100; nn + isum + slen
end
def touch(v) = (c = v.bytesize; 0.step(v.bytesize - 1, 64) { |i| c += v.getbyte(i) }; c)
def t5(c)
  cls, col = V.split("-", 2); parse = col.end_with?("-parse"); col = col.delete_suffix("-parse"); bin = col == "doc_bin"
  sql = "SELECT #{col} FROM t_blob WHERE size_class = '#{cls}' ORDER BY id"; ck = bytes = 0
  20.times do
    ck = 0
    c.exec(sql).each_row do |(v)|
      v = PG::Connection.unescape_bytea(v) if bin
      ck += touch(v); bytes += v.bytesize; JSON.parse(v) if parse
    end
  end
  $ops = bytes / 1024; ck
end
def row_b(i) = (i % 10 == 0 ? "o'k-" : "name-") + i.to_s
def t6(c)
  case V
  when "sqltext"
    1.step(1_000_000, 1000) do |st|
      c.exec("INSERT INTO t_bulk (id,a,b,c) VALUES " + (st...st + 1000).map { |i| "(#{i},#{i * 3},#{c.escape_literal(row_b(i))},#{i * 0.5})" }.join(","))
    end
  when "multiparam"
    sql = "INSERT INTO t_bulk (id,a,b,c) VALUES " + (0...1000).map { |k| "($#{4 * k + 1},$#{4 * k + 2},$#{4 * k + 3},$#{4 * k + 4})" }.join(",")
    1.step(1_000_000, 1000) { |st| c.exec_params(sql, (st...st + 1000).flat_map { |i| [i, i * 3, row_b(i), i * 0.5] }) }
  when "batch"
    c.prepare("s6", "INSERT INTO t_bulk (id,a,b,c) VALUES ($1,$2,$3,$4)") unless $prepared6
    $prepared6 = true
    c.enter_pipeline_mode
    1.step(1_000_000, 1000) do |st|
      (st...st + 1000).each { |i| c.send_query_prepared("s6", [i, i * 3, row_b(i), i * 0.5]) }
      c.pipeline_sync
      1000.times { c.get_result.check; c.get_result }   # each result, then the nil that ends it
      c.get_result   # PGRES_PIPELINE_SYNC
    end
    c.exit_pipeline_mode
  else
    1.step(1_000_000, 1000) do |st|
      c.copy_data("COPY t_bulk (id,a,b,c) FROM STDIN") { c.put_copy_data((st...st + 1000).map { |i| "#{i}\t#{i * 3}\t#{row_b(i)}\t#{i * 0.5}\n" }.join) }
    end
  end
  $ops = 1000; ""
end

def main
  meta = { stack: D.name, lib: D.lib, test: A[:test], variant: V, config: A[:config], server: A[:server] }
  write = ->(iters) { s = JSON.generate(meta.merge(iters: iters)); A[:out] ? File.write(A[:out], s) : puts(s) }
  raise NA, "floor measured in runner.rb (same language loop)" if A[:floor]
  tls = env("DB_TLS", "off") == "on" ? "on" : "off"
  if A[:test] == "T0"
    perf_open; m = Meter.new; m.begin_; c = D.connect(tls); D.exec(c, "SELECT 1")
    r = m.end_(1); meta.merge!(tls: D.cipher(c), ops_per_iter: 1, warmup: 0, rss_start_kb: RSS_START); write.([r]); return
  end
  c = nil
  if A[:test] == "T1" then c2 = D.connect(t1mode, V == "socket"); meta[:tls] = D.cipher(c2); D.close(c2)
  else c = D.connect(tls); meta[:tls] = D.cipher(c) end
  $ids = File.readlines(File.join(env("DATA_DIR", "/root/bench/data"), "ids_200k.txt")).map(&:to_i) if A[:test] == "T2"
  meta[:rss_baseline_kb] = status_kb("VmRSS:")
  fn = method({ "T1" => :t1, "T2" => :t2, "T3" => :t3, "T4" => :t4, "T5" => :t5, "T6" => :t6 }[A[:test]])
  t6 = A[:test] == "T6"
  iters = iterate(meta, -> { fn.(c) }, reset: t6 ? -> { D.exec(c, "TRUNCATE TABLE t_bulk") } : nil,
                  post: t6 ? -> { { checksum: c.exec("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk").values[0].map { |v| v.to_i.to_s }.join(":") } } : nil)
  meta.merge!(ops_per_iter: $ops, warmup: A[:warmup]); write.(iters)
end
begin
  main
rescue NA => e
  warn "n/a: #{e.message}"; exit 3
end
