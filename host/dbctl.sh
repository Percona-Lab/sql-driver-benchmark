#!/bin/bash
# dbctl.sh start ps|maria|pg18|pg19  -> stops the others, starts the requested one, verifies settings, prints the server PID
set -e
verify() {  # $1 = client command; refuses to continue if the benchmark config is not in effect
  local got; got=$($1 -N -e "SELECT CONCAT_WS(',', @@innodb_buffer_pool_size DIV 1073741824, @@log_bin, @@innodb_flush_log_at_trx_commit, @@max_allowed_packet DIV 1048576, @@ssl_cert)")
  [ "${got/,OFF,/,0,}" = "16,0,2,256,/etc/dbbench/tls/server-cert.pem" ] || { echo "CONFIG CHECK FAILED: $got" >&2; exit 2; }
}
pgverify() {  # $1 = major version
  local got; got=$(sudo -u postgres psql -p "$2" -XAtc "SELECT current_setting('shared_buffers')||','||current_setting('synchronous_commit')||','||current_setting('wal_level')||','||current_setting('ssl')||','||current_setting('ssl_cert_file')||','||split_part(current_setting('server_version'),'.',1)")
  [ "$got" = "16GB,off,minimal,on,/etc/dbbench/tls/server-cert.pem,$1" ] || { echo "CONFIG CHECK FAILED: $got" >&2; exit 2; }
}
stopall() { systemctl stop mysql mariadb-bench postgresql@18-main postgresql@19-main 2>/dev/null || true; }   # units that do not exist are skipped
case "$1" in
  start)
    if [ "$2" = pg18 ] || [ "$2" = pg19 ]; then
      V=${2#pg}; PORT=$([ "$V" = 18 ] && echo 5432 || echo 5433)
      stopall; systemctl start postgresql@$V-main
      for i in $(seq 50); do sudo -u postgres pg_isready -q -p $PORT && break; sleep 0.2; done
      pgverify $V $PORT
      head -1 /var/lib/postgresql/$V/main/postmaster.pid
    elif [ "$2" = ps ]; then
      systemctl stop postgresql@18-main postgresql@19-main
      update-alternatives --quiet --set my.cnf /etc/mysql/mysql.cnf   # mariadb-common may re-point it
      systemctl stop mariadb-bench; systemctl restart mysql; verify "mysql -uroot"
      # fill the caching_sha2_password cache (cleared by restart) so non-TLS TCP logins use the fast path
      mysql -ubench -pbench -S /var/run/mysqld/mysqld.sock -e "DO 1" 2>/dev/null
      systemctl show -p MainPID --value mysql
    else
      systemctl stop mysql postgresql@18-main postgresql@19-main; systemctl restart mariadb-bench; verify "/opt/mariadb/bin/mariadb -uroot -S /run/mariadb/mariadb.sock"
      systemctl show -p MainPID --value mariadb-bench
    fi ;;
  stop) stopall ;;
  *) echo "usage: dbctl.sh start ps|maria|pg18|pg19 | stop"; exit 1 ;;
esac
