// Deterministic single-thread BPR-MF training. Input indices are sorted per user.
#include <algorithm>
#include <cmath>
#include <numeric>
#include <random>
#include <vector>
extern "C" int fit(int seed,int nu,int ni,int n,int epochs,int low,
                   const int *ptr,const int *item,const float *rating,float *U,float *V) {
    constexpr int k=16;
    std::mt19937 rng(seed);
    std::normal_distribution<float> init(0,.05f);
    for(int i=0;i<nu*k;i++) U[i]=init(rng);
    for(int i=0;i<ni*k;i++) V[i]=init(rng);
    std::vector<int> users, pos, neg, starts(nu+1);
    for(int u=0;u<nu;u++){
        bool good=false;
        for(int j=ptr[u];j<ptr[u+1];j++)
            if(rating[j]<=2.5f) neg.push_back(item[j]);
        starts[u+1]=neg.size();
        if((low && starts[u]==starts[u+1]) || (!low && ptr[u+1]-ptr[u]==ni)) continue;
        for(int j=ptr[u];j<ptr[u+1];j++)
            if(rating[j]>=4){users.push_back(u);pos.push_back(item[j]);good=true;}
        if(!good) std::fill(U+u*k,U+(u+1)*k,0);
    }
    if(ptr[nu]!=n || pos.empty()) return -1;
    std::vector<int> order(pos.size());
    std::iota(order.begin(),order.end(),0);
    std::uniform_int_distribution<int> draw(0,ni-1);
    for(int e=0;e<epochs;e++) {
        std::shuffle(order.begin(),order.end(),rng);
        float eta=.04f/(1+.1f*e);
        for(int p:order){
            int u=users[p],a=pos[p],b;
            if(low) b=neg[std::uniform_int_distribution<int>(starts[u],starts[u+1]-1)(rng)];
            else do {b=draw(rng);} while(std::binary_search(item+ptr[u],item+ptr[u+1],b));
            float *x=U+u*k,*y=V+a*k,*z=V+b*k;
            float diff=0;
            for(int j=0;j<k;j++) diff+=x[j]*(y[j]-z[j]);
            float g=1.f/(1.f+std::exp(diff));
            for(int j=0;j<k;j++){
                float old=x[j];
                x[j]+=eta*(g*(y[j]-z[j])-.01f*old);
                y[j]+=eta*(g*old-.01f*y[j]);
                z[j]+=eta*(-g*old-.01f*z[j]);
            }
        }
    }
    return pos.size();
}
