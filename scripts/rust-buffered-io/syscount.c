// syscount.dylib: counts write(2)/writev(2) and read(2) calls (any fd) of the process it
// is loaded into (DYLD_INSERT_LIBRARIES) and appends one line to the file named
// by SYSCOUNT_OUT at exit:  writes=N write_bytes=N reads=N read_bytes=N
// Build: cc -O2 -dynamiclib -o syscount.dylib syscount.c
// Only works for binaries without SIP protection (our own, not /bin/cat).
// The byte counts of the first 16 writes go on a second line: sizes=a,b,c,...
#include <stdio.h>
#include <stdlib.h>
#include <sys/uio.h>
#include <unistd.h>

static unsigned long long n_w, b_w, n_r, b_r;

static long long first[16];
static void log_size(ssize_t r) {
    if (n_w <= 16) first[n_w - 1] = (long long)r;
}

static ssize_t my_write(int fd, const void *buf, size_t n) {
    ssize_t r = write(fd, buf, n);
    (void)fd; n_w++; if (r > 0) b_w += (unsigned long long)r;
    log_size(r);
    return r;
}
static ssize_t my_writev(int fd, const struct iovec *iov, int cnt) {
    ssize_t r = writev(fd, iov, cnt);
    (void)fd; n_w++; if (r > 0) b_w += (unsigned long long)r;
    return r;
}
static ssize_t my_read(int fd, void *buf, size_t n) {
    ssize_t r = read(fd, buf, n);
    n_r++; if (r > 0) b_r += (unsigned long long)r;
    return r;
}

__attribute__((used, section("__DATA,__interpose")))
static struct { const void *new_fn; const void *old_fn; } interposers[] = {
    {(const void *)my_write, (const void *)write},
    {(const void *)my_writev, (const void *)writev},
    {(const void *)my_read, (const void *)read},
};

__attribute__((destructor)) static void report(void) {
    const char *p = getenv("SYSCOUNT_OUT");
    if (!p) return;
    FILE *f = fopen(p, "a");
    if (!f) return;
    fprintf(f, "writes=%llu write_bytes=%llu reads=%llu read_bytes=%llu\n", n_w, b_w, n_r, b_r);
    fprintf(f, "sizes=");
    for (unsigned long long i = 0; i < n_w && i < 16; i++) fprintf(f, "%s%lld", i ? "," : "", first[i]);
    fprintf(f, "\n");
    fclose(f);
}
