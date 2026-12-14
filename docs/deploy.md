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

Open http://10.84.185.1:8086 from the LAN, or http://localhost:8086 on the server itself.

## Network access (plain HTTP)

The app is served over plain HTTP on port 8086 for use inside the office LAN. On the server, set in `.env`:

```bash
WEB_BIND_ADDRESS=0.0.0.0
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,10.84.185.1
DJANGO_HTTPS=0
DJANGO_TRUST_X_FORWARDED_FOR=0
```

Allow TCP 8086 in the server firewall (for example `sudo ufw allow from 10.84.0.0/16 to any port 8086 proto tcp`, adjusted to the team's network). Passwords and sessions travel unencrypted, so do not expose port 8086 to the internet. To publish the site outside the LAN, put an HTTPS reverse proxy in front and set `DJANGO_HTTPS=1` (and `DJANGO_TRUST_X_FORWARDED_FOR=1` if the proxy sets that header).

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

Application logs, including imports and sign-in lockouts, go to the container output: `docker compose logs -f web`. Set `DJANGO_LOG_LEVEL=DEBUG` in `.env` for more detail.

New installations start with an empty database. Git does not transfer claim records or accounts from another machine. PostgreSQL data persists in the Compose volume. Do not run `docker compose down -v` if you want to keep it.
