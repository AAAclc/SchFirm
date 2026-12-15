#include <errno.h>
#include <stdint.h>
#include <sys/stat.h>

/*
 * Minimal bare-metal newlib-nano syscall stubs for SchFirm Carrier Dock V2.
 * Replaces --specs=nosys.specs so linker emits zero libnosys stub warnings while
 * keeping stdio/filesystem syscalls unreachable and returning explicit ENOSYS if
 * any future code accidentally calls them.
 */

extern uint8_t _end;
extern uint8_t _estack;

void _exit(int status);
void *_sbrk(intptr_t incr);
int _close(int fd);
int _fstat(int fd, struct stat *st);
int _isatty(int fd);
int _lseek(int fd, int ptr, int dir);
int _read(int fd, char *ptr, int len);
int _write(int fd, const char *ptr, int len);
int _kill(int pid, int sig);
int _getpid(void);

void _exit(int status)
{
    (void)status;
    for (;;) {
    }
}

void *_sbrk(intptr_t incr)
{
    static uint8_t *heap_end = &_end;
    uint8_t *prev = heap_end;
    if ((incr < 0) || ((uintptr_t)(heap_end + incr) >= (uintptr_t)&_estack)) {
        errno = ENOMEM;
        return (void *)-1;
    }
    heap_end += incr;
    return prev;
}

int _close(int fd)
{
    (void)fd;
    errno = ENOSYS;
    return -1;
}

int _fstat(int fd, struct stat *st)
{
    (void)fd;
    if (st == (struct stat *)0) {
        errno = EINVAL;
        return -1;
    }
    st->st_mode = S_IFCHR;
    return 0;
}

int _isatty(int fd)
{
    (void)fd;
    return 1;
}

int _lseek(int fd, int ptr, int dir)
{
    (void)fd;
    (void)ptr;
    (void)dir;
    errno = ENOSYS;
    return -1;
}

int _read(int fd, char *ptr, int len)
{
    (void)fd;
    (void)ptr;
    (void)len;
    errno = ENOSYS;
    return -1;
}

int _write(int fd, const char *ptr, int len)
{
    (void)fd;
    (void)ptr;
    (void)len;
    errno = ENOSYS;
    return -1;
}

int _kill(int pid, int sig)
{
    (void)pid;
    (void)sig;
    errno = EINVAL;
    return -1;
}

int _getpid(void)
{
    return 1;
}
