// Per-worker scratch. One process uses one thread. Item IDs are local columns.
#include <algorithm>
#include <cmath>
#include <vector>
static thread_local std::vector<int> slots;
static thread_local std::vector<float> tags;
extern "C" void scan(int n, int m, int channels, int vocab, int nu,
    const int* query, const int* liked, const double* weight, const int* near,
    const double* sim, const float* user, const float* factors,
    const int* tp, const int* ti, const float* tv,
    const int* pp, const int* pi, const float* pv,
    int nt, const int* profile, const float* values, double* d, float* s, float* t){
    if(channels&1){
        if(query){
            if((int)slots.size()!=n) slots.assign(n,-1);
            for(int j=0;j<m;++j)slots[query[j]]=j;
        }
        for(int h=0;h<nu;++h){
            int start=100*liked[h];
            for(int p=start;p<start+100 && near[p]>=0;++p){
                int j=query?slots[near[p]]:near[p];
                if(j>=0)d[j]+=weight[h]*sim[p];
            }
        }
        if(query)for(int j=0;j<m;++j)slots[query[j]]=-1;
    }
    if(channels&2){
        for(int j=0;j<m;++j){
            const float* b=factors+16*(query?query[j]:j);
            float sum=0;
            for(int k=0;k<16;++k)sum+=user[k]*b[k];
            s[j]=sum;
        }
    }
    if(channels&4){
        if(!query){
            for(int j=0;j<nt;++j){
                int k=profile[j];
                for(int p=pp[k];p<pp[k+1];++p)t[pi[p]]+=values[j]*pv[p];
            }
        }else{
            if((int)tags.size()!=vocab)tags.assign(vocab,0.f);
            for(int j=0;j<nt;++j)tags[profile[j]]=values[j];
            for(int j=0;j<m;++j){
                int k=query[j];
                for(int p=tp[k];p<tp[k+1];++p)t[j]+=tags[ti[p]]*tv[p];
            }
            for(int j=0;j<nt;++j)tags[profile[j]]=0.f;
        }
    }
}
