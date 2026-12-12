"""Eligibility checks shared by the queue and integration adapter."""


def next_ready(tasks, passed_ids):
    return next((key for key, task in tasks if set(task.depends_on) <= passed_ids), None)


def promotion_allowed(*, owner_approved, tested_commit, integration_commit):
    return owner_approved and tested_commit is not None and tested_commit == integration_commit
