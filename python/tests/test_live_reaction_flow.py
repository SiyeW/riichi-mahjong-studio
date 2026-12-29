import copy
import random
import unittest
from collections import deque
from unittest.mock import patch

from rms_backend import game_setup, play_prefetch_runtime, service, snapshot_state
from rms_backend.action_recommendation_gateway import ActionRecommendationGateway
from rms_backend.service_helpers import build_wall


def game_with_hands(seed, hands, *, draw=None):
    game = service.create_empty_game(seed)
    node = game["nodes"][game["currentNodeId"]]
    stock = list(build_wall(random.Random(seed)))
    for hand in hands:
        for tile in hand:
            stock.remove(tile)
    if draw:
        stock.remove(draw)
    wall = []
    for hand in hands:
        remaining = 13 - len(hand)
        wall.extend(hand + stock[:remaining])
        del stock[:remaining]
    node["snapshot"] = game_setup.create_initial_snapshot(
        node["snapshot"]["matchState"], full_wall=wall + ([draw] if draw else []) + stock,
    )
    return game


def current(game):
    return game["nodes"][game["currentNodeId"]]


class LiveReactionFlowTests(unittest.TestCase):
    def setUp(self):
        state = patch.dict(service.STATE, {
            "mode": "play", "controlledSeat": 0, "gameLoaded": True,
            "pendingSeatSwitch": None,
        })
        state.start()
        self.addCleanup(state.stop)
        self.gateway = ActionRecommendationGateway()
        self.gateway._external_engine = True
        self.gateway._unloaded = False
        self.gateway._action_metrics = [{"id": "score", "format": "number"}]
        self.gateway._primary_metric_id = "score"
        self.addCleanup(self.gateway.shutdown)
        self.requests = []
        self.choose = lambda wire: "none"
        self.gateway._client.request = self.engine_reply
        self.enterContext(patch.object(self.gateway, "_ensure_initialized"))
        self.enterContext(patch.object(service, "ACTION_RECOMMENDATIONS", self.gateway))

    def engine_reply(self, method, params, **kwargs):
        if method != "analysis.run":
            return {}
        self.requests.append(params)
        candidates = params["outputs"][0]["parameters"]["candidates"]
        wire = [entry["action"] for entry in candidates]
        for action in wire:
            self.assertEqual(action["actor"], params["controlledSeat"])
            if action["type"] in ("pon", "chi", "daiminkan", "hora"):
                self.assertEqual(action["target"], params["events"][-1]["actor"])
                self.assertEqual(action["pai"], params["events"][-1]["pai"])
        desired = self.choose(wire)
        chosen = next((entry for entry in candidates if entry["action"] == desired or entry["action"]["type"] == desired), None)
        self.assertIsNotNone(chosen, (desired, wire))
        return {"outputs": [{"id": "action-recommendation", "data": {
            "bestCandidateId": chosen["candidateId"],
            "candidates": [{"candidateId": entry["candidateId"], "metrics": {"score": 1.0 if entry is chosen else 0.0}}
                           for entry in candidates],
        }}]}

    def test_engine_nine_terminals_is_not_silently_replaced_by_a_discard(self):
        hand = ["1m", "9m", "1p", "9p", "1s", "9s", "E", "S", "2m", "3m", "4m", "5m", "6m"]
        game = game_with_hands(13, [hand, [], [], []], draw="P")
        service.STATE.update(game=game, controlledSeat=1)
        self.choose = lambda wire: "ryukyoku"
        service.GAME_FLOW.advance(game)
        self.assertEqual(current(game)["action"]["type"], "round_result")
        declaration = game["nodes"][current(game)["parentId"]]
        self.assertEqual(declaration["action"]["type"], "ryukyoku")
        self.assertEqual(declaration["snapshot"]["lastAction"]["reason"], "kyuushu_kyuuhai")
        self.assertIsNone(declaration["snapshot"]["pendingDiscard"])

    def test_engine_discard_identity_survives_reach_and_duplicate_draws(self):
        hand = ["1m", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m", "1p", "1p", "2p", "2p"]
        for reach, tsumogiri in ((False, False), (True, True), (True, False)):
            with self.subTest(reach=reach, tsumogiri=tsumogiri):
                game = game_with_hands(13, [hand, [], [], []], draw="1p")
                service.STATE.update(game=game, controlledSeat=1)
                if reach:
                    self.choose = lambda wire: "reach"
                    service.GAME_FLOW.advance(game)
                    self.assertEqual(current(game)["action"]["type"], "reach")
                self.choose = lambda wire: {"type": "dahai", "actor": 0, "pai": "1p", "tsumogiri": tsumogiri}
                service.GAME_FLOW.advance(game)
                node = current(game)
                self.assertEqual(node["action"]["tsumogiri"], tsumogiri)
                self.assertEqual(node["snapshot"]["pendingDiscard"]["tsumogiri"], tsumogiri)
                self.assertEqual(node["snapshot"]["actionHistory"][-1]["tsumogiri"], tsumogiri)
                self.assertEqual(node["snapshot"]["pendingDiscard"]["riichi"], reach)

    def discard(self, game, tile):
        service.STATE["game"] = game
        snapshot, action = service.ROUND_ACTIONS.create_discard_snapshot(current(game)["snapshot"], tile)
        game["currentNodeId"] = service.TREE_EDITS.create_node(game, game["currentNodeId"], action, snapshot)
        self.assertIsNone(snapshot["reactionWindow"])
        return snapshot

    def test_fresh_calls_reach_analysis_run_and_commit_to_the_tree(self):
        for seed, tile, kind in ((1, "3m", "chi"), (1, "1p", "pon"), (39, "8m", "daiminkan")):
            with self.subTest(kind=kind):
                game = service.create_empty_game(seed)
                self.requests.clear()
                self.choose = lambda wire: kind
                self.discard(game, tile)
                service.GAME_FLOW.advance(game)
                self.assertEqual(len(self.requests), 1)
                self.assertEqual(current(game)["action"]["type"], kind)
                meld = current(game)["snapshot"]["melds"][1][-1]
                self.assertEqual((meld["type"], meld["target"], meld["pai"]), (kind, 0, tile))

    def test_ron_is_asked_before_window_exists_and_charges_actual_discarder(self):
        hand = ["1m", "2m", "3m", "4m", "5m", "6m", "1s", "2s", "3s", "P", "P", "P", "E"]
        game = game_with_hands(10, [["E"], hand, [], []])
        self.choose = lambda wire: "hora" if any(a["type"] == "hora" for a in wire) else "none"
        self.discard(game, "E")
        service.GAME_FLOW.advance(game)
        result = current(game)["snapshot"]["lastAction"]
        self.assertEqual((result["type"], result["actor"], result["target"]), ("hora", 1, 0))
        self.assertLess(result["deltas"][0], 0)
        self.assertGreater(result["deltas"][1], 0)
        self.assertEqual(result["deltas"][2:], [0, 0])

    def test_equal_ron_priority_keeps_the_existing_nearest_seat_rule(self):
        first = ["1m", "2m", "3m", "4m", "5m", "6m", "1s", "2s", "3s", "P", "P", "P", "E"]
        second = ["1p", "2p", "3p", "4p", "5p", "6p", "7s", "8s", "9s", "F", "F", "F", "E"]
        game = game_with_hands(10, [["E"], first, second, []])
        self.choose = lambda wire: "hora" if any(a["type"] == "hora" for a in wire) else "none"
        self.discard(game, "E")
        service.GAME_FLOW.advance(game)
        self.assertEqual([req["controlledSeat"] for req in self.requests][:2], [1, 2])
        self.assertEqual(current(game)["action"]["actor"], 1)
        self.assertEqual(current(game)["action"]["target"], 0)

    def test_red_tile_variant_keeps_identity_from_request_to_meld(self):
        game = game_with_hands(10, [["3m"], ["4m", "5m", "5mr"], [], []])
        self.discard(game, "3m")
        reply = self.engine_reply

        def choose_red(method, params, **kwargs):
            if method != "analysis.run" or params["controlledSeat"] != 1:
                return reply(method, params, **kwargs)
            self.choose = lambda wire: "chi"
            result = reply(method, params, **kwargs)
            red = next(entry for entry in params["outputs"][0]["parameters"]["candidates"]
                       if entry["action"]["type"] == "chi" and entry["action"]["consumed"] == ["4m", "5mr"])
            result["outputs"][0]["data"]["bestCandidateId"] = red["candidateId"]
            self.choose = lambda wire: "none"
            return result

        with patch.object(self.gateway._client, "request", side_effect=choose_red):
            service.GAME_FLOW.advance(game)
        snapshot = current(game)["snapshot"]
        self.assertEqual(snapshot["melds"][1][-1]["consumed"], ["4m", "5mr"])
        self.assertNotIn("5mr", snapshot["hands"][1])
        self.assertIn("5m", snapshot["hands"][1])

    def test_rinshan_win_survives_the_delayed_indicator_reveal(self):
        snapshot = current(service.create_empty_game(42))["snapshot"]
        snapshot["hands"][0] = ["2p", "3p", "4p", "6s", "7s", "8s", "1p", "2p", "3p", "N", "N"]
        snapshot["melds"][0] = [{"type": "kakan", "actor": 0, "from": 3, "pai": "5m",
                                 "consumed": ["5m"] * 3, "kakan": "5mr"}]
        snapshot["actionHistory"] = [{"type": "tsumo", "actor": 0, "pai": "N", "source": "rinshan"}]
        snapshot["doraIndicators"] = ["9m"]
        snapshot["doraIndicatorStack"] = ["9m", "9m"]
        service.ROUND_PROGRESSION.queue_dora_reveal(snapshot, after_action=True)
        snapshot_state.persist(snapshot)
        result, _ = service.ROUND_ACTIONS.create_special_snapshot(snapshot, "hora", "tsumo")
        self.assertEqual(result["doraIndicators"], ["9m", "9m"])
        self.assertIn("Rinshan Kaihou", result["lastAction"]["yaku"])
        self.assertEqual(result["lastAction"]["han"], 2)

    def test_chankan_uses_added_tile_and_stops_before_rinshan(self):
        hand = ["1m", "3m", "4p", "5p", "6p", "7s", "8s", "9s", "E", "E", "E", "S", "S"]
        game = game_with_hands(10, [["2m"] * 3, hand, [], ["2m"]])
        service.STATE["game"] = game
        position = copy.deepcopy(current(game)["snapshot"])
        rules = service.ROUND_ACTIONS

        def discard(actor, tile):
            rules.apply_discard(position, actor, tile)
            rules.apply_reaction_action(position, {"response": {"type": "none"}})

        discard(0, position["lastAction"]["pai"])
        for actor in (1, 2):
            tile = rules.draw_tile(position, actor)
            discard(actor, tile)
        rules.draw_tile(position, 3)
        rules.apply_discard(position, 3, "2m")
        pon = next(a for a in rules.reaction_candidates(position, 0) if a["type"] == "pon")
        rules.apply_reaction_action(position, {"response": pon})
        discard(0, next(tile for tile in position["hands"][0] if tile != "2m"))
        for actor in (1, 2, 3):
            tile = rules.draw_tile(position, actor)
            discard(actor, tile)
        rules.draw_tile(position, 0)
        rules.apply_self_kan_action(position, {"type": "kakan", "actor": 0, "pai": "2m"})
        self.assertIsNone(position["kanReactionWindow"])
        self.assertFalse(self.requests)
        current(game)["snapshot"] = position
        self.choose = lambda wire: "hora" if any(a["type"] == "hora" for a in wire) else "none"
        service.GAME_FLOW.advance(game)
        result = current(game)["snapshot"]
        self.assertEqual(current(game)["action"]["type"], "hora")
        self.assertEqual(result["lastAction"]["target"], 0)
        self.assertEqual(result["lastAction"]["actor"], 1)
        self.assertEqual(result["melds"][0][-1]["type"], "pon")
        self.assertEqual(result["rinshanWall"], position["rinshanWall"])

    def test_user_pass_or_chi_does_not_cancel_an_opponents_higher_priority_pon(self):
        for choice in ("none", "chi"):
            with self.subTest(choice=choice):
                game = game_with_hands(10, [["3m"], ["4m", "5mr"], ["3m"] * 2, []])
                self.requests.clear()
                service.STATE["controlledSeat"] = 0
                parent = self.discard(game, "3m")
                service.STATE["controlledSeat"] = 1
                self.choose = lambda wire: "pon" if any(a["type"] == "pon" for a in wire) else "none"
                service.GAME_FLOW.advance(game)
                self.assertIs(current(game)["snapshot"], parent)
                legal = service.build_legal_actions(parent)
                selected = next(a for a in legal if a["type"] == choice)
                self.assertNotIn(1, [req["controlledSeat"] for req in self.requests])
                after, _, action = service.REVIEW_SESSION.create_reaction_snapshot(
                    parent, choice, candidate_id=selected["id"],
                )
                self.assertTrue(action["decisionOnly"])
                self.assertEqual(after["reactionWindow"]["resolvedSeats"], [1])
                self.assertEqual(service.build_legal_actions(after), [])
                game["currentNodeId"] = service.TREE_EDITS.create_node(game, game["currentNodeId"], action, after)
                count = len(self.requests)
                service.GAME_FLOW.advance(game)
                self.assertEqual(len(self.requests), count)
                self.assertEqual((current(game)["action"]["type"], current(game)["action"]["actor"]), ("pon", 2))

    def test_prefetch_commits_prepared_window_without_requerying_engine(self):
        game = game_with_hands(10, [["3m"], ["4m", "5mr"], ["3m"] * 2, []])
        parent = self.discard(game, "3m")
        service.STATE["controlledSeat"] = 1
        self.choose = lambda wire: "pon" if any(a["type"] == "pon" for a in wire) else "none"
        prefetch = service.PLAY_PREFETCH
        draft = play_prefetch_runtime.create_draft(game)
        before = game["currentNodeId"]
        _, context = prefetch.runtime.start(dict(
            gameId=game["gameId"], draftGame=draft, modelPath="test",
            seat=1, nodeIdMap={before: before}, committedNodeIds={before},
            steps=deque(), opponentResults={}, decisionResults={},
        ))
        self.addCleanup(prefetch.cancel)
        step = prefetch._capture_step(context)
        self.assertIsNone(parent["reactionWindow"])
        self.assertEqual(step["transitionNodes"], [])
        count = len(self.requests)
        self.assertGreater(count, 0)
        prefetch.runtime.append_step(context, step)
        self.assertTrue(prefetch._commit_step()["committed"])
        self.assertEqual(len(self.requests), count)
        self.assertTrue(prefetch.is_user_barrier(current(game)["snapshot"]))
        self.assertEqual(current(game)["snapshot"]["reactionWindow"]["selected"]["seat"], 2)

    def test_switching_seats_gives_old_controlled_seat_to_the_engine(self):
        game = game_with_hands(10, [["3m"], ["4m", "5mr"], ["3m"] * 2, []])
        self.discard(game, "3m")
        service.STATE["controlledSeat"] = 1
        service.GAME_FLOW.advance(game)
        self.assertIn(2, [req["controlledSeat"] for req in self.requests])
        self.assertNotIn(1, [req["controlledSeat"] for req in self.requests])
        self.requests.clear()
        service.STATE["pendingSeatSwitch"] = 2
        service.GAME_FLOW.advance(game)
        self.assertIn(1, [req["controlledSeat"] for req in self.requests])
        self.assertNotIn(2, [req["controlledSeat"] for req in self.requests])
        self.assertTrue(service.build_legal_actions(current(game)["snapshot"]))

    def test_failure_does_not_commit_and_retry_keeps_candidate(self):
        game = service.create_empty_game(1)
        snapshot = self.discard(game, "1p")
        before = game["currentNodeId"]
        with patch.object(self.gateway._client, "request", side_effect=RuntimeError("test engine unavailable")):
            with self.assertRaisesRegex(RuntimeError, "test engine unavailable"):
                service.GAME_FLOW.advance(game)
        self.assertEqual(game["currentNodeId"], before)
        self.assertIsNone(snapshot["reactionWindow"])
        self.assertEqual(snapshot["pendingDiscard"]["pai"], "1p")
        self.gateway.prepare_reload()
        self.choose = lambda wire: "pon"
        service.GAME_FLOW.advance(game)
        self.assertEqual(current(game)["action"]["type"], "pon")

    def test_no_choice_does_not_dispatch_and_last_discard_does_not_offer_calls(self):
        game = service.create_empty_game(39)
        position = self.discard(game, "8m")
        position["drawIndex"] = len(position["wall"])
        snapshot_state.persist(position)
        window = service.ROUND_ACTIONS.evaluate_reactions(position)
        self.assertEqual(window["selected"]["response"]["type"], "none")
        self.assertFalse(self.requests)
        service.GAME_FLOW.advance(game)
        self.assertEqual(current(game)["action"]["type"], "round_result")
        self.assertEqual(current(game)["action"]["result"]["eventType"], "ryukyoku")

    def test_display_only_replay_window_does_not_stop_live_preparation(self):
        game = service.create_empty_game(1)
        position = self.discard(game, "3m")
        service.STATE["controlledSeat"] = 1
        position["reactionWindow"] = {
            "discard": copy.deepcopy(position["pendingDiscard"]),
            "reactions": [{"seat": 1, "response": {"type": "none", "actor": 1}}],
        }
        self.assertTrue(service.build_legal_actions(position))
        self.assertFalse(service.PLAY_PREFETCH.is_user_barrier(position))
        service.GAME_FLOW.advance(game)
        self.assertTrue(service.PLAY_PREFETCH.is_user_barrier(current(game)["snapshot"]))
