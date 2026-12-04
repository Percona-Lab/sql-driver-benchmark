package main

// PostgreSQL through database/sql (SPEC-PG.md): pgx's stdlib driver ("pgx-stdlib") and lib/pq ("lib-pq").
// text/binary (T3, T4): pgx-stdlib runs queries with the simple protocol (text results) when the variant is text
// and with its default mode (cached prepared statement, binary results) when it is binary; lib/pq reads text only.
// lib/pq tuned: binary_parameters=yes (skips the extra describe round trip for parameterized queries).

import (
	"database/sql"
	"database/sql/driver"
	"fmt"
	"runtime/debug"
	"strconv"
	"strings"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/stdlib"
	"github.com/lib/pq"
)

func modVersion(path string) string {
	if bi, ok := debug.ReadBuildInfo(); ok {
		for _, m := range bi.Deps {
			if m.Path == path {
				return m.Version + " (" + bi.GoVersion + ")"
			}
		}
	}
	return "?"
}

// pgDSN builds a libpq-style connection string; pgx and lib/pq both parse it.
func pgDSN(tlsMode string, sock bool, extra string) string {
	host := env("DB_HOST", "127.0.0.1")
	if sock {
		host = env("DB_SOCKET", "/var/run/postgresql")
	}
	mode := map[string]string{"off": "disable", "on": "require", "direct": "require", "verify": "verify-full"}[tlsMode]
	s := fmt.Sprintf("host=%s port=%s user=%s dbname=%s sslmode=%s", host, env("DB_PORT", "5432"), env("DB_USER", "bench"),
		env("DB_NAME", "bench"), mode)
	if p := envRaw("DB_PASS"); p != "" {
		s += " password=" + p
	}
	if tlsMode == "verify" {
		s += " sslrootcert=" + env("DB_CA", "")
	}
	if tlsMode == "direct" {
		s += " sslnegotiation=direct"
	}
	return s + extra
}

func pgT1Mode() string {
	switch {
	case strings.HasPrefix(fVariant, "tls-verify"):
		return "verify"
	case fVariant == "tls-direct":
		return "direct"
	case strings.HasPrefix(fVariant, "tls"):
		return "on"
	}
	return "off"
}

// escapePG: standard_conforming_strings is on, so a quote is doubled and nothing else changes
func escapePG(s string) string { return strings.ReplaceAll(s, "'", "''") }

type PGSQL struct {
	name  string
	tuned bool
	db    *sql.DB
	conn  *sql.Conn
	conns map[string]driver.Connector
}

func (d *PGSQL) Name() string { return "go-" + d.name }
func (d *PGSQL) Lib() string {
	if d.name == "lib-pq" {
		return "lib/pq " + modVersion("github.com/lib/pq")
	}
	return "pgx/v5 stdlib " + modVersion("github.com/jackc/pgx/v5")
}

func (d *PGSQL) connector(tlsMode string, sock bool) (driver.Connector, error) {
	key := fmt.Sprint(tlsMode, sock)
	if c, ok := d.conns[key]; ok {
		return c, nil
	}
	var c driver.Connector
	if d.name == "lib-pq" && tlsMode == "direct" {
		return nil, na("lib/pq has no direct TLS negotiation (sslnegotiation=direct)")
	}
	if d.name == "lib-pq" {
		extra := ""
		if d.tuned {
			extra = " binary_parameters=yes"
		}
		pc, err := pq.NewConnector(pgDSN(tlsMode, sock, extra))
		if err != nil {
			return nil, err
		}
		c = pc
	} else {
		cfg, err := pgx.ParseConfig(pgDSN(tlsMode, sock, ""))
		if err != nil {
			return nil, err
		}
		c = stdlib.GetConnector(*cfg)
	}
	if d.conns == nil {
		d.conns = map[string]driver.Connector{}
	}
	d.conns[key] = c
	return c, nil
}

func (d *PGSQL) Open(tlsMode string) error {
	c, err := d.connector(tlsMode, false)
	if err != nil {
		return err
	}
	d.db = sql.OpenDB(c)
	d.db.SetMaxOpenConns(1)
	d.db.SetMaxIdleConns(1)
	d.conn, err = d.db.Conn(ctx)
	return err
}

func (d *PGSQL) Close() {
	if d.conn != nil {
		d.conn.Close()
		d.db.Close()
		d.conn = nil
	}
}

func (d *PGSQL) Cipher() string {
	var v string
	if err := d.conn.QueryRowContext(ctx, pgCipherSQL).Scan(&v); err != nil {
		return "none"
	}
	return v
}

const pgCipherSQL = "SELECT coalesce((SELECT cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid() AND ssl), 'none')"

func (d *PGSQL) Connect(tlsMode string, sock bool) (func() error, error) {
	c, err := d.connector(tlsMode, sock)
	if err != nil {
		return nil, err
	}
	conn, err := c.Connect(ctx)
	if err != nil {
		return nil, err
	}
	return conn.Close, nil
}

func (d *PGSQL) Exec(q string) error { _, err := d.conn.ExecContext(ctx, q); return err }

func (d *PGSQL) T2(variant string, ids []int) (int64, error) {
	var s, v int64
	switch variant {
	case "literal":
		for _, id := range ids {
			if err := d.conn.QueryRowContext(ctx, "SELECT v FROM t_int WHERE id = "+strconv.Itoa(id)).Scan(&v); err != nil {
				return 0, err
			}
			s += v
		}
	case "param":
		for _, id := range ids {
			if err := d.conn.QueryRowContext(ctx, "SELECT v FROM t_int WHERE id = $1", id).Scan(&v); err != nil {
				return 0, err
			}
			s += v
		}
	default:
		st, err := d.conn.PrepareContext(ctx, "SELECT v FROM t_int WHERE id = $1")
		if err != nil {
			return 0, err
		}
		defer st.Close()
		for _, id := range ids {
			if err := st.QueryRowContext(ctx, id).Scan(&v); err != nil {
				return 0, err
			}
			s += v
		}
	}
	return s, nil
}

// query: text variants use the simple protocol (text results); binary the driver's extended-protocol default.
func (d *PGSQL) query(binary bool, q string) (*sql.Rows, error) {
	if binary {
		if d.name == "lib-pq" {
			return nil, na("lib/pq reads results in text format only")
		}
		return d.conn.QueryContext(ctx, q)
	}
	if d.name == "lib-pq" {
		return d.conn.QueryContext(ctx, q) // no arguments: lib/pq uses the simple protocol
	}
	return d.conn.QueryContext(ctx, q, pgx.QueryExecModeSimpleProtocol)
}

func (d *PGSQL) T3(variant string) (int64, error) {
	if strings.HasSuffix(variant, "buffered") {
		return 0, na("database/sql always streams rows; no buffered result API")
	}
	rows, err := d.query(strings.HasPrefix(variant, "binary"), "SELECT v FROM t_int")
	if err != nil {
		return 0, err
	}
	var s, v int64
	for rows.Next() {
		if err := rows.Scan(&v); err != nil {
			return 0, err
		}
		s += v
	}
	return s, rows.Close()
}

func (d *PGSQL) T4(variant string) (int64, int, error) {
	q := "SELECT * FROM t_wide_mix"
	if strings.HasPrefix(variant, "int") {
		q = "SELECT * FROM t_wide_int"
	}
	rows, err := d.query(strings.HasSuffix(variant, "binary"), q)
	if err != nil {
		return 0, 0, err
	}
	cts, _ := rows.ColumnTypes()
	n := len(cts)
	kinds := make([]byte, n)
	dest := make([]any, n)
	for i, ct := range cts {
		switch ct.DatabaseTypeName() {
		case "INT2", "INT4", "INT8":
			kinds[i], dest[i] = 'i', new(sql.NullInt64)
		case "VARCHAR", "TEXT", "BPCHAR":
			kinds[i], dest[i] = 's', new(sql.NullString)
		case "NUMERIC":
			kinds[i], dest[i] = 'd', new(sql.NullString)
		case "FLOAT8", "FLOAT4":
			kinds[i], dest[i] = 'f', new(sql.NullFloat64)
		default:
			kinds[i], dest[i] = 't', new(sql.NullTime)
		}
	}
	var nn, isum, slen int64
	nrows := 0
	for rows.Next() {
		if err := rows.Scan(dest...); err != nil {
			return 0, 0, err
		}
		nrows++
		for i := 1; i < n; i++ {
			switch kinds[i] {
			case 'i':
				if v := dest[i].(*sql.NullInt64); v.Valid {
					nn++
					isum += v.Int64
				}
			case 's':
				if v := dest[i].(*sql.NullString); v.Valid {
					nn++
					slen += int64(len(v.String))
				}
			case 'd':
				if dest[i].(*sql.NullString).Valid {
					nn++
				}
			case 'f':
				if dest[i].(*sql.NullFloat64).Valid {
					nn++
				}
			default:
				if dest[i].(*sql.NullTime).Valid {
					nn++
				}
			}
		}
	}
	return nn + isum + slen, nrows, rows.Close()
}

func (d *PGSQL) T5(q string, fn func(v []byte, s string, isStr bool)) error {
	rows, err := d.conn.QueryContext(ctx, q)
	if err != nil {
		return err
	}
	isStr := !strings.Contains(q, "doc_bin")
	var s string
	var b []byte
	for rows.Next() {
		if isStr {
			if err := rows.Scan(&s); err != nil {
				return err
			}
			fn(nil, s, true)
		} else {
			if err := rows.Scan(&b); err != nil {
				return err
			}
			fn(b, "", false)
		}
	}
	return rows.Close()
}

func pgSQLText(buf []byte, start int, esc func(string) string) []byte {
	buf = append(buf[:0], "INSERT INTO t_bulk (id,a,b,c) VALUES "...)
	for i := start; i < start+1000; i++ {
		if i > start {
			buf = append(buf, ',')
		}
		buf = append(buf, '(')
		buf = strconv.AppendInt(buf, int64(i), 10)
		buf = append(buf, ',')
		buf = strconv.AppendInt(buf, int64(i*3), 10)
		buf = append(buf, ",'"...)
		buf = append(buf, esc(rowB(i))...)
		buf = append(buf, "',"...)
		buf = strconv.AppendFloat(buf, float64(i)*0.5, 'g', -1, 64)
		buf = append(buf, ')')
	}
	return buf
}

var pgMultiSQL = func() string {
	var b strings.Builder
	b.WriteString("INSERT INTO t_bulk (id,a,b,c) VALUES ")
	for k := 0; k < 1000; k++ {
		if k > 0 {
			b.WriteByte(',')
		}
		fmt.Fprintf(&b, "($%d,$%d,$%d,$%d)", 4*k+1, 4*k+2, 4*k+3, 4*k+4)
	}
	return b.String()
}()

func (d *PGSQL) T6(variant string) error {
	switch variant {
	case "sqltext":
		buf := make([]byte, 0, 64*1024)
		for start := 1; start <= 1000000; start += 1000 {
			buf = pgSQLText(buf, start, escapePG)
			if _, err := d.conn.ExecContext(ctx, string(buf)); err != nil {
				return err
			}
		}
	case "multiparam":
		args := make([]any, 4000)
		for start := 1; start <= 1000000; start += 1000 {
			for k := 0; k < 1000; k++ {
				i := start + k
				args[4*k], args[4*k+1], args[4*k+2], args[4*k+3] = i, i*3, rowB(i), float64(i)*0.5
			}
			if _, err := d.conn.ExecContext(ctx, pgMultiSQL, args...); err != nil {
				return err
			}
		}
	case "copy":
		if d.name != "lib-pq" {
			return na("database/sql has no COPY API (pgx's own API has one: see pgx)")
		}
		for start := 1; start <= 1000000; start += 1000 { // lib/pq: COPY through a prepared statement in a transaction
			tx, err := d.conn.BeginTx(ctx, nil)
			if err != nil {
				return err
			}
			st, err := tx.PrepareContext(ctx, pq.CopyIn("t_bulk", "id", "a", "b", "c"))
			if err != nil {
				return err
			}
			for i := start; i < start+1000; i++ {
				if _, err := st.ExecContext(ctx, i, i*3, rowB(i), float64(i)*0.5); err != nil {
					return err
				}
			}
			if _, err := st.ExecContext(ctx); err != nil {
				return err
			}
			st.Close()
			if err := tx.Commit(); err != nil {
				return err
			}
		}
	default:
		return na("database/sql has no batch API")
	}
	return nil
}

func (d *PGSQL) Verify6() (string, error) {
	var a, b, c int64
	err := d.conn.QueryRowContext(ctx, "SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk").Scan(&a, &b, &c)
	return fmt.Sprintf("%d:%d:%d", a, b, c), err
}
