# EstateIQ deployment on AWS

This configuration is for a small EC2 instance running Docker Compose. Review Zillow and each property source's publication terms before transferring data to a hosted environment.

1. Choose an AWS region, set a budget and billing notifications, then check EC2, EBS, public IPv4, and egress prices for that region. RDS is an additional service and cost. Create a dedicated IAM role for the instance through Systems Manager with S3 read rights limited to the deployment data prefix. Use separate administrator and application credentials.
2. Launch an EC2 Linux instance with enough disk space for container layers and the local snapshot files. Attach an encrypted EBS volume or use encrypted root storage. Allow inbound 80 and 443 in the web security group. Use Systems Manager for administration. If using SSH, restrict access to your IP. Point a DNS record at the instance.
3. Install Docker Engine and its Compose plugin from your distribution's approved repository. Transfer the source and the permitted processed SQLite files, for example from a private S3 prefix with block-public-access enabled. Place `market.sqlite3` `nyc-sales.sqlite3` and `property-catalog.sqlite3` under `data/processed/`. Place the trusted historical model artifact in `models/` and its matching evaluation JSON in `reports/`. Preserve snapshots under immutable versioned object keys and record their checksums.
4. Copy `.env.example` to `.env`, set a fresh JWT secret and use `ESTATEIQ_SITE_ADDRESS=your.domain.example` and `ESTATEIQ_SECURE_COOKIE=1`. Limit access to the environment file. Caddy uses ports 80 and 443 for HTTPS certificate issuance and renewal. Keep the environment file outside version control.
5. For managed accounts, create a private PostgreSQL RDS instance, restrict port 5432 to the EC2 app security group, and initialize `database/postgis.sql` once with an authorized database role. Grant the runtime account access to `accounts`, `sessions` and `bookmarks` only. Set `ESTATEIQ_DATABASE_URL` using the RDS hostname and `sslmode=verify-full` with the RDS CA mounted read-only in the API container and `sslrootcert` pointing to its mounted path. For a single local test host, Compose also offers `--profile local-db`. Use a unique PostgreSQL password and set the service hostname in the URL to `db`. Start that service with `docker compose --profile local-db up -d db`. Confirm readiness with `docker compose --profile local-db exec db pg_isready -U estateiq` before using account routes. Sync the optional spatial index with `docker compose exec api python -m backend.spatial`.
6. Run `docker compose config --quiet` and `docker compose up -d --build`. Check the web page and `https://your.domain.example/api/v1/health`. Consult `docker compose logs --tail=100` for problems.
7. Monitor the API health response, HTTP errors, CPU, and disk usage. Configure scheduled RDS snapshots or PostgreSQL dumps and encrypted EBS snapshots. Verify a restore. If using SQLite accounts, back up via a consistent SQLite backup of the application volume. Use CloudWatch alarms for the EC2 status check and disk usage if an agent is configured.
8. To clean up, export needed data and confirm retention first. Then stop or terminate the instance and review leftover storage, RDS snapshots, DNS records, Elastic IPs, logs, and versioned S3 objects. Review Billing and Cost Explorer for remaining charges.

No AWS infrastructure has been provisioned and the local machine lacks Docker or psql, so Compose and the PostGIS migration still need deployment validation.

- [EC2 to RDS connectivity](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/tutorial-connect-ec2-instance-to-rds-database.html)
- [PostGIS on RDS](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Appendix.PostgreSQL.CommonDBATasks.PostGIS.html)
- [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html)


