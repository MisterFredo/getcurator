"""Schedule the Editorial queue through the existing durable runner."""

import os
from datetime import date, datetime, time, timedelta

from core.automation import calendar, store

KIND = "editorial_monday"


def latest_due(at):
    local = at.astimezone(calendar.PARIS)
    monday = local.date() - timedelta(days=local.weekday())
    scheduled = datetime.combine(monday, time(7), calendar.PARIS)
    if local < scheduled:
        scheduled -= timedelta(days=7)
    return (scheduled.date() - timedelta(days=7)).isoformat(), scheduled


def schedule(at, activation):
    if os.getenv("AUTOMATION_EDITORIAL_MONDAY_ENABLED", "false").lower() != "true":
        return
    cursors = activation["cursors"]
    cursor = datetime.fromisoformat(cursors[KIND]) if KIND in cursors else at - timedelta(minutes=15)
    if at < cursor:
        return
    period, scheduled = latest_due(at)
    if cursor < scheduled <= at:
        store.create(KIND, period, origin="cron")
    cursors[KIND] = at.isoformat()
    store.write("schedule.json", activation)


def turn(job, item):
    from core.automation.adapters import Attention, Waiting
    from core.editorial import monday_queue, review_history
    from core.editorial.repository import _rows

    end = (date.fromisoformat(job["period"]) + timedelta(days=6)).isoformat()
    state = monday_queue.read(end)
    if state is None:
        rows = _rows(f"""SELECT REVIEW_ID AS id FROM `{review_history.TABLE}`
            WHERE WEEK_END=DATE(@week) AND RESULT_JSON IS NOT NULL
            ORDER BY CREATED_AT DESC, REVIEW_ID DESC LIMIT 1""", {"week": end})
        if not rows:
            raise Waiting(f"La revue clôturée le {end} n’est pas encore disponible.")
        state = monday_queue.start(rows[0]["id"])

    review_id = state["review_id"]
    item.update(review_id=review_id,
                presentation_url=f"/admin/editorial/opportunities/monday?review={review_id}")
    if state["status"] != "COMPLETED":
        monday_queue.run(end, max_steps=1)
        state = monday_queue.read(end) or state
    if state["status"] == "FAILED":
        raise Attention(state.get("error") or "Préparation de la file interrompue.")
    if state["status"] == "COMPLETED":
        item.update(status="DONE", route_count=len(state["routes"]),
                    article_count=len(state["articles"]), dossier_count=len(state["additions"]))
    else:
        item["status"] = "RUNNING"
