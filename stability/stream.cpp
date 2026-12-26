// Each output column sees the original history order. Build without FMA.
#include <cstdint>
extern "C" int stream(int n, int width, int size, const int32_t* idx,
                      const float* weight, const float* table, float* __restrict out) {
    for (int i=0; i<size; ++i) {
        if (idx[i]<0 || idx[i]>=n) return -1;
        const float* row = table + static_cast<int64_t>(idx[i])*width;
        const float a = weight[i];
        for (int j=0; j<width; ++j) out[j] += row[j]*a;
    }
    return 0;
}
