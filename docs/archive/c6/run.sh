set -eu
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
initdb -D "$d/db" -A trust --locale=C -E UTF8 >/dev/null
postgres --single -j -D "$d/db" postgres <replay.sql >"$d/log" 2>&1
if grep -E 'ERROR:|FATAL:|PANIC:' "$d/log"; then exit 1; fi
grep ' = "' "$d/log"
