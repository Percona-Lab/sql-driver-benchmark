#!/bin/bash
# Percona Distribution for PostgreSQL 18 (port 5432) and 19 (port 5433), apt, one cluster each.
# Only one database server runs at a time during measurements (dbctl.sh start pg18|pg19).
# Settings mirror the MySQL servers: data in memory, commit without waiting for the WAL flush, no replication WAL,
# the same TLS certificate; everything else default. Identical for every stack, never tuned per stack.
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive
percona-release enable ppg-18 release
percona-release enable ppg-19 release
apt-get update
apt-get -y install percona-postgresql-18 percona-postgresql-19 percona-postgresql-client-19 libpq-dev
systemctl stop postgresql || true

# TLS: the server key must belong to postgres with mode 0600
install -d -o postgres -g postgres -m 0700 /etc/dbbench/pgtls
install -o postgres -g postgres -m 0600 /etc/dbbench/tls/server-key.pem /etc/dbbench/pgtls/server-key.pem

for V in 18 19; do
  PORT=$([ $V = 18 ] && echo 5432 || echo 5433)
  pg_lsclusters -h | grep -q "^$V main" || pg_createcluster $V main --port $PORT
  cat > /etc/postgresql/$V/main/conf.d/zz-bench.conf <<CNF
port = $PORT
listen_addresses = '127.0.0.1'
unix_socket_directories = '/var/run/postgresql'
max_connections = 100
shared_buffers = 16GB
synchronous_commit = off
wal_level = minimal
max_wal_senders = 0
max_wal_size = 64GB
checkpoint_timeout = 30min
password_encryption = 'scram-sha-256'
ssl = on
ssl_cert_file = '/etc/dbbench/tls/server-cert.pem'
ssl_key_file = '/etc/dbbench/pgtls/server-key.pem'
ssl_ca_file = '/etc/dbbench/tls/ca.pem'
ssl_min_protocol_version = 'TLSv1.2'
CNF
  cat > /etc/postgresql/$V/main/pg_hba.conf <<HBA
# TYPE  DATABASE USER        ADDRESS        METHOD
local   all      postgres                   peer
local   all      bench_trust                trust
local   all      all                        scram-sha-256
host    all      bench_trust 127.0.0.1/32   trust
host    all      all         127.0.0.1/32   scram-sha-256
HBA
  mkdir -p /etc/systemd/system/postgresql@$V-main.service.d
  printf "[Service]\nCPUAffinity=1 2 3\nOOMScoreAdjust=-1000\n" > /etc/systemd/system/postgresql@$V-main.service.d/bench.conf
done
systemctl daemon-reload
# no cluster starts at boot; dbctl.sh starts the one under test
for V in 18 19; do sed -i 's/^auto/manual/' /etc/postgresql/$V/main/start.conf; done
