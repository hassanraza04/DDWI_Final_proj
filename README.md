# CloudNine Systems

Group 11 · CSCI-UA 60 Database Design and Implementation

CloudNine is a reporting app for staff at a fictional cloud computing provider. It reads the submitted SQLite database and shows usage, billing, capacity, and reliability for January through June 2026.

## Run locally

From this folder, use Python 3.10 or newer.

```sh
python3 -m pip install -r requirements.txt
python3 app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). The app uses the included `Group11_cloudnine.db` and needs no database server, account, or setup script.

- **Overview** shows monthly charges, usage by region, top clients, invoice collections, and client balances. Pending estimates are shown separately from billed usage. Outstanding balances use July 15, 2026 as the reporting date.
- **Operations** shows reserved capacity, outages, reservation outcomes, and failover recovery. Choose a region and select **Apply** to update the reports together.

## Database and queries

| File | Contents |
| --- | --- |
| `Group11_cloudnine.db` | Ready-to-run SQLite database, with 25 tables and 21,143 rows |
| `Group11_01_schema.sql` and `Group11_02_data.sql` | SQL export to recreate the same database |
| `Group11_03_queries.sql` and `Group11_04_query_results.md` | The 14 milestone queries and their documented results |
| `app.py` | The eight reports used in the final app, with reporting filters and labels |

The ERD shows logical types. The SQLite schema uses `TEXT` for strings and timestamps, `REAL` for decimal values, and `INTEGER` with a `0` or `1` check for boolean flags. All primary keys are required.

To rebuild and run the milestone queries with the SQLite command-line tool, use a new filename:

```sh
sqlite3 cloudnine-rebuilt.db < Group11_01_schema.sql
sqlite3 cloudnine-rebuilt.db < Group11_02_data.sql
sqlite3 -header -column cloudnine-rebuilt.db < Group11_03_queries.sql
```

The final app reports billed usage, pending estimates, collections, and overdue balances separately. Its usage totals therefore follow the definitions on the page and can differ from the broader milestone query results.

## Other requirements

Some requirements are covered by how the existing tables are used, not by separate tables.

- **Grouped resources.** `resource_group` groups related resources into clusters, racks, pools, and failover pairs, and `resource_assignment` can assign a whole group to a reservation. A graphical viewer for these groups is out of scope, since the app only reads and reports on the data.
- **Individual clients.** An individual is stored as a client with one team and one user, so `client_type` does not need its own value for them.
- **Pause, resume, and migration.** Pausing and resuming a deployment are logged in `deployment_event` as `stop` and `restart` events. A migration is recorded in `deployment_resource` as one row with `removed_at` set and a new row with the reason `replacement` for the resource that took over.
- **Projected usage.** Future reservations (`pending` and `confirmed`), counted by resource type and region, are the projected demand. Comparing them with the resources available in each region shows capacity limits ahead of time.
- **Allocation policies.** Which resources go to a reservation is decided by staff. The database records the result in `resource_assignment`, and `staff_id` shows who made the assignment.
- **Emergency, expedited, and off-hours surcharges.** These are recorded in `adjustment` as `manual_charge` rows, and the `reason` says which kind of surcharge it is.
- **Consolidated bills.** A consolidated bill is a client-level query that adds up invoices across all of the client's billing accounts:

```sql
SELECT c.client_name,
       COUNT(DISTINCT b.billing_account_id) AS billing_accounts,
       ROUND(SUM(i.total_amount), 2) AS total_billed,
       ROUND(SUM(i.amount_paid), 2) AS total_paid,
       ROUND(SUM(i.total_amount - i.amount_paid), 2) AS balance
FROM client c
JOIN billing_account b ON b.client_id = c.client_id
JOIN invoice i ON i.billing_account_id = b.billing_account_id
GROUP BY c.client_id, c.client_name
ORDER BY balance DESC;
```

## Final documents

- [Group11_ERD.pdf](Group11_ERD.pdf)
- [Group11_Analysis_Report.pdf](Group11_Analysis_Report.pdf)
- [Group11_Presentation.pdf](Group11_Presentation.pdf)
