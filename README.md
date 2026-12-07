# Basecamp

Trip planning and summit log for backcountry hikers, backpackers, and mountaineers.
Plan a trip around an objective, attach a gear loadout, and log completed summits/trips.

**Stack:** Python 3, Flask, PostgreSQL, Jinja2, Bootstrap 5, gunicorn + nginx on AWS EC2 (Ubuntu).

## Run it locally

1. Install this first (Ubuntu/Debian; on Windows use WSL):
   ```bash
   sudo apt install git python3 python3-venv
   ```
2. Clone and start:
   ```bash
   git clone https://github.com/Aaron03115/Basecamp.git
   cd Basecamp
   ./start.sh
   ```
3. Open http://localhost:5000.

`./start.sh` does everything else for you. It checks Python, installs PostgreSQL with `apt` if
it is missing (it uses `sudo`, so it may ask for your password), starts the server, creates the
`basecamp` database role, the `basecamp` database and a `basecamp_test` database, creates a
virtual environment, installs `requirements.txt`, creates the tables and loads the objectives from `data/seed_objectives.json`,
and starts the app. It is safe to run again.

Options:
- Different database: `DATABASE_URL=postgresql://user:pass@host:5432/dbname ./start.sh`
- Different port: `PORT=8080 ./start.sh`

## Deploy to AWS EC2

You need the server's public IP, your `.pem` key (never commit it), and the login user.

1. Copy the deploy folder to a fresh server and run the one-time setup. This installs
   PostgreSQL, creates the `basecamp` database and role, installs the systemd service, and
   configures nginx:
   ```bash
   scp -i ~/keys/mykey.pem -r deploy ubuntu@<PUBLIC-IP>:~
   ssh -i ~/keys/mykey.pem ubuntu@<PUBLIC-IP>
   sudo bash deploy/setup-ec2.sh
   ```
   Override the DB credentials by exporting `DB_NAME`, `DB_USER`, `DB_PASSWORD` before
   running the script.
2. Commit your work (and tag it, e.g. `git tag -a cp1 -m "Checkpoint 1"`), then from your
   laptop deploy it (needs `rsync`):
   ```bash
   ./deploy/deploy.sh -h <PUBLIC-IP> -i ~/keys/mykey.pem
   ```
   The script refuses to deploy uncommitted changes (use `-f` to override), runs the tests if
   the local test database exists, copies the code, installs dependencies, restarts the
   service, checks `/api/health`, then runs `deploy/smoke-test.sh`, which confirms the public pages
   answer 200, the login-only pages redirect to the login page, and an unknown address gives a 404.
3. Open `http://<PUBLIC-IP>/`. The service is enabled in systemd, so it also comes back
   after `sudo reboot`.
4. Back up the database whenever you like (run on the server; keeps the 14 newest copies):
   ```bash
   bash /opt/basecamp/deploy/backup-db.sh
   ```
   Restore one with `gunzip -c ~/basecamp-backups/<file>.sql.gz | sudo -u postgres psql basecamp`.
   If something goes wrong after a deploy, `sudo journalctl -u basecamp -n 50` shows the app's log.

Make sure the instance's security group allows inbound HTTP (port 80) and SSH (port 22).

## Tests

Tests use `pytest` and always run against the `basecamp_test` database (never your dev data).
`./start.sh` creates it, so after running `./start.sh` once:

```bash
.venv/bin/python -m pytest -q
```

Use a different test database with `TEST_DATABASE_URL=postgresql://... ` (its name must end in
`_test`, because some tests delete data).

One test file per checkpoint (`tests/test_cp1.py` to `test_cp7.py`, plus `test_cp5_extras.py` and
`test_cp6_friends.py`). They cover validation, ownership (one user can never read or change another
user's data), CSRF, the status workflow, weight and Summit Log arithmetic, CSV export safety, security
headers, error pages, and a smoke check that every navigation page loads.

To check a running server (local or deployed) from the outside:

```bash
./deploy/smoke-test.sh 35.88.100.87        # or http://localhost:5000
```

## Pages

| Page | What it does |
|---|---|
| `/objectives` | Browse the objectives library. Search by name or region and filter by region, difficulty and season. Results are paginated. |
| `/objectives/<id>` | Detail page: elevation, difficulty, best season, coordinates, conditions notes, recent trip reports, and a "Plan a trip here" link. |

| `/signup`, `/login`, `/logout` | Accounts. Passwords are stored hashed (never in plain text), forms carry a CSRF token, and logging in starts a fresh session. |
| `/gear` | Your personal gear library (login required): add, edit and delete items with a name, category and weight (oz, lb, g or kg), a total weight with a per-category breakdown, and a category filter. You can only see and change your own items. |

| `/loadouts` | Loadout builder (login required): create named, reusable packing lists with a trip type. |
| `/loadouts/<id>` | Add items from your gear library with quantities, change quantities, remove items, rename, copy or delete the loadout. Total pack weight and a per-category breakdown are computed automatically from the current gear weights. |

| `/trips/plan` | Plan a trip (login required): choose an objective, optionally one of your loadouts, a date and notes. Saved with status "planned". Objective and loadout pages link here with that choice pre-selected. If you already have a trip to the same objective on the same date, it asks you to confirm before saving a second one. |
| `/trips` | My Trips: your trips with objective, loadout and its pack weight, status and notes. Filter by status, sort by date (newest or oldest first), and remove a trip. |
| `/trips/<id>/checklist` | Printable packing checklist for a trip: the loadout's items grouped by category with checkboxes, quantities, weights and the total. Use the browser's print button. |
| `/trips/<id>/calendar.ics` | Downloads the trip as an all-day calendar event (works with Google, Apple and Outlook calendars). |

| `/trips/<id>` | Trip detail: status, loadout and pack weight, notes, checklist and calendar links. While a trip is planned you can edit its date, loadout and notes. Move it through the status workflow (planned, attempted, completed; a trip dated in the future cannot be attempted or completed yet). Once attempted or completed you can add conditions reports. |

| `/friends` | Friends (login required): add a friend by exact email, accept or decline requests, unfriend, and a privacy switch for sharing your gear. Asking for a friend never reveals whether an email has an account. |
| `/trips/<id>/invite` | On your trip's page, invite friends. They answer on My Trips ("Trip invitations") and, once joined, see the trip read-only under "Trips shared with me". |
| `/trips/<id>/partners/<user>/gear` | A trip partner's gear library, read-only. Only people on the same trip can open it, and only while that person has gear sharing turned on (off by default). Unfriending ends shared trips immediately. |

| `/summit-log` | Summit Log and progress (login required): totals for summits, different peaks, attempts, summit rate, summit elevation, highest and latest summit; progress through the objective library overall and by region; your next goals; trips coming up; a log of every completed or attempted trip you can filter by outcome and year. `/summit-log.csv` downloads the same log (respecting the filters) for a spreadsheet. Only your own trips count. |

Conditions reports appear on the objective's page without the author's name. The objective page also
shows a small map (Leaflet with OpenStreetMap tiles, loaded from a CDN, so it needs internet access).

The objective page also shows "Your trips here" for the logged-in user (and a "Summited" badge once you
have completed it), the objectives list puts a check mark next to peaks you have summited, and each
loadout page has a "Plan a trip with this loadout" button.

The navbar links to every page; all pages are built now. (If you add a future page that is not ready,
give its entry in `PAGES` a `"checkpoint": N` key and it shows a "planned for Checkpoint N" placeholder.)

## Styling, accessibility and safety

- Bootstrap 5 plus one small stylesheet, `static/css/site.css` (pine-green accent, stat tiles, table and
  focus styles, print rules). Every page has a skip-to-content link, a visible keyboard focus outline,
  a descriptive `<title>`, a favicon and a mobile-friendly viewport.
- Responses carry `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy` headers, and an
  unexpected server error shows a friendly page instead of a stack trace.
- The CSV export prefixes cells that start with `=`, `+`, `-` or `@` so a spreadsheet never runs them as formulas.

## Accounts and the secret key

Login cookies are signed with a secret key. Set `SECRET_KEY` in the environment to choose one;
otherwise the app creates `instance/secret_key` the first time it runs and reuses it (that folder is
git-ignored and `deploy.sh` never overwrites it, so logins survive redeploys).

## Objective data

Objectives live in `data/seed_objectives.json` (hand-curated: region, difficulty, best season and notes
are written by hand). Every time the app starts, `init_db()` upserts that file into the `objectives`
table by name, so editing the file and redeploying updates the live site without losing anything else.

To add more peaks from OpenStreetMap (run on a machine with internet access, then review and commit):

```bash
python3 scripts/import_osm_peaks.py --dry-run   # see what would be added
python3 scripts/import_osm_peaks.py             # add Colorado peaks of 13,000 ft or more
```

Existing entries are never overwritten. Peak coordinates and elevations from OpenStreetMap are
(c) OpenStreetMap contributors, ODbL.

## Files

| File | Purpose |
|---|---|
| `start.sh` | Installs dependencies, sets up PostgreSQL, and starts the app on any Linux machine |
| `deploy/setup-ec2.sh` | One-time server setup incl. PostgreSQL (runs on the server with sudo) |
| `deploy/basecamp.service` | systemd unit: starts on boot, restarts on crash |
| `deploy/nginx-basecamp.conf` | nginx forwards port 80 to the app |
| `deploy/deploy.sh` | Copies code to the server and restarts it (runs on your laptop) |
| `deploy/smoke-test.sh` | Checks a running server's pages return the right status codes |
| `deploy/backup-db.sh` | Saves a compressed copy of the database (runs on the server) |
| `static/css/site.css` | The site's own styles on top of Bootstrap |
| `app.py`, `schema.sql`, `templates/` | The Flask app, database schema, and pages |
| `data/seed_objectives.json` | The objectives library (loaded into PostgreSQL on startup) |
| `scripts/import_osm_peaks.py` | Optional helper that adds peaks from OpenStreetMap to the seed file |
| `tests/` | pytest suite (grows with each checkpoint) |
