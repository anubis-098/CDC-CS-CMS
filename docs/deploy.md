# Ubuntu Server + Docker Compose

Install Docker Engine with the Compose plugin on Ubuntu.

## First deployment

```bash
git clone https://github.com/anubis-098/CDC-CS-CMS.git
cd CDC-CS-CMS
cp .env.example .env
nano .env
```

Set unique long random values for `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD`. Keep `WEB_BIND_ADDRESS=127.0.0.1` for access from the server itself. For LAN access, set the bind address and add the server IP or hostname to `DJANGO_ALLOWED_HOSTS`.

```bash
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

Open https://localhost:8086 on the server, or `https://<server-ip>:8086` from the LAN.

## HTTPS (port 8086)

The `https` service (Caddy) is the only published port. It serves HTTPS on host port 8086 and forwards to the Django `web` service, which is not published. `compose.yaml` sets `DJANGO_HTTPS=1`, so session and CSRF cookies are sent only over HTTPS. Plain `http://` on port 8086 is refused.

List every name or IP that users type in `.env`, and add the same values (without port) to `DJANGO_ALLOWED_HOSTS`:

```bash
HTTPS_SITES=localhost, 10.84.184.84
HTTPS_DEFAULT_SNI=10.84.184.84
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,10.84.184.84
```

`HTTPS_DEFAULT_SNI` picks the certificate for browsers that connect by IP address. Run `docker compose up -d` after changing these.

Caddy signs the certificate with its own internal CA, so browsers warn until the CA root is trusted. Export the root and install it on each client as a trusted root certificate (Windows: double-click the file, *Install Certificate* → *Local Machine* → *Trusted Root Certification Authorities*):

```bash
docker compose cp https:/data/caddy/pki/authorities/local/root.crt ./cdc-claims-root.crt
```

The CA is kept in the `caddy_data` volume, so the root stays the same across restarts and rebuilds. HSTS is off by default; set `DJANGO_HSTS_SECONDS` only after every client trusts the certificate.

## Updating

```bash
git pull
docker compose up -d --build
```

## Checks and data

```bash
docker compose exec web python manage.py check
docker compose exec web python manage.py test
docker compose logs --tail=100 web init
```

## Backups

```bash
scripts/backup.sh          # writes backups/cdc_claims-YYYYMMDD-HHMMSS.dump, keeps 14 days
scripts/backup.sh 30       # keep 30 days instead
scripts/restore.sh backups/cdc_claims-20261214-020000.dump   # asks before replacing data
```

Run a nightly backup with cron (`crontab -e`):

```cron
0 2 * * * cd /path/to/CDC-CS-CMS && scripts/backup.sh >> backups/backup.log 2>&1
```

Copy `backups/` to another machine or storage regularly, and test a restore on a spare server. On Windows use `.\scripts\backup.ps1`.

## Logs

Application logs, including imports and sign-in lockouts, go to the container output: `docker compose logs -f web` (HTTPS proxy: `docker compose logs -f https`). Set `DJANGO_LOG_LEVEL=DEBUG` in `.env` for more detail.

New installations start with an empty database. Git does not transfer claim records or accounts from another machine. PostgreSQL data persists in the Compose volume. Do not run `docker compose down -v` if you want to keep it.
