/* The varargs macros of old libiberty (ansidecl.h) that P^nMPI's patch tool still uses
 * (Dockerfile.dampi). */
#include <stdarg.h>
#define VPARAMS(ARGS) ARGS
#define VA_OPEN(AP, VAR) { va_list AP; va_start(AP, VAR); { struct Qdmy
#define VA_CLOSE(AP) } va_end(AP); }
#define VA_FIXEDARG(AP, T, N) struct Qdmy
