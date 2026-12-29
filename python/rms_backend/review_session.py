"""User action submission and pending-review coordination."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable

from . import game_tree
from .reaction_decision_history import mark_reaction_resolved
from . import snapshot_state
from .service_helpers import (
    build_comparison_result,
    build_reaction_comparison_result,
    build_special_action_comparison_result,
)


@dataclass
class ReviewSessionDependencies:
    build_legal_actions: Callable[..., list[dict[str, Any]]]
    refresh_reused_child: Callable[..., None]
    create_node: Callable[..., str]
    attach_mainline: Callable[..., None]
    promote_mainline: Callable[..., None]
    replace_pending_review_main_child: Callable[..., bool]


class ReviewSession:
    """Own the path from a user choice through review to a committed branch."""

    def __init__(
        self,
        state: dict[str, Any],
        round_actions: Any,
        round_progression: Any,
        decision_analysis: Any,
        engine_management: Any,
        game_flow: Any,
        dependencies: ReviewSessionDependencies,
    ) -> None:
        self.state = state
        self.round_actions = round_actions
        self.round_progression = round_progression
        self.decision_analysis = decision_analysis
        self.engine_management = engine_management
        self.game_flow = game_flow
        self.dependencies = dependencies

    def ensure_game_loaded(self):
        if not self.state["gameLoaded"] or not self.state["game"]:
            raise ValueError("No active game is loaded.")

    def _user_reaction_choice(self, snapshot, action_type, variant, candidate_id):
        seat = self.state["controlledSeat"]
        candidates = self.dependencies.build_legal_actions(snapshot, controlled_seat=seat)
        for candidate in candidates:
            if candidate["type"] != action_type:
                continue
            if candidate_id is not None:
                if candidate["id"] != candidate_id:
                    continue
            elif variant is not None and candidate["variant"] != variant:
                continue
            response = copy.deepcopy(candidate)
            del response["id"]
            return {
                "seat": seat,
                "response": response,
                "priority": self.round_actions.get_reaction_priority(response["type"]),
            }
        raise ValueError(f"Unsupported or unavailable reaction action: {action_type} ({variant})")


    def create_reaction_snapshot(self, parent_snapshot, action_type, variant=None, candidate_id=None):
        next_snapshot = copy.deepcopy(parent_snapshot)
        window = self.round_actions.prepare_reactions(next_snapshot)
        selected = self._user_reaction_choice(next_snapshot, action_type, variant, candidate_id)
        seat = selected["seat"]
        window["reactions"] = [
            selected if item.get("seat") == seat else item for item in window["reactions"]
        ]
        # A person's choice only resolves their own response. Other seats may
        # already have a higher-priority call (or any call if this seat passes).
        trigger = window["kan"] if next_snapshot["phase"] == "kan_reaction_window" else window["discard"]
        effective = self.round_actions.select_reaction(window["reactions"], int(trigger["actor"]))
        window["selected"] = copy.deepcopy(effective)
        mark_reaction_resolved(window, seat)
        action = copy.deepcopy(selected["response"])
        action["source"] = "user_reaction"
        if action["type"] != "none" and effective["seat"] == seat:
            self.round_actions.apply_reaction_action(next_snapshot, effective)
        else:
            action["decisionOnly"] = True
        return next_snapshot, selected, action

    def _record_choice(self, game, parent_id, action, next_snapshot, comparison):
        child_id = self.find_existing_child(game, parent_id, action)
        if child_id is None:
            child_id = self.dependencies.create_node(game, parent_id, action, next_snapshot)
        else:
            self.dependencies.refresh_reused_child(game, child_id, action, next_snapshot)
        child = game["nodes"][child_id]
        if comparison is not None and child.get("comparison") != comparison:
            child["comparison"] = copy.deepcopy(comparison)
            game_tree.mark_tree_changed(game)
        return child_id

    def find_existing_child(self, game, parent_id, action):
        identity = game_tree.action_identity(action)
        parent_node = game["nodes"].get(parent_id)
        if not parent_node:
            return None
        for child_id in parent_node.get("children", []):
            child = game["nodes"].get(child_id)
            if not child:
                continue
            child_action = child.get("action") or {}
            if game_tree.action_identity(child_action) == identity:
                return child_id
        return None

    def finalize(
        self,
        tile=None,
        action_type=None,
        variant=None,
        confirm_proposed=False,
        from_drawn=None,
        candidate_id=None,
    ):
        self.ensure_game_loaded()
        game = self.state["game"]
        pending_review = game.get("pendingReview")
        if not pending_review:
            raise ValueError("No pending review to finalize.")

        parent_id = pending_review["parentNodeId"]
        proposed_node_id = pending_review["proposedNodeId"]
        chosen_node_id = proposed_node_id
        if not confirm_proposed:
            parent_node = game["nodes"][parent_id]
            snapshot = parent_node["snapshot"]
            actor = self.state["controlledSeat"]
            reaction = pending_review["phase"] not in ("discard", "special")
            if reaction:
                if not action_type:
                    raise ValueError("An action type must be provided to finalize a reaction review.")
                next_snapshot, _selected, action = self.create_reaction_snapshot(
                    snapshot, action_type, variant, candidate_id)
                action["source"] = "user_review"
            elif tile:
                next_snapshot, action = self.round_actions.create_discard_snapshot(
                    snapshot, tile, source="user_review", from_drawn=from_drawn)
            elif action_type:
                next_snapshot, action = self.round_actions.create_special_snapshot(
                    snapshot, action_type, variant, source="user_review")
            else:
                raise ValueError("A tile or action type is required to finalize a review.")

            proposed = game["nodes"][proposed_node_id]["action"]
            if game_tree.action_identity(action) != game_tree.action_identity(proposed):
                analysis = self.decision_analysis.ensure_cached(parent_node, snapshot)
                comparison = None
                if isinstance(analysis, dict):
                    if reaction:
                        comparison = build_reaction_comparison_result(analysis, action_type, actor, variant, candidate_id)
                    elif tile:
                        comparison = build_comparison_result(analysis, tile, actor, action["tsumogiri"])
                    else:
                        comparison = build_special_action_comparison_result(analysis, action_type, actor, variant)
                chosen_node_id = self._record_choice(game, parent_id, action, next_snapshot, comparison)

        game["pendingReview"] = None
        if not self.dependencies.replace_pending_review_main_child(
            game,
            parent_id,
            proposed_node_id,
            chosen_node_id,
        ):
            self.dependencies.attach_mainline(parent_id, chosen_node_id)
        game["currentNodeId"] = chosen_node_id
        self.dependencies.promote_mainline(game, chosen_node_id)
        self.advance_after_review(game, game["nodes"][chosen_node_id]["snapshot"])

    def register(self, game, parent_id, child_id, comparison):
        self.dependencies.attach_mainline(parent_id, child_id)
        game["pendingReview"] = {
            "phase": comparison["phase"],
            "parentNodeId": parent_id,
            "proposedNodeId": child_id,
            "chosenKey": comparison["chosenKey"],
            "bestKey": comparison["bestKey"],
            "chosenPai": comparison.get("chosenPai"),
            "bestPai": comparison.get("bestPai"),
            "chosenLabel": comparison["chosenLabel"],
            "bestLabel": comparison["bestLabel"],
            "comparison": copy.deepcopy(comparison),
        }

    def should_trigger(self, comparison):
        if not self.state.get("decisionRecommendationsEnabled", True):
            return False
        if comparison is None:
            return False
        training = self.engine_management.training_config()
        mode = training.get("mode", "threshold_review")
        if mode == "preview_before_click":
            return False
        if mode == "no_review":
            return False
        if mode == "always_review":
            return True
        if mode == "threshold_review":
            if comparison.get("isBest"):
                return False
            threshold = float(training.get("mistakeThreshold", 0.25))
            best_bar = float(comparison.get("bestBar", 0.0) or 0.0)
            chosen_bar = float(comparison.get("chosenBar", 0.0) or 0.0)
            if best_bar > 0:
                ratio = max(0.0, min(1.0, chosen_bar / best_bar))
                return ratio < threshold
            return float(comparison.get("valueGap", 0.0) or 0.0) > 0.0
        return False

    def advance_after_review(self, game, node_snapshot):
        if node_snapshot["phase"] in ("game_end", "match_end", "round_result"):
            return
        if (
            self.state.get("mode") != "play"
            and node_snapshot["phase"] not in ("reaction_window", "kan_reaction_window", "reach_declaration")
        ):
            self.game_flow.advance(game)

    def _submit_choice(self, game, action, next_snapshot, comparison, *, force_commit=False):
        parent_id = game["currentNodeId"]
        child_id = self._record_choice(game, parent_id, action, next_snapshot, comparison)
        if not force_commit and self.should_trigger(comparison):
            self.register(game, parent_id, child_id, comparison)
            game["currentNodeId"] = parent_id
            return False

        self.dependencies.attach_mainline(parent_id, child_id)
        game["currentNodeId"] = child_id
        self.dependencies.promote_mainline(game, child_id)
        return True

    def submit_special_action(self, action_type, variant=None):
        self.ensure_game_loaded()
        game = self.state["game"]
        if game.get("pendingReview"):
            self.finalize(action_type=action_type, variant=variant)
            return

        current_snapshot = game["nodes"][game["currentNodeId"]]["snapshot"]
        current_node = game["nodes"][game["currentNodeId"]]
        actor = current_snapshot["currentActor"]

        if current_snapshot["phase"] != "discard":
            raise ValueError("This action is only legal during discard selection.")
        if actor != self.state["controlledSeat"]:
            raise ValueError("Only the controlled seat can declare this action.")

        next_snapshot, action = self.round_actions.create_special_snapshot(current_snapshot, action_type, variant, source="user")
        comparison = None
        analysis = self.decision_analysis.ensure_cached(current_node, current_snapshot)
        if isinstance(analysis, dict):
            comparison = build_special_action_comparison_result(
                analysis,
                action_type,
                actor,
                variant,
            )

        if not self._submit_choice(game, action, next_snapshot, comparison):
            return

        if action_type in ("ankan", "kakan") and next_snapshot["phase"] == "game_end":
            self.round_progression.advance_terminal_round(game)
            return

        if action_type == "ryukyoku":
            self.round_progression.advance_terminal_round(game)

    def submit_discard(self, tile, from_drawn=None):
        self._submit_discard(tile, from_drawn, phase="discard")

    def toggle_riichi(self):
        self.submit_special_action("reach", "declare")

    def submit_riichi_discard(self, tile, from_drawn=None):
        self._submit_discard(tile, from_drawn, phase="reach_declaration")

    def _submit_discard(self, tile, from_drawn, *, phase):
        self.ensure_game_loaded()
        game = self.state["game"]
        if game.get("pendingReview"):
            self.finalize(tile=tile, from_drawn=from_drawn)
            return

        node = game["nodes"][game["currentNodeId"]]
        snapshot = node["snapshot"]
        actor = snapshot["currentActor"]
        if actor != self.state["controlledSeat"]:
            raise ValueError("It is not the controlled seat's turn.")
        if snapshot["phase"] != phase:
            raise ValueError("The current state is not waiting for this discard.")

        next_snapshot, action = self.round_actions.create_discard_snapshot(snapshot, tile, from_drawn=from_drawn)
        analysis = self.decision_analysis.ensure_cached(node, snapshot)
        comparison = None
        if isinstance(analysis, dict):
            comparison = build_comparison_result(analysis, tile, actor, action["tsumogiri"])
        self._submit_choice(game, action, next_snapshot, comparison,
                            force_commit=phase == "discard" and snapshot.get("pendingRiichiSeat") == actor)

    def submit_abortive_draw(self, reason):
        self.submit_special_action("ryukyoku", reason)

    def submit_self_hora(self):
        self.submit_special_action("hora", "tsumo")

    def submit_self_kan(self, variant):
        action_type = str(variant or "").split(":", 1)[0] or "ankan"
        self.submit_special_action(action_type, variant)

    def submit_riichi_ankan_skip(self):
        self.ensure_game_loaded()
        game = self.state["game"]
        parent_id = game["currentNodeId"]
        parent_node = game["nodes"][parent_id]
        parent_snapshot = parent_node["snapshot"]
        actor = int(parent_snapshot.get("currentActor", -1))
        if (
            parent_snapshot.get("phase") != "discard"
            or actor != self.state["controlledSeat"]
        ):
            raise ValueError("Skip is only legal during the controlled riichi ankan choice.")
        action = next(
            (
                copy.deepcopy(candidate)
                for candidate in self.dependencies.build_legal_actions(parent_snapshot, controlled_seat=actor)
                if candidate.get("type") == "none"
            ),
            None,
        )
        if action is None:
            raise ValueError("The current position has no riichi ankan skip action.")
        action.pop("id", None)
        action["decisionOnly"] = True
        action["source"] = "user"
        next_snapshot = copy.deepcopy(parent_snapshot)
        next_snapshot["riichiDiscardState"] = "tsumogiri"
        snapshot_state.persist(next_snapshot)
        child_id = self.dependencies.create_node(game, parent_id, action, next_snapshot)

        analysis = self.decision_analysis.ensure_cached(parent_node, parent_snapshot)
        if isinstance(analysis, dict):
            comparison = build_special_action_comparison_result(
                analysis,
                "none",
                actor,
                action.get("variant"),
            )
            if comparison is not None:
                game["nodes"][child_id]["comparison"] = comparison
        self.dependencies.attach_mainline(parent_id, child_id)
        game["currentNodeId"] = child_id
        self.dependencies.promote_mainline(game, child_id)
        self.game_flow.process_riichi_auto_tsumogiri(game, next_snapshot, actor)

    def submit_reaction(self, action_type, variant=None, candidate_id=None):
        self.ensure_game_loaded()
        game = self.state["game"]
        current_snapshot = game["nodes"][game["currentNodeId"]]["snapshot"]
        current_node = game["nodes"][game["currentNodeId"]]

        if current_snapshot["phase"] not in ("reaction_window", "kan_reaction_window"):
            raise ValueError("The current state is not waiting for a reaction.")

        if game.get("pendingReview"):
            self.finalize(
                action_type=action_type,
                variant=variant,
                candidate_id=candidate_id,
            )
            return

        next_snapshot, _selected, action = self.create_reaction_snapshot(
            current_snapshot,
            action_type,
            variant,
            candidate_id,
        )
        comparison = None
        analysis = self.decision_analysis.ensure_cached(current_node, current_snapshot)
        if isinstance(analysis, dict):
            comparison = build_reaction_comparison_result(
                analysis,
                action_type,
                self.state["controlledSeat"],
                variant,
                candidate_id,
            )

        if self._submit_choice(game, action, next_snapshot, comparison):
            self.advance_after_review(game, next_snapshot)
