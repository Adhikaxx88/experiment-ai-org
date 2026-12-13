"""Private official Google Calendar mock adapter, instantiated on a fresh state snapshot."""
import json
import sys

def simulate(calendar, arguments):
    from google_calendar import state
    from google_calendar.tools.events import create_event
    if not {"summary","start","end"} <= arguments.keys() <= {"summary","start","end","attendees","location","description"}:
        raise ValueError("unsupported calendar arguments")
    state.state_from_json(calendar)
    result = create_event(**arguments)
    if result.get("status") != "success":
        raise ValueError("native calendar rejected event")
    return result["event"]


if __name__ == "__main__":
    sys.path.insert(0,sys.argv[1])
    request = json.load(sys.stdin)
    print(json.dumps(simulate(request["calendar"],request["arguments"])))
