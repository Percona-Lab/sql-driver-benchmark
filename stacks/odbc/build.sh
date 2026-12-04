#!/bin/bash
# ODBC runner (Tier 3): unixODBC driver manager (Ubuntu), drivers selected by library path in the connection string.
#   MySQL Connector/ODBC 26.10 (Oracle debs unpacked in /opt/oracle, ANSI driver libmyodbc26a.so)
#   MariaDB Connector/ODBC 3.2.10 (built from source, linked to MariaDB Connector/C 3.4 in /opt/mariadb-connc)
#   psqlODBC (Ubuntu odbc-postgresql, ANSI driver psqlodbca.so, on the system libpq 19)
set -euo pipefail
cd "$(dirname "$0")"
gcc -O2 -g -fno-omit-frame-pointer -Wall -Wno-unused-function runner.c -o runner -lodbc
cat > run <<'EOR'
#!/bin/bash
cd "$(dirname "$0")"
export ODBC_MYSQL=/opt/oracle/usr/lib/x86_64-linux-gnu/odbc/libmyodbc26a.so ODBC_MARIADB=/opt/mariadb-odbc/lib/mariadb/libmaodbc.so
export ODBC_PSQL=/usr/lib/x86_64-linux-gnu/odbc/psqlodbca.so
exec ./runner "$@"
EOR
chmod +x run
