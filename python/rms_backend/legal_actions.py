import copy
from itertools import combinations, product

from . import snapshot_state
from .rule_kernel import get_ankan_candidates, get_valid_riichi_discards, has_kan_capacity, wall_remaining
from .seat import normalize_seat
from .service_helpers import (
    actor_just_drew,
    get_forbidden_discard_families_after_call,
    get_forbidden_discard_families_after_self_furo,
    get_pon_tiles,
    normalize_tile_family,
    sort_tiles,
    unique_preserving_order,
)


def _discard_choices(hand, actor, drawn, *, riichi=False, allowed=None, forbidden=()):
    prefix = "Riichi " if riichi else ""
    actions = []
    for tile in unique_preserving_order(hand):
        family = normalize_tile_family(tile)
        if family in forbidden or (allowed is not None and family not in allowed):
            continue
        choice = {"id": f"dahai:{tile}", "type": "dahai", "actor": actor,
                  "pai": tile, "label": f"{prefix}Discard {tile}"}
        if riichi:
            choice["riichi"] = True
        if tile == drawn:
            duplicate = hand.count(tile) > 1
            actions.append({**choice, "id": choice["id"] + (":tsumo" if duplicate else ""),
                            "tsumogiri": True, "label": f"{prefix}Tsumogiri {tile}"})
            if not duplicate:
                continue
        actions.append(choice)
    return actions


def build_legal_actions(
    snapshot,
    controlled_seat,
    *,
    build_player_state,
    can_declare_tsumo,
    can_declare_riichi,
    can_declare_kyuushu_kyuuhai,
    reaction_candidates,
    debug=None,
):
    controlled_seat = normalize_seat(controlled_seat)

    if snapshot["phase"] == "discard":
        actor = snapshot["currentActor"]
        if actor != controlled_seat:
            if debug is not None:
                debug(f"[FLOW] build_legal_actions SKIP phase=discard actor={actor} controlled={controlled_seat}")
            return []

        is_riichi = snapshot.get("riichiAccepted", [False, False, False, False])[actor]
        if is_riichi and snapshot.get("riichiDiscardState") in {"pending_pause", "tsumogiri"}:
            return []

        can_use_drawn_tile_options = actor_just_drew(snapshot, actor)
        drawn_tile = snapshot_state.drawn_tile(snapshot, actor) if can_use_drawn_tile_options else None
        hand = snapshot.get("hands", [[], [], [], []])[actor]
        tsumo = {"id": "hora:tsumo", "type": "hora", "variant": "tsumo", "actor": actor, "label": "Tsumo"}
        if is_riichi:
            if not drawn_tile:
                return []
            actions = [tsumo] if can_declare_tsumo(snapshot, actor) else []
            kans = get_legal_kan_actions(snapshot, actor)
            if kans:
                actions.extend({**entry, "actor": actor, "id": f"kan:{entry['variant']}"} for entry in kans)
                actions.append({
                    "id": "riichi_ankan:skip", "type": "none", "variant": "skip_ankan",
                    "actor": actor, "pai": drawn_tile, "tsumogiri": True, "label": "Skip (Tsumogiri)",
                })
            elif actions and drawn_tile in hand:
                actions.extend(_discard_choices([drawn_tile], actor, drawn_tile))
            return actions

        actions = _discard_choices(hand, actor, drawn_tile,
                                   forbidden=get_forbidden_discard_families_after_self_furo(snapshot, actor))
        player_state = build_player_state(snapshot, actor) if can_use_drawn_tile_options else None
        if can_use_drawn_tile_options and can_declare_tsumo(snapshot, actor, state=player_state):
            actions.append(tsumo)
        if can_use_drawn_tile_options:
            actions.extend({**entry, "actor": actor, "id": f"kan:{entry['variant']}"}
                           for entry in get_legal_kan_actions(snapshot, actor))
        if can_use_drawn_tile_options and can_declare_riichi(snapshot, actor, state=player_state):
            actions.append(
                {
                    "id": "reach:declare",
                    "type": "reach",
                    "variant": "declare",
                    "actor": actor,
                    "label": "Cancel Riichi" if snapshot.get("pendingRiichiSeat") == actor else "Riichi",
                }
            )
        if can_declare_kyuushu_kyuuhai(snapshot, actor, player_state=player_state):
            actions.append(
                {
                    "id": "ryukyoku:kyuushu_kyuuhai",
                    "type": "ryukyoku",
                    "variant": "kyuushu_kyuuhai",
                    "actor": actor,
                    "label": "Abortive Draw",
                }
            )
        return actions

    if snapshot["phase"] in ("reaction_window", "kan_reaction_window"):
        reaction_window = snapshot.get("reactionWindow") if snapshot["phase"] == "reaction_window" else snapshot.get("kanReactionWindow")
        reaction_window = reaction_window or {}
        resolved_seats = {
            int(seat)
            for seat in reaction_window.get("resolvedSeats", [])
            if isinstance(seat, int) or str(seat).isdigit()
        }
        if controlled_seat in resolved_seats:
            return []
        controlled_reaction = next((item for item in reaction_window.get("reactions", []) if item.get("seat") == controlled_seat), None)
        if not controlled_reaction:
            return []
        return reaction_candidates(snapshot, controlled_seat)

    if snapshot["phase"] == "reach_declaration":
        actor = snapshot["currentActor"]
        if actor != controlled_seat:
            return []
        return _discard_choices(snapshot["hands"][actor], actor, snapshot_state.drawn_tile(snapshot, actor),
                                riichi=True, allowed=set(get_valid_riichi_discards(snapshot, actor)))

    return []


def get_legal_kan_actions(snapshot, actor):
    snapshot_state.sync(snapshot)
    if not actor_just_drew(snapshot, actor) or not has_kan_capacity(snapshot):
        return []
    hand = list(snapshot.get("hands", [[], [], [], []])[actor])
    melds = list(snapshot.get("melds", [[], [], [], []])[actor])
    actions = []

    grouped_hand = {}
    for tile in hand:
        grouped_hand.setdefault(normalize_tile_family(tile), []).append(tile)

    riichi = snapshot["riichiAccepted"][actor]
    valid = get_ankan_candidates(snapshot, actor) if riichi else None
    for family, tiles in grouped_hand.items():
        if len(tiles) == 4 and (valid is None or family in valid):
            actual_tiles = tiles[:4]
            actions.append(
                {
                    "type": "ankan",
                    "variant": f"ankan:{family}",
                    "pai": actual_tiles[0],
                    "consumed": copy.deepcopy(actual_tiles),
                    "label": f"Closed Kan {family}",
                }
            )

    if riichi:
        return actions
    for meld in melds:
        if meld.get("type") != "pon":
            continue
        family = normalize_tile_family(str(meld.get("pai") or ""))
        matching_tiles = grouped_hand.get(family) or []
        if not matching_tiles:
            continue
        consumed = get_pon_tiles(meld)
        actions.append(
            {
                "type": "kakan",
                "variant": f"kakan:{family}",
                "pai": matching_tiles[0],
                "consumed": consumed,
                "label": f"Add Kan {family}",
            }
        )

    return actions


def _unique_consumed_combinations(tiles, count):
    unique = {}
    for selected in combinations(tiles, count):
        canonical = tuple(sort_tiles(list(selected)))
        unique[canonical] = list(canonical)
    return list(unique.values())


def _build_local_chi_actions(snapshot, actor, called_tile):
    normalized = normalize_tile_family(str(called_tile or ""))
    if len(normalized) != 2 or normalized[0] not in "123456789" or normalized[1] not in ("m", "p", "s"):
        return []

    hand = list(snapshot.get("hands", [[], [], [], []])[actor])
    number = int(normalized[0])
    suit = normalized[1]
    actions = []
    variants = [
        ("chi_low", [number + 1, number + 2]),
        ("chi_mid", [number - 1, number + 1]),
        ("chi_high", [number - 2, number - 1]),
    ]
    for variant, needed_numbers in variants:
        if any(value < 1 or value > 9 for value in needed_numbers):
            continue
        exact_options = []
        for target_number in needed_numbers:
            family = f"{target_number}{suit}"
            matches = unique_preserving_order(
                tile for tile in hand
                if normalize_tile_family(tile) == family
            )
            if not matches:
                exact_options = []
                break
            exact_options.append(matches)
        if not exact_options:
            continue
        for selected in product(*exact_options):
            consumed = list(selected)
            consumed_id = ",".join(consumed)
            actions.append({
                "id": f"reaction:{variant}:{consumed_id}",
                "type": "chi",
                "variant": variant,
                "actor": actor,
                "label": variant,
                "pai": called_tile,
                "consumed": copy.deepcopy(consumed),
            })
    return actions


def _has_discard_after_call(hand, action):
    remaining = list(hand)
    for tile in action["consumed"]:
        remaining.remove(tile)
    forbidden = get_forbidden_discard_families_after_call(action)
    return any(normalize_tile_family(tile) not in forbidden for tile in remaining)


def build_reaction_candidates(snapshot, actor, *, can_resolve_hora_reaction):
    """Enumerate executable choices from a pending event, before anyone responds."""
    phase = snapshot.get("phase")
    if phase == "reaction_window":
        trigger = snapshot.get("pendingDiscard")
    elif phase == "kan_reaction_window":
        trigger = snapshot.get("pendingKan")
    else:
        return []
    if not trigger:
        return []
    target = int(trigger["actor"])
    called_tile = trigger["pai"]
    if actor == target or not called_tile or called_tile == "?":
        return []

    actions = []
    if can_resolve_hora_reaction(snapshot, actor):
        actions.append({
            "id": "reaction:hora", "type": "hora", "variant": "hora",
            "actor": actor, "target": target, "label": "Ron", "pai": called_tile,
        })

    if (phase == "reaction_window" and wall_remaining(snapshot) > 0
            and not snapshot["riichiAccepted"][actor]):
        hand = snapshot["hands"][actor]
        matching = [tile for tile in hand if normalize_tile_family(tile) == normalize_tile_family(called_tile)]
        for kind, label, count in (("pon", "Pon", 2), ("daiminkan", "Kan", 3)):
            if len(matching) < count or (kind == "daiminkan" and not has_kan_capacity(snapshot)):
                continue
            for consumed in _unique_consumed_combinations(matching, count):
                action = {
                    "id": f"reaction:{kind}:{','.join(consumed)}",
                    "type": kind, "variant": kind, "actor": actor, "target": target,
                    "label": label, "pai": called_tile, "consumed": consumed,
                }
                if kind == "daiminkan" or _has_discard_after_call(hand, action):
                    actions.append(action)
        if actor == (target + 1) % 4:
            actions.extend({**action, "target": target}
                           for action in _build_local_chi_actions(snapshot, actor, called_tile)
                           if _has_discard_after_call(hand, action))

    if actions:
        actions.append({
            "id": "reaction:none", "type": "none", "variant": "none",
            "actor": actor, "label": "Pass",
        })
    return actions
