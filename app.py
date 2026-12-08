"""Read-only reports for the CloudNine Systems course project."""

import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Flask, render_template, request

app = Flask(__name__)
DATABASE = Path(__file__).with_name("Group11_cloudnine.db")
AS_OF = "2026-07-15"


@app.template_filter()
def dollars(value):
    if value is None:
        return "N/A"
    return f"${value:,.2f}"


@app.get("/")
def overview():
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        monthly = db.execute("""
            SELECT strftime('%Y-%m', period_start) AS month,
                   SUM(CASE WHEN charge_status = 'billed' THEN amount ELSE 0 END) AS billed,
                   SUM(CASE WHEN charge_status = 'pending' AND is_estimate = 1
                            THEN amount ELSE 0 END) AS estimated
            FROM usage_record
            WHERE period_start >= '2026-01-01' AND period_start < '2026-07-01'
            GROUP BY month ORDER BY month
        """).fetchall()
        regions = db.execute("""
            SELECT r.region_name,
                   SUM(CASE WHEN u.period_start < '2026-04-01'
                            AND u.charge_status = 'billed' THEN u.amount ELSE 0 END) AS q1_billed,
                   SUM(CASE WHEN u.period_start >= '2026-04-01'
                            AND u.charge_status = 'billed' THEN u.amount ELSE 0 END) AS q2_billed,
                   SUM(CASE WHEN u.period_start >= '2026-04-01'
                            AND u.charge_status = 'pending' AND u.is_estimate = 1
                            THEN u.amount ELSE 0 END) AS q2_estimated
            FROM usage_record u
            JOIN deployment_owner o ON o.deployment_id = u.deployment_id
            JOIN region r ON r.region_id = o.region_id
            WHERE u.period_start >= '2026-01-01' AND u.period_start < '2026-07-01'
            GROUP BY r.region_id
            ORDER BY q2_billed DESC, r.region_name
        """).fetchall()
        clients = db.execute("""
            SELECT c.client_name, c.discount_pct,
                   SUM(u.amount) * (1 - c.discount_pct / 100.0) AS net_billed
            FROM usage_record u
            JOIN deployment_owner o ON o.deployment_id = u.deployment_id
            JOIN client c ON c.client_id = o.client_id
            WHERE u.charge_status = 'billed'
              AND u.period_start >= '2026-01-01' AND u.period_start < '2026-07-01'
            GROUP BY c.client_id ORDER BY net_billed DESC, c.client_name LIMIT 5
        """).fetchall()
        balances = db.execute("""
            SELECT c.client_name, COUNT(*) AS invoices,
                   SUM(i.total_amount - i.amount_paid) AS outstanding,
                   SUM(CASE WHEN i.due_date < ?
                            THEN i.total_amount - i.amount_paid ELSE 0 END) AS past_due
            FROM invoice i
            JOIN billing_account b ON b.billing_account_id = i.billing_account_id
            JOIN client c ON c.client_id = b.client_id
            WHERE i.total_amount > i.amount_paid AND i.period_end < ?
            GROUP BY c.client_id ORDER BY past_due DESC, outstanding DESC, c.client_name
        """, (AS_OF, AS_OF)).fetchall()
        collections = db.execute("""
            SELECT strftime('%Y-%m', period_start) AS month, COUNT(*) AS invoices,
                   SUM(total_amount) AS invoiced, SUM(amount_paid) AS collected
            FROM invoice
            WHERE period_start >= '2026-01-01' AND period_start < '2026-07-01'
            GROUP BY month ORDER BY month
        """).fetchall()

    return render_template(
        "overview.html",
        monthly=monthly,
        regions=regions,
        clients=clients,
        balances=balances,
        collections=collections,
        billed=sum(row["billed"] for row in monthly),
        estimated=sum(row["estimated"] for row in monthly),
        past_due=sum(row["past_due"] for row in balances),
        chart_max=max((row["billed"] + row["estimated"] for row in monthly), default=1) or 1,
    )


@app.get("/operations")
def operations():
    region_id = request.args.get("region", default=None, type=int)
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        regions = db.execute("SELECT region_id, region_name FROM region ORDER BY region_name").fetchall()
        if region_id not in {row["region_id"] for row in regions}:
            region_id = None

        centers = db.execute("""
            WITH capacity AS (
                SELECT s.dc_id, COUNT(DISTINCT s.resource_id) AS resources,
                       SUM(COALESCE((strftime('%s', MIN(a.assigned_to, '2026-07-01 00:00:00'))
                                   - strftime('%s', MAX(a.assigned_from, '2026-04-01 00:00:00')))
                                    / 3600.0, 0)) AS hours
                FROM resource s
                LEFT JOIN resource_assignment a ON a.resource_id = s.resource_id
                 AND a.assigned_from < '2026-07-01 00:00:00'
                 AND a.assigned_to > '2026-04-01 00:00:00'
                GROUP BY s.dc_id
            ),
            incidents AS (
                SELECT s.dc_id, COUNT(*) AS outages,
                       AVG((strftime('%s', l.end_time) - strftime('%s', l.start_time)) / 60.0) AS repair_minutes
                FROM resource_status_log l
                JOIN resource s ON s.resource_id = l.resource_id
                WHERE l.status = 'outage'
                  AND l.start_time >= '2026-01-01' AND l.start_time < '2026-07-01'
                GROUP BY s.dc_id
            )
            SELECT dc.dc_name, dc.city, r.region_name, COALESCE(c.resources, 0) AS resources,
                   ROUND(100.0 * c.hours / NULLIF(c.resources * 2184, 0), 1) AS reserved_pct,
                   COALESCE(i.outages, 0) AS outages, ROUND(i.repair_minutes) AS repair_minutes
            FROM data_center dc
            JOIN availability_zone z ON z.zone_id = dc.zone_id
            JOIN region r ON r.region_id = z.region_id
            LEFT JOIN capacity c ON c.dc_id = dc.dc_id
            LEFT JOIN incidents i ON i.dc_id = dc.dc_id
            WHERE (? IS NULL OR r.region_id = ?)
            ORDER BY r.region_name, dc.dc_name
        """, (region_id, region_id)).fetchall()
        reservations = db.execute("""
            SELECT c.client_type, COUNT(DISTINCT r.reservation_id) AS reservations,
                   SUM(r.status = 'cancelled') AS cancelled,
                   SUM(r.status = 'cancelled' AND EXISTS (
                       SELECT 1 FROM reservation_change rc
                       WHERE rc.reservation_id = r.reservation_id
                         AND rc.change_type = 'cancel' AND rc.status = 'approved'
                         AND LOWER(TRIM(rc.new_value)) = 'cancelled - no capacity'
                   )) AS capacity_cancellations
            FROM reservation r
            JOIN project p ON p.project_id = r.project_id
            JOIN team t ON t.team_id = p.team_id
            JOIN client c ON c.client_id = t.client_id
            WHERE r.start_time >= '2026-01-01' AND r.start_time < '2026-07-01'
              AND (? IS NULL OR r.region_id = ?)
            GROUP BY c.client_type ORDER BY reservations DESC, c.client_type
        """, (region_id, region_id)).fetchall()
        failovers = db.execute("""
            SELECT rt.category, COUNT(*) AS failovers,
                   ROUND(AVG((strftime('%s', dr.added_at) - strftime('%s', a.assigned_from)) / 60.0))
                        AS recovery_minutes
            FROM resource_assignment a
            JOIN reservation r ON r.reservation_id = a.reservation_id
            JOIN deployment d ON d.reservation_id = r.reservation_id
            JOIN deployment_resource dr ON dr.deployment_id = d.deployment_id
                  AND dr.resource_id = a.resource_id AND dr.reason = 'replacement'
                  AND dr.added_at >= a.assigned_from AND dr.added_at < a.assigned_to
            JOIN resource s ON s.resource_id = a.resource_id
            JOIN resource_type rt ON rt.type_id = s.type_id
            WHERE a.reason = 'failover'
              AND a.assigned_from >= '2026-01-01' AND a.assigned_from < '2026-07-01'
              AND (? IS NULL OR r.region_id = ?)
            GROUP BY rt.category ORDER BY failovers DESC, rt.category
        """, (region_id, region_id)).fetchall()

    return render_template("operations.html", regions=regions, selected_region=region_id,
                           centers=centers, reservations=reservations, failovers=failovers)


if __name__ == "__main__":
    app.run(port=5000)
