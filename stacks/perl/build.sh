#!/bin/bash
# Perl DBI drivers (Tier 3), latest CPAN releases in a local library (./local):
#   DBD::mysql   built against Oracle libmysqlclient 9.7 (/opt/oracle)
#   DBD::MariaDB built against MariaDB Connector/C 3.4 (/opt/mariadb-connc)
set -euo pipefail
cd "$(dirname "$0")"
L=$PWD/local
cpanm -q -n -L $L DBI@1.656
cpanm -q -n -L $L --configure-args="--mysql_config=/opt/oracle/usr/bin/mysql_config" DBD::mysql@5.014
cpanm -q -n -L $L --configure-args="--mariadb_config=/opt/mariadb-connc/bin/mariadb_config" DBD::MariaDB@1.24
POSTGRES_INCLUDE=$(pg_config --includedir) POSTGRES_LIB=$(pg_config --libdir) cpanm -q -n -L $L DBD::Pg   # PostgreSQL (libpq 19)
cat > run <<'EOR'
#!/bin/bash
cd "$(dirname "$0")"
export PERL5LIB=$PWD/local/lib/perl5
[ "$1" = "--driver" ] && [ "$2" = "pg" ] && exec perl pg.pl "$@"
exec perl runner.pl "$@"
EOR
chmod +x run
PERL5LIB=$L/lib/perl5 perl -MDBI -MDBD::mysql -MDBD::MariaDB -e 'print "DBI $DBI::VERSION, DBD::mysql $DBD::mysql::VERSION, DBD::MariaDB $DBD::MariaDB::VERSION\n"'
for so in $(find $L -name "mysql.so" -o -name "MariaDB.so"); do echo "$so"; ldd $so | grep -E "mysqlclient|mariadb"; done
