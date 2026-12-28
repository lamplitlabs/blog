#!/bin/sh
# A test command that starts a dev server, hangs, and is retried: first under subprocess.run, then
# under leash.py. Usage: sh demo.sh [PORT]
cd "$(dirname "$0")" || exit 1
PORT=${1:-8123}
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
answers() { python3 -c "import socket; socket.create_connection(('127.0.0.1', $PORT), 1)" 2>/dev/null && echo "port $PORT: something still answers" || echo "port $PORT: free"; }
cat > "$WORK/test.sh" <<T
python3 -m http.server $PORT --bind 127.0.0.1 >/dev/null 2>"$WORK/server.log" &
echo \$! >> "$WORK/pids"
sleep 1; grep -o 'Address already in use' "$WORK/server.log" | head -1
echo \$\$ >> "$WORK/pids"; exec sleep 60
T
answers | grep -q free || { echo "port $PORT is taken, pass another one"; exit 1; }

echo '$ subprocess.run("sh test.sh", shell=True, timeout=3)'
python3 -c "
import subprocess
try: subprocess.run('sh $WORK/test.sh; true', shell=True, timeout=3)
except subprocess.TimeoutExpired: print('TimeoutExpired after 3 seconds')"
answers
echo '$ # the agent tries again'
python3 -c "
import subprocess
try: subprocess.run('sh $WORK/test.sh; true', shell=True, timeout=3)
except subprocess.TimeoutExpired: print('TimeoutExpired after 3 seconds')"
while read -r pid; do kill "$pid" 2>/dev/null; done < "$WORK/pids"
sleep 0.5
echo
for try in 1 2; do
  echo '$ python3 leash.py 3 -- sh test.sh'
  python3 leash.py 3 -- sh "$WORK/test.sh" 2>&1
  answers
done
