"""In-round snapshot mutations for draws, discards, kans and reactions."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable

from . import legal_actions
from . import snapshot_state
from .hora_calculation import compute_hora_result
from .reaction_decision_history import get_active_reaction_window, reaction_window_field, reaction_window_prepared
from .rule_kernel import can_declare_riichi, can_declare_ron, can_declare_tsumo, get_valid_riichi_discards
from .service_helpers import (
    actor_just_drew,
    get_abortive_reason_label,
    get_forbidden_discard_families_after_self_furo,
    get_pon_tiles,
    normalize_tile_family,
    resolve_reaction_hand_consumed,
    sort_tiles,
)


@dataclass
class RoundActionDependencies:
    controlled_seat: Callable[[], int]
    action_weight_path: Callable[[], str]
    choose_ai_action: Callable[..., dict[str, Any]]


class RoundActions:
    """Apply action-level mutations to a supplied round snapshot."""

    def __init__(self, round_progression: Any, dependencies: RoundActionDependencies) -> None:
        self.round_progression = round_progression
        self.dependencies = dependencies

    def draw_tile(self, snapshot, seat, source="wall"):
        snapshot_state.sync(snapshot)
        if source == "rinshan":
            if not self.round_progression.has_rinshan_draw_available(snapshot):
                raise ValueError("Rinshan exhausted.")
            tile = snapshot["rinshanWall"][0]
            snapshot["rinshanWall"] = snapshot["rinshanWall"][1:]
            # 开杠摸岭上牌：王牌区向牌山区扩张一格，牌山最后一张变为不可摸
            if snapshot["drawIndex"] < len(snapshot["wall"]):
                snapshot["wall"] = snapshot["wall"][:-1]
        else:
            if snapshot["drawIndex"] >= len(snapshot["wall"]):
                raise ValueError("Wall exhausted.")
            tile = snapshot["wall"][snapshot["drawIndex"]]
            snapshot["drawIndex"] += 1
        snapshot["hands"][seat].append(tile)
        snapshot["hands"][seat] = sort_tiles(snapshot["hands"][seat])
        snapshot["lastAction"] = {
            "type": "tsumo",
            "actor": seat,
            "pai": tile,
            "source": source,
        }
        snapshot["actionHistory"].append(
            {
                "type": "tsumo",
                "actor": seat,
                "pai": tile,
                "tsumogiri": False,
                "source": source,
            }
        )
        snapshot_state.persist(snapshot)
        return tile


    @staticmethod
    def _settle_win(snapshot, winner, target, tile):
        tsumo = winner == target
        result = compute_hora_result(snapshot, winner, target, tile, tsumo)
        event = dict(type="hora", actor=winner, target=target, pai=tile)
        details = {key: result[key] for key in (
            "deltas", "uraMarkers", "han", "fu", "yaku", "yakuDetails", "isOpenHand", "cost")}
        snapshot["lastAction"] = {**event, "isTsumo": tsumo, **details}
        snapshot["actionHistory"].append(event)
        snapshot["pendingDiscard"] = None
        snapshot["reactionWindow"] = None
        snapshot["kanReactionWindow"] = None
        snapshot["pendingKan"] = None
        snapshot["phase"] = "game_end"
        snapshot["currentActor"] = winner
        snapshot_state.persist(snapshot)

    def create_special_snapshot(self, parent_snapshot, action_type, variant=None, source="user"):
        actor = parent_snapshot["currentActor"]
        next_snapshot = copy.deepcopy(parent_snapshot)

        if action_type == "reach" and variant == "declare":
            if parent_snapshot["riichiAccepted"][actor]:
                raise ValueError("This seat has already accepted riichi this hand.")
            if not actor_just_drew(parent_snapshot, actor):
                raise ValueError("Riichi can only be declared immediately after drawing.")
            if parent_snapshot["scores"][actor] < 1000:
                raise ValueError("Riichi requires at least 1000 points.")
            if not can_declare_riichi(parent_snapshot, actor):
                raise ValueError("Riichi is not legal in the current position.")
            next_snapshot["pendingRiichiSeat"] = actor
            next_snapshot["riichiDeclared"][actor] = True
            next_snapshot["phase"] = "reach_declaration"
            next_snapshot["lastAction"] = {
                "type": "reach",
                "actor": actor,
                "pai": "",
            }
            next_snapshot["actionHistory"].append({
                "type": "reach",
                "actor": actor,
            })
            next_snapshot["pendingDiscard"] = None
            next_snapshot["reactionWindow"] = None
            snapshot_state.persist(next_snapshot)
            action = dict(type="reach", actor=actor, variant="declare", source=source)
            return next_snapshot, action

        if action_type == "ryukyoku" and variant == "kyuushu_kyuuhai":
            if not self.round_progression.can_declare_kyuushu_kyuuhai(parent_snapshot, actor):
                raise ValueError("This hand cannot declare 9 terminals abortive draw.")
            self.round_progression.mark_abortive_ryukyoku(next_snapshot, variant, actor=actor)
            action = {
                "type": "ryukyoku",
                "actor": actor,
                "reason": variant,
                "reasonLabel": get_abortive_reason_label(variant),
                "source": source,
            }
            return next_snapshot, action

        if action_type == "hora":
            if not actor_just_drew(parent_snapshot, actor):
                raise ValueError("Tsumo can only be declared on a self-drawn tile.")
            if not can_declare_tsumo(parent_snapshot, actor):
                raise ValueError("Tsumo is not legal in the current position.")
            winning_tile = snapshot_state.drawn_tile(parent_snapshot, actor)
            if not winning_tile:
                raise ValueError("Unable to resolve the tsumo tile for settlement.")

            self.round_progression.promote_delayed_dora_reveal(next_snapshot)
            self.round_progression.reveal_all_pending_dora(next_snapshot)
            self._settle_win(next_snapshot, actor, actor, winning_tile)
            action = {
                "type": "hora",
                "actor": actor,
                "target": actor,
                "pai": winning_tile,
                "variant": "tsumo",
                "source": source,
            }
            return next_snapshot, action

        if action_type in ("ankan", "kakan"):
            entry = next(
                (
                    item for item in legal_actions.get_legal_kan_actions(parent_snapshot, actor)
                    if item["type"] == action_type and item.get("variant") == variant
                ),
                None,
            )
            if not entry:
                raise ValueError(f"Kan variant is not legal in the current position: {variant or action_type}")
            response = {
                "type": entry["type"],
                "variant": entry["variant"],
                "actor": actor,
                "pai": entry.get("pai"),
                "consumed": copy.deepcopy(entry.get("consumed") or []),
                "label": entry.get("label"),
            }
            self.apply_self_kan_action(next_snapshot, response)
            action = copy.deepcopy(response)
            action["source"] = source
            return next_snapshot, action

        raise ValueError(f"Unsupported discard-phase special action: {action_type} ({variant})")

    def create_discard_snapshot(self, parent_snapshot, tile, source="user", from_drawn=None):
        actor = parent_snapshot["currentActor"]
        next_snapshot = copy.deepcopy(parent_snapshot)
        if parent_snapshot["phase"] == "reach_declaration":
            if normalize_tile_family(tile) not in get_valid_riichi_discards(parent_snapshot, actor):
                raise ValueError("The declaration discard must leave the hand in tenpai.")
        self.apply_discard(next_snapshot, actor, tile, from_drawn=from_drawn)
        action = {**next_snapshot["lastAction"], "source": source}
        if not action.get("riichi"):
            action.pop("riichi", None)
        return next_snapshot, action

    def apply_discard(self, snapshot, actor, tile, from_drawn=None):
        snapshot_state.sync(snapshot)
        hand = snapshot["hands"][actor]
        if tile not in hand:
            raise ValueError(f"Tile {tile} not found in actor {actor} hand.")
        riichi = snapshot["phase"] == "reach_declaration"
        tsumogiri = self.resolve_discard_tsumogiri(snapshot, actor, tile, from_drawn)
        if snapshot["riichiAccepted"][actor] and not tsumogiri:
            raise ValueError("Only tsumogiri is allowed after riichi.")
        if normalize_tile_family(tile) in get_forbidden_discard_families_after_self_furo(snapshot, actor):
            raise ValueError("This discard is forbidden after a call.")
        hand.remove(tile)
        self.round_progression.promote_delayed_dora_reveal(snapshot)
        if snapshot["riichiAccepted"][actor]:
            self.round_progression.ensure_ippatsu_flags(snapshot)[actor] = False
        event = dict(type="dahai", actor=actor, pai=tile, tsumogiri=tsumogiri, riichi=riichi)
        snapshot["pendingDiscard"] = dict(actor=actor, pai=tile, tsumogiri=tsumogiri,
                                          targetActor=(actor + 1) % 4, riichi=riichi)
        snapshot["pendingRiichiDiscard"] = None
        snapshot["reactionWindow"] = None
        snapshot["lastAction"] = event
        snapshot["actionHistory"].append(event.copy())
        snapshot["turn"] += 1
        snapshot["currentActor"] = actor
        snapshot["phase"] = "reaction_window"
        snapshot_state.persist(snapshot)

    @staticmethod
    def resolve_discard_tsumogiri(snapshot, actor, tile, requested=None):
        if snapshot_state.drawn_tile(snapshot, actor) != tile:
            return False
        return requested is not False or snapshot["hands"][actor].count(tile) == 1

    def get_reaction_priority(self, action_type):
        priorities = {
            "none": 0,
            "chi": 1,
            "pon": 2,
            "daiminkan": 3,
            "hora": 4,
        }
        return priorities.get(action_type, -1)


    def can_resolve_hora_reaction(self, snapshot, winner):
        return can_declare_ron(snapshot, winner)


    def normalize_called_tile(self, snapshot, actor, tile):
        if tile in snapshot["hands"][actor]:
            return tile

        normalized_candidates = {
            "5m": ["5m", "5mr"],
            "5p": ["5p", "5pr"],
            "5s": ["5s", "5sr"],
        }.get(tile, [tile])

        for candidate in normalized_candidates:
            if candidate in snapshot["hands"][actor]:
                return candidate

        return tile


    def remove_consumed_tiles(self, snapshot, actor, consumed):
        snapshot_state.sync(snapshot)
        for tile in consumed:
            actual_tile = self.normalize_called_tile(snapshot, actor, tile)
            if actual_tile not in snapshot["hands"][actor]:
                raise ValueError(f"Consumed tile {tile} not found in actor {actor} hand.")
            snapshot["hands"][actor].remove(actual_tile)
        snapshot_state.persist(snapshot)


    def remove_single_tile(self, snapshot, actor, tile):
        snapshot_state.sync(snapshot)
        actual_tile = self.normalize_called_tile(snapshot, actor, tile)
        if actual_tile not in snapshot["hands"][actor]:
            raise ValueError(f"Tile {tile} not found in actor {actor} hand.")
        snapshot["hands"][actor].remove(actual_tile)
        snapshot_state.persist(snapshot)
        return actual_tile


    def apply_self_kan_action(self, snapshot, response):
        snapshot_state.sync(snapshot)
        actor = int(response["actor"])
        action_type = str(response.get("type") or "")
        # The riichi ankan prompt is a one-shot state. Carrying it into the
        # rinshan draw would expose a second, invalid skip prompt.
        snapshot["riichiDiscardState"] = None
        self.round_progression.clear_all_ippatsu(snapshot)
        self.round_progression.promote_delayed_dora_reveal(snapshot)
        snapshot_state.persist(snapshot)
        if action_type == "kakan":
            self.start_kakan_reaction_window(snapshot, response)
            return
        if action_type in ("ankan", "daiminkan"):
            self.remove_consumed_tiles(snapshot, actor, response.get("consumed", []))
            snapshot["melds"][actor].append(copy.deepcopy(response))
        else:
            raise ValueError(f"Unsupported kan action: {action_type}")

        snapshot["lastAction"] = copy.deepcopy(response)
        snapshot["actionHistory"].append(copy.deepcopy(response))
        snapshot_state.persist(snapshot)
        if action_type == "ankan":
            self.round_progression.queue_dora_reveal(snapshot, after_action=False)
        else:
            self.round_progression.queue_dora_reveal(snapshot, after_action=True)
        snapshot["currentActor"] = actor
        snapshot["pendingRinshanDraw"] = True
        snapshot["phase"] = "draw_or_discard"
        snapshot_state.persist(snapshot)


    def reaction_candidates(self, snapshot, seat):
        return legal_actions.build_reaction_candidates(
            snapshot, seat, can_resolve_hora_reaction=self.can_resolve_hora_reaction,
        )

    def build_kan_reaction_window(self, snapshot):
        return self._collect_reactions(snapshot, "pendingKan", "kan")

    def prepare_reactions(self, snapshot, *, refresh=False):
        field = reaction_window_field(snapshot)
        if field is None:
            raise ValueError("The current state is not waiting for a reaction.")
        if refresh or not reaction_window_prepared(snapshot, self.dependencies.controlled_seat()):
            if field == "kanReactionWindow":
                snapshot[field] = self.build_kan_reaction_window(snapshot)
            else:
                snapshot[field] = self.evaluate_reactions(snapshot)
        return snapshot[field]

    @staticmethod
    def select_reaction(reactions, triggering_seat):
        return max(reactions, key=lambda item: (
            item["priority"], -((item["seat"] - triggering_seat) % 4),
        ))

    def _collect_reactions(self, snapshot, pending_key, window_key):
        snapshot_state.sync(snapshot)
        trigger = snapshot.get(pending_key)
        if not trigger:
            raise ValueError(f"Missing {pending_key} in the reaction phase.")
        triggering_seat = int(trigger["actor"])
        controlled_seat = self.dependencies.controlled_seat()
        previous = get_active_reaction_window(snapshot)
        resolved = {
            item["seat"]: item for item in previous.get("reactions", [])
            if item.get("seat") in previous.get("resolvedSeats", [])
        }
        reactions = []
        thinking_time = 0.0
        for offset in range(1, 4):
            seat = (triggering_seat + offset) % 4
            if seat in resolved:
                reactions.append(copy.deepcopy(resolved[seat]))
                continue
            response = {"type": "none", "actor": seat, "variant": "none", "label": "Pass"}
            if seat != controlled_seat:
                candidates = self.reaction_candidates(snapshot, seat)
                if candidates:
                    response = self.dependencies.choose_ai_action(
                        snapshot, seat, self.dependencies.action_weight_path(),
                        candidates=candidates, accumulate_thinking=False,
                    )
                    thinking_time = max(thinking_time, float(
                        (response.get("meta") or {}).get("thinking_time_s") or 0.0
                    ))
            reactions.append({
                "seat": seat,
                "response": response,
                "priority": self.get_reaction_priority(response["type"]),
            })
        return {
            window_key: copy.deepcopy(trigger),
            "reactions": reactions,
            "selected": copy.deepcopy(self.select_reaction(reactions, triggering_seat)),
            "thinkingTimeS": thinking_time,
            "awaitingSeat": controlled_seat,
            **({"resolvedSeats": list(resolved)} if resolved else {}),
        }


    def start_kakan_reaction_window(self, snapshot, response):
        snapshot_state.sync(snapshot)
        actor = int(response["actor"])
        pai = str(response.get("pai") or "")
        consumed = None
        for meld in snapshot["melds"][actor]:
            if meld.get("type") == "pon" and normalize_tile_family(meld.get("pai")) == normalize_tile_family(pai):
                consumed = get_pon_tiles(meld)
                break
        if not consumed:
            raise ValueError("Added kan requires an existing pon.")
        self.remove_single_tile(snapshot, actor, pai)
        response = copy.deepcopy(response)
        response["consumed"] = consumed
        pending_kan = copy.deepcopy(response)
        pending_kan["source"] = "kakan"
        snapshot["pendingKan"] = pending_kan
        snapshot["pendingDiscard"] = None
        snapshot["reactionWindow"] = None
        snapshot["lastAction"] = copy.deepcopy(response)
        snapshot["actionHistory"].append(copy.deepcopy(response))
        snapshot["currentActor"] = actor
        snapshot["phase"] = "kan_reaction_window"
        snapshot["kanReactionWindow"] = None
        snapshot_state.persist(snapshot)


    def finalize_kakan_resolution(self, snapshot):
        snapshot_state.sync(snapshot)
        pending_kan = copy.deepcopy(snapshot.get("pendingKan"))
        if not pending_kan:
            return

        actor = int(pending_kan["actor"])
        pai = str(pending_kan.get("pai") or "")
        upgraded = False
        for meld in snapshot["melds"][actor]:
            if meld.get("type") == "pon" and normalize_tile_family(meld.get("pai")) == normalize_tile_family(pai):
                meld["type"] = "kakan"
                meld["kakan"] = pai
                meld["consumed"] = copy.deepcopy(pending_kan["consumed"])
                upgraded = True
                break
        if not upgraded:
            snapshot["melds"][actor].append(copy.deepcopy(pending_kan))

        snapshot["pendingKan"] = None
        snapshot["kanReactionWindow"] = None
        snapshot_state.persist(snapshot)
        self.round_progression.queue_dora_reveal(snapshot, after_action=True)
        snapshot["pendingRinshanDraw"] = True
        snapshot["currentActor"] = actor
        snapshot["phase"] = "draw_or_discard"
        snapshot_state.persist(snapshot)


    def evaluate_reactions(self, snapshot):
        return self._collect_reactions(snapshot, "pendingDiscard", "discard")


    def finalize_pending_discard_to_river(self, snapshot):
        snapshot_state.sync(snapshot)
        pending_discard = snapshot.get("pendingDiscard")
        if not pending_discard:
            return
        snapshot["rivers"][pending_discard["actor"]].append(pending_discard["pai"])
        snapshot["pendingDiscard"] = None
        snapshot_state.persist(snapshot)


    def apply_reaction_action(self, snapshot, selected):
        snapshot_state.sync(snapshot)
        response = selected["response"]
        action_type = response.get("type")
        if snapshot.get("phase") == "kan_reaction_window":
            pending_kan = copy.deepcopy(snapshot.get("pendingKan") or {})
            if action_type == "none":
                self.finalize_kakan_resolution(snapshot)
                return

            if action_type == "hora":
                winner = int(response.get("actor", snapshot.get("currentActor", 0)))
                target = int(pending_kan.get("actor", snapshot.get("currentActor", 0)))
                win_tile = str(pending_kan.get("pai") or "")
                self._settle_win(snapshot, winner, target, win_tile)
                return

            raise ValueError(f"Unsupported kan reaction action: {response}")

        discard = snapshot["pendingDiscard"]
        had_pending_riichi = snapshot.get("pendingRiichiSeat") is not None

        if action_type == "none":
            self.finalize_pending_discard_to_river(snapshot)
            snapshot["reactionWindow"] = None
            # Riichi is accepted before the next draw.
            if had_pending_riichi:
                self.round_progression.resolve_pending_riichi_acceptance(snapshot)
            if self.round_progression.maybe_mark_abortive_ryukyoku(snapshot):
                return
            snapshot["currentActor"] = discard["targetActor"]
            snapshot["phase"] = "draw_or_discard"
            snapshot_state.persist(snapshot)
            return

        self.finalize_pending_discard_to_river(snapshot)
        snapshot["reactionWindow"] = None

        if action_type == "hora":
            winner = int(response.get("actor", discard["targetActor"]))
            target = int(discard["actor"])
            self._settle_win(snapshot, winner, target, str(discard["pai"]))
            return

        # Riichi is accepted before processing the following meld.
        if had_pending_riichi:
            self.round_progression.resolve_pending_riichi_acceptance(snapshot)

        if action_type in ("pon", "chi"):
            actor = int(response.get("actor", -1))
            if actor >= 0 and snapshot.get("riichiAccepted", [False, False, False, False])[actor]:
                raise ValueError(f"Riichi player cannot {action_type}.")
            self.round_progression.clear_all_ippatsu(snapshot)
            actor = response["actor"]
            resolved_consumed = resolve_reaction_hand_consumed(snapshot["hands"][actor], response, discard["pai"], normalize_tile_family)
            self.remove_consumed_tiles(snapshot, actor, resolved_consumed)
            response = copy.deepcopy(response)
            response["consumed"] = copy.deepcopy(resolved_consumed)
            response["from"] = int(discard["actor"])
            snapshot["melds"][actor].append(copy.deepcopy(response))
            snapshot["lastAction"] = copy.deepcopy(response)
            snapshot["actionHistory"].append(copy.deepcopy(response))
            snapshot["currentActor"] = actor
            snapshot["phase"] = "discard"
            snapshot_state.persist(snapshot)
            return

        if action_type == "daiminkan":
            actor = int(response.get("actor", -1))
            if actor >= 0 and snapshot.get("riichiAccepted", [False, False, False, False])[actor]:
                raise ValueError(f"Riichi player cannot daiminkan.")
            self.round_progression.clear_all_ippatsu(snapshot)
            response = copy.deepcopy(response)
            response["consumed"] = copy.deepcopy(
                resolve_reaction_hand_consumed(snapshot["hands"][int(response["actor"])], response, discard["pai"], normalize_tile_family)
            )
            response["from"] = int(discard["actor"])
            self.apply_self_kan_action(snapshot, response)
            return

        raise ValueError(f"Unsupported reaction action: {response}")
