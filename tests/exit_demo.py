"""Live demo of the exit hand-off across two separately started services.

Runs the weekend pair through real HTTP requests, including a disconnected
board collection (guide offline, exit reply dropped), proof registration, and
looking the sealed卷 up by record id after reopening the same database.
"""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.exit_fixture import LocalSite, discard_reply
from tests.http_fixture import EXAMPLES


def _guide_argv(database):
    return lambda port: [sys.executable, "-B", "-m", "desk.http", "--db", str(database),
                         "--rosters", str(EXAMPLES / "fixed_route.json"), "--port", str(port)]


def _exit_argv(database):
    return lambda port: [sys.executable, "-B", "-m", "board.http", "--db", str(database),
                         "--exit-id", "north", "--port", str(port)]


def _call(site, operation, payload):
    status, response = site.call(operation, payload)
    if status != 200:
        raise SystemExit(f"{operation} failed: {status} {response}")
    return response["result"]


def _expect_error(site, operation, payload, code):
    status, response = site.call(operation, payload)
    if status == 200 or response["error"]["code"] != code:
        raise SystemExit(f"{operation} expected {code}, got {status} {response}")
    return response["error"]


def run(directory):
    guide = LocalSite(_guide_argv(Path(directory) / "guide.sqlite3"))
    exit_station = LocalSite(_exit_argv(Path(directory) / "exit.sqlite3"))
    evidence = {}
    try:
        guide.start()
        exit_station.start()
        fixture = json.loads((EXAMPLES / "fixed_route.json").read_text(encoding="utf-8"))
        _call(guide, "draft", fixture["draft"])
        release = _call(guide, "publish_release", fixture["publish"])
        release_id = release["release_id"]
        for round_id in ("am", "pm"):
            _call(guide, "open_round", {"round_id": round_id, "release_id": release_id,
                                        "roster_id": "weekend"})
        _call(guide, "pair_rounds", {"prior_round_id": "am", "next_round_id": "pm",
                                     "exit_id": "north"})
        alice = _call(guide, "arrive", {"round_id": "am", "entry_id": "alice"})["visit_id"]
        page = _call(guide, "fetch_page", {"round_id": "am", "visit_id": alice})
        _call(guide, "submit_action", {"round_id": "am", "visit_id": alice,
                                       "ticket_id": page["ticket"]["ticket_id"],
                                       "action_code": "exit", "request_id": "walk-alice"})
        issued = _call(guide, "issue_exit", {"round_id": "am", "visit_id": alice})
        ticket = issued["exit_ticket"]

        old_depart = _expect_error(guide, "depart", {"round_id": "am", "visit_id": alice},
                                   "exit_proof_required")
        old_arrive = _expect_error(guide, "arrive", {"round_id": "pm", "entry_id": "alice"},
                                   "exit_proof_required")

        # Board is collected while the guide host is stopped.
        guide.stop()
        discard_reply(exit_station, "release_board", {"exit_ticket": ticket, "request_id": "G7"})
        exit_station.stop()
        evidence["disconnected_collection"] = {
            "guide": "stopped", "reply_dropped": True, "request_id": "G7"}
        exit_station.start()
        proof = _call(exit_station, "release_board",
                      {"exit_ticket": ticket, "request_id": "G7"})["proof"]
        evidence["reopened_exit"] = _call(exit_station, "release_board",
                                          {"exit_ticket": ticket, "request_id": "G7"})
        exit_station.stop()

        guide.start()
        evidence["old_depart_blocked"] = old_depart["code"]
        evidence["old_arrive_blocked"] = old_arrive["code"]
        stolen = _expect_error(guide, "arrive_with_exit",
                               {"round_id": "pm", "entry_id": "bob", "proof": proof},
                               "exit_material_mismatch")
        evidence["stolen_proof_blocked"] = stolen["code"]
        arrival = _call(guide, "arrive_with_exit",
                        {"round_id": "pm", "entry_id": "alice", "proof": proof})
        evidence["afternoon_registration"] = arrival
        evidence["reconcile"] = _call(guide, "reconcile_exit",
                                      {"round_id": "am", "visit_id": alice, "proof": proof})
        record = _call(guide, "seal_record", {"round_id": "am", "request_id": "seal-am"})
        evidence["sealed_departure"] = next(
            item for item in record["visitors"] if item["entry_id"] == "alice")["visit"]["departure"]
        guide.stop()
        guide.start()
        reopened = _call(guide, "read_record", {"record_id": record["record_id"]})
        evidence["reopened_record"] = {
            "record_id": reopened["record_id"],
            "pages": [[page["from_page_id"], page["action_code"], page["to_page_id"]]
                      for page in reopened["pages"]],
            "alice_departure": next(
                item for item in reopened["visitors"]
                if item["entry_id"] == "alice")["visit"]["departure"],
        }
        evidence["late_reconcile"] = _call(guide, "reconcile_exit",
                                          {"round_id": "am", "visit_id": alice, "proof": proof})
    finally:
        guide.stop()
        exit_station.stop()
    return evidence


def main():
    expected = {
        "old_depart_blocked": "exit_proof_required",
        "old_arrive_blocked": "exit_proof_required",
        "stolen_proof_blocked": "exit_material_mismatch",
        "sealed_departure": {"release_id": 1, "page_id": "E", "exit_id": "north",
                             "exit_request_id": "G7"},
        "reopened_record": {"record_id": 1, "pages": [["A", "exit", "E"]],
                            "alice_departure": {"release_id": 1, "page_id": "E",
                                                "exit_id": "north", "exit_request_id": "G7"}},
    }
    with TemporaryDirectory() as directory:
        actual = run(directory)
    checks = {key: actual[key] == value for key, value in expected.items()}
    for key, value in expected.items():
        if not checks[key]:
            print(f"MISMATCH {key}: expected {value!r} got {actual[key]!r}", file=sys.stderr)
    print("POINTWISE_SCENARIO " + json.dumps({
        "case_id": "t8.exit_handoff",
        "disconnected_collection": actual["disconnected_collection"],
        "reopened_exit": {"exit_id": actual["reopened_exit"]["exit_id"],
                          "request_id": actual["reopened_exit"]["request_id"]},
        "afternoon_registration": actual["afternoon_registration"],
        "sealed_departure": actual["sealed_departure"],
        "reopened_record": actual["reopened_record"],
        "late_reconcile": actual["late_reconcile"],
        "expected": expected, "actual": actual, "checks": checks,
        "oracle": ("手动核对：断联时出口先收板并扣回，重开取回 G7 原凭据；"
                   "乙不能用甲的凭据；甲凭凭据在下午登记，签卷后重开仍按卷号查回 A→E 与"
                   "north/G7 及原发行和终页。"),
    }, ensure_ascii=False, sort_keys=True))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
