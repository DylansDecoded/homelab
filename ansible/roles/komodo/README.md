# Komodo

Opt-in files for a private Komodo dashboard. The site play does not include them. Nothing in this role enrolls a VPN account, opens a public port, or moves a workload.

Core and DocumentDB are for the media Pi. Each Docker host that should appear in the dashboard gets its own Periphery agent, which connects out to Core. The agent group in inventory is empty until a live pilot is approved.

## Access

Home-and-away only. Set `komodo_vpn_address` to an address already assigned on the Core host. The play refuses an empty address, a hostname, all interfaces, loopback, the house LAN `10.1.20.0/24`, and a public address. It does not install Tailscale or any other VPN. If no private VPN address is assigned, enrollment needs a separate approval.

Core listens with its own TLS certificate on that address, port 9120, and nowhere else. The database port is not published. Periphery publishes no port and binds its unused listen address to loopback. Sign-in is local, registration is off, and external login providers are off. Automatic updates are not enabled: this role creates no stack, and the image poll interval is one day. Run a poll from the dashboard when a pilot needs it.

Komodo cannot force a second factor from a setting. The agent play refuses to start until `komodo_two_factor_confirmed` is true. Turn on TOTP or a passkey for the only user before setting that.

## Images

Pinned linux/arm64 digests. The Core tag is `2.4.0`, not `v2.4.0`.

| Image | Digest |
| --- | --- |
| `ghcr.io/moghtech/komodo-core` | `sha256:65f4a1ee853be550f149459f4ac54818285f6662b1ce6d6e265046d06a829f57` |
| `ghcr.io/documentdb/documentdb/documentdb-local` | `sha256:eb8eec260d56a42ada2c23ae25d9816c21963a54c0cb1ce72082fbbedd8504b3` |
| `ghcr.io/moghtech/komodo-periphery` | `sha256:7fd0bf0abcd2ee9054fcb8f422c53a56110cdff8b3a8595caf4b19738e09d08f` |

Core is limited to 500 MB and the database to 1000 MB. The agent cap is 512 MB. Container logs rotate at 10 MB, three files. The database image's usage telemetry is off. The media Pi also runs other services, including a planned monitor, so these caps leave that memory alone.

## Secrets

Create the files on the hosts before the play runs. `install` replaces a file, so use it only to create one that is not there yet.

On the media Pi:

```bash
sudo install -d -m 700 /opt/docker/komodo
sudo install -m 600 -o root -g root /dev/null /opt/docker/komodo/secrets.env
```

Fill it from `files/secrets.env.example`. `admin`, `changeme`, `a_random_secret` and `a_random_jwt_secret` are refused. Database user and password are letters and digits only.

On an agent host, after the Core certificate exists:

```bash
sudo install -d -m 700 /opt/docker/komodo-periphery
sudo install -m 600 -o root -g root /dev/null /opt/docker/komodo-periphery/secrets.env
sudo install -m 644 -o root -g root /path/to/cert.pem /opt/docker/komodo-periphery/core.crt
```

Fill the agent file from `files/periphery.secrets.env.example`. Copy the certificate, not the private key. Create the onboarding key in the dashboard, put it in the file, run the agent play, then remove the key and set `PERIPHERY_ALREADY_ONBOARDED=true`.

Pass the VPN address only for that run. Do not commit it.

```bash
ansible-playbook playbooks/komodo.yaml -e komodo_vpn_address=ADDRESS
```

The agent play also needs `-e komodo_two_factor_confirmed=true` after the second factor is on. Add hosts to `komodo_agents` only when a live pilot is approved.

## Keys and restore

Core writes `encryption.key` and `core.key` under `/opt/docker/komodo/core-keys`. That directory is not mounted into Periphery. The play copies both keys to `/var/backups/komodo/keys`, which is separate from `/var/backups/komodo/database`. Copy the key backup off the Pi as well. A database dump without the same encryption key cannot be read, and a copy of the key stored with the dump reveals the secrets in it.

`/usr/local/sbin/komodo-restore` checks those paths and prints the restore order. It copies the keys back only with `--apply`. It does not drop the database, pass secrets on the command line, or start containers. After the keys are back, restore the dump with `km database restore` inside the Core image, using a fresh target database if the old one already has documents. Then start Core and confirm an agent reconnects before any deploy.

## What this role does not do

Periphery can control Docker on a host where it runs. Treat that as host administrator access. This role does not adopt SearXNG or any other current container. Ansible keeps Core, the database, the agents, host configuration, and every workload that has not been handed over. A live install, a pilot, and a workload move each need their own approval.
