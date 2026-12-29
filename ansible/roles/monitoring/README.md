# Monitoring

One Gatus container on the media Pi, and one hourly script on the Home Assistant Pi.

The container is `twinproduction/gatus:v5.38.0`. It stores history in SQLite, restarts unless stopped, and publishes port 8090 to the container port 8080. Its DNS servers are public, so an alert can still leave when house DNS is down. The status page has no sign-in and is only for the home network.

## Checks

| Check | Timing | Alert priority |
| --- | --- | --- |
| Home Assistant `http://10.1.20.90:8123/` returns 200 | Every minute, 3 failures to open, 2 successes to close | 5 |
| House DNS, `10.1.20.91` asked for `hass.internal`, response code `NOERROR` only | Same | 5 |
| NAS `10.1.20.210` accepts TCP 445 | Same | 3 |
| `hass.robsonhome.cloud` connects and has more than 336 hours of certificate life | Same | 3 |
| Newest backup | External report, 90-minute heartbeat, threshold 1 | 3 |
| Home Assistant Pi disk | External report, no heartbeat, threshold 1 | 3 |

The web name is mapped to `10.1.20.92` in the container. A DNS or Home Assistant fault does not open a second alert, and the certificate check does not require a status code. Comparing the DNS answer to an address would print that address in the alert, so the check does not.

Alerts go to ntfy, send an all-clear, and repeat every 24 hours. The monitor also requests the healthchecks.io ping URL every 5 minutes. Create that check with a 5-minute period and 15 minutes of grace, and alert through ntfy and email. The ping URL is not in Git.

A quiet backup report is noticed after 1.5 to 3 hours, because Gatus checks silence once per heartbeat interval. The disk endpoint has no heartbeat, so a quiet script opens the backup alert only.

## Secrets

The monitor directory does not exist until the play creates it. Create it first, then fill the secrets file there:

```bash
sudo mkdir -p /opt/docker/monitoring
sudo cp .env.example /opt/docker/monitoring/.env
sudo chmod 600 /opt/docker/monitoring/.env
sudo chown root:root /opt/docker/monitoring/.env
```

Copy `files/ha-monitor.token.example` to `/root/ha-monitor.token` on the Home Assistant Pi, mode `0600`, owner root. Fill the values in both files on the Pis. The example files have no values, and the filled files are not committed.

ntfy needs no app key. The topic is the channel name. An ntfy token is optional and, if set, must start with `tk_`. `EXTERNAL_TOKEN` must match the bearer value in the token file. The hourly script reads that header from the file and does not put it on the command line.

## Hourly script

`/etc/cron.d/ha-monitor` runs `/usr/local/sbin/ha-monitor-report.sh` at minute 40 as root. If `/mnt/ha-nas` is not mounted, the script mounts `//10.1.20.210/dylan` with the nightly job's options: `credentials=/root/.ha-backup-smb,uid=dylan,gid=dylan,file_mode=0600,dir_mode=0700,noserverino`. It does not mount read-only, because that would break the nightly job. It does not install packages and does not change the nightly job.

The newest `ha-full-*.tar.gz` in `homelab-backups/home-assistant` passes when it is under 1,800 minutes old and `gzip -t` succeeds. Disk use of `/` fails when it is over 85 percent. NAS reads, including the check for an existing mount, are wrapped in `timeout`.

## Playbook

`playbooks/monitoring.yaml` installs the container on `pi-media` and the hourly script on `pi-homeauto`. Run it only after the two secret files exist. Removing the pilot is deleting the container, the script, and the schedule line, then deleting the alert channel and the outside account.
