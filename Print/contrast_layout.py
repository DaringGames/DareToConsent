"""Separate color sets on each sheet and optimize measured cut-edge contrast.

Cards stay upright. Latin-square layouts prevent like-colored neighbors. We
exhaustively compare pose assignments within those layouts, then use dynamic
programming to choose the best partition of 17 colors into five triples and
one pair sharing the first sheet with the text card and two menus.
"""
from functools import lru_cache
from itertools import combinations, permutations, product
import json
from pathlib import Path

import numpy as np
from PIL import Image

EDGES = [(r * 3 + c, r * 3 + c + 1, 0)
         for r in range(3) for c in range(2)] + [
         (r * 3 + c, (r + 1) * 3 + c, 1)
         for r in range(2) for c in range(3)]


def lab(rgb):
    a = np.asarray(rgb, dtype=float) / 255
    a = np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4)
    xyz = a @ np.array([[.4124564, .3575761, .1804375],
                        [.2126729, .7151522, .0721750],
                        [.0193339, .1191920, .9503041]]).T
    xyz /= [ .95047, 1, 1.08883 ]
    f = np.where(xyz > (6/29)**3, np.cbrt(xyz), xyz/(3*(6/29)**2)+4/29)
    return np.stack((116*f[...,1]-16, 500*(f[...,0]-f[...,1]),
                     200*(f[...,1]-f[...,2])), axis=-1)


def strips(path):
    # 0.02 inch strip at each trim edge. Ignore corners where two cut lines meet.
    with Image.open(path) as im:
        im = im.convert('RGB')
        w, h = im.size
        d = max(1, round(w * .008))
        boxes = [(0, d, d, h-d), (w-d, d, w, h-d),
                 (d, 0, w-d, d), (d, h-d, w-d, h)]
        return [lab(np.asarray(im.crop(b).resize((1,64) if i<2 else (64,1),
                          Image.Resampling.BOX)).reshape(64,3))
                for i,b in enumerate(boxes)]


def edge_matrices(deck, flip='long-edge'):
    cached = {p: strips(p) for p in dict.fromkeys(
              p for c in deck for p in (c.front, c.back))}
    n = len(deck)
    contrast = np.zeros((2,n,n))
    for i,a in enumerate(deck):
        for j,b in enumerate(deck):
            af,bf,ab,bb = [cached[p] for p in (a.front,b.front,a.back,b.back)]
            back_horizontal = (bb[1],ab[0]) if flip=='long-edge' else (ab[1],bb[0])
            back_vertical = (ab[3],bb[2]) if flip=='long-edge' else (bb[3],ab[2])
            for direction, pairs in enumerate((((af[1],bf[0]),back_horizontal),
                                                ((af[3],bf[2]),back_vertical))):
                # Mean of front/back lower-quartile delta-E76: textured artwork
                # cannot hide a long pale segment with little visible separation.
                contrast[direction,i,j] = np.mean([
                    np.quantile(np.linalg.norm(x-y,axis=1),.25) for x,y in pairs])
    return contrast


def score_layouts(layouts, contrasts):
    values = np.stack([contrasts[d,layouts[:,a],layouts[:,b]]
                       for a,b,d in EDGES], axis=1)
    # Penalize weak edges as well as rewarding total separation.
    return (values - 35*np.exp(-values/8)).sum(axis=1), values


def group_layouts(colors):
    """All 12 Latin squares and all 6**3 assignments of poses to each color."""
    result=[]
    for first in permutations(range(3)):
        for step in (1,2):
            grid=np.array([first[(c+r*step)%3] for r in range(3) for c in range(3)])
            for poses in product(tuple(permutations(range(3))), repeat=3):
                row=np.empty(9,dtype=int)
                for k,color in enumerate(colors):
                    row[np.where(grid==k)[0]]=3+3*color+np.array(poses[k])
                result.append(row)
    return np.array(result)


def pair_layouts(colors):
    result=[]
    # Text card remains first. Menus and the two colors must have no identical
    # orthogonal neighbors, with each consent triplet retained on this sheet.
    for menus in combinations(range(1,9),2):
        free=[i for i in range(1,9) if i not in menus]
        for slots in combinations(free,3):
            grid=np.full(9,-1);grid[0]=-2;grid[list(menus)]=-3
            grid[list(slots)]=0
            grid[[i for i in free if i not in slots]]=1
            if any(grid[a]==grid[b] for a,b,_ in EDGES):continue
            for poses in product(tuple(permutations(range(3))),repeat=2):
                row=np.empty(9,dtype=int);row[0]=0;row[list(menus)]=[1,2]
                for k,color in enumerate(colors):
                    row[np.where(grid==k)[0]]=3+3*color+np.array(poses[k])
                result.append(row)
    return np.array(result)


def optimize(deck, color_names, report=None, flip='long-edge'):
    if len(deck)!=54 or len(color_names)!=17:
        raise ValueError('Contrast layout requires the complete 54-card home deck')
    contrasts=edge_matrices(deck, flip)
    scores={};best={}
    for size in (2,3):
        template=pair_layouts(range(2)) if size==2 else group_layouts(range(3))
        for colors in combinations(range(17),size):
            mapping=np.array([0,1,2]+[3+3*c+p for c in colors for p in range(3)])
            layouts=mapping[template]
            values,_=score_layouts(layouts,contrasts)
            winner=int(np.argmax(values))
            mask=sum(1<<i for i in colors)
            scores[mask]=float(values[winner]);best[mask]=layouts[winner].tolist()
    @lru_cache(None)
    def partition(mask):
        if not mask:return (0,())
        first=(mask & -mask).bit_length()-1
        others=[i for i in range(first+1,17) if mask>>i&1]
        winner=(-float('inf'),())
        for j,k in combinations(others,2):
            group=(1<<first)|(1<<j)|(1<<k)
            score,groups=partition(mask^group)
            candidate=(score+scores[group],(group,)+groups)
            if candidate[0]>winner[0]:winner=candidate
        return winner
    full=(1<<17)-1
    winner=(-float('inf'),())
    for colors in combinations(range(17),2):
        pair=sum(1<<i for i in colors)
        score,groups=partition(full^pair)
        candidate=(score+scores[pair],(pair,)+groups)
        if candidate[0]>winner[0]:winner=candidate
    indices=[i for group in winner[1] for i in best[group]]
    assert sorted(indices)==list(range(54))
    def statistics(order):
        _,v=score_layouts(np.asarray(order).reshape(6,9),contrasts)
        same=0
        for sheet in np.asarray(order).reshape(6,9):
            for a,b,_ in EDGES:
                i,j=sheet[a],sheet[b]
                if i>=3 and j>=3 and (i-3)//3==(j-3)//3:same+=1
        return {'mean_edge_delta_e76':float(v.mean()),
                'minimum_edge_delta_e76':float(v.min()),
                'consent_same_color_adjacent_edges':same}
    record={'method':'Exact best partition within upright Latin-square color layouts; '
                     'all pose permutations; lower-quartile edge Delta-E76 averaged '
                     'across fronts and mirrored backs; weak-edge penalty',
            'duplex_flip':flip,
            'sampling':'0.02 inch trim-edge strips, 64 samples, lower quartile',
            'legacy':statistics(list(range(54))), 'optimized':statistics(indices),
            'sheets':[]}
    for start in range(0,54,9):
        entries=[]
        for i in indices[start:start+9]:
            entries.append({'id':i,'color':color_names[(i-3)//3] if i>=3 else
                            ('Text' if i==0 else 'Menu'),
                            'pose':('yes','no','heck')[(i-3)%3] if i>=3 else None})
        record['sheets'].append(entries)
    if report:
        Path(report).write_text(json.dumps(record,indent=2)+'\n')
    return [deck[i] for i in indices],record
