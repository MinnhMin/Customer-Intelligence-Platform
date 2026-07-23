import argparse
from datetime import date

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.config import Settings
from customer_intelligence.pipelines.sprint1 import run_sprint1


def main() -> None:
    parser = argparse.ArgumentParser(description="Customer Intelligence Sprint 1 CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run = subparsers.add_parser("run-sprint1")
    run.add_argument("--as-of-date", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    settings = Settings()
    if args.command == "run-sprint1":
        with TeamAClient(settings.team_a_base_url, settings.team_a_timeout_seconds) as client:
            print(run_sprint1(client, settings.raw_snapshot_dir, settings.output_dir, settings.report_dir, args.as_of_date))


if __name__ == "__main__":
    main()
