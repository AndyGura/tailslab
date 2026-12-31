#!/usr/bin/env bash
# Opens a sample prop / car / track / world of a game from the gitignored games/ folder in the GUI, in dev mode: the window
# loads the Angular dev server, so frontend edits show without a build. Starts the dev server when it isn't running
# and stops it again when the script ends (the window closed, Ctrl+C); a dev server already running (`npm run start` of
# your own) keeps running.
#
#   ./test.sh <game> <prop|car|track|world>   open the sample, e.g. ./test.sh nfsu car
#   ./test.sh                           list the samples
#   ./test.sh stop                      stop a dev server left running
set -euo pipefail
cd "$(dirname "$0")"

DEV_SERVER=http://localhost:4200
DEV_SERVER_PORT=4200
TMP_DIR="${TMPDIR:-/tmp}"
DEV_SERVER_LOG="${TMP_DIR%/}/tailslab-dev-server.log"

# game kind path
SAMPLES="
tnfs     prop  games/tnfsse/SIMDATA/ETRACKFM/AL1_001.FAM
tnfs     car   games/tnfsse/SIMDATA/CARFAMS/P911.CFM
tnfs     track games/tnfsse/SIMDATA/MISC/AL1.TRI
tnfs_psx prop  games/tnfs_psx/ZAL1_POR.FAM
tnfs_psx car   games/tnfs_psx/ZP911.VSM
tnfs_psx track games/tnfs_psx/ZAL1.TRI
skyline  prop  games/tnfs_skyline_memorial/ZAL1_POR.FAM
skyline  car   games/tnfs_skyline_memorial/ZBCNR.VSM
skyline  track games/tnfs_skyline_memorial/ZAL1.TRI
saturn   car   games/tnfs_saturn_gtr/MODELS/NSX/high.orix
nfs2     prop  games/nfs2/GAMEDATA/CARMODEL/PC/LOG.GEO
nfs2     car   games/nfs2/GAMEDATA/CARMODEL/PC/MCF1.GEO
nfs2     track games/nfs2/GAMEDATA/TRACKS/PC/TR02.TRK
nfs2se   track games/nfs2se/GAMEDATA/TRACKS/SE/TR08.TRK
nfs3     prop  games/nfs3/GameData/Render/PC/CONE.FCE
nfs3     car   games/nfs3/GameData/CarModel/Diab/car.viv
nfs3     track games/nfs3/GameData/Tracks/TRK000/TR00.FRD
nfs4     prop  games/nfs4/Data/GameArt/HayBale.fce
nfs4     car   games/nfs4/Data/Cars/Elni/car.viv
nfs4     track games/nfs4/Data/Tracks/Redrock/Tr.frd
nfs5     prop  games/nfs5/FEData/Models/dealer2a.crp
nfs5     car   games/nfs5/GameData/CarModel/356_1.crp
nfs5     track games/nfs5/GameData/Track/monaco5.crp
nfs6     prop  games/nfs6/actors/Tr00/Model1/model.o
nfs6     car   games/nfs6/Cars/911t/car.viv
nfs6     track games/nfs6/tracks/Parkland/level00/aipaths.dat
nfs6_ps2 prop  games/nfs6_ps2/ZZDATA/TRACKS/TRACKB11.LZC
nfs6_ps2 car   games/nfs6_ps2/ZZDATA/CARS/911TURBO/GEOMETRY.BIN
nfs6_ps2 track games/nfs6_ps2/ZZDATA/TRACKS/TRACKB41.LZC
nfsu     prop  games/nfsu/Tracks/STREAML1RA.BUN
nfsu     car   games/nfsu/Cars/350Z/GEOMETRY.BIN
nfsu     track games/nfsu/Tracks/TRACKB1210.lzc
nfsu     world games/nfsu/Tracks/TRACKB1001.lzc
nfsu2    prop  games/nfsu2/TRACKS/STREAML4RH.BUN
nfsu2    car   games/nfsu2/CARS/SKYLINE/GEOMETRY.BIN
nfsu2    world games/nfsu2/TRACKS/L4RA.BUN
nfsmw    prop  games/nfsmw/TRACKS/STREAML2RA.BUN
nfsmw    car   games/nfsmw/CARS/RX8/GEOMETRY.BIN
nfsmw    world games/nfsmw/TRACKS/L2RA.BUN
"

usage() {
  echo "Usage: $0 <game> <prop|car|track|world> | stop"
  echo
  echo "Samples:"
  echo "$SAMPLES" | sed '/^$/d; s/^/  /'
}

dev_server_up() {
  curl -s -o /dev/null "$DEV_SERVER"
}

# the npm process of the dev server this script started; killing it stops ng serve too
dev_server_pid=

stop_started_dev_server() {
  if [ -n "$dev_server_pid" ] && kill "$dev_server_pid" 2>/dev/null; then
    # until it has exited: a test.sh started right after must not take the dying one for a running dev server
    wait "$dev_server_pid" 2>/dev/null || true
    echo "Dev server stopped"
  fi
}

if [ $# -eq 1 ] && [ "$1" = stop ]; then
  pids=$(lsof -ti "tcp:$DEV_SERVER_PORT" -sTCP:LISTEN || true)
  if [ -n "$pids" ]; then
    kill $pids
    echo "Dev server stopped"
  else
    echo "Dev server is not running"
  fi
  exit 0
fi

if [ $# -ne 2 ]; then
  usage
  exit 1
fi

path=$(echo "$SAMPLES" | awk -v game="$1" -v kind="$2" '$1 == game && $2 == kind { print $3 }')
if [ -z "$path" ]; then
  echo "No $2 sample for $1"
  echo
  usage
  exit 1
fi
if [ ! -f "$path" ]; then
  echo "Missing file $path (games/ is gitignored: copy the game there)"
  exit 1
fi

if ! dev_server_up; then
  if [ ! -d frontend/node_modules ]; then
    echo "Run 'cd frontend && npm install' first"
    exit 1
  fi
  echo "Starting the Angular dev server, log: $DEV_SERVER_LOG"
  (cd frontend && exec nohup npm run start >"$DEV_SERVER_LOG" 2>&1) &
  dev_server_pid=$!
  trap stop_started_dev_server EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  for _ in $(seq 1 300); do
    dev_server_up && break
    sleep 1
  done
  if ! dev_server_up; then
    echo "Dev server didn't start in 5 minutes, see $DEV_SERVER_LOG"
    exit 1
  fi
fi

if [ -n "$dev_server_pid" ]; then
  echo "Opening $path (the dev server stops when the window closes)"
else
  echo "Opening $path (the dev server was already running: it keeps running)"
fi
./.venv/bin/python run.py --dev "$path"
