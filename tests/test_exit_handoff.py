"""End-to-end tests for the exit hand-off between two independent services."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.exit_fixture import LocalSite, discard_reply
from tests.http_fixture import EXAMPLES


def guide_argv(database, roster_file=None):
    roster = roster_file or (EXAMPLES / "fixed_route.json")
    return lambda port: [sys.executable, "-B", "-m", "desk.http", "--db", str(database),
                         "--rosters", str(roster), "--port", str(port)]


def exit_argv(database, exit_id="north"):
    return lambda port: [sys.executable, "-B", "-m", "board.http", "--db", str(database),
                         "--exit-id", exit_id, "--port", str(port)]


class HandoffCase(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.guide = LocalSite(guide_argv(root / "guide.sqlite3"))
        self.exit = LocalSite(exit_argv(root / "exit.sqlite3"))
        self.addCleanup(self.guide.stop)
        self.addCleanup(self.exit.stop)
        self.guide.start()
        self.exit.start()

    def ok(self, site, operation, payload=None):
        status, response = site.call(operation, payload)
        self.assertEqual(status, 200, response)
        return response["result"]

    def error(self, site, operation, payload, status, code):
        observed, response = site.call(operation, payload)
        self.assertEqual(observed, status, response)
        self.assertEqual(response["error"]["code"], code, response)
        return response["error"]

    def open_weekend(self):
        fixture = json.loads((EXAMPLES / "fixed_route.json").read_text(encoding="utf-8"))
        self.ok(self.guide, "draft", fixture["draft"])
        release_id = self.ok(self.guide, "publish_release", fixture["publish"])["release_id"]
        for round_id in ("am", "pm"):
            self.ok(self.guide, "open_round", {"round_id": round_id, "release_id": release_id,
                                               "roster_id": "weekend"})
        self.ok(self.guide, "pair_rounds", {"prior_round_id": "am", "next_round_id": "pm",
                                            "exit_id": "north"})
        return release_id

    def reach_end(self, entry_id, round_id="am"):
        visit = self.ok(self.guide, "arrive", {"round_id": round_id, "entry_id": entry_id})
        visit_id = visit["visit_id"]
        page = self.ok(self.guide, "fetch_page", {"round_id": round_id, "visit_id": visit_id})
        self.ok(self.guide, "submit_action", {
            "round_id": round_id, "visit_id": visit_id,
            "ticket_id": page["ticket"]["ticket_id"], "action_code": "exit",
            "request_id": f"walk-{entry_id}"})
        return visit_id


class ExitHandoffTests(HandoffCase):
    def test_full_handoff(self):
        release_id = self.open_weekend()
        alice = self.reach_end("alice")

        issued = self.ok(self.guide, "issue_exit", {"round_id": "am", "visit_id": alice})
        self.assertEqual({key: issued[key] for key in ("round_id", "visit_id", "release_id",
                                                       "page_id", "exit_id")},
                         {"round_id": "am", "visit_id": alice, "release_id": release_id,
                          "page_id": "E", "exit_id": "north"})
        ticket = issued["exit_ticket"]
        self.assertEqual(self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                            "visit_id": alice}), issued)

        # Old unproven entrances stay closed before the board is collected.
        self.error(self.guide, "depart", {"round_id": "am", "visit_id": alice}, 409,
                   "exit_proof_required")
        self.error(self.guide, "arrive", {"round_id": "pm", "entry_id": "alice"}, 409,
                   "exit_proof_required")
        blocked = self.error(self.guide, "seal_record", {"round_id": "am",
                                                         "request_id": "seal-am"},
                             409, "close_blocked")["blockers"]
        self.assertEqual(blocked[0]["reasons"], ["awaiting_departure"])
        # A terminal submission receipt or the exit ticket itself is not a release proof.
        self.error(self.guide, "arrive_with_exit",
                   {"round_id": "pm", "entry_id": "alice", "proof": ticket}, 422, "invalid_token")

        # The guide is offline while the exit station collects the board.
        self.guide.stop()
        discard_reply(self.exit, "release_board", {"exit_ticket": ticket, "request_id": "G7"})
        self.exit.stop()
        self.exit.start()
        proof = self.ok(self.exit, "release_board", {"exit_ticket": ticket,
                                                     "request_id": "G7"})["proof"]
        self.assertEqual(self.ok(self.exit, "release_board",
                                 {"exit_ticket": ticket, "request_id": "G7"})["proof"], proof)

        # The exit is offline too; the guide must reconcile purely from the material.
        self.exit.stop()
        self.guide.start()
        tampered = proof[:-2] + ("aa" if proof[-2:] != "aa" else "bb")
        self.error(self.guide, "reconcile_exit",
                   {"round_id": "am", "visit_id": alice, "proof": tampered}, 422, "invalid_token")
        # Another visitor may not borrow the proof; nothing moves.
        self.error(self.guide, "arrive_with_exit",
                   {"round_id": "pm", "entry_id": "bob", "proof": proof}, 409,
                   "exit_material_mismatch")
        self.error(self.guide, "arrive", {"round_id": "pm", "entry_id": "bob"}, 409,
                   "exit_proof_required")

        arrival = self.ok(self.guide, "arrive_with_exit",
                          {"round_id": "pm", "entry_id": "alice", "proof": proof})
        self.assertEqual(arrival["round_id"], "pm")
        self.assertEqual(arrival["entry_id"], "alice")
        prior = arrival["prior_exit"]
        self.assertEqual(prior, {"round_id": "am", "visit_id": alice, "release_id": release_id,
                                 "page_id": "E", "exit_id": "north", "exit_request_id": "G7"})
        self.assertEqual(self.ok(self.guide, "arrive_with_exit",
                                 {"round_id": "pm", "entry_id": "alice", "proof": proof}),
                         arrival)
        # Registration alone ratifies the prior departure; no separate reconcile needed.
        self.assertEqual(self.ok(self.guide, "depart", {"round_id": "am", "visit_id": alice}),
                         {"round_id": "am", "visit_id": alice, "release_id": release_id,
                          "page_id": "E", "exit_id": "north", "exit_request_id": "G7"})

        # The separate reconciliation returns the same single release.
        self.assertEqual(self.ok(self.guide, "reconcile_exit",
                                 {"round_id": "am", "visit_id": alice, "proof": proof}), prior)

        record = self.ok(self.guide, "seal_record", {"round_id": "am", "request_id": "seal-am"})
        alice_visit = next(item for item in record["visitors"] if item["entry_id"] == "alice")["visit"]
        self.assertEqual(alice_visit["departure"],
                         {"release_id": release_id, "page_id": "E", "exit_id": "north",
                          "exit_request_id": "G7"})
        self.assertEqual([(page["from_page_id"], page["action_code"], page["to_page_id"])
                          for page in record["pages"]], [("A", "exit", "E")])

        # A late resend after reopening the same database finds the sealed卷 unchanged.
        self.guide.stop()
        self.guide.start()
        self.assertEqual(self.ok(self.guide, "reconcile_exit",
                                 {"round_id": "am", "visit_id": alice, "proof": proof}), prior)
        self.assertEqual(self.ok(self.guide, "read_record", {"record_id": record["record_id"]}),
                         record)

    def test_reconcile_first_then_register(self):
        self.open_weekend()
        alice = self.reach_end("alice")
        ticket = self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                    "visit_id": alice})["exit_ticket"]
        proof = self.ok(self.exit, "release_board", {"exit_ticket": ticket,
                                                     "request_id": "R1"})["proof"]
        source = self.ok(self.guide, "reconcile_exit",
                         {"round_id": "am", "visit_id": alice, "proof": proof})
        self.assertEqual(source["exit_request_id"], "R1")
        # Once verified, the old departure path reports the same established fact.
        departed = self.ok(self.guide, "depart", {"round_id": "am", "visit_id": alice})
        self.assertEqual({key: departed[key] for key in ("release_id", "page_id",
                                                         "exit_id", "exit_request_id")},
                         {"release_id": source["release_id"], "page_id": "E",
                          "exit_id": "north", "exit_request_id": "R1"})
        first = self.ok(self.guide, "arrive_with_exit",
                        {"round_id": "pm", "entry_id": "alice", "proof": proof})
        self.assertEqual(first["prior_exit"], source)
        # Re-sending the same material never issues a second afternoon visit.
        again = self.ok(self.guide, "arrive_with_exit",
                        {"round_id": "pm", "entry_id": "alice", "proof": proof})
        self.assertEqual(again, first)

    def test_exit_request_is_fixed(self):
        self.open_weekend()
        alice = self.reach_end("alice")
        bob = self.reach_end("bob")
        alice_ticket = self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                          "visit_id": alice})["exit_ticket"]
        bob_ticket = self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                        "visit_id": bob})["exit_ticket"]
        self.ok(self.exit, "release_board", {"exit_ticket": alice_ticket, "request_id": "G7"})
        self.error(self.exit, "release_board", {"exit_ticket": bob_ticket, "request_id": "G7"},
                   409, "request_conflict")
        self.ok(self.exit, "release_board", {"exit_ticket": bob_ticket, "request_id": "H8"})
        self.error(self.exit, "release_board", {"exit_ticket": bob_ticket, "request_id": "H9"},
                   409, "ticket_already_released")
        proof = self.ok(self.exit, "release_board",
                        {"exit_ticket": alice_ticket, "request_id": "G7"})["proof"]
        self.error(self.guide, "reconcile_exit",
                   {"round_id": "am", "visit_id": bob, "proof": proof}, 409,
                   "exit_material_mismatch")

    def test_both_releases_required_before_seal(self):
        release_id = self.open_weekend()
        alice = self.reach_end("alice")
        bob = self.reach_end("bob")
        alice_ticket = self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                          "visit_id": alice})["exit_ticket"]
        bob_ticket = self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                        "visit_id": bob})["exit_ticket"]
        proof = self.ok(self.exit, "release_board",
                        {"exit_ticket": alice_ticket, "request_id": "G7"})["proof"]
        self.ok(self.guide, "reconcile_exit",
                {"round_id": "am", "visit_id": alice, "proof": proof})
        blocked = self.error(self.guide, "seal_record",
                             {"round_id": "am", "request_id": "seal-am"}, 409,
                             "close_blocked")["blockers"]
        self.assertEqual([(row["entry_id"], row["reasons"]) for row in blocked],
                         [("bob", ["awaiting_departure"])])
        bob_proof = self.ok(self.exit, "release_board",
                            {"exit_ticket": bob_ticket, "request_id": "H8"})["proof"]
        self.ok(self.guide, "reconcile_exit",
                {"round_id": "am", "visit_id": bob, "proof": bob_proof})
        record = self.ok(self.guide, "seal_record", {"round_id": "am", "request_id": "seal-am"})
        for entry_id, request_id in (("alice", "G7"), ("bob", "H8")):
            visit = next(item for item in record["visitors"] if item["entry_id"] == entry_id)["visit"]
            self.assertEqual(visit["departure"],
                             {"release_id": release_id, "page_id": "E", "exit_id": "north",
                              "exit_request_id": request_id})

    def test_roster_mismatch_refused(self):
        fixture = json.loads((EXAMPLES / "fixed_route.json").read_text(encoding="utf-8"))
        roster_file = Path(self.temporary.name) / "two_rosters.json"
        roster_file.write_text(json.dumps({
            "rosters": fixture["rosters"] + [
                {"roster_id": "other", "entries": [{"entry_id": "zed", "name": "访客新"}]}],
        }, ensure_ascii=False), encoding="utf-8")
        self.guide.stop()
        self.guide = LocalSite(guide_argv(Path(self.temporary.name) / "guide.sqlite3",
                                          roster_file))
        self.addCleanup(self.guide.stop)
        self.guide.start()
        self.ok(self.guide, "draft", fixture["draft"])
        release_id = self.ok(self.guide, "publish_release", fixture["publish"])["release_id"]
        self.ok(self.guide, "open_round", {"round_id": "am", "release_id": release_id,
                                           "roster_id": "weekend"})
        self.ok(self.guide, "open_round", {"round_id": "pm", "release_id": release_id,
                                           "roster_id": "other"})
        self.error(self.guide, "pair_rounds",
                   {"prior_round_id": "am", "next_round_id": "pm", "exit_id": "north"},
                   422, "roster_mismatch")

    def test_exit_station_rejects_other_station_ticket(self):
        self.open_weekend()
        alice = self.reach_end("alice")
        ticket = self.ok(self.guide, "issue_exit", {"round_id": "am",
                                                    "visit_id": alice})["exit_ticket"]
        wrong = LocalSite(exit_argv(Path(self.temporary.name) / "exit2.sqlite3", exit_id="south"))
        self.addCleanup(wrong.stop)
        wrong.start()
        self.error(wrong, "release_board", {"exit_ticket": ticket, "request_id": "G7"},
                   409, "exit_mismatch")

    def test_pairing_rules(self):
        fixture = json.loads((EXAMPLES / "fixed_route.json").read_text(encoding="utf-8"))
        self.ok(self.guide, "draft", fixture["draft"])
        release_id = self.ok(self.guide, "publish_release", fixture["publish"])["release_id"]
        for round_id in ("am", "pm", "late"):
            self.ok(self.guide, "open_round", {"round_id": round_id, "release_id": release_id,
                                               "roster_id": "weekend"})
        self.error(self.guide, "pair_rounds",
                   {"prior_round_id": "am", "next_round_id": "am", "exit_id": "north"},
                   422, "same_round")
        self.error(self.guide, "pair_rounds",
                   {"prior_round_id": "am", "next_round_id": "ghost", "exit_id": "north"},
                   404, "round_not_found")
        alice = self.reach_end("alice")
        self.error(self.guide, "pair_rounds",
                   {"prior_round_id": "am", "next_round_id": "pm", "exit_id": "north"},
                   409, "round_started")
        self.error(self.guide, "issue_exit", {"round_id": "late", "visit_id": alice}, 409,
                   "round_not_paired")

    def test_pair_is_fixed_and_scoped(self):
        fixture = json.loads((EXAMPLES / "fixed_route.json").read_text(encoding="utf-8"))
        self.ok(self.guide, "draft", fixture["draft"])
        release_id = self.ok(self.guide, "publish_release", fixture["publish"])["release_id"]
        for round_id in ("am", "pm", "am2", "late"):
            self.ok(self.guide, "open_round", {"round_id": round_id, "release_id": release_id,
                                               "roster_id": "weekend"})
        fixed = {"prior_round_id": "am", "next_round_id": "pm", "exit_id": "north"}
        self.assertEqual(self.ok(self.guide, "pair_rounds", fixed), fixed)
        self.assertEqual(self.ok(self.guide, "pair_rounds", fixed), fixed)
        self.error(self.guide, "pair_rounds",
                   {"prior_round_id": "am", "next_round_id": "am2", "exit_id": "north"},
                   409, "pair_conflict")

        # The unpaired morning round keeps the ordinary departure path.
        late = self.ok(self.guide, "arrive", {"round_id": "late", "entry_id": "alice"})["visit_id"]
        page = self.ok(self.guide, "fetch_page", {"round_id": "late", "visit_id": late})
        self.ok(self.guide, "submit_action", {
            "round_id": "late", "visit_id": late, "ticket_id": page["ticket"]["ticket_id"],
            "action_code": "exit", "request_id": "walk-late"})
        departure = self.ok(self.guide, "depart", {"round_id": "late", "visit_id": late})
        self.assertEqual(departure, {"round_id": "late", "visit_id": late,
                                     "release_id": release_id, "page_id": "E"})
        # The paired next round is the only proof entrance; the prior one is not.
        self.error(self.guide, "arrive_with_exit",
                   {"round_id": "am", "entry_id": "alice", "proof": "x.y"}, 409,
                   "round_not_paired")
        # Issuing a ticket before the frozen terminal is refused.
        early = self.ok(self.guide, "arrive", {"round_id": "am", "entry_id": "alice"})["visit_id"]
        self.error(self.guide, "issue_exit", {"round_id": "am", "visit_id": early}, 409,
                   "journey_unfinished")


if __name__ == "__main__":
    unittest.main()
