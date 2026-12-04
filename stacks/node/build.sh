#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH=/opt/node/bin:$PATH
[ -f package.json ] || npm init -y >/dev/null
npm install --no-audit --no-fund mysql2@3.24.6 mariadb@3.5.5 mysql@2.18.1   # versions measured in Phase 2
# Phase 3 frameworks (Prisma pinned to the latest stable 7.x; npm "latest" points at an 8.0 release candidate)
npm install --no-audit --no-fund knex@3.3.0 sequelize@6.37.8 typeorm@1.1.3 reflect-metadata drizzle-orm@0.45.4 \
  @prisma/client@7.10.1 prisma@7.10.1 @prisma/adapter-mariadb@7.10.1
npm install --no-audit --no-fund @mysql/xdevapi@8.0.35   # Tier 3: X Protocol (last published release)
# PostgreSQL (SPEC-PG.md): node-postgres (+ native binding on libpq, streaming and COPY companions), postgres.js,
# Prisma's pg adapter. npm 11 blocks install scripts: the libpq addon's native build is approved explicitly.
npm install --no-audit --no-fund pg@8.23.1 pg-native@3.9.1 pg-query-stream@4.17.1 pg-copy-streams@7.0.0 postgres@4.2.0 @prisma/adapter-pg@7.10.1
npm install-scripts approve libpq >/dev/null 2>&1 || true; npm rebuild libpq
python3 gen_prisma.py
npx prisma generate --schema prisma/schema.prisma
npx prisma generate --schema prisma-pg/schema.prisma
node -v; npm ls --depth=0
