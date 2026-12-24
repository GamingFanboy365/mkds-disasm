/* Stops the clock that the emulated console asks for the time of day, so
   that two runs of a script see the same.  Loaded with LD_PRELOAD. */
#include <sys/time.h>
#include <time.h>

#define NOON 1000036800         /* a day in 2001 */

time_t time(time_t *out)
{
    if (out)
        *out = NOON;
    return NOON;
}

int gettimeofday(struct timeval *restrict out, void *restrict zone)
{
    (void)zone;
    out->tv_sec = NOON;
    out->tv_usec = 0;
    return 0;
}
