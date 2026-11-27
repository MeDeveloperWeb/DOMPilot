p='film/film.js'; s=open(p,encoding='utf8').read()
a="put(S.lu, { o: vis(lp), s: (0.8 + 0.2 * lp) * (1 + 1.1 * gr), x: -150 * gr, y: 40 * gr });"
assert a in s
s=s.replace(a,"put(S.lu, { o: vis(lp), s: (0.8 + 0.2 * lp) * (1 + 0.5 * gr), x: -60 * gr, y: -30 * gr });")
open(p,'w',encoding='utf8').write(s); print('r4 seal ok')
