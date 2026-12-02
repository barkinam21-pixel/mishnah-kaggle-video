#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <netdb.h>
#include <netinet/in.h>
#include <stddef.h>
#include <string.h>
#include <sys/socket.h>

static int loopback_only(const struct sockaddr *addr) {
    if (!addr) return 1;
    if (addr->sa_family == AF_UNIX) return 1;
    if (addr->sa_family == AF_INET) {
        const struct sockaddr_in *in = (const struct sockaddr_in *)addr;
        return (ntohl(in->sin_addr.s_addr) >> 24) == 127;
    }
    if (addr->sa_family == AF_INET6) {
        const struct sockaddr_in6 *in6 = (const struct sockaddr_in6 *)addr;
        return IN6_IS_ADDR_LOOPBACK(&in6->sin6_addr);
    }
    return 0;
}

int connect(int fd, const struct sockaddr *addr, socklen_t len) {
    static int (*real_connect)(int, const struct sockaddr *, socklen_t);
    if (!loopback_only(addr)) {
        errno = EPERM;
        return -1;
    }
    if (!real_connect) real_connect = dlsym(RTLD_NEXT, "connect");
    return real_connect(fd, addr, len);
}

ssize_t sendto(int fd, const void *buf, size_t count, int flags,
               const struct sockaddr *addr, socklen_t len) {
    static ssize_t (*real_sendto)(int, const void *, size_t, int,
                                  const struct sockaddr *, socklen_t);
    if (addr && !loopback_only(addr)) {
        errno = EPERM;
        return -1;
    }
    if (!real_sendto) real_sendto = dlsym(RTLD_NEXT, "sendto");
    return real_sendto(fd, buf, count, flags, addr, len);
}

int getaddrinfo(const char *node, const char *service,
                const struct addrinfo *hints, struct addrinfo **result) {
    static int (*real_getaddrinfo)(const char *, const char *,
                                   const struct addrinfo *, struct addrinfo **);
    if (node && strcmp(node, "localhost") != 0 &&
        strcmp(node, "127.0.0.1") != 0 && strcmp(node, "::1") != 0) {
        return EAI_FAIL;
    }
    if (!real_getaddrinfo) real_getaddrinfo = dlsym(RTLD_NEXT, "getaddrinfo");
    return real_getaddrinfo(node, service, hints, result);
}
