"""Checkpoint 7 tests: Summit Log / progress page, CSV export, site-wide polish and smoke checks."""
import datetime
import re

import pytest

import app as basecamp_app
from helpers import delete_test_users, post, signup


@pytest.fixture(autouse=True)
def cleanup():
    yield
    delete_test_users()


@pytest.fixture()
def other_client():
    return basecamp_app.app.test_client()


def day(offset):
    return (datetime.date.today() + datetime.timedelta(days=offset)).isoformat()


def q(sql, *params):
    with basecamp_app.get_db_connection() as conn:
        return conn.execute(sql, params).fetchall()


def obj(name):
    return q("SELECT id, elevation_ft FROM objectives WHERE name = %s", name)[0]


def user_id(email):
    return q("SELECT id FROM users WHERE email = %s", email)[0]["id"]


def add_trip(email, name, status, trip_date, notes=None):
    """Insert a trip straight into the database (setup shortcut that skips the workflow rules)."""
    with basecamp_app.get_db_connection() as conn:
        row = conn.execute(
            "INSERT INTO trips (user_id, objective_id, trip_date, status, notes) VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (user_id(email), obj(name)["id"], trip_date, status, notes),
        ).fetchone()
        conn.commit()
    return row["id"]


def page(client, url="/summit-log"):
    resp = client.get(url)
    assert resp.status_code == 200, (url, resp.status_code)
    return resp.get_data(as_text=True)


def stat(html, stat_id):
    m = re.search(rf'id="{stat_id}"[^>]*>(.*?)</div>', html, re.S)
    assert m, stat_id
    return re.sub(r"<[^>]+>", "", m.group(1)).strip()


def log_rows(html):
    """Objective names in the log table, in order."""
    body = html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    return re.findall(r'<a href="/trips/\d+">([^<]+)</a>', body)


@pytest.fixture()
def hiker(client):
    email = signup(client, "Summit Hiker")
    # 3 summits (2 different peaks), 1 attempt, 1 planned (future) trip.
    add_trip(email, "Mount Elbert", "completed", "2024-07-04")
    add_trip(email, "Mount Elbert", "completed", "2025-08-01")
    add_trip(email, "Mount Massive", "attempted", "2025-07-10")
    add_trip(email, "Mount Harvard", "completed", "2025-09-02")
    add_trip(email, "Mount Princeton", "planned", day(40))
    return email


# --- access ----------------------------------------------------------------------
def test_summit_log_requires_login(client):
    for url in ("/summit-log", "/summit-log.csv"):
        resp = client.get(url)
        assert resp.status_code == 302 and "/login" in resp.headers["Location"], url


def test_summit_log_is_a_real_page_now(client):
    signup(client)
    html = page(client)
    assert "<h1" in html and "Summit Log" in html and "planned for Checkpoint" not in html


# --- numbers ---------------------------------------------------------------------
def test_empty_state_for_a_new_user(client):
    signup(client)
    html = page(client)
    assert "summit-empty" in html and "Nothing logged yet" in html
    assert stat(html, "stat-summits") == "0" and stat(html, "stat-peaks") == "0"
    assert stat(html, "stat-success") == "-" and stat(html, "stat-highest") == "-"
    assert "export-csv" not in html and "summit-table" not in html


def test_stats_count_summits_peaks_attempts_and_rate(client, hiker):
    html = page(client)
    assert stat(html, "stat-summits") == "3"
    assert stat(html, "stat-peaks") == "2"          # Elbert twice counts once
    assert stat(html, "stat-attempts") == "1"
    assert stat(html, "stat-success") == "75%"      # 3 of 4 tries
    expected = obj("Mount Elbert")["elevation_ft"] + obj("Mount Harvard")["elevation_ft"]
    assert stat(html, "stat-elevation") == f"{expected:,} ft"
    assert "Mount Elbert" in stat(html, "stat-highest")
    assert "Mount Harvard" in stat(html, "stat-latest")   # latest summit is 2025-09-02


def test_planned_trips_are_not_in_the_log_but_show_up_next(client, hiker):
    html = page(client)
    assert "Mount Princeton" not in log_rows(html)
    assert "up-next" in html and "Mount Princeton" in html.split('id="up-next"', 1)[1].split("</ul>", 1)[0]


def test_past_planned_trips_are_not_listed_as_up_next(client):
    email = signup(client)
    add_trip(email, "Mount Princeton", "planned", day(-10))
    assert 'id="up-next"' not in page(client)


def test_library_progress_numbers(client, hiker):
    html = page(client)
    total = q("SELECT COUNT(*) AS n FROM objectives")[0]["n"]
    assert f"<strong>2</strong> of <strong>{total}</strong>" in html
    pct = round(100 * 2 / total)
    assert f'aria-valuenow="{pct}"' in html
    # Sawatch Range holds Elbert, Massive and Harvard: 2 of them summited.
    sawatch_total = q("SELECT COUNT(*) AS n FROM objectives WHERE region = 'Sawatch Range'")[0]["n"]
    block = html.split('id="region-progress"', 1)[1].split("</ul>", 1)[0]
    assert f"2 / {sawatch_total}" in block
    goals = html.split('id="next-goals"', 1)[1].split("</ul>", 1)[0]
    assert "Mount Elbert" not in goals and "Mount Harvard" not in goals
    assert goals.count("<li") == 5


def test_summits_by_year_line(client, hiker):
    html = page(client)
    line = re.sub(r"<[^>]+>", "", html.split('id="by-year"', 1)[1].split("</p>", 1)[0])
    assert "2025: 2" in line and "2024: 1" in line
    assert line.index("2025") < line.index("2024")


def test_only_your_own_trips_are_counted(client, other_client, hiker):
    signup(other_client, "Someone Else")
    html = page(other_client)
    assert stat(html, "stat-summits") == "0" and "summit-table" not in html


def test_trips_shared_with_you_do_not_count_as_your_summits(client, other_client, hiker):
    email2 = signup(other_client, "Partner")
    tid = q("SELECT id FROM trips WHERE user_id = %s AND status = 'completed' LIMIT 1", user_id(hiker))[0]["id"]
    with basecamp_app.get_db_connection() as conn:
        conn.execute("INSERT INTO trip_participants (trip_id, user_id, status) VALUES (%s, %s, 'joined')",
                     (tid, user_id(email2)))
        conn.commit()
    assert stat(page(other_client), "stat-summits") == "0"


# --- table and filters -----------------------------------------------------------
def test_log_lists_newest_first(client, hiker):
    rows = log_rows(page(client))
    assert rows == ["Mount Harvard", "Mount Elbert", "Mount Massive", "Mount Elbert"]


def test_show_filters(client, hiker):
    assert log_rows(page(client, "/summit-log?show=summits")) == ["Mount Harvard", "Mount Elbert", "Mount Elbert"]
    assert log_rows(page(client, "/summit-log?show=attempts")) == ["Mount Massive"]
    html = page(client, "/summit-log?show=attempts")
    assert stat(html, "stat-summits") == "3"   # the tiles always show your totals, not the filtered view


def test_year_filter_and_invalid_values_fall_back(client, hiker):
    assert log_rows(page(client, "/summit-log?year=2024")) == ["Mount Elbert"]
    assert len(log_rows(page(client, "/summit-log?year=2025"))) == 3
    assert len(log_rows(page(client, "/summit-log?year=1999"))) == 4        # year with no trips: ignored
    assert len(log_rows(page(client, "/summit-log?show=hacked&year=%27%3Bdrop"))) == 4


def test_combined_filters_and_empty_result_message(client, hiker):
    assert log_rows(page(client, "/summit-log?show=attempts&year=2025")) == ["Mount Massive"]
    html = page(client, "/summit-log?show=attempts&year=2024")
    assert "No entries match those filters" in html


def test_undated_trip_is_listed_under_undated(client):
    email = signup(client)
    add_trip(email, "Mount Elbert", "completed", None)
    html = page(client)
    assert 'value="undated"' in html and len(log_rows(page(client, "/summit-log?year=undated"))) == 1


def test_report_checkmark(client, hiker):
    tid = q("SELECT id FROM trips WHERE user_id = %s AND status = 'attempted'", user_id(hiker))[0]["id"]
    assert post(client, f"/trips/{tid}/reports", conditions_text="Whiteout above treeline").status_code == 302
    body = page(client).split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    rows = body.split("<tr>")
    assert "&#10003;" in [r for r in rows if "Mount Massive" in r][0]
    assert "&#10003;" not in [r for r in rows if "Mount Harvard" in r][0]


# --- end to end ------------------------------------------------------------------
def test_marking_a_trip_completed_adds_it_to_the_log(client):
    signup(client)
    oid = obj("Mount Elbert")["id"]
    assert post(client, "/trips/plan", objective_id=str(oid), loadout_id="", trip_date=day(-5), notes="").status_code == 302
    assert stat(page(client), "stat-summits") == "0"
    tid = q("SELECT id FROM trips ORDER BY id DESC LIMIT 1")[0]["id"]
    assert post(client, f"/trips/{tid}/status", status="completed").status_code == 302
    html = page(client)
    assert stat(html, "stat-summits") == "1" and log_rows(html) == ["Mount Elbert"]


def test_objective_pages_mark_summited_peaks(client, hiker):
    elbert, massive = obj("Mount Elbert")["id"], obj("Mount Massive")["id"]
    assert "summited-badge" in page(client, f"/objectives/{elbert}")
    assert "summited-badge" not in page(client, f"/objectives/{massive}")     # only attempted
    listing = page(client, "/objectives?q=Elbert")
    assert 'aria-label="Summited"' in listing
    assert 'aria-label="Summited"' not in page(client, "/objectives?q=Massive")


def test_logged_out_objective_list_has_no_summit_marks(client):
    assert 'aria-label="Summited"' not in page(client, "/objectives")


# --- CSV export ------------------------------------------------------------------
def test_csv_export(client, hiker):
    resp = client.get("/summit-log.csv")
    assert resp.status_code == 200 and resp.mimetype == "text/csv"
    assert "attachment" in resp.headers["Content-Disposition"]
    lines = resp.get_data(as_text=True).strip().splitlines()
    assert lines[0] == "date,status,objective,region,elevation_ft,difficulty,notes"
    assert len(lines) == 5
    assert lines[1].startswith("2024-07-04,completed,Mount Elbert")      # oldest first
    assert lines[-1].startswith("2025-09-02,completed,Mount Harvard")


def test_csv_respects_filters(client, hiker):
    text = client.get("/summit-log.csv?show=attempts").get_data(as_text=True).strip().splitlines()
    assert len(text) == 2 and "Mount Massive" in text[1]
    assert len(client.get("/summit-log.csv?year=2024").get_data(as_text=True).strip().splitlines()) == 2


def test_csv_only_contains_your_trips(client, other_client, hiker):
    signup(other_client, "Other")
    assert len(other_client.get("/summit-log.csv").get_data(as_text=True).strip().splitlines()) == 1


def test_csv_blocks_spreadsheet_formulas(client):
    email = signup(client)
    add_trip(email, "Mount Elbert", "completed", "2025-01-01", notes='=HYPERLINK("http://evil.example","x")')
    add_trip(email, "Mount Massive", "completed", "2025-01-02", notes="+1+1")
    body = client.get("/summit-log.csv").get_data(as_text=True)
    assert "'=HYPERLINK" in body and "'+1+1" in body
    assert ",=HYPERLINK" not in body and ',"=HYPERLINK' not in body


@pytest.mark.parametrize("raw,expected", [
    ("=1+1", "'=1+1"), ("+5", "'+5"), ("-2", "'-2"), ("@sum", "'@sum"), ("fine", "fine"), (None, ""), (12, "12"),
])
def test_csv_safe_helper(raw, expected):
    assert basecamp_app.csv_safe(raw) == expected


def test_csv_commas_and_quotes_are_escaped(client):
    import csv
    import io
    email = signup(client)
    add_trip(email, "Mount Elbert", "completed", "2025-01-01", notes='cold, "windy", long day')
    rows = list(csv.reader(io.StringIO(client.get("/summit-log.csv").get_data(as_text=True))))
    assert rows[1][-1] == 'cold, "windy", long day'


# --- polish: styling, headers, errors, smoke --------------------------------------
def test_stylesheet_is_served_and_linked(client):
    html = page(client, "/")
    assert "/static/css/site.css" in html
    css = client.get("/static/css/site.css")
    assert css.status_code == 200 and "text/css" in css.mimetype and "--bc-accent" in css.get_data(as_text=True)


def test_every_page_has_title_skip_link_favicon_and_main(client):
    for url in ("/", "/objectives", "/login", "/signup"):
        html = page(client, url)
        assert re.search(r"<title>[^<]+ \| Basecamp</title>", html), url
        assert 'href="#main"' in html and 'id="main"' in html, url
        assert 'rel="icon"' in html, url
        assert 'name="viewport"' in html, url


def test_security_headers_present(client):
    resp = client.get("/")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "Referrer-Policy" in resp.headers
    assert client.get("/no-such-page").headers["X-Content-Type-Options"] == "nosniff"


def test_unexpected_errors_show_a_friendly_page_not_a_stack_trace(client):
    signup(client)
    original = basecamp_app.load_summit_rows
    basecamp_app.load_summit_rows = lambda *a, **k: 1 / 0
    basecamp_app.app.config["PROPAGATE_EXCEPTIONS"] = False
    try:
        resp = client.get("/summit-log")
    finally:
        basecamp_app.load_summit_rows = original
        basecamp_app.app.config["PROPAGATE_EXCEPTIONS"] = None
    body = resp.get_data(as_text=True)
    assert resp.status_code == 500 and "Something went wrong" in body
    assert "ZeroDivisionError" not in body and "Traceback" not in body


def test_404_page_is_friendly(client):
    resp = client.get("/definitely-not-here")
    assert resp.status_code == 404 and "<html" in resp.get_data(as_text=True)


def test_home_page_changes_with_login_state(client):
    assert "Create an account" in page(client, "/") and "My Summit Log" not in page(client, "/")
    signup(client)
    html = page(client, "/")
    assert "My Summit Log" in html and "Create an account" not in html


def test_every_navigation_page_loads_when_logged_in(client):
    signup(client)
    for p in basecamp_app.PAGES:
        assert client.get(p["path"]).status_code == 200, p["path"]
        assert "checkpoint" not in p, p            # no placeholder pages are left
    oid = obj("Mount Elbert")["id"]
    for url in (f"/objectives/{oid}", "/api/health", "/summit-log.csv"):
        assert client.get(url).status_code == 200, url


def test_logged_out_pages_never_error(client):
    for p in basecamp_app.PAGES:
        assert client.get(p["path"]).status_code in (200, 302), p["path"]
    assert client.get("/api/health").get_json() == {"status": "ok"}


def test_navigation_marks_the_current_page(client):
    signup(client)
    html = page(client)
    assert re.search(r'class="nav-link active" href="/summit-log"', html)
