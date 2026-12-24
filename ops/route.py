"""Replay only. Learn ranker on t50, policy on t60, then score t70 and t80."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
import lightgbm as lgb
from scipy.special import gammaln, digamma
from scipy.optimize import minimize
from sklearn.ensemble import RandomForestRegressor

SEED = 42
DISCOUNT = 1 / np.log2(np.arange(2, 12))
ROOT = Path(sys.argv[1])
OUT = Path(sys.argv[2])
OUT.mkdir(exist_ok=False)
I = (100, 0, 0)
ACTIONS = [I, (98, 2, 0), (95, 5, 0), (95, 0, 5), (90, 10, 0),
           (90, 5, 5), (80, 20, 0), (70, 20, 10), (34, 33, 33)]


def read(k, kind):
    return pd.concat([pd.read_csv(p) for p in sorted((ROOT/str(k)/kind).glob('part-*'))],
                     ignore_index=True).sort_values(['uid', 'id'] if kind == 'pool' else 'uid',
                                                    ignore_index=True)


def take(m, j):
    return np.take_along_axis(m, j, axis=1)


class Window:
    def __init__(self, k, model=None):
        self.k = k
        u = read(k, 'users')
        d = read(k, 'pool')
        self.uid = u.uid.to_numpy()
        self.truth = u.truth.to_numpy()
        self.hist = u.cnt.to_numpy()
        self.n = len(u)
        g, counts = np.unique(d.uid.to_numpy(), return_counts=True)
        assert np.array_equal(g, self.uid) and counts.max() <= 600
        assert not d.duplicated(['uid', 'id']).any() and self.truth.min() > 0
        print('INPUT', k, self.n, len(d), self.truth.sum(), flush=True)
        self.end = len(d)
        self.ids = np.r_[d.id.to_numpy(), -1]
        self.hit = np.r_[d.hit.to_numpy(dtype=np.int8), 0]
        pos = np.arange(len(d), dtype=np.int32)
        who = np.repeat(np.arange(self.n), counts)
        self.who = who[self.hit[:-1] > 0]
        r = d[['i', 'a', 't']].to_numpy(dtype=np.int16)
        self.good = np.where(r[self.hit[:-1] > 0] > 0, r[self.hit[:-1] > 0], 999)
        self.rank = np.vstack([np.where(r > 0, r, 999), [999]*3]).astype(np.int16)
        self.route = []
        for v in r.T:
            ix = np.full((self.n, 200), self.end, dtype=np.int32)
            ok = v > 0
            ix[who[ok], v[ok]-1] = pos[ok]
            assert np.count_nonzero(ix != self.end) == ok.sum()
            self.route.append(ix)
        self.i = self.route[0][:, :100]
        matrix = np.full((self.n, 600), self.end, dtype=np.int32)
        matrix[who, pos - np.repeat(counts.cumsum()-counts, counts)] = pos
        rr = np.where(r > 0, 1.0/(60+r), 0)
        rrf = np.r_[rr[:, 1]+rr[:, 0]+rr[:, 2], -1.]
        self.rrf = take(matrix, np.argsort(-rrf[matrix], kind='stable')[:, :100])
        self.meta = u[['cnt','mean','sd','likeRate','idle','span','recent']].to_numpy(float)
        self.meta[:, [0,4,5]] = np.log1p(self.meta[:, [0,4,5]])
        common = d[['logSupport','quality','matchScore']].to_numpy(np.float32)
        extras = []
        for j, route in enumerate(self.route):
            top = route[:, :20]
            extras.append((route != self.end).mean(1))
            extras.extend(np.vstack([common, np.zeros((1,3))])[top].mean(1).T)
            for h in range(j):
                extras.append((self.rank[route[:, :100], h] <= 100).mean(1))
        self.ctx = np.column_stack([self.meta, *extras])
        assert np.isfinite(self.ctx).all()
        # Static ranker sees exactly the same features in every quota ablation.
        mask = ((r > 0) & (r <= 100)).any(axis=1)
        mask[self.rrf.ravel()[self.rrf.ravel() != self.end]] = True
        x = np.column_stack([common[mask], rr[mask], (r[mask] > 0).sum(1),
                             self.meta[who[mask]]]).astype(np.float32)
        if model is None:
            assert k == 50
            params = dict(objective='lambdarank', metric='ndcg', ndcg_eval_at=[10],
                          lambdarank_truncation_level=13, learning_rate=.05, num_leaves=15,
                          min_data_in_leaf=100, num_threads=3, deterministic=True,
                          force_col_wise=True, seed=SEED, verbosity=-1)
            ds = lgb.Dataset(x, label=self.hit[:-1][mask], group=np.bincount(who[mask]))
            self.model = lgb.train(params, ds, num_boost_round=60)
            binary = lgb.train(dict(params,objective='binary',metric='binary_logloss'),
                               lgb.Dataset(x,label=self.hit[:-1][mask]),num_boost_round=60)
            binary.save_model(str(OUT/'binary.txt'))
            self.model.save_model(str(OUT/'lambda.txt'))
            print('FIT', x.shape, 'positive', self.hit[:-1][mask].sum(), flush=True)
            return
        self.score = np.full(len(d)+1, -np.inf)
        self.score[pos[mask]] = model.predict(x, num_threads=3)
        self.binary = np.full(len(d)+1, -np.inf)
        binary = lgb.Booster(model_file=str(OUT/'binary.txt'))
        self.binary[pos[mask]] = binary.predict(x,num_threads=3)
        self.idcg = DISCOUNT.cumsum()[np.minimum(10, self.truth)-1]

    def recall(self, q):
        ok = (self.good <= (q[self.who] if np.ndim(q)==2 else q)).any(1)
        return np.bincount(self.who[ok], minlength=self.n)/self.truth

    def pool(self, q):
        # No backfill: exact prefix union with <=100 distinct IDs.
        q = np.broadcast_to(q, (self.n, 3))
        assert np.all(q.sum(1)==100) and np.all(q>=0)
        col = np.arange(100)[None, :]
        m = np.full_like(self.i, self.end)
        shift = np.zeros((self.n, 1), int)
        for j, src in enumerate(self.route):
            offset = col-shift
            use = (offset >= 0) & (offset < q[:, j:j+1])
            rows, cols = np.nonzero(use)
            m[rows, cols] = src[rows, offset[use]]
            shift += q[:, j:j+1]
        m.sort(axis=1)
        m[:, 1:] = np.where(np.diff(m,axis=1)==0, self.end, m[:, 1:])
        return m

    def order(self, m):
        assert np.isfinite(self.score[m[m!=self.end]]).all()
        return take(m, np.lexsort((self.ids[m], -self.score[m]), axis=1)[:, :10])

    def quality(self, top):
        return (self.hit[top] @ DISCOUNT)/self.idcg

    def strategies(self, m):
        im = take(m, np.lexsort((self.ids[m], np.where(m==self.end,1000,self.rank[m,0])), axis=1)[:, :10])
        lm = self.order(m)
        protected = np.concatenate([im[:, :5], lm], axis=1)
        dup = (lm[:, :, None] == im[:, None, :5]).any(2)
        protected[:, 5:][dup] = self.end
        protected = take(protected, np.argsort(protected == self.end, kind='stable')[:, :10])
        return np.stack([im, lm, protected], axis=1)


def quotas(p):
    z = p*100
    a = np.floor(z).astype(int)
    n = 100-a.sum(1)
    return a + (np.argsort(np.argsort(a-z, kind='stable'), kind='stable') < n[:,None])


def cem(w):
    rng = np.random.default_rng(SEED)
    alpha = np.ones(3)
    best = (-1., None)
    for _ in range(6):
        samples = rng.dirichlet(alpha, 48)
        q = quotas(samples)
        score = np.array([w.recall(v).mean() for v in q])
        elite = samples[score >= np.sort(score)[-10]]
        logs = np.log(elite.clip(1e-100)).mean(0)

        def cost(a):
            return (gammaln(a).sum()-gammaln(a.sum())-(a-1)@logs,
                    digamma(a)-digamma(a.sum())-logs)

        opt = minimize(cost, alpha, jac=True, bounds=[(.1, 500)]*3, method='L-BFGS-B')
        assert opt.success
        alpha = .5*(alpha+opt.x)
        if score.max() > best[0]:
            best = (score.max(), tuple(q[score.argmax()].tolist()))
    print('CEM', best, flush=True)
    return best[1]

class Policy:
    """Linear Dirichlet REINFORCE, with per-user ItemCF reward baseline."""
    def encode(self, w):
        return np.column_stack([np.ones(w.n), ((w.ctx-self.mu)/self.sd).clip(-3,3)])

    def __init__(self, w):
        self.mu = w.ctx.mean(0)
        self.sd = w.ctx.std(0).clip(.001)
        x = self.encode(w)
        self.b = np.zeros((x.shape[1], 3))
        rng = np.random.default_rng(SEED)
        base = w.recall(I)
        m, v = 0., 0.
        for t in range(1, 81):
            z = x@self.b
            a = .15 + np.exp(z.clip(-4,4))
            grad = 0.
            for _ in range(3):
                r = rng.gamma(a).clip(1e-100)
                p = r/r.sum(1, keepdims=True)
                adv = w.recall(quotas(p))-base
                score = digamma(a.sum(1, keepdims=True))-digamma(a)+np.log(p)
                grad += x.T @ (adv[:,None]*score*(a-.15)*(abs(z)<4))/(3*w.n)
            m = .9*m+.1*grad
            v = .999*v+.001*grad**2
            self.b += .03*(m/(1-.9**t))/(np.sqrt(v/(1-.999**t))+1e-8)

    def predict(self, w):
        a = .15+np.exp((self.encode(w)@self.b).clip(-4,4))
        return quotas(a/a.sum(1, keepdims=True))


def forest(x, reward):
    # Fit regret relative to first action, using the same user for every action.
    return RandomForestRegressor(n_estimators=100, max_depth=5, min_samples_leaf=100,
                                 random_state=SEED, n_jobs=2).fit(x, reward-reward[:, :1])


def ci(d):
    rng = np.random.default_rng(SEED)
    boot = np.concatenate([d[rng.integers(len(d), size=(100, len(d)))].mean(1)
                           for _ in range(20)])
    return ' '.join(f'{x:.7f}' for x in (d.mean(), *np.quantile(boot, [.025,.975])))


def fit(w):
    cq = cem(w)
    pg = Policy(w)
    choices = np.unique(np.array(ACTIONS+[cq]), axis=0)[::-1]
    assert tuple(choices[0]) == I
    ret = np.column_stack([w.recall(q) for q in choices])
    values = []
    for q in choices:
        m = w.pool(q)
        assert np.allclose(w.hit[m].sum(1)/w.truth, w.recall(q))
        values.extend(w.quality(t) for t in w.strategies(m).transpose(1,0,2))
    nd = np.column_stack(values)
    rec = forest(w.ctx, ret)
    joint = forest(w.ctx, nd)
    rank = forest(w.ctx, nd[:, :3])
    history = forest(w.meta, nd)
    channels = forest(w.ctx[:,7:], nd)
    print('ACTIONS', choices.tolist(), 'bestRecall', ret.mean(0).argmax(),
          'bestJoint', nd.mean(0).argmax(), 'bestRank', nd[:, :3].mean(0).argmax(), flush=True)
    return (cq, pg, choices, rec, joint, rank, history, channels, ret.mean(0).argmax(),
            nd.mean(0).argmax(), nd[:, :3].mean(0).argmax())


def evaluate(w, fitted):
    cq, pg, choices, rec, joint, rank, history, channels, bestrec, best, bestrank = fitted
    idx = np.arange(w.n)
    scores, pools, ids = {}, {}, {}
    def record(name, pool, top):
        assert top.shape == (w.n,10)
        assert ((np.diff(np.sort(top,axis=1),axis=1)!=0) |
                (np.sort(top,axis=1)[:,1:]==w.end)).all()
        scores[name] = w.quality(top)
        pools[name] = w.hit[pool].sum(1)/w.truth
        ids[name] = w.ids[top]
        h = w.hit[top].sum(1)
        print('ROW', w.k, name, f'{scores[name].mean():.7f}', f'{pools[name].mean():.7f}',
              f'{(h/w.truth).mean():.7f}', h.sum(), (top!=w.end).sum(),
              (pool!=w.end).sum(), np.unique(w.ids[top[top!=w.end]]).size, flush=True)
    def apply(name, action):
        a = np.broadcast_to(action,(w.n,))
        m = w.pool(choices[a//3])
        record(name, m, w.strategies(m)[idx,a%3])
        print('CHOICE', w.k, name, np.bincount(a//3).tolist(), np.bincount(a%3).tolist())
    record('I', w.i, w.i[:,:10])
    record('RRF', w.rrf, w.rrf[:,:10])
    if w.k == 80:
        assert w.n==6542 and w.truth.sum()==226357
        assert abs(scores['I'].mean()-.1174904)<1e-7 and abs(scores['RRF'].mean()-.0595254)<1e-7
    record('RRF_L', w.rrf, w.order(w.rrf))
    record('I_Binary',w.i,take(w.i,np.lexsort((w.ids[w.i],-w.binary[w.i]),axis=1)[:,:10]))
    record('I_L', w.i, w.order(w.i))
    record('Protect5', w.i, w.strategies(w.i)[:,2])
    qpg = pg.predict(w)
    for name, q in [('Equal',(34,33,33)),('CEM',cq),('PG',qpg)]:
        m = w.pool(q)
        assert np.allclose(w.hit[m].sum(1)/w.truth, w.recall(q))
        record(name, m, w.order(m))
    print('PGmean',w.k,qpg.mean(0).round(3).tolist(), 'unique',len(np.unique(qpg,axis=0)))
    apply('GlobalRec', 3*bestrec+1)
    apply('DynamicRec', 3*rec.predict(w.ctx).argmax(1)+1)
    apply('GlobalRank', bestrank)
    apply('DynamicRank', rank.predict(w.ctx).argmax(1))
    apply('GlobalJoint', best)
    ja = joint.predict(w.ctx).argmax(1)
    apply('DynamicJoint', ja)
    apply('History', history.predict(w.meta).argmax(1))
    apply('Channels', channels.predict(w.ctx[:,7:]).argmax(1))
    # Shuffle the assignment, preserving the same policy mix.
    apply('Shuffle',np.random.default_rng(SEED).permutation(ja))
    for key, base in [('I_L','I_Binary'),('I_L','I'),('RRF_L','I'),('Protect5','I'),('PG','CEM'),
                      ('DynamicRec','GlobalRec'),('DynamicRank','GlobalRank'),
                      ('DynamicJoint','GlobalJoint'),('DynamicJoint','Shuffle'),
                      ('DynamicJoint','History'),('DynamicJoint','Channels'),
                      ('DynamicJoint','I'),('DynamicJoint','I_L')]:
        d = scores[key]-scores[base]
        print('PAIR',w.k,key,base,ci(d),int((d>0).sum()),int((d<0).sum()))
    for key, base in [('PG','CEM'),('DynamicRec','GlobalRec'),('DynamicJoint','GlobalJoint')]:
        print('RECALL',w.k,key,base,ci(pools[key]-pools[base]))
    for b in range(4):
        mask = np.digitize(w.hist,[21,101,501])==b
        print('BAND',w.k,b,int(mask.sum()),*(f'{scores[k][mask].mean():.6f}'
              for k in ['I','I_L','GlobalJoint','DynamicJoint']),
              'meanQuota',choices[ja[mask]//3].mean(0).round(2).tolist(),
              'rank',np.bincount(ja[mask]%3,minlength=3).tolist())
    np.savez_compressed(OUT/f'paired-{w.k}.npz',uid=w.uid,history=w.hist,choice=ja,pg=qpg,
                        **scores, **{'pool_'+k:v for k,v in pools.items()},
                        **{'top_'+k:v for k,v in ids.items()})
    print('PASS ranking', w.k, flush=True)



def genre_masks():
    movies = pd.read_csv(ROOT.parent/'dist'/'ml-32m'/'movies.csv')
    labels = sorted(set('|'.join(movies.genres).split('|'))-{'(no genres listed)'})
    assert len(labels)<=31
    bits = {name:1<<j for j, name in enumerate(labels)}
    table = np.zeros(movies.movieId.max()+2,dtype=np.uint32)
    table[movies.movieId] = [sum(bits.get(g,0) for g in gs.split('|')) for gs in movies.genres]
    return table


def similarity(a,b):
    return np.bitwise_count(a&b)/np.maximum(np.bitwise_count(a|b),1)


def rerank(w):
    # Keep the pool, base scores and genre metric fixed for every lambda.
    m = w.i
    ix = np.arange(w.n)
    masks = genre_masks_cached[w.ids[m]]
    valid = m!=w.end
    raw = w.score[m]
    high = np.where(valid,raw,-1e9).max(1)
    low = np.where(valid,raw,1e9).min(1)
    rel = np.where(valid,(raw-low[:,None])/np.maximum(1e-9,high-low)[:,None],0)
    nd, div = [], []
    for alpha in (1., .95, .9, .8, .75, .5):
        used = ~valid
        pen = np.zeros_like(rel)
        picks = []
        for _ in range(10):
            z = np.where(used,-np.inf,alpha*rel-(1-alpha)*pen)
            # Break score ties by movie ID, as for unpenalized LambdaMART.
            j = np.where(z==z.max(1)[:,None], np.where(used, w.end, m),w.end).argmin(1)
            picks.append(np.where(used[ix,j],w.end,m[ix,j]))
            used[ix,j] = True
            pen = np.maximum(pen,similarity(masks,masks[ix,j,None]))
        top = np.column_stack(picks)
        if alpha==1:
            assert np.array_equal(top,w.order(m))
        g = genre_masks_cached[w.ids[top]]
        a,b = np.triu_indices(10,k=1)
        ok = (top[:,a]!=w.end)&(top[:,b]!=w.end)
        ild = ((1-similarity(g[:,a],g[:,b]))*ok).sum(1)/ok.sum(1).clip(1)
        div.append(ild)
        nd.append(w.quality(top))
    return np.column_stack(nd),np.column_stack(div)


def diversity_fit(w):
    n,d = rerank(w)
    # Learn loss relative to unpenalized ranking, OOB for the budget search.
    rf = RandomForestRegressor(n_estimators=100, max_depth=5, min_samples_leaf=100,
                               random_state=SEED, n_jobs=2, oob_score=True)
    rf.fit(w.ctx,n-n[:, :1])
    pred = rf.oob_prediction_
    ix = np.arange(w.n)
    def search(p):
        vals = []
        for beta in [0,.005,.01,.02,.04,.08,.16,.32,1]:
            pick = (p+beta*d).argmax(1)
            loss = (n[:,0]-n[ix,pick]).mean()
            if loss <= .005:
                vals.append((d[ix,pick].mean(),beta))
        return max(vals)[1] if vals else None
    fixed = np.where(n.mean(0)>=n[:,0].mean()-.005,d.mean(0),-1).argmax()
    common = (n-n[:, :1]).mean(0)
    beta = search(pred)
    print('DIVERSITYFIT',fixed,beta,search(common),flush=True)
    return rf,fixed,beta,common,search(common)


def diversity_eval(w, state):
    rf,fixed,beta,common,gamma = state
    n,d = rerank(w)
    ix = np.arange(w.n)
    def decide(p,b):
        return np.zeros(w.n,int) if b is None else (p+b*d).argmax(1)
    adaptive = decide(rf.predict(w.ctx),beta)
    ref = decide(common,gamma)
    for name,j in [('Base',0),('Half',5),('Fixed',fixed),('List',ref),('Personal',adaptive)]:
        print('DIV',w.k,name,round(n[ix,j].mean(),7),round(d[ix,j].mean(),7),
              ci(n[ix,j]-n[:,0]),np.bincount(np.broadcast_to(j,(w.n,)),minlength=6).tolist())
    print('DIVPAIR',w.k,'Personal-List',ci(n[ix,adaptive]-n[ix,ref]),ci(d[ix,adaptive]-d[ix,ref]))
    np.savez_compressed(OUT/f'diversity-{w.k}.npz',uid=w.uid,n=n,d=d,adaptive=adaptive,ref=ref)


if __name__ == '__main__':
    genre_masks_cached = genre_masks()
    model = Window(50).model
    gate = Window(60, model)
    fitted = fit(gate)
    state = diversity_fit(gate)
    del gate
    for cut in (70,80):
        w = Window(cut, model)
        evaluate(w, fitted)
        diversity_eval(w, state)
        del w
    print('PASS ALL')
