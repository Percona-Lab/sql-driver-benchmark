//! Rust runner for PostgreSQL (SPEC-PG.md): the `postgres` crate (sync API over tokio-postgres) and sqlx's PostgreSQL
//! driver (tokio current-thread runtime). Same CLI/env contract and harness as stacks/rust.
//!
//! postgres: queries use the extended protocol with binary results; text variants (T3/T4) use simple_query (text,
//! buffered: text-streamed n/a). T2 literal/param = query_one with an unnamed statement (Parse/Describe, then
//! Bind/Execute), prepared = prepare once. T3 streamed = query_raw (RowIter). T5 doc reads the raw jsonb value (version
//! byte + text) through a pass-through FromSql type. T6 batch: no batch API (n/a); copy = copy_in.
//! tokio-postgres (Tier 3): the same calls, async on a tokio current-thread runtime; T6 batch = pipelining (1,000
//! concurrent executes of a prepared INSERT, then wait for all); copy = copy_in sink.
//! sqlx: text = raw_sql (simple protocol), binary = query (prepared, cached); T5 reads with query (binary);
//! T6 copy = copy_in_raw; no batch API.
use std::{env, fs, fmt::Write as _, io::Write as _};

mod harness;
use harness::*;

#[derive(Debug)]
pub struct NA(pub String);
impl std::fmt::Display for NA { fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result { write!(f, "{}", self.0) } }
impl std::error::Error for NA {}
type R<T> = Result<T, Box<dyn std::error::Error>>;
fn na<T>(m: &str) -> R<T> { Err(Box::new(NA(m.into()))) }

pub struct Args { pub driver: String, pub test: String, pub variant: String, pub config: String, pub server: String, pub out: Option<String>, pub warmup: usize, pub iters: usize }
fn e(k: &str, d: &str) -> String { env::var(k).ok().filter(|v| !v.is_empty()).unwrap_or_else(|| d.to_string()) }
fn t1_mode(v: &str) -> &'static str {
    if v.starts_with("tls-verify") { "verify" } else if v == "tls-direct" { "direct" } else if v.starts_with("tls") { "on" } else { "off" }
}
fn t1_n(v: &str) -> i64 { if t1_mode(v) == "off" && e("DB_USER", "") == "bench_trust" { 5000 } else { 2000 } }   // SCRAM: ~2 ms per connect
fn row_b(i: i32) -> String { if i % 10 == 0 { format!("o'k-{i}") } else { format!("name-{i}") } }
fn esc(s: &str) -> String { s.replace('\'', "''") }   // standard_conforming_strings; neither crate exports an escaping function
fn touch(b: &[u8]) -> i64 { let mut c = b.len() as i64; let mut i = 0; while i < b.len() { c += b[i] as i64; i += 64; } c }
fn t5_sql(v: &str) -> (String, bool, bool) {
    let (cls, col) = v.split_once('-').unwrap(); let parse = col.ends_with("-parse"); let col = col.trim_end_matches("-parse");
    (format!("SELECT {col} FROM t_blob WHERE size_class = '{cls}' ORDER BY id"), parse, col == "doc_bin")
}
const CIPHER_SQL: &str = "SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')";
fn multi_sql() -> String {
    let mut s = String::from("INSERT INTO t_bulk (id,a,b,c) VALUES ");
    for k in 0..1000 { if k > 0 { s.push(','); } let _ = write!(s, "(${},${},${},${})", 4 * k + 1, 4 * k + 2, 4 * k + 3, 4 * k + 4); }
    s
}
fn copy_text(s0: i32, buf: &mut String) {
    buf.clear();
    for i in s0..s0 + 1000 { let _ = writeln!(buf, "{i}\t{}\t{}\t{}", i * 3, row_b(i), i as f64 * 0.5); }
}
fn sql_text(s0: i32, q: &mut String) {
    q.clear(); q.push_str("INSERT INTO t_bulk (id,a,b,c) VALUES ");
    for i in s0..s0 + 1000 { if i > s0 { q.push(','); } let _ = write!(q, "({i},{},'{}',{})", i * 3, esc(&row_b(i)), i as f64 * 0.5); }
}

// ======================================================================== postgres (sync)
mod sync_drv {
    use super::*;
    use postgres::{fallible_iterator::FallibleIterator, types::{FromSql, ToSql, Type}, Client, NoTls, SimpleQueryMessage};
    use openssl::ssl::{SslConnector, SslMethod, SslVerifyMode};
    use postgres_openssl::MakeTlsConnector;

    /// The value bytes as the server sent them (binary format), for any column type.
    pub struct Raw<'a>(pub &'a [u8]);
    impl<'a> FromSql<'a> for Raw<'a> {
        fn from_sql(_: &Type, raw: &'a [u8]) -> Result<Self, Box<dyn std::error::Error + Sync + Send>> { Ok(Raw(raw)) }
        fn accepts(_: &Type) -> bool { true }
    }
    fn cfg(tls: &str, sock: bool) -> postgres::Config {
        let mut c = postgres::Config::new();
        c.user(&e("DB_USER", "bench")).dbname(&e("DB_NAME", "bench")).port(e("DB_PORT", "5432").parse().unwrap());
        if let Ok(p) = env::var("DB_PASS") { if !p.is_empty() { c.password(p); } }
        if sock { c.host_path(e("DB_SOCKET", "/var/run/postgresql")); }
        else if tls == "verify" { c.host("localhost").hostaddr("127.0.0.1".parse().unwrap()); }   // verify the certificate's DNS name
        else { c.host(&e("DB_HOST", "127.0.0.1")); }
        c.ssl_mode(if tls == "off" { postgres::config::SslMode::Disable } else { postgres::config::SslMode::Require });
        if tls == "direct" { c.ssl_negotiation(postgres::config::SslNegotiation::Direct); }
        c
    }
    pub fn tls_connector(tls: &str) -> R<MakeTlsConnector> {
        let mut b = SslConnector::builder(SslMethod::tls())?;
        if tls == "verify" { b.set_ca_file(e("DB_CA", ""))?; } else { b.set_verify(SslVerifyMode::NONE); }
        if tls == "direct" { b.set_alpn_protos(b"\x0apostgresql")?; }   // direct TLS requires the "postgresql" ALPN protocol
        Ok(MakeTlsConnector::new(b.build()))
    }
    pub struct Conn { pub c: Client }
    pub fn connect(tls: &str, sock: bool) -> R<Conn> {
        let c = cfg(tls, sock);
        Ok(Conn { c: if tls == "off" { c.connect(NoTls)? } else { c.connect(tls_connector(tls)?)? } })
    }
    pub fn cipher(c: &mut Conn) -> String { c.c.query_one(CIPHER_SQL, &[]).map(|r| r.get::<_, String>(0)).unwrap_or("none".into()) }
    pub fn exec(c: &mut Conn, sql: &str) -> R<()> { Ok(c.c.batch_execute(sql)?) }
    pub fn verify6(c: &mut Conn) -> R<String> {
        let r = c.c.query_one("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk", &[])?;
        Ok(format!("{}:{}:{}", r.get::<_, i64>(0), r.get::<_, i64>(1), r.get::<_, i64>(2)))
    }
    pub fn step(a: &Args, cn: &mut Conn, ids: &[i32], ops: &mut i64) -> R<String> {
        let v = a.variant.as_str(); let c = &mut cn.c;
        match a.test.as_str() {
            "T1" => {
                let n = t1_n(v); let config = cfg(t1_mode(v), v == "socket");
                if t1_mode(v) == "off" { for _ in 0..n { drop(config.connect(NoTls)?); } }
                else { let t = tls_connector(t1_mode(v))?; for _ in 0..n { drop(config.connect(t.clone())?); } }
                *ops = n; Ok(n.to_string())
            }
            "T2" => {
                let mut s = 0i64;
                match v {
                    "literal" => for id in ids { s += c.query_one(&format!("SELECT v FROM t_int WHERE id = {id}"), &[])?.get::<_, i32>(0) as i64; },
                    "param" => for id in ids { s += c.query_one("SELECT v FROM t_int WHERE id = $1", &[id])?.get::<_, i32>(0) as i64; },
                    _ => { let st = c.prepare("SELECT v FROM t_int WHERE id = $1")?; for id in ids { s += c.query_one(&st, &[id])?.get::<_, i32>(0) as i64; } }
                }
                *ops = ids.len() as i64; Ok(s.to_string())
            }
            "T3" => {
                let mut s = 0i64; let sql = "SELECT v FROM t_int";
                match v {
                    "text-buffered" => for m in c.simple_query(sql)? { if let SimpleQueryMessage::Row(r) = m { s += r.get(0).unwrap().parse::<i64>()?; } },
                    "text-streamed" => return na("simple_query returns the whole result; streaming (query_raw) uses binary results"),
                    "binary-buffered" => for r in c.query(sql, &[])? { s += r.get::<_, i32>(0) as i64 },
                    _ => { let mut it = c.query_raw(sql, std::iter::empty::<i32>())?; while let Some(r) = it.next()? { s += r.get::<_, i32>(0) as i64 } }
                }
                *ops = 1_000_000; Ok(s.to_string())
            }
            "T4" => {
                let sql = if v.starts_with("int") { "SELECT * FROM t_wide_int" } else { "SELECT * FROM t_wide_mix" };
                let (mut nn, mut isum, mut slen, mut n) = (0i64, 0i64, 0i64, 0i64);
                if v.ends_with("binary") {
                    for r in c.query(sql, &[])? {
                        n += 1;
                        for i in 1..r.len() {
                            match *r.columns()[i].type_() {
                                Type::INT2 => if let Some(x) = r.get::<_, Option<i16>>(i) { nn += 1; isum += x as i64 },
                                Type::INT4 => if let Some(x) = r.get::<_, Option<i32>>(i) { nn += 1; isum += x as i64 },
                                Type::INT8 => if let Some(x) = r.get::<_, Option<i64>>(i) { nn += 1; isum += x },
                                Type::VARCHAR | Type::TEXT => if let Some(x) = r.get::<_, Option<&str>>(i) { nn += 1; slen += x.len() as i64 },
                                Type::NUMERIC => if r.get::<_, Option<rust_decimal::Decimal>>(i).is_some() { nn += 1 },
                                Type::FLOAT8 => if r.get::<_, Option<f64>>(i).is_some() { nn += 1 },
                                Type::DATE => if r.get::<_, Option<chrono::NaiveDate>>(i).is_some() { nn += 1 },
                                _ => if r.get::<_, Option<chrono::NaiveDateTime>>(i).is_some() { nn += 1 },
                            }
                        }
                    }
                } else {
                    let mut kinds: Vec<u8> = vec![];
                    for m in c.simple_query(sql)? {
                        match m {
                            SimpleQueryMessage::RowDescription(cols) => {
                                // simple_query reports no types: the column order of the tables gives them (SPEC section 2)
                                kinds = cols.iter().enumerate().map(|(i, _)| if v.starts_with("int") { b'i' } else { match (i + 9) % 10 { 0 | 1 | 7 | 9 => b'i', 4 | 8 => b's', _ => b'o' } }).collect();
                            }
                            SimpleQueryMessage::Row(r) => {
                                n += 1;
                                for i in 1..r.len() {
                                    let Some(x) = r.get(i) else { continue };
                                    nn += 1;
                                    match kinds[i] { b'i' => isum += x.parse::<i64>()?, b's' => slen += x.len() as i64, _ => {} }
                                }
                            }
                            _ => {}
                        }
                    }
                }
                *ops = n * 100; Ok((nn + isum + slen).to_string())
            }
            "T5" => {
                let (sql, parse, bin) = t5_sql(v); let (mut ck, mut bytes) = (0i64, 0i64);
                for _ in 0..20 {
                    ck = 0;
                    for r in c.query(&sql, &[])? {
                        let d: &[u8] = if bin { r.get::<_, &[u8]>(0) } else { &r.get::<_, Raw>(0).0[1..] };   // jsonb: version byte + text
                        ck += touch(d); bytes += d.len() as i64;
                        if parse { let _: serde_json::Value = serde_json::from_slice(d)?; }
                    }
                }
                *ops = bytes / 1024; Ok(ck.to_string())
            }
            _ => {
                match v {
                    "sqltext" => { let mut q = String::with_capacity(64 * 1024); for s0 in (1..=1_000_000).step_by(1000) { sql_text(s0, &mut q); c.batch_execute(&q)?; } }
                    "multiparam" => {
                        let st = c.prepare(&multi_sql())?;
                        for s0 in (1..=1_000_000i32).step_by(1000) {
                            let (ids, as_, bs, cs): (Vec<i32>, Vec<i32>, Vec<String>, Vec<f64>) =
                                ((s0..s0 + 1000).collect(), (s0..s0 + 1000).map(|i| i * 3).collect(), (s0..s0 + 1000).map(row_b).collect(), (s0..s0 + 1000).map(|i| i as f64 * 0.5).collect());
                            let mut p: Vec<&(dyn ToSql + Sync)> = Vec::with_capacity(4000);
                            for k in 0..1000 { p.push(&ids[k]); p.push(&as_[k]); p.push(&bs[k]); p.push(&cs[k]); }
                            c.execute(&st, &p)?;
                        }
                    }
                    "copy" => {
                        let mut buf = String::with_capacity(32 * 1024);
                        for s0 in (1..=1_000_000).step_by(1000) {
                            copy_text(s0, &mut buf);
                            let mut w = c.copy_in("COPY t_bulk (id,a,b,c) FROM STDIN")?; w.write_all(buf.as_bytes())?; w.finish()?;
                        }
                    }
                    _ => return na("the postgres crate has no batch API (its async core pipelines concurrent queries: see tokio-postgres)"),
                }
                *ops = 1000; Ok(String::new())
            }
        }
    }
}


// ======================================================================== tokio-postgres (async; Tier 3)
mod async_drv {
    use super::*;
    use futures_util::{future::try_join_all, StreamExt, pin_mut};
    use tokio_postgres::{types::{ToSql, Type}, Client, NoTls, SimpleQueryMessage};
    use super::sync_drv::Raw;
    pub struct Conn { pub c: Client }
    fn cfg(tls: &str, sock: bool) -> tokio_postgres::Config {
        let mut c = tokio_postgres::Config::new();
        c.user(&e("DB_USER", "bench")).dbname(&e("DB_NAME", "bench")).port(e("DB_PORT", "5432").parse().unwrap());
        if let Ok(p) = env::var("DB_PASS") { if !p.is_empty() { c.password(p); } }
        if sock { c.host_path(e("DB_SOCKET", "/var/run/postgresql")); }
        else if tls == "verify" { c.host("localhost").hostaddr("127.0.0.1".parse().unwrap()); }
        else { c.host(&e("DB_HOST", "127.0.0.1")); }
        c.ssl_mode(if tls == "off" { tokio_postgres::config::SslMode::Disable } else { tokio_postgres::config::SslMode::Require });
        if tls == "direct" { c.ssl_negotiation(tokio_postgres::config::SslNegotiation::Direct); }
        c
    }
    async fn open(config: &tokio_postgres::Config, tls: &str) -> R<Client> {
        if tls == "off" { let (c, conn) = config.connect(NoTls).await?; tokio::spawn(conn); Ok(c) }
        else { let (c, conn) = config.connect(sync_drv::tls_connector(tls)?).await?; tokio::spawn(conn); Ok(c) }
    }
    pub async fn connect(tls: &str, sock: bool) -> R<Conn> { Ok(Conn { c: open(&cfg(tls, sock), tls).await? }) }
    pub async fn cipher(c: &mut Conn) -> String { c.c.query_one(CIPHER_SQL, &[]).await.map(|r| r.get::<_, String>(0)).unwrap_or("none".into()) }
    pub async fn exec(c: &mut Conn, sql: &str) -> R<()> { Ok(c.c.batch_execute(sql).await?) }
    pub async fn verify6(c: &mut Conn) -> R<String> {
        let r = c.c.query_one("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk", &[]).await?;
        Ok(format!("{}:{}:{}", r.get::<_, i64>(0), r.get::<_, i64>(1), r.get::<_, i64>(2)))
    }
    pub async fn step(a: &Args, cn: &mut Conn, ids: &[i32], ops: &mut i64) -> R<String> {
        let v = a.variant.as_str(); let c = &cn.c;
        match a.test.as_str() {
            "T1" => { let n = t1_n(v); let config = cfg(t1_mode(v), v == "socket"); for _ in 0..n { drop(open(&config, t1_mode(v)).await?); } *ops = n; Ok(n.to_string()) }
            "T2" => {
                let mut s = 0i64;
                match v {
                    "literal" => for id in ids { s += c.query_one(&format!("SELECT v FROM t_int WHERE id = {id}"), &[]).await?.get::<_, i32>(0) as i64; },
                    "param" => for id in ids { s += c.query_one("SELECT v FROM t_int WHERE id = $1", &[id]).await?.get::<_, i32>(0) as i64; },
                    _ => { let st = c.prepare("SELECT v FROM t_int WHERE id = $1").await?; for id in ids { s += c.query_one(&st, &[id]).await?.get::<_, i32>(0) as i64; } }
                }
                *ops = ids.len() as i64; Ok(s.to_string())
            }
            "T3" => {
                let mut s = 0i64; let sql = "SELECT v FROM t_int";
                match v {
                    "text-buffered" => for m in c.simple_query(sql).await? { if let SimpleQueryMessage::Row(r) = m { s += r.get(0).unwrap().parse::<i64>()?; } },
                    "text-streamed" => return na("simple_query returns the whole result; streaming (query_raw) uses binary results"),
                    "binary-buffered" => for r in c.query(sql, &[]).await? { s += r.get::<_, i32>(0) as i64 },
                    _ => { let st = c.query_raw(sql, std::iter::empty::<i32>()).await?; pin_mut!(st); while let Some(r) = st.next().await { s += r?.get::<_, i32>(0) as i64 } }
                }
                *ops = 1_000_000; Ok(s.to_string())
            }
            "T4" => {
                if v.ends_with("text") { return na("text results through simple_query: see the postgres crate (same code)"); }
                let sql = if v.starts_with("int") { "SELECT * FROM t_wide_int" } else { "SELECT * FROM t_wide_mix" };
                let (mut nn, mut isum, mut slen, mut n) = (0i64, 0i64, 0i64, 0i64);
                for r in c.query(sql, &[]).await? {
                    n += 1;
                    for i in 1..r.len() {
                        match *r.columns()[i].type_() {
                            Type::INT2 => if let Some(x) = r.get::<_, Option<i16>>(i) { nn += 1; isum += x as i64 },
                            Type::INT4 => if let Some(x) = r.get::<_, Option<i32>>(i) { nn += 1; isum += x as i64 },
                            Type::INT8 => if let Some(x) = r.get::<_, Option<i64>>(i) { nn += 1; isum += x },
                            Type::VARCHAR | Type::TEXT => if let Some(x) = r.get::<_, Option<&str>>(i) { nn += 1; slen += x.len() as i64 },
                            Type::NUMERIC => if r.get::<_, Option<rust_decimal::Decimal>>(i).is_some() { nn += 1 },
                            Type::FLOAT8 => if r.get::<_, Option<f64>>(i).is_some() { nn += 1 },
                            Type::DATE => if r.get::<_, Option<chrono::NaiveDate>>(i).is_some() { nn += 1 },
                            _ => if r.get::<_, Option<chrono::NaiveDateTime>>(i).is_some() { nn += 1 },
                        }
                    }
                }
                *ops = n * 100; Ok((nn + isum + slen).to_string())
            }
            "T5" => {
                let (sql, parse, bin) = t5_sql(v); let (mut ck, mut bytes) = (0i64, 0i64);
                for _ in 0..20 {
                    ck = 0;
                    for r in c.query(&sql, &[]).await? {
                        let d: &[u8] = if bin { r.get::<_, &[u8]>(0) } else { &r.get::<_, Raw>(0).0[1..] };
                        ck += touch(d); bytes += d.len() as i64;
                        if parse { let _: serde_json::Value = serde_json::from_slice(d)?; }
                    }
                }
                *ops = bytes / 1024; Ok(ck.to_string())
            }
            _ => {
                match v {
                    "sqltext" => { let mut q = String::with_capacity(64 * 1024); for s0 in (1..=1_000_000).step_by(1000) { sql_text(s0, &mut q); c.batch_execute(&q).await?; } }
                    "multiparam" => {
                        let st = c.prepare(&multi_sql()).await?;
                        for s0 in (1..=1_000_000i32).step_by(1000) {
                            let (ids, as_, bs, cs): (Vec<i32>, Vec<i32>, Vec<String>, Vec<f64>) =
                                ((s0..s0 + 1000).collect(), (s0..s0 + 1000).map(|i| i * 3).collect(), (s0..s0 + 1000).map(row_b).collect(), (s0..s0 + 1000).map(|i| i as f64 * 0.5).collect());
                            let mut p: Vec<&(dyn ToSql + Sync)> = Vec::with_capacity(4000);
                            for k in 0..1000 { p.push(&ids[k]); p.push(&as_[k]); p.push(&bs[k]); p.push(&cs[k]); }
                            c.execute(&st, &p).await?;
                        }
                    }
                    "batch" => {   // pipelining: 1,000 single-row INSERTs in flight on the connection, then wait for all
                        let st = c.prepare("INSERT INTO t_bulk (id,a,b,c) VALUES ($1,$2,$3,$4)").await?;
                        for s0 in (1..=1_000_000i32).step_by(1000) {
                            let rows: Vec<(i32, i32, String, f64)> = (s0..s0 + 1000).map(|i| (i, i * 3, row_b(i), i as f64 * 0.5)).collect();
                            let params: Vec<[&(dyn ToSql + Sync); 4]> = rows.iter().map(|r| [&r.0 as &(dyn ToSql + Sync), &r.1, &r.2, &r.3]).collect();
                            try_join_all(params.iter().map(|p| c.execute(&st, p))).await?;
                        }
                    }
                    _ => {
                        let mut buf = String::with_capacity(32 * 1024);
                        for s0 in (1..=1_000_000).step_by(1000) {
                            copy_text(s0, &mut buf);
                            let sink = c.copy_in::<_, bytes_crate::Bytes>("COPY t_bulk (id,a,b,c) FROM STDIN").await?;
                            pin_mut!(sink);
                            futures_util::SinkExt::send(&mut sink, bytes_crate::Bytes::copy_from_slice(buf.as_bytes())).await?;
                            sink.finish().await?;
                        }
                    }
                }
                *ops = 1000; Ok(String::new())
            }
        }
    }
}

// ======================================================================== sqlx (async)
mod sqlx_drv {
    use super::*;
    use futures_util::TryStreamExt;
    use sqlx::{postgres::*, AssertSqlSafe, Column, ConnectOptions, Connection, Executor, Row, TypeInfo, ValueRef};
    fn opts(tls: &str, sock: bool) -> R<PgConnectOptions> {
        if tls == "direct" { return na("sqlx has no direct TLS negotiation"); }
        let mut o = PgConnectOptions::new().username(&e("DB_USER", "bench")).database(&e("DB_NAME", "bench")).port(e("DB_PORT", "5432").parse().unwrap());
        if let Ok(p) = env::var("DB_PASS") { if !p.is_empty() { o = o.password(&p); } }
        o = if sock { o.socket(e("DB_SOCKET", "/var/run/postgresql")) } else { o.host(&e("DB_HOST", "127.0.0.1")) };
        Ok(match tls { "off" => o.ssl_mode(PgSslMode::Disable), "on" => o.ssl_mode(PgSslMode::Require),
                       _ => o.ssl_mode(PgSslMode::VerifyFull).ssl_root_cert(e("DB_CA", "")) })
    }
    pub async fn connect(tls: &str, sock: bool) -> R<PgConnection> { Ok(opts(tls, sock)?.connect().await?) }
    pub async fn cipher(c: &mut PgConnection) -> String { sqlx::query_scalar::<_, String>(CIPHER_SQL).fetch_one(&mut *c).await.unwrap_or("none".into()) }
    pub async fn exec(c: &mut PgConnection, sql: &str) -> R<()> { c.execute(sqlx::raw_sql(AssertSqlSafe(sql.to_string()))).await?; Ok(()) }
    pub async fn verify6(c: &mut PgConnection) -> R<String> {
        let r = sqlx::query("SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk").fetch_one(&mut *c).await?;
        Ok(format!("{}:{}:{}", r.try_get::<i64, _>(0)?, r.try_get::<i64, _>(1)?, r.try_get::<i64, _>(2)?))
    }
    pub async fn step(a: &Args, c: &mut PgConnection, ids: &[i32], ops: &mut i64) -> R<String> {
        let v = a.variant.as_str();
        match a.test.as_str() {
            "T1" => { let n = t1_n(v); let o = opts(t1_mode(v), v == "socket")?; for _ in 0..n { o.connect().await?.close().await?; } *ops = n; Ok(n.to_string()) }
            "T2" => {
                let mut s = 0i64;
                for id in ids {
                    s += match v {
                        "literal" => { let r = sqlx::raw_sql(AssertSqlSafe(format!("SELECT v FROM t_int WHERE id = {id}"))).fetch_one(&mut *c).await?; r.try_get::<i32, _>(0)? as i64 }
                        "param" => sqlx::query_scalar::<_, i32>("SELECT v FROM t_int WHERE id = $1").bind(id).persistent(false).fetch_one(&mut *c).await? as i64,
                        _ => sqlx::query_scalar::<_, i32>("SELECT v FROM t_int WHERE id = $1").bind(id).fetch_one(&mut *c).await? as i64,
                    };
                }
                *ops = ids.len() as i64; Ok(s.to_string())
            }
            "T3" => {
                let mut s = 0i64; let sql = "SELECT v FROM t_int";
                match v {
                    "text-buffered" => for r in sqlx::raw_sql(sql).fetch_all(&mut *c).await? { s += r.try_get::<i32, _>(0)? as i64 },
                    "text-streamed" => { let mut st = sqlx::raw_sql(sql).fetch(&mut *c); while let Some(r) = st.try_next().await? { s += r.try_get::<i32, _>(0)? as i64 } }
                    "binary-buffered" => for r in sqlx::query(sql).fetch_all(&mut *c).await? { s += r.try_get::<i32, _>(0)? as i64 },
                    _ => { let mut st = sqlx::query(sql).fetch(&mut *c); while let Some(r) = st.try_next().await? { s += r.try_get::<i32, _>(0)? as i64 } }
                }
                *ops = 1_000_000; Ok(s.to_string())
            }
            "T4" => {
                let sql = if v.starts_with("int") { "SELECT * FROM t_wide_int" } else { "SELECT * FROM t_wide_mix" };
                let rows = if v.ends_with("binary") { sqlx::query(sql).fetch_all(&mut *c).await? } else { sqlx::raw_sql(sql).fetch_all(&mut *c).await? };
                let (mut nn, mut isum, mut slen) = (0i64, 0i64, 0i64);
                for r in &rows {
                    for i in 1..r.len() {
                        if r.try_get_raw(i)?.is_null() { continue; }
                        nn += 1;
                        match r.column(i).type_info().name() {
                            "INT2" => isum += r.try_get::<i16, _>(i)? as i64,
                            "INT4" => isum += r.try_get::<i32, _>(i)? as i64,
                            "INT8" => isum += r.try_get::<i64, _>(i)?,
                            "VARCHAR" | "TEXT" => slen += r.try_get::<String, _>(i)?.len() as i64,
                            "NUMERIC" => { r.try_get::<rust_decimal::Decimal, _>(i)?; }
                            "FLOAT8" => { r.try_get::<f64, _>(i)?; }
                            "DATE" => { r.try_get::<chrono::NaiveDate, _>(i)?; }
                            _ => { r.try_get::<chrono::NaiveDateTime, _>(i)?; }
                        }
                    }
                }
                *ops = rows.len() as i64 * 100; Ok((nn + isum + slen).to_string())
            }
            "T5" => {
                let (sql, parse, bin) = t5_sql(v); let (mut ck, mut bytes) = (0i64, 0i64);
                for _ in 0..20 {
                    ck = 0;
                    // sqlx::query (binary results), the API sqlx applications read with; raw_sql's text format would
                    // hex-decode bytea
                    for r in sqlx::query(AssertSqlSafe(sql.clone())).fetch_all(&mut *c).await? {
                        if bin {
                            let d: &[u8] = r.try_get(0)?; ck += touch(d); bytes += d.len() as i64;
                        } else {
                            let d: &[u8] = &r.try_get_raw(0)?.as_bytes().map_err(|e| e.to_string())?[1..];   // jsonb: version byte + text
                            ck += touch(d); bytes += d.len() as i64;
                            if parse { let _: serde_json::Value = serde_json::from_slice(d)?; }
                        }
                    }
                }
                *ops = bytes / 1024; Ok(ck.to_string())
            }
            _ => {
                match v {
                    "sqltext" => { let mut q = String::with_capacity(64 * 1024); for s0 in (1..=1_000_000).step_by(1000) { sql_text(s0, &mut q); c.execute(sqlx::raw_sql(AssertSqlSafe(q.clone()))).await?; } }
                    "multiparam" => {
                        let sql = multi_sql();
                        for s0 in (1..=1_000_000i32).step_by(1000) {
                            let mut q = sqlx::query(AssertSqlSafe(sql.clone()));
                            for i in s0..s0 + 1000 { q = q.bind(i).bind(i * 3).bind(row_b(i)).bind(i as f64 * 0.5); }
                            q.execute(&mut *c).await?;
                        }
                    }
                    "copy" => {
                        let mut buf = String::with_capacity(32 * 1024);
                        for s0 in (1..=1_000_000).step_by(1000) {
                            copy_text(s0, &mut buf);
                            let mut cp = c.copy_in_raw("COPY t_bulk (id,a,b,c) FROM STDIN").await?; cp.send(buf.as_bytes()).await?; cp.finish().await?;
                        }
                    }
                    _ => return na("sqlx has no batch API (QueryBuilder::push_values builds the multiparam statement)"),
                }
                *ops = 1000; Ok(String::new())
            }
        }
    }
}

// ======================================================================== main
fn main() {
    let rss_start = status_kb("VmRSS:");
    let _ = rustls::crypto::aws_lc_rs::default_provider().install_default();
    let mut a = Args { driver: "postgres".into(), test: "T0".into(), variant: String::new(), config: "default".into(), server: "pg18".into(), out: None, warmup: 2, iters: 5 };
    let argv: Vec<String> = env::args().collect();
    let mut i = 1;
    while i < argv.len() {
        let v = argv.get(i + 1).cloned().unwrap_or_default();
        match argv[i].as_str() {
            "--driver" => a.driver = v, "--test" => a.test = v, "--variant" => a.variant = v, "--config" => a.config = v,
            "--server" => a.server = v, "--out" => a.out = Some(v), "--warmup" => a.warmup = v.parse().unwrap(), "--iters" => a.iters = v.parse().unwrap(),
            "--floor" => { eprintln!("n/a: floor not implemented in Rust (no interpreter overhead to separate)"); std::process::exit(3) }
            x => panic!("unknown arg {x}"),
        }
        i += 2;
    }
    if let Err(err) = run(&a, rss_start) {
        if err.downcast_ref::<NA>().is_some() { eprintln!("n/a: {err}"); std::process::exit(3) }
        eprintln!("{err}"); std::process::exit(1)
    }
}

fn run(a: &Args, rss_start: i64) -> R<()> {
    if a.config != "default" { return na("Rust driver options are covered by the explicit variants"); }
    let (stack, lib) = match a.driver.as_str() {
        "sqlx" => ("rust-sqlx", format!("sqlx {} (postgres)", env!("SQLX_VERSION"))),
        "tokio-postgres" => ("rust-tokio-postgres", format!("tokio-postgres {}", env!("TOKIO_POSTGRES_VERSION"))),
        _ => ("rust-postgres", format!("postgres {} / tokio-postgres {}", env!("POSTGRES_VERSION"), env!("TOKIO_POSTGRES_VERSION"))),
    };
    let mut meta = serde_json::json!({"stack": stack, "lib": lib, "test": a.test, "variant": a.variant, "config": a.config, "server": a.server});
    let tls = if e("DB_TLS", "off") == "on" { "on" } else { "off" };
    let ids: Vec<i32> = if a.test == "T2" { fs::read_to_string(format!("{}/ids_200k.txt", e("DATA_DIR", "/root/bench/data")))?.lines().map(|l| l.parse().unwrap()).collect() } else { vec![] };
    let mut iters = vec![];
    let mut ops = 0i64;
    let mut perf = Perf::open();
    if a.driver == "tokio-postgres" {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        rt.block_on(async {
            if a.test == "T0" {
                perf = Perf::open(); let m = Meter::begin(&mut perf);
                let mut c = async_drv::connect(tls, false).await?; async_drv::exec(&mut c, "SELECT 1").await?;
                iters.push(m.end(&mut perf, "1".into())); meta["tls"] = async_drv::cipher(&mut c).await.into(); meta["rss_start_kb"] = rss_start.into(); ops = 1;
                return Ok::<(), Box<dyn std::error::Error>>(());
            }
            if a.test == "T1" { let mut c2 = async_drv::connect(t1_mode(&a.variant), a.variant == "socket").await?; meta["tls"] = async_drv::cipher(&mut c2).await.into(); }
            let mut c = async_drv::connect(tls, false).await?;
            if a.test != "T1" { meta["tls"] = async_drv::cipher(&mut c).await.into(); }
            meta["rss_baseline_kb"] = status_kb("VmRSS:").into();
            perf = Perf::open();
            for k in 0..a.warmup + a.iters {
                if a.test == "T6" { async_drv::exec(&mut c, "TRUNCATE TABLE t_bulk").await?; }
                if k < a.warmup { async_drv::step(a, &mut c, &ids, &mut ops).await?; continue; }
                let m = Meter::begin(&mut perf); let ck = async_drv::step(a, &mut c, &ids, &mut ops).await; let mut r = m.end(&mut perf, ck?);
                if a.test == "T6" { r["checksum"] = async_drv::verify6(&mut c).await?.into(); }
                iters.push(r);
            }
            Ok(())
        })?;
    } else if a.driver == "sqlx" {
        let rt = tokio::runtime::Builder::new_current_thread().enable_all().build()?;
        rt.block_on(async {
            if a.test == "T0" {
                perf = Perf::open(); let m = Meter::begin(&mut perf);
                let mut c = sqlx_drv::connect(tls, false).await?; sqlx_drv::exec(&mut c, "SELECT 1").await?;
                iters.push(m.end(&mut perf, "1".into())); meta["tls"] = sqlx_drv::cipher(&mut c).await.into(); meta["rss_start_kb"] = rss_start.into(); ops = 1;
                return Ok::<(), Box<dyn std::error::Error>>(());
            }
            if a.test == "T1" { let mut c2 = sqlx_drv::connect(t1_mode(&a.variant), a.variant == "socket").await?; meta["tls"] = sqlx_drv::cipher(&mut c2).await.into(); }
            let mut c = sqlx_drv::connect(tls, false).await?;
            if a.test != "T1" { meta["tls"] = sqlx_drv::cipher(&mut c).await.into(); }
            meta["rss_baseline_kb"] = status_kb("VmRSS:").into();
            perf = Perf::open();
            for k in 0..a.warmup + a.iters {
                if a.test == "T6" { sqlx_drv::exec(&mut c, "TRUNCATE TABLE t_bulk").await?; }
                if k < a.warmup { sqlx_drv::step(a, &mut c, &ids, &mut ops).await?; continue; }
                let m = Meter::begin(&mut perf); let ck = sqlx_drv::step(a, &mut c, &ids, &mut ops).await; let mut r = m.end(&mut perf, ck?);
                if a.test == "T6" { r["checksum"] = sqlx_drv::verify6(&mut c).await?.into(); }
                iters.push(r);
            }
            Ok(())
        })?;
    } else if a.test == "T0" {
        perf = Perf::open(); let m = Meter::begin(&mut perf);
        let mut c = sync_drv::connect(tls, false)?; sync_drv::exec(&mut c, "SELECT 1")?;
        iters.push(m.end(&mut perf, "1".into())); meta["tls"] = sync_drv::cipher(&mut c).into(); meta["rss_start_kb"] = rss_start.into(); ops = 1;
    } else {
        if a.test == "T1" { let mut c2 = sync_drv::connect(t1_mode(&a.variant), a.variant == "socket")?; meta["tls"] = sync_drv::cipher(&mut c2).into(); }
        let mut c = sync_drv::connect(tls, false)?;
        if a.test != "T1" { meta["tls"] = sync_drv::cipher(&mut c).into(); }
        meta["rss_baseline_kb"] = status_kb("VmRSS:").into();
        perf = Perf::open();
        for k in 0..a.warmup + a.iters {
            if a.test == "T6" { sync_drv::exec(&mut c, "TRUNCATE TABLE t_bulk")?; }
            if k < a.warmup { sync_drv::step(a, &mut c, &ids, &mut ops)?; continue; }
            let m = Meter::begin(&mut perf); let ck = sync_drv::step(a, &mut c, &ids, &mut ops); let mut r = m.end(&mut perf, ck?);
            if a.test == "T6" { r["checksum"] = sync_drv::verify6(&mut c)?.into(); }
            iters.push(r);
        }
    }
    meta["ops_per_iter"] = ops.into(); meta["warmup"] = (if a.test == "T0" { 0 } else { a.warmup }).into(); meta["iters"] = iters.into();
    let s = meta.to_string();
    match &a.out { Some(p) => fs::write(p, s)?, None => println!("{s}") }
    Ok(())
}
