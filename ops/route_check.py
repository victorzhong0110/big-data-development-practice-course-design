"""Paired checks of the earlier <=20 history hypothesis, no threshold search."""
import sys
from pathlib import Path
import numpy as np

root = Path(sys.argv[1])
for cut in (70, 80):
    data = np.load(root/f'paired-{cut}.npz')
    sparse = data['history'] <= 20
    i, lm, protected = [data[k] for k in ('I','I_L','Protect5')]
    gate = np.where(sparse,lm,i)
    # DynamicRank actions on I100 are I, LambdaMART, and Protect5.
    # Use the logged action mix from this run to integrate over random permutations.
    import ast
    line = next(x for x in Path(sys.argv[2]).read_text().splitlines()
                if x.startswith(f'CHOICE {cut} DynamicRank '))
    counts = np.array(ast.literal_eval(line.split('] ')[1]))
    counts = np.pad(counts,(0,3-len(counts)))
    assert counts.sum()==len(i)
    mixture = counts @ np.stack([i,lm,protected])/len(i)
    for key, a, b in [('sparse',lm[sparse],i[sparse]),('other',lm[~sparse],i[~sparse]),
                      ('switch',gate,i),('switch_vs_joint',gate,data['DynamicJoint']),
                      ('rank_vs_expected_shuffle',data['DynamicRank'],mixture)]:
        d = a-b
        rng = np.random.default_rng(42)
        boot = np.concatenate([d[rng.integers(len(d),size=(100,len(d)))].mean(1) for _ in range(20)])
        print(cut,key,len(d),*(f'{v:.7f}' for v in (a.mean(),b.mean(),d.mean(),*np.quantile(boot,[.025,.975]))),
              int((d>0).sum()),int((d<0).sum()))

    # Compare optional diversity only on the short-history branch.
    import pandas as pd
    movies = pd.read_csv(root.parent/'dist'/'ml-32m'/'movies.csv')
    ids = data['top_I']
    vocab = sorted(set('|'.join(movies.genres).split('|'))-{'(no genres listed)'})
    bits = {name:1<<j for j,name in enumerate(vocab)}
    table = np.zeros(movies.movieId.max()+2,dtype=np.uint32)
    table[movies.movieId] = [sum(bits.get(g,0) for g in gs.split('|')) for gs in movies.genres]
    a,b = np.triu_indices(10,k=1)
    g = table[ids]
    ok = (ids[:,a]!=-1)&(ids[:,b]!=-1)
    sim = np.bitwise_count(g[:,a]&g[:,b])/np.bitwise_count(g[:,a]|g[:,b]).clip(1)
    ild = ((1-sim)*ok).sum(1)/ok.sum(1).clip(1)
    div = np.load(root/f'diversity-{cut}.npz')
    assert np.array_equal(data['uid'],div['uid']) and np.allclose(lm,div['n'][:,0])
    print(cut,'I_ILD',ild.mean(),'sparse',ild[sparse].mean())
    for name,j in [('Switch',0),('SwitchFixed',4),('SwitchPersonal',div['adaptive'])]:
        x = np.arange(len(ild))
        candidate = np.where(sparse,div['n'][x,j],i)
        diversity = np.where(sparse,div['d'][x,j],ild)
        print(cut,name,'NDCG/ILD/sparseNDCG/sparseILD',candidate.mean(),diversity.mean(),
              candidate[sparse].mean(),diversity[sparse].mean())
