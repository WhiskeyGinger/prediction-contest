"""🧯 Restore test (WHISK3Y Blueprint item 002): compares the newest server-backup snapshot with the live server and
prints exactly what a restore would put back. Read-only: it never changes the server.

Run "Restore check" (restore-check.yml). It fetches snapshots/ from the server-backup branch, picks the newest one
that has exact values (raw_overwrites, from 2026-12-13 on) and lists, per channel ID: channels that are gone (would be
recreated with their name, category, topic and permissions), and name / category / topic / permission changes (would be
set back). Roles the same way. Exit 0 = the snapshot is complete enough to restore from; exit 1 = it is not.
"""
import glob
import json
import os
import sys

from layout import Discord


def restorable(snap):
    """Why this snapshot can't be restored from, or '' when it can."""
    ch = [c for c in snap.get('channels') or []]
    if not ch:
        return 'no channels'
    if any('raw_overwrites' not in c or 'parent_id' not in c for c in ch):
        return 'taken before exact values were stored (no raw_overwrites/parent_id)'
    if any('raw_permissions' not in r for r in snap.get('roles') or []):
        return 'roles have no raw permissions'
    return ''


def norm_ow(ows):
    return sorted((o['id'], int(o['type']), str(o['allow']), str(o['deny'])) for o in ows or [])


def diff(snap, live_channels, live_roles):
    """[(kind, id, text)] of what a restore would do. Pure: easy to test."""
    live = {c['id']: c for c in live_channels}
    out = []
    for c in snap['channels']:
        cur = live.get(c['id'])
        if cur is None:
            out.append(('recreate', c['id'], '#%s (%s) in %s, %d permission entries' % (
                c['name'], c['type'], c.get('category') or 'no category', len(c['raw_overwrites']))))
            continue
        if cur['name'] != c['name']:
            out.append(('rename', c['id'], '#%s → #%s' % (cur['name'], c['name'])))
        if cur.get('parent_id') != c.get('parent_id'):
            out.append(('move', c['id'], '#%s back to %s' % (c['name'], c.get('category') or 'no category')))
        if c['type'] != 'category' and (cur.get('topic') or None) != (c.get('topic') or None):
            out.append(('topic', c['id'], '#%s topic' % c['name']))
        if norm_ow(cur.get('permission_overwrites')) != norm_ow(c['raw_overwrites']):
            out.append(('permissions', c['id'], '#%s permissions' % c['name']))
    known = {c['id'] for c in snap['channels']}
    for c in live_channels:
        if c['id'] not in known:
            out.append(('new-since-backup', c['id'], '#%s (left alone)' % c['name']))
    lroles = {r['id']: r for r in live_roles}
    for r in snap.get('roles') or []:
        cur = lroles.get(r['id'])
        if cur is None:
            out.append(('recreate-role', r['id'], r['name']))
        elif str(cur['permissions']) != r['raw_permissions'] or cur['name'] != r['name']:
            out.append(('role', r['id'], '%s name/permissions' % r['name']))
    return out


def newest(paths):
    for p in sorted(paths, reverse=True):
        snap = json.load(open(p))
        if not restorable(snap):
            return p, snap
    return None, None


def main(env=os.environ, api=None):
    path, snap = newest(glob.glob(env.get('SNAP_DIR', 'snapshots') + '/snapshot-*.json'))
    if not snap:
        print('No restorable snapshot yet: run "Server snapshot" with save = yes first.')
        return 1
    api = api or Discord(env['DISCORD_BOT_TOKEN'])
    gid = api('GET', '/users/@me/guilds')[0]['id']
    steps = diff(snap, api('GET', '/guilds/%s/channels' % gid), api('GET', '/guilds/%s/roles' % gid))
    real = [s for s in steps if s[0] != 'new-since-backup']
    print('Snapshot %s (%s): %d channels, %d roles, all with exact permission values.' % (
        os.path.basename(path), snap.get('taken_at'), len(snap['channels']), len(snap.get('roles') or [])))
    print('A restore would make %d change(s); %d channel(s) are newer than the backup.' % (len(real), len(steps) - len(real)))
    for kind, i, text in steps:
        print('  %-17s %s  %s' % (kind, i, text))
    print('\nRestore test passed: every channel and role in the backup has what is needed to put it back.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
