#!/bin/bash
# One venv with all Python drivers (latest releases), built against Oracle libmysqlclient 9.7 and
# MariaDB Connector/C 3.4 from /opt.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv venv
. venv/bin/activate
pip -q install --upgrade pip
export MYSQLCLIENT_CFLAGS="$(/opt/oracle/usr/bin/mysql_config --cflags)"
export MYSQLCLIENT_LDFLAGS="-L/opt/oracle/usr/lib/x86_64-linux-gnu -Wl,-rpath,/opt/oracle/usr/lib/x86_64-linux-gnu -lmysqlclient"
export MARIADB_CONFIG=/opt/mariadb-connc/bin/mariadb_config
pip -q install --no-binary mysqlclient mysqlclient==2.3.1
pip -q install --no-binary mariadb mariadb==1.1.15
pip -q install pymysql==1.2.4 cryptography pynacl mysql-connector-python==26.10.0   # pynacl: PyMySQL's optional ed25519 support
pip -q install sqlalchemy==2.1.9 django==6.1.3   # Phase 3 frameworks
pip -q install aiomysql==0.3.2 asyncmy==0.2.18 mysqlx-connector-python==26.10.0   # Tier 3: asyncio, X Protocol
# PostgreSQL (SPEC-PG.md): psycopg2 and psycopg 3's C implementation built against the system libpq 19
pip -q install --no-binary psycopg2 psycopg2==2.9.13
pip -q install "psycopg[c]==3.3.9" pg8000==1.31.8 asyncpg==0.32.0
pip list 2>/dev/null | grep -iE "mysql|maria|crypto|sqlalchemy|django|asyncmy|psycopg|pg8000|asyncpg"
python -c "import mysql.connector; print('connector C ext:', mysql.connector.HAVE_CEXT)"
