"""Ahnentafel check: print slots LO to HI of the Cornelis-Mertens kwartierstaat from a GEDCOM, with
dates, marriage, parents and whether the person has a book page. Usage: ahnen.py <ged> <lo> <hi>"""
import sys, re, os
ged, lo, hi = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
inc = os.path.expanduser('~/Library/CloudStorage/GoogleDrive-barry@nauta.be/My Drive/Arbasoen/cornelis-mertens/includes/')
lines = open(ged, encoding='utf-8', errors='replace').read().replace('\r\n','\n').replace('\r','\n').split('\n')
recs = {}; cur = None
for l in lines:
    m = re.match(r'0 (@[^@]+@) (\w+)', l)
    if m: cur = (m.group(1), m.group(2)); recs[cur[0]] = (cur[1], []); continue
    if l.startswith('0 '): cur = None; continue
    if cur: recs[cur[0]][1].append(l)
def ev(rec, tag):
    out=[]; i=0; L=rec[1]
    while i < len(L):
        if L[i].startswith('1 '+tag):
            d=p=''; j=i+1
            while j < len(L) and not L[j].startswith('1 '):
                if L[j].startswith('2 DATE'): d=L[j][7:]
                if L[j].startswith('2 PLAC'): p=L[j][7:].split(',')[0]
                j+=1
            out.append((d+' '+p).strip() or '?'); i=j
        else: i+=1
    return out
def name(x):
    if not x or x not in recs: return '-'
    for l in recs[x][1]:
        if l.startswith('1 NAME'): return l[7:].replace('/','').strip()
    return '?'
def famc(x):
    for l in recs[x][1]:
        if l.startswith('1 FAMC'): return l.split()[2]
def fam_parts(f):
    h=w=None
    for l in recs[f][1]:
        if l.startswith('1 HUSB'): h=l.split()[2]
        if l.startswith('1 WIFE'): w=l.split()[2]
    return h,w
def fams(x): return [l.split()[2] for l in recs[x][1] if l.startswith('1 FAMS')]
slot={1:'@75037808@'}
for n in range(1, hi//2+1):
    x=slot.get(n)
    if not x: continue
    f=famc(x)
    if f:
        h,w=fam_parts(f)
        if h: slot[2*n]=h
        if w: slot[2*n+1]=w
seen={}
for n in range(lo, hi+1):
    x=slot.get(n)
    if not x: continue
    dup = f' DUP of #{seen[x]}' if x in seen else ''
    seen.setdefault(x,n)
    r=recs[x]; xid=x.strip('@')
    pg = ('P' if os.path.exists(inc+xid+'.tex') else '-') + ('fs' if os.path.exists(inc+xid+'.fs') else '  ')
    b='/'.join(ev(r,'BIRT')+['c '+c for c in ev(r,'CHR')]) or '?'
    d='/'.join(ev(r,'DEAT')+['bur '+c for c in ev(r,'BURI')]) or '?'
    # marriage with the other slot partner
    partner = slot.get(n^1)
    m='?'
    for f in fams(x):
        h,w=fam_parts(f)
        if partner in (h,w): m='/'.join(ev(recs[f],'MARR')) or '?'
    f=famc(x); par='- x -'
    if f:
        h,w=fam_parts(f); par=f'{name(h)} x {name(w)}'
    print(f'#{n} {pg} {x} {name(x)} | b {b} | d {d} | x {m} | par {par}{dup}')
print('filled', sum(1 for n in range(lo,hi+1) if n in slot), 'of', hi-lo+1, file=sys.stderr)
