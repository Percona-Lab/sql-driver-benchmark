#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1
(cd ../dotnet && python3 gen_wide.py)
dotnet publish -c Release -o out runner.csproj
cat > run <<'EOR'
#!/bin/bash
cd "$(dirname "$0")"
exec ./out/runner "$@"
EOR
chmod +x run
dotnet --version; ls out | grep -iE "^Npgsql.*dll$"
