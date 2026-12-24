# First start makes the 20-clip test's links. Read them with: python benchmark/gate1.py links --base https://your-address
[ -f "$REGENESYS_DATA/gate1.sqlite" ] || python benchmark/gate1.py setup ${GATE1_SETUP:-}
exec python -m station.hosted
