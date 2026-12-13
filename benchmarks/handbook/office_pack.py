"""Pure transitions for registered office tools on a scoped synthetic trial snapshot."""
from copy import deepcopy

TOOLS = {"office.mail.get":{"id":str}, "office.jira.get":{"id":str},
         "office.calendar.get":{"id":str}, "office.calendar.create":{"summary":str,"start":dict,"end":dict}}


def transition(state, tool, arguments, allowed_reads):
    if tool not in TOOLS or not isinstance(arguments,dict):
        raise ValueError("unregistered office tool")
    fields = TOOLS[tool]
    if any(not isinstance(arguments.get(k), cls) for k,cls in fields.items()):
        raise ValueError("invalid office tool arguments")
    if tool == "office.calendar.create":
        from benchmarks.handbook.calendar_native import simulate
        event = simulate(deepcopy(state["google_calendar"]),arguments)
        if event["id"] in state["google_calendar"]["events"]:
            raise ValueError("calendar event ID already exists")
        calendar = deepcopy(state["google_calendar"])
        calendar["events"][event["id"]] = event
        return dict(state,google_calendar=calendar), {"event_id":event["id"],"summary":event["summary"]}
    key = arguments["id"]
    if set(arguments) != {"id"} or key not in allowed_reads.get(tool,[]):
        raise PermissionError("office item is outside the authorized read scope")
    if tool == "office.mail.get":
        record = next((row for row in state["google_mail"]["emails"] if row["email_id"] == key),None)
    elif tool == "office.jira.get":
        record = state["jira"]["issues"].get(key)
    else:
        record = state["google_calendar"]["events"].get(key)
    if record is None:
        raise ValueError("office item not found")
    return state, deepcopy(record)
