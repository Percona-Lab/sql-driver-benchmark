package main

// pgx v5 through its own API (pgx.Conn), the way most Go PostgreSQL applications use it (SPEC-PG.md).
// Default query mode: cached prepared statements with binary results. Text variants (T3, T4) pass
// pgx.QueryExecModeSimpleProtocol. T6 batch = pgx.Batch (pipelined, one implicit transaction per batch);
// copy = CopyFrom (binary COPY). pgx buffers nothing: rows are always streamed (T3 buffered: n/a).

import (
	"fmt"
	"strconv"
	"strings"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgtype"
)

type PGX struct {
	conn *pgx.Conn
	cfgs map[string]*pgx.ConnConfig
}

func (d *PGX) Name() string { return "go-pgx" }
func (d *PGX) Lib() string  { return "pgx/v5 " + modVersion("github.com/jackc/pgx/v5") }

func (d *PGX) cfg(tlsMode string, sock bool) (*pgx.ConnConfig, error) {
	key := fmt.Sprint(tlsMode, sock)
	if c, ok := d.cfgs[key]; ok {
		return c, nil
	}
	c, err := pgx.ParseConfig(pgDSN(tlsMode, sock, ""))
	if err != nil {
		return nil, err
	}
	if d.cfgs == nil {
		d.cfgs = map[string]*pgx.ConnConfig{}
	}
	d.cfgs[key] = c
	return c, nil
}

func (d *PGX) Open(tlsMode string) error {
	c, err := d.cfg(tlsMode, false)
	if err != nil {
		return err
	}
	d.conn, err = pgx.ConnectConfig(ctx, c)
	return err
}

func (d *PGX) Close() {
	if d.conn != nil {
		d.conn.Close(ctx)
		d.conn = nil
	}
}

func (d *PGX) Cipher() string {
	var v string
	if err := d.conn.QueryRow(ctx, pgCipherSQL).Scan(&v); err != nil {
		return "none"
	}
	return v
}

func (d *PGX) Connect(tlsMode string, sock bool) (func() error, error) {
	c, err := d.cfg(tlsMode, sock)
	if err != nil {
		return nil, err
	}
	conn, err := pgx.ConnectConfig(ctx, c)
	if err != nil {
		return nil, err
	}
	return func() error { return conn.Close(ctx) }, nil
}

func (d *PGX) Exec(q string) error { _, err := d.conn.Exec(ctx, q); return err }

func (d *PGX) T2(variant string, ids []int) (int64, error) {
	var s, v int64
	q := "SELECT v FROM t_int WHERE id = $1"
	if variant == "prepared" {
		if _, err := d.conn.Prepare(ctx, "s2", q); err != nil {
			return 0, err
		}
		q = "s2"
	}
	for _, id := range ids {
		var err error
		if variant == "literal" {
			err = d.conn.QueryRow(ctx, "SELECT v FROM t_int WHERE id = "+strconv.Itoa(id)).Scan(&v)
		} else {
			err = d.conn.QueryRow(ctx, q, id).Scan(&v)
		}
		if err != nil {
			return 0, err
		}
		s += v
	}
	return s, nil
}

func (d *PGX) query(binary bool, q string) (pgx.Rows, error) {
	if binary {
		return d.conn.Query(ctx, q)
	}
	return d.conn.Query(ctx, q, pgx.QueryExecModeSimpleProtocol)
}

func (d *PGX) T3(variant string) (int64, error) {
	if strings.HasSuffix(variant, "buffered") {
		return 0, na("pgx always streams rows; no buffered result API")
	}
	rows, err := d.query(strings.HasPrefix(variant, "binary"), "SELECT v FROM t_int")
	if err != nil {
		return 0, err
	}
	var s int64
	var v int32
	for rows.Next() {
		if err := rows.Scan(&v); err != nil {
			return 0, err
		}
		s += int64(v)
	}
	rows.Close()
	return s, rows.Err()
}

func (d *PGX) T4(variant string) (int64, int, error) {
	q := "SELECT * FROM t_wide_mix"
	if strings.HasPrefix(variant, "int") {
		q = "SELECT * FROM t_wide_int"
	}
	rows, err := d.query(strings.HasSuffix(variant, "binary"), q)
	if err != nil {
		return 0, 0, err
	}
	fds := rows.FieldDescriptions()
	n := len(fds)
	kinds := make([]byte, n)
	dest := make([]any, n)
	for i, f := range fds {
		switch f.DataTypeOID {
		case pgtype.Int2OID, pgtype.Int4OID, pgtype.Int8OID:
			kinds[i], dest[i] = 'i', new(pgtype.Int8)
		case pgtype.VarcharOID, pgtype.TextOID, pgtype.BPCharOID:
			kinds[i], dest[i] = 's', new(pgtype.Text)
		case pgtype.NumericOID:
			kinds[i], dest[i] = 'd', new(pgtype.Numeric)
		case pgtype.Float8OID:
			kinds[i], dest[i] = 'f', new(pgtype.Float8)
		case pgtype.DateOID:
			kinds[i], dest[i] = 'D', new(pgtype.Date)
		default:
			kinds[i], dest[i] = 't', new(pgtype.Timestamp)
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
				if v := dest[i].(*pgtype.Int8); v.Valid {
					nn++
					isum += v.Int64
				}
			case 's':
				if v := dest[i].(*pgtype.Text); v.Valid {
					nn++
					slen += int64(len(v.String))
				}
			case 'd':
				if dest[i].(*pgtype.Numeric).Valid {
					nn++
				}
			case 'f':
				if dest[i].(*pgtype.Float8).Valid {
					nn++
				}
			case 'D':
				if dest[i].(*pgtype.Date).Valid {
					nn++
				}
			default:
				if dest[i].(*pgtype.Timestamp).Valid {
					nn++
				}
			}
		}
	}
	rows.Close()
	return nn + isum + slen, nrows, rows.Err()
}

func (d *PGX) T5(q string, fn func(v []byte, s string, isStr bool)) error {
	rows, err := d.conn.Query(ctx, q)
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
	rows.Close()
	return rows.Err()
}

func (d *PGX) T6(variant string) error {
	switch variant {
	case "sqltext":
		buf := make([]byte, 0, 64*1024)
		esc := func(s string) string { // pgconn's escaping function (requires standard_conforming_strings, the default)
			e, err := d.conn.PgConn().EscapeString(s)
			if err != nil {
				panic(err)
			}
			return e
		}
		for start := 1; start <= 1000000; start += 1000 {
			buf = pgSQLText(buf, start, esc)
			if _, err := d.conn.Exec(ctx, string(buf)); err != nil {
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
			if _, err := d.conn.Exec(ctx, pgMultiSQL, args...); err != nil {
				return err
			}
		}
	case "batch":
		for start := 1; start <= 1000000; start += 1000 {
			b := &pgx.Batch{}
			for i := start; i < start+1000; i++ {
				b.Queue("INSERT INTO t_bulk (id,a,b,c) VALUES ($1,$2,$3,$4)", i, i*3, rowB(i), float64(i)*0.5)
			}
			if err := d.conn.SendBatch(ctx, b).Close(); err != nil {
				return err
			}
		}
	default: // copy
		rows := make([][]any, 1000)
		for start := 1; start <= 1000000; start += 1000 {
			for k := range rows {
				i := start + k
				rows[k] = []any{i, i * 3, rowB(i), float64(i) * 0.5}
			}
			if _, err := d.conn.CopyFrom(ctx, pgx.Identifier{"t_bulk"}, []string{"id", "a", "b", "c"}, pgx.CopyFromRows(rows)); err != nil {
				return err
			}
		}
	}
	return nil
}

func (d *PGX) Verify6() (string, error) {
	var a, b, c int64
	err := d.conn.QueryRow(ctx, "SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk").Scan(&a, &b, &c)
	return fmt.Sprintf("%d:%d:%d", a, b, c), err
}
