"""Business deadlines use Paris time; Render only wakes the runner in UTC."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


PARIS = ZoneInfo("Europe/Paris")

KINDS = (
    "web",
    "brightdata",
    "editorial",
    "digests",
    "monthly",
    "weekly_review",
)

WEEKLY_KINDS = {
    "editorial",
    "digests",
    "weekly_review",
}

HOURS = {
    "web": 7,
    "brightdata": 3,
    "editorial": 0,
    "digests": 3,
    "monthly": 5,
    "weekly_review": 3,
}


def current_time():
    return datetime.now(PARIS)


def monday(day):
    return day - timedelta(days=day.weekday())


def previous_month(day):
    return (
        day.replace(day=1) - timedelta(days=1)
    ).strftime("%Y-%m")


def latest_due(kind, at=None):

    at = (at or current_time()).astimezone(PARIS)
    day = at.date()

    if kind not in KINDS:
        raise ValueError("Type de traitement inconnu.")

    if kind == "web":

        scheduled = datetime.combine(
            day, time(HOURS[kind]), PARIS
        )

        if at < scheduled:
            scheduled -= timedelta(days=1)

        return scheduled.date().isoformat(), scheduled

    if kind == "brightdata":

        sunday = day - timedelta(
            days=(day.weekday() + 1) % 7
        )

        scheduled = datetime.combine(
            sunday, time(HOURS[kind]), PARIS
        )

        if at < scheduled:
            scheduled -= timedelta(days=7)

        return (
            monday(scheduled.date()).isoformat(),
            scheduled,
        )

    if kind in WEEKLY_KINDS:

        scheduled = datetime.combine(
            monday(day), time(HOURS[kind]), PARIS
        )

        if at < scheduled:
            scheduled -= timedelta(days=7)

        return (
            (scheduled.date() - timedelta(days=7)).isoformat(),
            scheduled,
        )

    if kind == "monthly":

        scheduled = datetime.combine(
            day.replace(day=1),
            time(HOURS[kind]),
            PARIS,
        )

        if at < scheduled:

            previous = day.replace(day=1) - timedelta(days=1)

            scheduled = datetime.combine(
                previous.replace(day=1),
                time(HOURS[kind]),
                PARIS,
            )

        return previous_month(scheduled.date()), scheduled

    raise ValueError("Type de traitement inconnu.")


def validate_period(kind, period, at=None):

    at = (at or current_time()).astimezone(PARIS)
    today = at.date()

    if kind not in KINDS:
        raise ValueError("Type de traitement inconnu.")

    if kind == "monthly":

        day = date.fromisoformat(period + "-01")

        if (
            day.strftime("%Y-%m") != period
            or day >= today.replace(day=1)
        ):
            raise ValueError("Choisir un mois terminé.")

    else:

        day = date.fromisoformat(period)

        if day.isoformat() != period or day > today:
            raise ValueError("Période invalide.")

        if kind != "web" and day.weekday() != 0:
            raise ValueError(
                "La période doit commencer un lundi."
            )

        if (
            kind in WEEKLY_KINDS
            and day + timedelta(days=6) >= today
        ):
            raise ValueError(
                "La semaine doit être terminée."
            )

    if kind == "monthly":

        next_month = (
            day.replace(day=28) + timedelta(days=4)
        ).replace(day=1)

        deadline = datetime.combine(
            next_month,
            time(HOURS[kind]),
            PARIS,
        )

    elif kind == "web":

        deadline = datetime.combine(
            day,
            time(HOURS[kind]),
            PARIS,
        )

    elif kind == "brightdata":

        deadline = datetime.combine(
            day + timedelta(days=6),
            time(HOURS[kind]),
            PARIS,
        )

    else:

        deadline = datetime.combine(
            day + timedelta(days=7),
            time(HOURS[kind]),
            PARIS,
        )

    if deadline > at:
        raise ValueError(
            "Cette occurrence planifiée n’est pas encore due. "
            "Utiliser le parcours individuel pour un lancement anticipé."
        )

    return period


def month_bounds(period):

    start = date.fromisoformat(period + "-01")

    next_month = (
        start.replace(day=28) + timedelta(days=4)
    ).replace(day=1)

    return start, next_month - timedelta(days=1)


def slots_between(kind, start, end):

    if kind not in KINDS:
        raise ValueError("Type de traitement inconnu.")

    start = start.astimezone(PARIS)
    end = end.astimezone(PARIS)

    cursor = start.date()

    if (end.date() - cursor).days > 366:
        raise ValueError(
            "Plus d’un an de rattrapage : "
            "utiliser des lancements explicites."
        )

    while cursor <= end.date():

        eligible = (
            kind == "web"
            or (
                kind == "brightdata"
                and cursor.weekday() == 6
            )
            or (
                kind in WEEKLY_KINDS
                and cursor.weekday() == 0
            )
            or (
                kind == "monthly"
                and cursor.day == 1
            )
        )

        scheduled = datetime.combine(
            cursor,
            time(HOURS[kind]),
            PARIS,
        )

        if eligible and start < scheduled <= end:

            if kind == "web":

                period = cursor.isoformat()

            elif kind == "brightdata":

                period = monday(cursor).isoformat()

            elif kind == "monthly":

                period = previous_month(cursor)

            else:

                period = (
                    cursor - timedelta(days=7)
                ).isoformat()

            yield period, scheduled

        cursor += timedelta(days=1)
