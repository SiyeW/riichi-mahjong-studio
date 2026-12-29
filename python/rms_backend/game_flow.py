"""High-level coordination of draws, discards, reactions and round transitions."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable

from . import snapshot_state
from .reaction_decision_history import get_active_reaction_window, reaction_window_field
from .rule_kernel import can_ankan, can_declare_riichi, can_declare_tsumo
from .service_helpers import actor_just_drew


@dataclass
class GameFlowDependencies:
    controlled_seat: Callable[[], int]
    action_weight_path: Callable[[], str]
    choose_ai_action: Callable[..., dict[str, Any]]
    build_legal_actions: Callable[..., list[dict[str, Any]]]
    controlled_seat_has_pending_action: Callable[[dict[str, Any]], bool]
    apply_pending_seat_switch: Callable[[dict[str, Any]], bool]
    materialize_automatic_reaction_decisions: Callable[..., dict[str, Any]]
    create_node: Callable[..., str]
    attach_mainline: Callable[..., None]
    promote_mainline: Callable[..., None]
    debug: Callable[[str], None]


class GameFlow:
    """Advance the live game tree one observable action at a time."""

    def __init__(
        self,
        round_actions: Any,
        round_progression: Any,
        dependencies: GameFlowDependencies,
    ) -> None:
        self.round_actions = round_actions
        self.round_progression = round_progression
        self.dependencies = dependencies

    def choose_ai_discard(self, snapshot, actor):
        snapshot_state.sync(snapshot)
        response = self.dependencies.choose_ai_action(snapshot, actor, self.dependencies.action_weight_path())
        kind = response.get("type")
        if actor_just_drew(snapshot, actor):
            if kind == "reach" and can_declare_riichi(snapshot, actor):
                return {"type": "reach", "variant": "declare", "actor": actor}
            if kind in ("ankan", "kakan", "hora", "ryukyoku"):
                return response
            if kind == "none" and response.get("variant") == "skip_ankan":
                return response

        if kind == "dahai" and response.get("pai") in snapshot["hands"][actor]:
            # The selected host candidate omits False on hand discards.
            return {**response, "tsumogiri": bool(response.get("tsumogiri"))}

        # A fallback must respect kuikae and declaration discard restrictions.
        choices = [action for action in self.dependencies.build_legal_actions(snapshot, controlled_seat=actor)
                   if action["type"] == "dahai"]
        if not choices:
            raise ValueError(f"No legal fallback discard for actor {actor}.")
        return next((action for action in choices if action.get("tsumogiri")), choices[-1])

    def create_tsumo_node(self, game, parent_snapshot, actor, source="wall"):
        """Create a TSUMO child node: draw a tile for the actor, transitioning to discard phase."""
        self._draw_and_commit(game, copy.deepcopy(parent_snapshot), actor, source)

    def _draw_and_commit(self, game, next_snapshot, actor, source):
        """Draw into an owned snapshot. Sorting the hand loses the draw's position."""
        drawn_tile = self.round_actions.draw_tile(next_snapshot, actor, source=source)
        next_snapshot["pendingRinshanDraw"] = False
        next_snapshot["phase"] = "discard"
        snapshot_state.persist(next_snapshot)
        action = {
            "type": "tsumo",
            "actor": actor,
            "pai": drawn_tile,
        }
        if source != "wall":
            action["source"] = source
        self._commit_action(game, next_snapshot, action)

    def advance_reaction_window(self, game, snapshot):
        """Resolve other seats' choices before committing the action or next draw."""
        switched = self.dependencies.apply_pending_seat_switch(snapshot)
        window = self.round_actions.prepare_reactions(snapshot, refresh=bool(switched))
        if self.dependencies.controlled_seat_has_pending_action(snapshot):
            return

        resolution = self.dependencies.materialize_automatic_reaction_decisions(game, snapshot, window["selected"])
        next_snapshot = copy.deepcopy(resolution)
        selected = get_active_reaction_window(next_snapshot)["selected"]
        response = selected["response"]
        self.round_actions.apply_reaction_action(next_snapshot, selected)

        exhausted = False
        if next_snapshot["phase"] != "game_end" and response.get("type") == "none":
            actor = next_snapshot["currentActor"]
            if next_snapshot.get("pendingRinshanDraw"):
                self._draw_and_commit(game, next_snapshot, actor, "rinshan")
                return
            if self.round_progression.has_wall_draw_available(next_snapshot):
                self._draw_and_commit(game, next_snapshot, actor, "wall")
                return
            self.round_progression.mark_exhaustive_ryukyoku(next_snapshot)
            exhausted = True

        if next_snapshot["phase"] == "game_end":
            last = next_snapshot["lastAction"]
            if last["type"] == "ryukyoku":
                action = {
                    "type": "ryukyoku",
                    "actor": last["actor"],
                    "reason": last.get("reason"),
                    "reasonLabel": last.get("reasonLabel"),
                }
            else:
                action = {key: last[key] for key in ("type", "actor", "target", "pai")}
        else:
            action = copy.deepcopy(response)

        self._commit_action(game, next_snapshot, action)
        if exhausted:
            self.round_progression.advance_terminal_round(game)

    def process_ai_discard(self, game, snapshot, actor):
        """Compute AI discard action and create the appropriate child node."""
        choice = self.choose_ai_discard(snapshot, actor)
        kind = choice["type"]
        if kind == "dahai":
            next_snapshot, action = self.round_actions.create_discard_snapshot(
                snapshot, choice["pai"], source="ai", from_drawn=bool(choice.get("tsumogiri")))
        elif kind == "none" and choice.get("variant") == "skip_ankan":
            next_snapshot = copy.deepcopy(snapshot)
            next_snapshot["riichiDiscardState"] = "tsumogiri"
            snapshot_state.persist(next_snapshot)
            action = dict(type="none", variant="skip_ankan", actor=actor, decisionOnly=True,
                          pai=snapshot_state.drawn_tile(snapshot, actor), tsumogiri=True, source="ai")
        else:
            next_snapshot, action = self.round_actions.create_special_snapshot(
                snapshot, kind, choice.get("variant"), source="ai")
        self._commit_action(game, next_snapshot, action)
        if kind == "none":
            self.process_riichi_auto_tsumogiri(game, next_snapshot, actor)
        elif kind in ("ankan", "kakan", "ryukyoku") and next_snapshot["phase"] == "game_end":
            self.round_progression.advance_terminal_round(game)

    def process_riichi_auto_tsumogiri(self, game, snapshot, actor):
        """Auto-discard only the tile from the recorded draw."""
        drawn_tile = snapshot_state.drawn_tile(snapshot, actor)
        if not drawn_tile:
            raise ValueError("Cannot determine drawn tile for riichi auto-tsumogiri.")
        next_snapshot, action = self.round_actions.create_discard_snapshot(
            snapshot, drawn_tile, source="riichi_auto", from_drawn=True)
        next_snapshot["riichiDiscardState"] = None
        self._commit_action(game, next_snapshot, action)

    def _commit_action(self, game, next_snapshot, action):
        parent_id = game["currentNodeId"]
        child_id = self.dependencies.create_node(game, parent_id, action, next_snapshot)
        self.dependencies.attach_mainline(parent_id, child_id)
        game["currentNodeId"] = child_id
        self.dependencies.promote_mainline(game, child_id)

    def advance(self, game):
        """Process exactly one mjai action per call, creating a tree node for each frame."""
        current_snapshot = game["nodes"][game["currentNodeId"]]["snapshot"]

        if current_snapshot["phase"] == "match_end":
            return

        if current_snapshot["phase"] == "game_end":
            self.round_progression.advance_terminal_round(game)
            return

        if current_snapshot["phase"] == "round_result":
            match_state = game.get("matchState") or {}
            last_result = (current_snapshot.get("lastAction") or {}).get("result") or {}
            round_result_stub = {
                "canRenchan": bool(last_result.get("canRenchan", False)),
                "hasHora": bool(last_result.get("hasHora", False)),
                "hasAbortiveRyukyoku": bool(last_result.get("hasAbortiveRyukyoku", False)),
                "eventType": last_result.get("eventType"),
                "eventData": copy.deepcopy(last_result.get("eventData") or {}),
                "scores": copy.deepcopy(last_result.get(
                    "scores",
                    current_snapshot.get("scores", [25000, 25000, 25000, 25000]),
                )),
                "kyotakuLeft": int(last_result.get("kyotakuLeft", current_snapshot.get("kyotaku", 0))),
            }
            if match_state.get("ended"):
                game["currentNodeId"] = self.round_progression.ensure_match_end_node(
                    game,
                    game["currentNodeId"],
                    current_snapshot,
                    round_result_stub,
                    match_state,
                )
            else:
                next_kyoku_snapshot = self.round_progression.create_next_kyoku_snapshot(
                    current_snapshot,
                    match_state,
                )
                self.round_progression.commit_system_transition(
                    game,
                    game["currentNodeId"],
                    {
                        "type": "start_kyoku",
                        "source": "system",
                        "bakaze": match_state.get("bakaze", "E"),
                        "kyoku": match_state.get("kyoku", 1),
                    },
                    next_kyoku_snapshot,
                )
            return

        if current_snapshot["phase"] == "reach_declaration":
            if current_snapshot["currentActor"] == self.dependencies.controlled_seat():
                return
            actor = current_snapshot["currentActor"]
            self.process_ai_discard(game, current_snapshot, actor)
            return

        if self.round_progression.has_immediate_dora_reveal(current_snapshot):
            next_snapshot = copy.deepcopy(current_snapshot)
            self.round_progression.consume_immediate_dora_reveal(next_snapshot)
            self.round_progression.reveal_next_dora(next_snapshot)
            self.round_progression.maybe_mark_abortive_ryukyoku(next_snapshot)
            snapshot_state.persist(next_snapshot)
            action = copy.deepcopy(next_snapshot.get("lastAction") or {"type": "dora", "actor": current_snapshot.get("currentActor", 0)})
            self._commit_action(game, next_snapshot, action)
            return

        if current_snapshot.get("pendingRinshanDraw") and current_snapshot["phase"] == "draw_or_discard":
            actor = current_snapshot["currentActor"]
            self.create_tsumo_node(game, current_snapshot, actor, source="rinshan")
            return

        if reaction_window_field(current_snapshot):
            self.advance_reaction_window(game, current_snapshot)
            return

        self.dependencies.apply_pending_seat_switch(current_snapshot)
        actor = current_snapshot["currentActor"]

        if current_snapshot["phase"] == "draw_or_discard":
            if len(current_snapshot["hands"][actor]) % 3 == 2:
                current_snapshot["phase"] = "discard"
            else:
                if not self.round_progression.has_wall_draw_available(current_snapshot):
                    self.round_progression.mark_exhaustive_ryukyoku(current_snapshot)
                    self.round_progression.advance_terminal_round(game)
                    return
                self.create_tsumo_node(game, current_snapshot, actor)
                return

        if actor == self.dependencies.controlled_seat() and current_snapshot["phase"] == "discard":
            if current_snapshot.get("riichiAccepted", [False, False, False, False])[actor]:
                if current_snapshot.get("riichiDiscardState") == "tsumogiri":
                    self.process_riichi_auto_tsumogiri(game, current_snapshot, actor)
                    return
                if actor_just_drew(current_snapshot, actor) and can_declare_tsumo(current_snapshot, actor):
                    self.dependencies.debug(f"[FLOW] advance_game_flow WAIT_USER riichi tsumo available actor={actor}")
                    return

                riichi_state = current_snapshot.get("riichiDiscardState")
                if riichi_state == "ankan_choice":
                    current_snapshot["riichiDiscardState"] = None
                    self.process_riichi_auto_tsumogiri(game, current_snapshot, actor)
                    return
                if riichi_state != "pending_pause":
                    current_snapshot["riichiDiscardState"] = "pending_pause"
                    return
                if can_ankan(current_snapshot, actor):
                    current_snapshot["riichiDiscardState"] = "ankan_choice"
                    return
                current_snapshot["riichiDiscardState"] = None
                self.process_riichi_auto_tsumogiri(game, current_snapshot, actor)
                return

            self.dependencies.debug(f"[FLOW] advance_game_flow WAIT_USER phase={current_snapshot['phase']} actor={actor}")
            return

        if current_snapshot["phase"] != "discard":
            return

        if current_snapshot.get("riichiAccepted", [False, False, False, False])[actor]:
            if actor_just_drew(current_snapshot, actor) and can_declare_tsumo(current_snapshot, actor):
                pass  # fall through to the decision engine — AI needs to decide tsumo
            elif can_ankan(current_snapshot, actor):
                pass  # fall through to the decision engine — AI needs to decide ankan
            else:
                self.process_riichi_auto_tsumogiri(game, current_snapshot, actor)
                return

        self.dependencies.debug(f"[FLOW] advance_game_flow -> _process_ai_discard phase={current_snapshot['phase']} actor={actor}")
        self.process_ai_discard(game, current_snapshot, actor)
