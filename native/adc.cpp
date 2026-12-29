// The Python caller validates shapes, supplies non-overlapping buffers and
// retains ownership throughout each call. No heap allocations on this path.
#include <cstdint>
#include <cstddef>
#include <algorithm>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C" __attribute__((visibility("default")))
#endif

// One frame is [loop, channel, fast-time sample, I/Q]. A configuration
// with a different lane layout must be decoded before reaching these kernels.
API void window_iq(const std::int16_t* src, const float* w, float* dst,
                   int rows, int width) {
    for (int i = 0; i < rows; ++i) {
        for (int j = 0; j < width; ++j) dst[j] = src[j] * w[j];
        dst += width;
        src += width;
    }
}

API void reduce_spectrum(const float* src, float* dst, int loops, int channels,
                         int width, int keep) {
    std::fill_n(dst, channels * keep, 0.f);
    for (int l = 0; l < loops; ++l) {
        for (int c = 0; c < channels; ++c) {
            for (int j = 0; j < keep; ++j) dst[c * keep + j] += src[j];
            src += width;
        }
    }
    for (int j = 0; j < channels * keep; ++j) dst[j] /= loops;
}

// Use only for coherent output. For int16 and <= 65536 loops int32 is exact.
API void sum_iq(const std::int16_t* src, std::int32_t* dst, int loops, int width) {
    std::fill_n(dst, width, 0);
    for (int l = 0; l < loops; ++l) {
        for (int j = 0; j < width; ++j) dst[j] += src[j];
        src += width;
    }
}
