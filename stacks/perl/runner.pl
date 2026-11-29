#!/usr/bin/perl
# Perl runner (Tier 3): DBI with DBD::mysql (Oracle libmysqlclient) and DBD::MariaDB (MariaDB Connector/C).
# Same CLI/env contract and tests as the other runners (SPEC.md section 5).
use strict; use warnings;
use DBI; use JSON::PP; use Time::HiRes qw(clock_gettime CLOCK_PROCESS_CPUTIME_ID CLOCK_MONOTONIC);
use Getopt::Long;

sub status_kb { my $k = shift; open my $f, '<', '/proc/self/status' or return -1; while (<$f>) { return 0 + (split)[1] if /^\Q$k\E/ } -1 }
my $RSS_START = status_kb('VmRSS:');
my %A = (driver => 'mysql', test => 'T0', variant => '', config => 'default', server => 'ps', out => undef, warmup => 2, iters => 5, floor => 0);
GetOptions(\%A, 'driver=s', 'test=s', 'variant=s', 'config=s', 'server=s', 'out=s', 'warmup=i', 'iters=i', 'floor');
my $V = $A{variant};
sub na { print STDERR "n/a: $_[0]\n"; exit 3 }
sub E { my ($k, $d) = @_; defined $ENV{$k} && $ENV{$k} ne '' ? $ENV{$k} : $d }
na('Perl driver options are covered by the explicit variants') if $A{config} ne 'default';
na('floor not measured for Perl') if $A{floor};

# ------------------------------------------------------------------ harness
sub ns { int(clock_gettime($_[0]) * 1e9) }
sub srv_ticks { my $pid = $ENV{MYSQLD_PID} or return -1; open my $f, '<', "/proc/$pid/stat" or return -1; my $s = <$f>;
    my @f = split ' ', substr($s, rindex($s, ')') + 2); $f[11] + $f[12] }
my ($ctl, $ack);
sub perf_open { return unless $ENV{PERF_CTL} && $ENV{PERF_ACK}; open $ctl, '>', $ENV{PERF_CTL}; $ctl->autoflush(1); open $ack, '<', $ENV{PERF_ACK} }
sub perf { return unless $ctl; print $ctl $_[0]; sysread $ack, my $b, 8 }
sub meter_begin {
    open my $c, '>', '/proc/self/clear_refs'; print $c '5'; close $c;
    my %m = (rss => status_kb('VmRSS:'), srv => srv_ticks()); perf("enable\n");
    $m{wall} = ns(CLOCK_MONOTONIC); $m{cpu} = ns(CLOCK_PROCESS_CPUTIME_ID); \%m
}
sub meter_end { my ($m, $ck) = @_;
    my $cpu = ns(CLOCK_PROCESS_CPUTIME_ID); my $wall = ns(CLOCK_MONOTONIC); perf("disable\n"); my $s = srv_ticks();
    { cpu_ns => $cpu - $m->{cpu}, wall_ns => $wall - $m->{wall}, srv_ticks => ($s >= 0 && $m->{srv} >= 0 ? $s - $m->{srv} : -1),
      rss_start_kb => $m->{rss}, rss_peak_kb => status_kb('VmHWM:'), rss_end_kb => status_kb('VmRSS:'), checksum => "$ck" } }

# ------------------------------------------------------------------ driver
my $P = $A{driver} eq 'mariadb' ? 'mariadb' : 'mysql';             # DSN / attribute prefix
my $DRV = $A{driver} eq 'mariadb' ? 'MariaDB' : 'mysql';
my $STACK = $A{driver} eq 'mariadb' ? 'perl-dbd-mariadb' : 'perl-dbd-mysql';
eval "require DBD::$DRV; 1" or die $@;   # load now (DBI loads it at the first connect) so the version is known
use FindBin; my $NOSSL = "$FindBin::Bin/nossl.cnf"; my $TLSON = "$FindBin::Bin/tlson.cnf";
sub connect_db { my ($tls, $sock) = @_;
    my $dsn = "DBI:$DRV:database=" . E('DB_NAME', 'bench');
    $dsn .= $sock ? ";host=localhost;${P}_socket=" . E('DB_SOCKET', '') : ';host=' . E('DB_HOST', '127.0.0.1') . ';port=' . E('DB_PORT', '3306');
    if ($tls eq 'off') {
        $dsn .= ";${P}_ssl=0";
        $dsn .= ";mariadb_read_default_file=$NOSSL;mariadb_read_default_group=client" if $P eq 'mariadb';   # see nossl.cnf
    }
    elsif ($tls eq 'on') {   # TLS without verification: DBD::MariaDB refuses "enforced" TLS without verification, only ssl_optional allows it
        if ($P eq 'mariadb') { $dsn .= ";mariadb_read_default_file=$TLSON;mariadb_read_default_group=client" }   # see tlson.cnf
        else { $dsn .= ";${P}_ssl=1;${P}_ssl_verify_server_cert=0" }
    }
    else { $dsn .= ";${P}_ssl=1;${P}_ssl_verify_server_cert=1;${P}_ssl_ca_file=" . E('DB_CA', '') }
    DBI->connect($dsn, E('DB_USER', 'bench'), E('DB_PASS', 'bench'), { RaiseError => 1, PrintError => 0, AutoCommit => 1 })
}
sub cipher { my $r = $_[0]->selectrow_arrayref("SHOW SESSION STATUS LIKE 'Ssl_cipher'"); $r && $r->[1] ? $r->[1] : 'none' }
my $LIB = "DBI $DBI::VERSION, DBD::$DRV " . ($DRV eq 'mysql' ? "$DBD::mysql::VERSION" : "$DBD::MariaDB::VERSION") . " (perl $^V)";

# ------------------------------------------------------------------ tests
my ($OPS, @IDS) = (0);
sub t1mode { $V =~ /^tls-verify/ ? 'verify' : $V =~ /^tls/ ? 'on' : 'off' }
sub t1 { my $n = t1mode() eq 'off' ? 5000 : 2000; connect_db(t1mode(), $V eq 'socket')->disconnect for 1 .. $n; $OPS = $n; $n }
sub t2 { my $c = shift; my $s = 0;
    if ($V eq 'literal') { $s += ($c->selectrow_array("SELECT v FROM t_int WHERE id = $_"))[0] for @IDS }
    else {   # param: DBI placeholders, client-side by default; prepared: server-side prepared statement
        my $st = $c->prepare('SELECT v FROM t_int WHERE id = ?', $V eq 'prepared' ? { "${P}_server_prepare" => 1 } : {});
        for (@IDS) { $st->execute($_); $s += $st->fetchrow_arrayref->[0]; $st->finish }
    }
    $OPS = scalar @IDS; $s }
sub stmt { my ($c, $sql, $streamed, $binary) = @_;
    my %a; $a{"${P}_use_result"} = 1 if $streamed; $a{"${P}_server_prepare"} = 1 if $binary;
    my $st = $c->prepare($sql, \%a); $st->execute; $st }
sub t3 { my $c = shift; my $s = 0;
    na("DBD::$DRV cannot stream rows of a server-side prepared statement (use_result is text-protocol only)") if $V eq 'binary-streamed';
    my $st = stmt($c, 'SELECT v FROM t_int', $V =~ /streamed/, $V =~ /^binary/);
    while (my $r = $st->fetchrow_arrayref) { $s += $r->[0] }
    $OPS = 1_000_000; $s }
my %INT = map { $_ => 1 } (4, 5, -6, -5);   # SQL_INTEGER, SQL_SMALLINT, SQL_TINYINT, SQL_BIGINT
my %STR = map { $_ => 1 } (1, 12, -1, -8, -9);   # CHAR, VARCHAR, LONGVARCHAR, WCHAR, WVARCHAR
sub t4 { my $c = shift; my ($nn, $isum, $slen, $n) = (0, 0, 0, 0);
    my $st = stmt($c, $V =~ /^int/ ? 'SELECT * FROM t_wide_int' : 'SELECT * FROM t_wide_mix', 0, $V =~ /binary$/);
    my @t = @{ $st->{TYPE} };
    while (my $r = $st->fetchrow_arrayref) {
        $n++;
        for my $i (1 .. $#$r) {
            my $v = $r->[$i]; next unless defined $v;
            $nn++;
            if ($INT{ $t[$i] }) { $isum += $v } elsif ($STR{ $t[$i] }) { $slen += length $v }
        }
    }
    $OPS = $n * 100; $nn + $isum + $slen }
sub touch { my $v = shift; my $l = length $v; my $c = $l; for (my $i = 0; $i < $l; $i += 64) { $c += ord substr($v, $i, 1) } $c }
sub t5 { my $c = shift; my ($cls, $col) = split /-/, $V, 2; my $parse = $col =~ s/-parse$//;
    my $sql = "SELECT $col FROM t_blob WHERE size_class = '$cls' ORDER BY id"; my ($ck, $b) = (0, 0);
    for (1 .. 20) { $ck = 0; for my $v (@{ $c->selectcol_arrayref($sql) }) { $ck += touch($v); $b += length $v; JSON::PP::decode_json($v) if $parse } }
    $OPS = int($b / 1024); $ck }
sub rowb { my $i = shift; ($i % 10 == 0 ? "o'k-" : 'name-') . $i }
sub t6 { my $c = shift;
    if ($V eq 'sqltext') {
        for (my $st = 1; $st <= 1_000_000; $st += 1000) {
            $c->do('INSERT INTO t_bulk (id,a,b,c) VALUES ' . join(',', map { "($_," . $_ * 3 . ',' . $c->quote(rowb($_)) . ',' . $_ * 0.5 . ')' } $st .. $st + 999));
        }
    } elsif ($V eq 'multiparam') {
        my $sth = $c->prepare('INSERT INTO t_bulk (id,a,b,c) VALUES ' . join(',', ('(?,?,?,?)') x 1000));
        for (my $st = 1; $st <= 1_000_000; $st += 1000) { $sth->execute(map { ($_, $_ * 3, rowb($_), $_ * 0.5) } $st .. $st + 999) }
    } else {   # execute_array: DBI's batch API (one execute per row in these drivers)
        my $sth = $c->prepare('INSERT INTO t_bulk (id,a,b,c) VALUES (?,?,?,?)');
        for (my $st = 1; $st <= 1_000_000; $st += 1000) {
            my @ids = ($st .. $st + 999);
            $sth->execute_array({}, \@ids, [map { $_ * 3 } @ids], [map { rowb($_) } @ids], [map { $_ * 0.5 } @ids]);
        }
    }
    $OPS = 1000; '' }

# ------------------------------------------------------------------ main
my %meta = (stack => $STACK, lib => $LIB, test => $A{test}, variant => $V, config => $A{config}, server => $A{server});
my $write = sub { my $j = JSON::PP->new->canonical->encode({ %meta, iters => $_[0] });
    if ($A{out}) { open my $f, '>', $A{out}; print $f $j } else { print $j } };
my $tls = E('DB_TLS', 'off');
if ($A{test} eq 'T0') {
    perf_open(); my $m = meter_begin(); my $c = connect_db($tls, 0); $c->do('SELECT 1'); my $r = meter_end($m, 1);
    @meta{qw(tls ops_per_iter warmup rss_start_kb)} = (cipher($c), 1, 0, $RSS_START); $write->([$r]); exit 0;
}
na('DBI drivers expose no TLS session resumption') if $A{test} eq 'T1' && $V =~ /resume/;
my $c;
if ($A{test} eq 'T1') { my $c2 = connect_db(t1mode(), $V eq 'socket'); $meta{tls} = cipher($c2); $c2->disconnect; $c = connect_db('off', 0) }
else { $c = connect_db($tls, 0); $meta{tls} = cipher($c) }
if ($A{test} eq 'T2') { open my $f, '<', E('DATA_DIR', '/root/bench/data') . '/ids_200k.txt'; chomp(@IDS = <$f>) }
$meta{rss_baseline_kb} = status_kb('VmRSS:');
my %fn = (T1 => \&t1, T2 => \&t2, T3 => \&t3, T4 => \&t4, T5 => \&t5, T6 => \&t6);
my $fn = $fn{ $A{test} };
perf_open(); my @iters;
for my $i (0 .. $A{warmup} + $A{iters} - 1) {
    $c->do('TRUNCATE TABLE t_bulk') if $A{test} eq 'T6';
    if ($i < $A{warmup}) { $fn->($c); next }
    my $m = meter_begin(); my $ck = eval { $fn->($c) };
    if ($@) { my $e = $@; na($1) if $e =~ /n\/a: (.*)/; die $e }
    my $r = meter_end($m, $ck);
    if ($A{test} eq 'T6') { $r->{checksum} = join ':', map { int } $c->selectrow_array('SELECT COUNT(*), SUM(a), SUM(CHAR_LENGTH(b)) FROM t_bulk') }
    push @iters, $r;
}
@meta{qw(ops_per_iter warmup)} = ($OPS, $A{warmup});
$write->(\@iters);
$c->disconnect;
