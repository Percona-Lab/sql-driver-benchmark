#!/usr/bin/env python3
"""Profile shares quoted in the PostgreSQL reports, computed from the folded stacks (results/raw-prof/pg18 and
results/raw-prof-pgsend), saved to results/pg-profile-stats.json. Each value is the share of sampled client CPU cycles
whose stack contains the named function(s) (inclusive), in the profile of one cell."""
import glob, json, re

P = "results/raw-prof/pg18/"
S = "results/raw-prof-pgsend/"


def folded(path_glob):
    return sorted(glob.glob(path_glob))[0]


def share(path, pat, leaf_only=False, thread=None):
    rx = re.compile(pat); tot = hit = 0
    for line in open(path):
        st, _, n = line.rstrip("\n").rpartition(" ")
        n = int(n); fr = st.split(";"); tot += n
        if thread and fr[0] != thread:
            continue
        if rx.search(fr[-1] if leaf_only else st):
            hit += n
    return round(100 * hit / tot, 1)


libpq_t1 = folded(P + "c-libpq/T1-tcp-default-*.folded")
out = {
    # libpq SCRAM: the PBKDF2 loop, the per-round HMAC re-initialization and OpenSSL's algorithm lookup inside it
    "libpq_scram": share(libpq_t1, r"scram_SaltedPassword"),
    "libpq_hmac_init": share(libpq_t1, r"pg_hmac_init"),
    "libpq_evp_fetch": share(libpq_t1, r"EVP_MD_fetch|evp_generic_fetch"),
    "libpq_sha256": share(libpq_t1, r"sha256_block_data_order", leaf_only=True),
    "go_scram": share(folded(P + "go-pgx/T1-tcp-default-*.folded"), r"pbkdf2|scram|SCRAM"),
    # Npgsql: synchronous API on the async socket engine
    "npgsql_t2_sched_yield": share(folded(P + "dotnet-npgsql/T2-param-default-*.folded"), r"__x64_sys_sched_yield"),
    "npgsql_t2_tp_worker": share(folded(P + "dotnet-npgsql/T2-param-default-*.folded"), r".", thread=".NET_TP_Worker"),
    "npgsql_t2_socket_thread": share(folded(P + "dotnet-npgsql/T2-param-default-*.folded"), r".", thread=".NET_Sockets"),
    # bytea in text format: hex decoding in libpq (100 KB values, PG 18)
    "libpq_unescape_bytea": share(folded(S + "pg18/c-libpq/T5-100k-doc_bin-default-*.folded"), r"PQunescapeBytea"),
}
json.dump(out, open("results/pg-profile-stats.json", "w"), indent=1)
print(out)
