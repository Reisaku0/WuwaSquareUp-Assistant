"""Unequipped entries are unknown, not a claim that the NPC has no items.
Sources are keyed by video chapter. Identical I/II icons use II in the reference case.
"""
VIDEO='https://www.bilibili.com/video/BV12WSxzxEE7/'
# dungeon id -> video chapter, emblem, visible dice, identified items
SEEN={
 # p=0 denotes the separate BV1XqS7zyEFJ @ 00:00/00:24. Die variants inferred.
 250020:(0,3,[2,37,37,36,36,12],[6]),
 250019:(2,1,[1,1,1,1,37,37],None),
 250028:(3,1,[1,1,1,37,37,36],None),
 250037:(4,1,[1,1,1,1,38,35],None),
 250230:(5,2,[1,1,33,36,37,37],[42]),
 250053:(6,2,[1,1,7,33,38,13],None),
 250069:(7,2,[9,38,38,13,36,1],None),
 250077:(8,4,[1,1,10,10,12,39],None),
 250231:(9,4,[9,10,10,39,37,37],[43]),
 250098:(10,2,[14,17,17,33,34,35],None),
 250105:(11,4,[9,10,10,37,37,39],None),
 250112:(12,3,[9,34,34,36,36,4],None),
 250091:(13,2,[14,40,39,37,37,33],None),
 250232:(14,3,[2,4,6,8,7,36],[44,7]),
 250118:(15,4,[9,37,37,12,13,38],None),
 250124:(16,2,[14,38,33,33,18,6],None),
 250130:(17,5,[14,17,17,37,37,40],None),
 250142:(18,3,[2,6,8,18,34,34],None),
 250221:(19,3,[9,38,37,37,8,1],None),
 250136:(20,4,[9,39,7,10,10,33],None),
 # BV171UyzcEab, 00:22-28. Both amethyst pairs and the replica star are legible.
 250233:(21,5,[14,17,17,15,15,40],[3,45]),
 250234:(22,6,[19,21,24,23,22,25],[46,31,16]),
 250235:(24,7,[26,27,29,30,31,32],[47,16,35]),
 250222:(23,2,[14,33,33,36,35,7],[8,21,11]),
 250201:(25,6,[19,25,23,24,36,36],[12,25,11]),
 250205:(26,4,[9,13,10,10,39,38],[7,4,22]),
 250209:(27,5,[14,15,15,17,17,36],[3,33,15]),
 250217:(29,2,[9,38,38,37,37,33],[8,10,5]),
 250061:(30,5,[14,7,18,17,17,33],[15,5,17]),
 250213:(28,6,[19,22,25,21,24,36],[29,28,16]),
 250084:(31,4,[9,10,10,13,12,39],[23,7,4]),
 250236:(32,8,[38,38,10,10,33,33,9,14],[5,17,11]),
}

# BV1qJUrznEpP: page and second. The two difficulties can have different
# emblems as well as different dice. Same-icon tiers are conservative estimates.
EXTRA={
 250029:(2,1337,5,[14,37,37,17,17,40],[26]),
 250038:(2,1483,6,[19,25,25,24,38,38],[13,21]),
 250078:(2,1670,6,[19,25,23,24,36,38],[25,16]),
 250099:(3,4387,3,[2,6,7,4,36,38],[8,17,22]),
 250106:(3,4970,5,[14,7,18,18,37,37],[26,3,15]),
 # 5,600 initial and 2,800 revived imply +400 from the third item.
 250113:(3,4642,7,[26,30,32,28,37,37],[20,25,28]),
 250119:(3,5153,6,[19,25,12,12,23,24],[18,21,13]),
 250167:(3,1513,4,[9,10,10,17,17,13],[4,34,29]),
 250155:(3,2071,6,[19,22,25,25,24,23],[25,26,45]),
 # Check hard-mode equipment strip in P3 at 32:30, 32:57 and 33:16.
 # The bicycle is visually inferred. The shell and microcosm match all three frames.
 250161:(3,1950,5,[14,17,17,37,37,32],[3,33,29]),
 250131:(3,1042,5,[14,17,17,40,18,38],[30,3,29]),
}

def observed(m):
    # BV1ugUSz8EZ1 P23 00:02, 00:35, 00:45, 01:06. Purple die tiers inferred.
    if m['id']==250148:
        return dict(enemyCore=3,enemyLevel=2,enemyDice=[2,37,37,17,17,7],enemyItems=[30,5])
    if m['id'] in EXTRA:
        _,_,core,dice,items=EXTRA[m['id']]
        return dict(enemyCore=core,enemyDice=dice,**({'enemyItems':items} if items is not None else {}))
    row=SEEN.get(m['id'])
    if not row:return {}
    p,c,d,b=row
    result=dict(enemyCore=c,enemyDice=d)
    if m['id']==250233:result['enemyLevel']=3
    if b is not None:result['enemyItems']=b
    return result