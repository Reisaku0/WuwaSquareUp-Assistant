"""Replay optional reward orders. Every NPC must be beaten on its first try."""
from collections import Counter
from shop_check import ALL, PLAN, MATCHES, HERE, Machine, data, inventory, covered, job, measure, profile


def lookup(doc,key):
    if isinstance(key,int):
        return doc['results'][str(key)]
    if key.startswith('clear'):
        return doc['clear'][key[5:]]
    return doc['options'][key]


def step(row,past):
    i=row['index']
    rank=1+sum(MATCHES[x]['mode']=='挑战赛' for x in past)
    (core,dice,items),policy,tune=profile(row)
    own,gear,emblems=inventory(frozenset(past))
    if (rank!=row['rank'] or core not in emblems or not Counter(dice)<=Counter(own)
            or not set(items)<=set(gear).union({26,28}) or i in covered(past)):
        raise ValueError(f"不可用的前置配装或重复挑战 {i}，当前等级 {rank}")
    job(i,rank,(core,dice,items),policy,1,0,tune=tune)
    past.append(i)


def validate(doc):
    order=doc['order']
    if order[:7]!=PLAN['order'][:7] or len(order)!=len(PLAN['order']) or len(covered(order))!=len(MATCHES):
        raise ValueError('前置路线覆盖不全')
    past=order[:7]
    for i in order[7:]:
        row=doc['results'].get(str(i),ALL[i])
        if i==28:row=dict(data(HERE,'shop.json')['results']['28'],index=i)
        step(row,past)
    for name,chain in doc['chains'].items():
        past=order[:7]
        for key in chain['path']:
            if key=='mechanic7':
                # The later challenge and its follow-up unlock rank 7 and
                # belong to the common route, outside these five measured fights.
                for j in (55,19):step(ALL[j],past)
            step(lookup(doc,key),past)
        if name in ('all7','all8'):
            limit=int(name[-1])
            eligible={i for i,r in enumerate(MATCHES) if r['mode']!='挑战赛' and r['rank']<=limit}
            if covered(past[:-1])!=eligible.union(order[:3]):raise ValueError('清图奖励覆盖不符')


def replay(doc,n,seed):
    if not 1<=n<=600000:raise ValueError('路线模拟次数范围为 1 到 600000')
    validate(doc)
    trials=(n+2999)//3000*3000
    cache={}
    with Machine(8,shop=True) as machine:
        for name,label in [('four','4 级机械师'),('five','5 级机械师'),('seven','7 级机械师'),
                           ('all7','提前打至 7 级'),('all8','提前打至 8 级')]:
            wins=(1<<(8*n))-1
            for key in doc['chains'][name]['path']:
                if key not in cache:
                    row=lookup(doc,key)
                    _,bits=measure(machine,row['index'],row['rank'],profile(row),seed,trials)
                    cache[key]=int.from_bytes(bits[:n],'little')
                wins&=cache[key]
            count=wins.bit_count()
            print(f"{label}    全胜 {count:,}/{n:,}   {count/n:.3%}    种子 {seed}",flush=True)
