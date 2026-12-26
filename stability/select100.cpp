// Keep the worst retained element on top. A tie favors the earlier local index.
#include <algorithm>
#include <cmath>
#include <cstdint>

template<typename T> struct Entry { T score; int32_t index; };
template<typename T>
static int select100(const T* row, int n, int32_t* out, int primary) {
    Entry<T> heap[100];
    int m=0;
    auto better=[](const Entry<T>& a, const Entry<T>& b) {
        return a.score>b.score || (a.score==b.score && a.index<b.index);
    };
    for (int i=0;i<n;++i) {
        T v=row[i];
        if (!std::isfinite(v)) {
            // Original primary best() partitions before filtering. Delegate uncommon cases.
            if (primary && !(v<0)) return -1;
            continue;
        }
        if (m==100) {
            if (v<=heap[0].score) continue;
            std::pop_heap(heap,heap+m,better);
            --m;
        }
        heap[m++]={v,i};
        std::push_heap(heap,heap+m,better);
    }
    std::sort_heap(heap,heap+m,better);
    for (int j=0;j<m;++j) out[j]=heap[j].index;
    return m;
}
extern "C" int top32(const float* x,int n,int32_t* out,int primary) {return select100(x,n,out,primary);}
extern "C" int top64(const double* x,int n,int32_t* out,int primary) {return select100(x,n,out,primary);}
