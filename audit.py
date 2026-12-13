"""Read-only snapshot of the server's setup (channels, permissions, roles, onboarding) for a review. Changes nothing."""
import json, os, time
from contest import Discord


def age_days(snowflake, now=None):
    """Days since a Discord id (e.g. a channel's last_message_id) was made; None if there is none."""
    if not snowflake:
        return None
    now = time.time() * 1000 if now is None else now
    return round((now - ((int(snowflake) >> 22) + 1420070400000)) / 86400000, 1)

NAMES={0:'VIEW_AUDIT',10:'VIEW',11:'SEND',14:'EMBED',15:'ATTACH',16:'HISTORY',17:'MENTION_EVERYONE',6:'ADD_REACTIONS',0x0:'CREATE_INVITE',3:'ADMIN',5:'MANAGE_GUILD',4:'MANAGE_CHANNELS',28:'MANAGE_ROLES',13:'MANAGE_MESSAGES',49:'POLLS',40:'TIMEOUT',29:'MANAGE_WEBHOOKS',22:'SPEAK'}
NAMES={1<<b:n for b,n in NAMES.items() if n!='VIEW_AUDIT'}; NAMES[1]='CREATE_INVITE'
def bits(v): v=int(v); return [n for b,n in NAMES.items() if v&b]
TYPES={0:'text',2:'voice',4:'category',5:'announcement',13:'stage',15:'forum'}

# Audit-log actions worth a look when someone other than the owner or our bot did them.
WATCH={1:'server settings changed',12:'channel deleted',14:'channel permissions changed',13:'channel permissions changed',
       15:'channel permissions removed',20:'member kicked',22:'member banned',24:'member roles changed',25:'member roles changed',
       28:'bot added',30:'role created',31:'role changed',32:'role deleted',50:'webhook created',51:'webhook changed',
       52:'webhook deleted',121:'onboarding changed',140:'automod rule changed'}


def security(api, gid, owner, bot, now=None):
    """Last 7 days of the audit log, summed up without member names (the log is public): counts by who did it and
    anything security-relevant done by someone other than the owner or our bot (needs View Audit Log)."""
    now=time.time()*1000 if now is None else now
    try: log=api('GET','/guilds/%s/audit-logs?limit=100'%gid)
    except Exception as e: return 'unavailable: %s'%str(e)[:120]
    bots={u['id']:u.get('username') for u in log.get('users',[]) if u.get('bot')}
    hooks={h['id']:h.get('name') for h in log.get('webhooks',[])}
    out={'by':{'owner':0,'our bot':0,'other bots':0,'members':0},'alerts':[]}
    for e in log.get('audit_log_entries',[]):
        if now-((int(e['id'])>>22)+1420070400000)>7*86400000: continue
        who=e.get('user_id')
        kind='owner' if who==owner else 'our bot' if who==bot else 'other bots' if who in bots else 'members'
        out['by'][kind]+=1
        what=WATCH.get(e.get('action_type'))
        if what and kind not in ('owner','our bot'):
            out['alerts'].append({'what':what,'by':bots.get(who,'a member') if kind=='other bots' else 'a member',
                                  'target':hooks.get(e.get('target_id'),'') ,'days_ago':age_days(e['id'],now)})
    return out


def save(out):
    """Weekly backup and growth history: snapshot.json + history.csv on the server-backup branch (committed by the workflow)."""
    os.makedirs('backup',exist_ok=True)
    day=out['taken_at'][:10]
    json.dump(out,open('backup/snapshot-%s.json'%day,'w'),ensure_ascii=False,indent=1)
    g=out['guild']; line='%s,%s,%s,%d\n'%(day,g.get('approximate_member_count'),g.get('approximate_presence_count'),
                                          sum(1 for c in out['channels'] if c['type']!='category'))
    open('backup/history-row.csv','w').write(line)
    print('backup written for',day)


def main():
    api=Discord(os.environ['DISCORD_BOT_TOKEN'])
    g=api('GET','/users/@me/guilds')[0]; gid=g['id']
    guild=api('GET','/guilds/%s?with_counts=true'%gid)
    out={'guild':{k:guild.get(k) for k in ('name','description','approximate_member_count','approximate_presence_count','verification_level','explicit_content_filter',
                   'default_message_notifications','mfa_level','premium_tier','premium_subscription_count','features','vanity_url_code','preferred_locale')},
         'has_icon':bool(guild.get('icon')),'has_banner':bool(guild.get('banner')),'has_splash':bool(guild.get('splash')),
         'system_channel':guild.get('system_channel_id'),'rules_channel':guild.get('rules_channel_id')}
    roles={r['id']:r for r in api('GET','/guilds/%s/roles'%gid)}
    out['roles']=[{'name':r['name'],'pos':r['position'],'managed':r.get('managed'),'perms':bits(r['permissions']),'color':r.get('color'),'hoist':r.get('hoist'),
                   'id':r['id'],'raw_permissions':str(r['permissions']),'mentionable':r.get('mentionable')} for r in sorted(roles.values(),key=lambda r:-r['position'])]
    chans=api('GET','/guilds/%s/channels'%gid); byid={c['id']:c for c in chans}
    def who(i): return roles[i]['name'] if i in roles else 'member:'+i
    out['channels']=[]
    for c in sorted(chans,key=lambda c:(byid.get(c.get('parent_id'),{}).get('position',c['position'] if c['type']==4 else -1),c['type']!=4,c['position'])):
        out['channels'].append({'name':c['name'],'type':TYPES.get(c['type'],c['type']),'id':c['id'],'category':byid.get(c.get('parent_id'),{}).get('name'),
            'topic':c.get('topic'),'slowmode':c.get('rate_limit_per_user'),'nsfw':c.get('nsfw'),
            'last_post_days':age_days(c.get('last_message_id')) if c['type']!=4 else None,
            'overwrites':[{'who':who(o['id']),'allow':bits(o['allow']),'deny':bits(o['deny'])} for o in c.get('permission_overwrites',[])],
            # exact values for restore_check.py (blueprint item 002): ids, raw permission bits, position
            'parent_id':c.get('parent_id'),'position':c.get('position'),'type_id':c['type'],
            'raw_overwrites':[{'id':o['id'],'type':o['type'],'allow':str(o['allow']),'deny':str(o['deny'])} for o in c.get('permission_overwrites',[])]})
    try:   # webhooks per channel (Manage Webhooks): orphans and duplicates show up here
        hooks={}
        for h in api('GET','/guilds/%s/webhooks'%gid): hooks.setdefault(h.get('channel_id'),[]).append(h.get('name'))
        for c in out['channels']: c['webhooks']=hooks.get(c['id'],[]) if c['type']!='category' else None
    except Exception as e: out['webhooks']='unavailable: %s'%str(e)[:120]
    for path,key in (('/guilds/%s/onboarding','onboarding'),('/guilds/%s/welcome-screen','welcome_screen')):
        try: out[key]=api('GET',path%gid)
        except Exception as e: out[key]='unavailable: %s'%str(e)[:120]
    try: out['invites']=[{'channel':i.get('channel',{}).get('name'),'uses':i.get('uses'),'max_age':i.get('max_age'),'inviter':(i.get('inviter') or {}).get('username')} for i in api('GET','/guilds/%s/invites'%gid)]
    except Exception as e: out['invites']='unavailable: %s'%str(e)[:120]
    try: out['events']=[{'name':e['name'],'start':e['scheduled_start_time'],'status':e.get('status'),'type':e.get('entity_type'),'interested':e.get('user_count')} for e in api('GET','/guilds/%s/scheduled-events?with_user_count=true'%gid)]
    except Exception as e: out['events']='unavailable: %s'%str(e)[:160]
    out['security']=security(api,gid,guild.get('owner_id'),api('GET','/users/@me')['id'])
    out['taken_at']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
    print('AUDIT_JSON '+json.dumps(out,ensure_ascii=False))
    if os.environ.get('SAVE')=='yes': save(out)
if __name__=='__main__': main()
