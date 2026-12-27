"""G-0714b (Q-1626): a test helper for the amendment lane. rules.yaml is an owner file, so the lane files one open question and writes the rule
only after the owner's Yes. `answer_yes` answers every open question of the owner files with Yes (what the owner does with `umwayi queue answer ID Yes`); the test runs the lane again. The research step is a fake with one stored item. Not a test module."""
from datetime import datetime, timezone

from umwayi import openq, research, taskqueue


def ensure(root, topic, today, out=print):
    research.append(root, topic, "https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/",
                    "If any of the controllers in either phase reject the request, the entire request is rejected immediately.", "test", today)
    return True


def answer_yes(root, today=None) -> list:
    """`today` is the date the test's lane uses (the logbook never goes backwards); the real UTC date when none is given."""
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    done = []
    for row in openq.open_rows(root):
        taskqueue.answer(root, row.id, "Yes", today, revisit_if="none")
        done.append(row.id)
    return done
