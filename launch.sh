#!/bin/bash
# fully detach the server from the calling shell's process group
cd /workspace/chipmat_discovery
pkill -f "server.py 8080" 2>/dev/null
sleep 1
setsid nohup python3 website/server.py 8080 > /tmp/chipmat_web.log 2>&1 < /dev/null &
# disown so it survives this script exiting
disown
echo "server launched, detached (pid in /tmp)"
