"""Run from backend/: python -m core.automation.cli ..."""
import argparse
import json
import logging
import sys

from core.automation.calendar import KINDS, latest_due, validate_period


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('plan')
    tick = sub.add_parser('tick')
    tick.add_argument('--budget-seconds', type=int, default=480)
    tick.add_argument('--no-schedule', action='store_true')
    run = sub.add_parser('run')
    run.add_argument('kind', choices=KINDS)
    run.add_argument('--period')
    run.add_argument('--budget-seconds', type=int, default=480)
    resume = sub.add_parser('resume')
    resume.add_argument('job_id')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    if args.command == 'plan':
        print(json.dumps({kind: {'period': latest_due(kind)[0], 'scheduled_at': latest_due(kind)[1].isoformat()} for kind in KINDS}, indent=2))
        return 0
    from core.automation import runner, store
    if args.command == 'run':
        job = runner.launch(args.kind, args.period)
        result = runner.tick(budget_seconds=args.budget_seconds, scheduled=False, only_job=job['id'])
    elif args.command == 'resume':
        job = store.resume(args.job_id)
        result = runner.tick(scheduled=False, only_job=job['id'])
    else:
        result = runner.tick(budget_seconds=args.budget_seconds, scheduled=not args.no_schedule)
    print(json.dumps(result, ensure_ascii=False))
    # Signal blockers only after the finite round has processed the other items.
    # Subsequent passes do not resubmit those terminal blocked items.
    return 1 if result['status'] == 'failed' else 2 if result['status'] == 'partial' else 0


if __name__ == '__main__':
    sys.exit(main())
