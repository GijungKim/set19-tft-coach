$ErrorActionPreference = 'Continue'
& 'C:\Windows\System32\wsl.exe' -d Ubuntu-22.04 -e bash -lc 'export PATH=/home/<linux-user>/.local/bin:/usr/bin:/bin; export HF_HOME=/mnt/a/tft-training/.cache/hf; cd /mnt/a/tft-training && : > poc/watch.log && rm -f poc/stop-watch && exec .venv/bin/python -u scripts/watch_loop.py --seconds 3600 >> poc/watch.log 2>&1'
