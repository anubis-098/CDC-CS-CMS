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

Open http://localhost:8085 on the server, or use its configured address from the LAN.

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

New installations start with an empty database. Git does not transfer claim records or accounts from another machine. PostgreSQL data persists in the Compose volume. Do not run `docker compose down -v` if you want to keep it.
