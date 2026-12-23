/* Hook callbacks for trace.py, which compiles this at run time.
 *
 * The emulator calls on_exec for every instruction and on_read for every load
 * inside the watched ranges, so these have to be quick: they only set flags
 * in a byte map (one byte per halfword) and count calls in a hash table.
 */
#include <stdint.h>
#include <string.h>

enum { ARM = 1, THUMB = 2, READ = 4, RANGES = 16, EDGES = 1 << 17 };

struct range { uint32_t base, end, cpu; uint8_t *map; };
struct edge { uint32_t site, target, count, frame, seq, args[4]; };

struct range ranges[RANGES];
int range_count;
struct edge edges[EDGES];
uint32_t frame, seq, lost;
int quiet;                              /* set while the tool itself reads */
/* register file of each processor, r0 upwards; in front of it are the opcode
 * and address of the current instruction and the address of the next */
const uint32_t *regs[2];
uint32_t entry;                         /* where the ARM9 program starts */
static uint32_t next[2];                /* address after the last instruction */

static struct range *find(uint32_t addr)
{
    static struct range *last = ranges;
    if (addr - last->base < last->end - last->base)
        return last;
    for (int i = 0; i < range_count; i++)
        if (addr - ranges[i].base < ranges[i].end - ranges[i].base)
            return last = &ranges[i];
    return 0;
}

static void call(uint32_t site, uint32_t target, const uint32_t *r)
{
    uint32_t at = (site * 2654435761u ^ target * 40503u) % EDGES;
    for (int n = 0; n < 64; n++, at = (at + 1) % EDGES) {
        struct edge *e = &edges[at];
        if (!e->count) {
            e->site = site;
            e->target = target;
            e->frame = frame;
            e->seq = seq++;
            memcpy(e->args, r, sizeof e->args);
        } else if (e->site != site || e->target != target)
            continue;
        e->count++;
        return;
    }
    lost++;
}

/* A call shows as a jump that leaves the address after it in lr.  `site` is
 * the last halfword or word of the calling instruction. */
void on_exec(uint32_t addr, int size)
{
    struct range *g = find(addr);
    if (!g)
        return;
    const uint32_t *r = regs[g->cpu];
    uint32_t from = next[g->cpu];
    int thumb = size == 2;
    uint8_t *at = &g->map[(addr - g->base) >> 1];
    at[0] |= thumb ? THUMB : ARM;
    if (!thumb)
        at[1] |= ARM;
    if (addr != from && (r[14] & ~1u) == from)
        call(from - (r[14] & 1 ? 2 : 4), addr | thumb, r);
    next[g->cpu] = addr + size;
}

void on_read(uint32_t addr, int size)
{
    struct range *g = quiet ? 0 : find(addr);
    if (!g)
        return;
    /* the start-up code unpacks whole programs in place, which tells nothing;
     * the address of the current instruction is two words before r0 */
    if (!g->cpu && regs[0][-2] - entry < 0x400)
        return;
    /* the emulator also reports fetches: of the current instruction, and next
     * to a branch while that branch runs.  Neither is a load. */
    const uint32_t *r = regs[g->cpu];
    uint32_t op = r[-3];
    int branch = r[16] & 0x20 ? (op >> 12 >= 0xD && op >> 8 != 0xDF)
                              : (op >> 25 & 7) == 5;
    if (addr == r[-2] || branch)
        return;
    uint32_t at = (addr - g->base) >> 1;
    g->map[at] |= READ;
    if (size == 4)
        g->map[at + 1] |= READ;
}

void clear(void)
{
    memset(edges, 0, sizeof edges);
    for (int i = 0; i < range_count; i++)
        memset(ranges[i].map, 0, (ranges[i].end - ranges[i].base) / 2 + 2);
}
