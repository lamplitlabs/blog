// cprintf: the iobench log line written with C stdio printf, as a reference for
// what C does by default: line-buffered on a terminal, fully buffered
// (BUFSIZ) into a pipe or a file. Same seeded records as iobench's rec().
// Build: cc -O2 -o cprintf cprintf.c     Run: cprintf <lines>
// Like iobench, appends "variant=cprintf lines=N ns_per_line=X" to the file
// named by IOBENCH_STATS (timed up to the last printf, plus the exit flush).
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static const char *MODELS[4] = {"smollm2-135m", "smollm3-3b", "qwen3-8b", "llama-3.1-8b"};

int main(int argc, char **argv) {
    uint64_t n = argc > 1 ? strtoull(argv[1], NULL, 10) : 1000000;
    uint64_t t0 = clock_gettime_nsec_np(CLOCK_MONOTONIC);
    for (uint64_t i = 0; i < n; i++) {
        uint64_t z = i + 0x9E3779B97F4A7C15ull;
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        z ^= z >> 31;
        printf("req=%07llu model=%s tokens_in=%u tokens_out=%u ms=%.3f\n", (unsigned long long)i,
               MODELS[z & 3], (unsigned)(32 + ((z >> 8) % 4000)), (unsigned)(1 + ((z >> 24) % 900)),
               (double)((z >> 40) % 2000000) / 1000.0);
    }
    fflush(stdout);
    double ns = (double)(clock_gettime_nsec_np(CLOCK_MONOTONIC) - t0);
    const char *p = getenv("IOBENCH_STATS");
    if (p) {
        FILE *f = fopen(p, "a");
        if (f) {
            fprintf(f, "variant=cprintf lines=%llu ns_per_line=%.2f\n", (unsigned long long)n, ns / (double)n);
            fclose(f);
        }
    }
    return 0;
}
