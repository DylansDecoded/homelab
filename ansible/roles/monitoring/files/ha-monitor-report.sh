#!/bin/bash
# Tells the monitor whether the newest Home Assistant copy and the disk are healthy.
set -u
set -o pipefail

cred=${CRED_FILE:-/root/.ha-backup-smb}
mount_point=${MOUNT_POINT:-/mnt/ha-nas}
dest=${BACKUP_DIR:-$mount_point/homelab-backups/home-assistant}
header=${HEADER_FILE:-/root/ha-monitor.token}
url=${MONITOR_URL:-http://10.1.20.94:8090}
max_age_min=${MAX_AGE_MIN:-1800}
max_disk=${MAX_DISK:-85}
nas_timeout=${NAS_TIMEOUT:-30}

report() {
  curl -fsS -m 10 --retry 3 -o /dev/null -X POST -H @"$header" \
    "$url/api/v1/endpoints/$1/external?success=$2"
}

# Same options as the nightly job. A read-only mount here would break that job.
mount_backup() {
  if [ ! -f "$cred" ]; then
    return 1
  fi
  # timeout exits 124 when the mount is stuck. Do not try to mount over it.
  timeout "$nas_timeout" mountpoint -q "$mount_point"
  status=$?
  if [ "$status" -eq 0 ]; then
    return 0
  fi
  if [ "$status" -eq 124 ]; then
    return 1
  fi
  mkdir -p "$mount_point"
  timeout "$nas_timeout" mount -t cifs //10.1.20.210/dylan "$mount_point" \
    -o "credentials=$cred,uid=dylan,gid=dylan,file_mode=0600,dir_mode=0700,noserverino"
}

backup=false
if mount_backup; then
  newest=$(timeout "$nas_timeout" find "$dest" -maxdepth 1 -type f -name 'ha-full-*.tar.gz' -printf '%T@ %p\n' | sort -n | tail -n 1 | cut -d' ' -f2-) || newest=
  if [ -n "${newest:-}" ] \
    && [ -n "$(timeout "$nas_timeout" find "$newest" -mmin "-$max_age_min" -print)" ] \
    && timeout "$nas_timeout" gzip -t "$newest"; then
    backup=true
  fi
fi

used=$(df --output=pcent / | tail -n 1 | tr -dc 0-9)
disk=false
# The approved check is over 85 percent, so 85 percent still passes.
if [ -n "$used" ] && [ "$used" -le "$max_disk" ]; then
  disk=true
fi

rc=0
report copies_backup "$backup" || rc=1
report copies_disk "$disk" || rc=1
echo "reported backup=$backup disk=$disk"
exit "$rc"
