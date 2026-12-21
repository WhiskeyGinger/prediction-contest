"""Owner-approved WHISK3Y free/premium layout. No deletes, no member role assignments."""
import copy
import re

GUILD = "1464130009223663715"
PREMIUM = ("live-calls", "volume-spikes", "breakouts", "ultimate-meme",
           "top-ranked-tokens", "rising-stars", "risk-alerts", "premium-chat")
FREE = ("x-feed", "breaking-news", "narrative-alerts", "new-launches", "near-graduation", "graduates")
ARCHIVE = "pump-calls"
ROLE = "Premium Member"
VIEW, SEND, HISTORY, REACT = 1 << 10, 1 << 11, 1 << 16, 1 << 6
CHAT = VIEW | SEND | HISTORY | REACT | (1 << 14) | (1 << 15) | (1 << 38)
READ = VIEW | HISTORY | REACT
ADMIN = 1 << 3
SERVICE_ROLES = {"Whisk3y Intelligence", "Whisk3y widget"}


def norm(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def one(items, name, typ=None, required=True):
    found = [c for c in items if norm(c["name"]) == norm(name) and (typ is None or c.get("type") == typ)]
    if len(found) > 1 or (required and len(found) != 1):
        raise ValueError("Expected exactly one %s; found %d" % (name, len(found)))
    return found[0] if found else None


def effective(c, channels):
    ow = c.get("permission_overwrites") or []
    if not ow and c.get("parent_id"):
        parent = next((x for x in channels if x["id"] == c["parent_id"]), None)
        ow = parent.get("permission_overwrites", []) if parent else []
    return copy.deepcopy(ow)


def update(ow, rid, allow, deny):
    """Change only the bits specified; retain unrelated permission bits."""
    ow = copy.deepcopy(ow)
    found = next((x for x in ow if x["id"] == rid and x["type"] == 0), None)
    if found is None:
        found = {"id": rid, "type": 0, "allow": "0", "deny": "0"}
        ow.append(found)
    found["allow"] = str((int(found["allow"]) | allow) & ~deny)
    found["deny"] = str((int(found["deny"]) | deny) & ~allow)
    return ow


def permission_plan(channel, channels, roles, gid, premium_id, tier):
    ow = effective(channel, channels)
    if tier in ("premium", "chat"):
        ow = update(ow, gid, 0, VIEW | SEND)
        # Both services already participate in the existing intelligence category.
        # Keep read access even when a former public feed is locked. Do not grant
        # SEND or administrative permissions, and preserve existing bot-specific rules.
        for role in roles:
            if role.get("managed") and role["name"] in SERVICE_ROLES:
                ow = update(ow, role["id"], VIEW | HISTORY, 0)
        ow = update(ow, premium_id, CHAT if tier == "chat" else READ, 0 if tier == "chat" else SEND)
    elif tier == "free":
        ow = update(ow, gid, READ, SEND)
    elif tier == "archive":
        ow = update(ow, gid, 0, VIEW)
    else:
        raise ValueError("Unexpected tier")
    return ow


def assert_no_public_bypass(api, gid, channels, roles, selected, premium_id):
    byid = {r["id"]: r for r in roles}
    guild = api("GET", "/guilds/%s" % gid)
    owner = guild.get("owner_id")
    members = {}
    for c in selected:
        for o in effective(c, channels):
            if not int(o.get("allow", 0)) & VIEW or o["id"] in (gid, premium_id):
                continue
            if o["type"] == 0:
                role = byid.get(o["id"])
                if not role or not (role.get("managed") or int(role.get("permissions", 0)) & ADMIN):
                    raise ValueError("Unexpected non-premium role with View in #" + c["name"])
            else:
                if o["id"] not in members:
                    members[o["id"]] = api("GET", "/guilds/%s/members/%s" % (gid, o["id"]))
                if o["id"] != owner and not members[o["id"]].get("user", {}).get("bot"):
                    raise ValueError("Unexpected non-owner human View override in #" + c["name"])


def run(api, gid, channels, mode, onboarding_without):
    if gid != GUILD or mode not in ("plan", "apply"):
        raise ValueError("Unexpected guild or mode; nothing changed")
    premium = one(channels, "PREMIUM INTELLIGENCE", 4)
    admin = one(channels, "ADMIN", 4)
    free = one(channels, "FREE INTELLIGENCE", 4, required=False)
    premium_channels = [one(channels, n, 0) for n in PREMIUM]
    free_channels = [one(channels, n, 0) for n in FREE]
    archive = one(channels, ARCHIVE, 0)
    roles = api("GET", "/guilds/%s/roles" % gid)
    role = one(roles, ROLE, required=False)
    if role and (role.get("managed") or int(role.get("permissions", 0)) != 0 or role.get("mentionable")):
        raise ValueError("Existing Premium Member role has unexpected permissions; no changes")
    trial_id = role["id"] if role else "NEW_ROLE"
    assert_no_public_bypass(api, gid, channels, roles, [premium] + premium_channels, trial_id)
    if free:
        outsiders = [c["name"] for c in channels if c.get("parent_id") == free["id"] and c["name"] not in FREE]
        if outsiders:
            raise ValueError("Free category has unrelated channels; no changes: " + ", ".join(outsiders))
    board = api("GET", "/guilds/%s/onboarding" % gid)
    body, msg = onboarding_without(board, [c["id"] for c in premium_channels] + [archive["id"]])
    # A paid role must never be a self-assigned onboarding reward.
    if role and any(role["id"] in (o.get("role_ids") or []) for p in board.get("prompts", []) for o in p.get("options", [])):
        raise ValueError("Premium role is self-assigned through onboarding; no changes")
    print("Plan: %s (zero server permissions; no self-assignment or members assigned)" % ("reuse Premium Member role" if role else "create Premium Member role"))
    print("  %s FREE INTELLIGENCE category" % ("reuse" if free else "create"))
    print("  lock PREMIUM INTELLIGENCE: only Premium Member, owner/admin and existing bot access")
    for c in premium_channels:
        print("  #%s -> PREMIUM INTELLIGENCE (%s)" % (c["name"], "premium chat" if c["name"] == "premium-chat" else "premium read-only"))
    for c in free_channels:
        print("  #%s -> FREE INTELLIGENCE (all members read-only)" % c["name"])
    print("  #pump-calls -> ADMIN (hidden, history retained)")
    print("  onboarding: " + msg)
    print("  No deletions, no changes to other channels, no role assignments.")
    if mode == "plan":
        print("Plan only.")
        return 0
    if body is not None:
        api("PUT", "/guilds/%s/onboarding" % gid, body)
    if not role:
        role = api("POST", "/guilds/%s/roles" % gid, {"name": ROLE, "permissions": "0", "mentionable": False, "hoist": False})
    rid = role["id"]
    if not free:
        free = api("POST", "/guilds/%s/channels" % gid, {
            "name": "FREE INTELLIGENCE", "type": 4,
            "permission_overwrites": update([], gid, READ, SEND)})
    # Permission overwrites and parent ID go in the same PATCH to avoid both
    # visibility gaps and permission syncing while moving a channel.
    changes = [(premium, None, "premium")] + [(c, premium["id"], "chat" if c["name"] == "premium-chat" else "premium") for c in premium_channels]
    changes += [(free, None, "free")] + [(c, free["id"], "free") for c in free_channels] + [(archive, admin["id"], "archive")]
    for c, parent, tier in changes:
        new_ow = permission_plan(c, channels, roles, gid, rid, tier)
        patch = {"permission_overwrites": new_ow}
        if parent is not None:
            patch.update(parent_id=parent, lock_permissions=False)
        api("PATCH", "/channels/%s" % c["id"], patch)
        print("Done: %s (%s)" % (c["name"], tier))
    # Verify the actual post-change state rather than trusting PATCH counts.
    current = api("GET", "/guilds/%s/channels" % gid)
    byid = {c["id"]: c for c in current}
    for c, parent, tier in changes:
        actual = byid[c["id"]]
        if parent is not None and actual.get("parent_id") != parent:
            raise RuntimeError("Wrong parent: " + c["name"])
        ow = {o["id"]: o for o in actual.get("permission_overwrites", [])}
        everyone = ow.get(gid, {})
        if tier in ("premium", "chat", "archive"):
            if not int(everyone.get("deny", 0)) & VIEW or int(everyone.get("allow", 0)) & VIEW:
                raise RuntimeError("Not hidden from everyone: " + c["name"])
            if tier != "archive" and not int(ow.get(rid, {}).get("allow", 0)) & VIEW:
                raise RuntimeError("Premium role cannot view: " + c["name"])
        elif not int(everyone.get("allow", 0)) & VIEW or int(everyone.get("deny", 0)) & VIEW:
            raise RuntimeError("Free channel not visible: " + c["name"])
    print("Verified: eight paid channels, six free channels, archived Pump Caller hidden. Premium Member role is not assigned automatically.")
    return 0
