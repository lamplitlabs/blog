/* A fixed CPU workload for the benchmark-noise post.
 * Usage: work <scale-per-mille>   (1000 = baseline work, 970 = 3% less)
 * Prints: <wall ns of the work loop> <checksum> <thread CPU ns of the loop>
 * The checksum stops the compiler from removing the loop and proves every
 * variant ran the same code path. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define N (1u << 18) /* 1 MiB of uint32: larger than L2 on most cores */

static uint32_t buf[N];

int main(int argc, char **argv) {
    long scale = argc > 1 ? strtol(argv[1], NULL, 10) : 1000;
    long passes = 15 * scale; /* 15000 passes at scale 1000: 34-70 ms on the test VM */
    uint32_t x = 2463534242u;
    for (uint32_t i = 0; i < N; i++) {
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        buf[i] = x;
    }
    struct timespec t0, t1, c0, c1;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &c0);
    clock_gettime(CLOCK_MONOTONIC, &t0);
    uint64_t h = 1469598103934665603ull;
    long steps = passes * (long)(N / 1000);
    uint32_t j = 0;
    for (long s = 0; s < steps; s++) {
        uint32_t v = buf[j];
        h = (h ^ v) * 1099511628211ull;
        j = (j + (v & 1023u) + 1u) & (N - 1u); /* data-dependent stride */
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &c1);
    long long ns = (long long)(t1.tv_sec - t0.tv_sec) * 1000000000ll + (t1.tv_nsec - t0.tv_nsec);
    long long cpu = (long long)(c1.tv_sec - c0.tv_sec) * 1000000000ll + (c1.tv_nsec - c0.tv_nsec);
    printf("%lld %016llx %lld\n", ns, (unsigned long long)h, cpu);
    return 0;
}
