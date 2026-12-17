/* The hosted event loop with a stand-in core, so the order of its steps can
 * be tested without the timing of a real program.
 *
 * The stand-in world has one source, standard input, and a soul that waits
 * to hear it: the core answers AMAE_WAIT until a round runs after a world
 * line was handed over, then ends the world with exit code 0. The loop is
 * right if a line already waiting on standard input when the core first
 * says AMAE_WAIT leads to that round; a loop that sleeps instead never ends.
 */
#include "../../runtime/hosted.c"

static int heard_line, rounds_after;

int amae_world_start(World **world, const Program *p, int argc, char **argv, uint32_t budget) {
    (void)p; (void)argc; (void)argv; (void)budget;
    World *w = calloc(1, sizeof *w);
    w->src = calloc(1, sizeof *w->src);
    w->nsrc = w->capsrc = 1;
    w->src[0].fd = 0;
    w->hearing = 1;
    *world = w;
    return AMAE_WAIT;
}

int amae_world_event(World *w, const AmaeEvent *e) {
    (void)w;
    if (e->kind == AMAE_EVENT_WORLD) { heard_line = 1; return AMAE_MORE; }
    if (e->kind == AMAE_EVENT_WORLD_END) return AMAE_MORE;
    if (heard_line) { rounds_after++; return AMAE_EXIT_BASE; }
    return AMAE_WAIT;
}

int amae_world_takes(World *w, uint32_t instance) { (void)w; (void)instance; return 1; }

/* the rest of the core, which the loop does not reach in this world */
static void unreachable(const char *name) { fprintf(stderr, "loop: %s reached\n", name); _exit(3); }
void advance(Soul *s) { (void)s; unreachable("advance"); }
const char *cs(Value v) { (void)v; unreachable("cs"); return ""; }
void needs_word(World *w, const char *what, Value v) { (void)w; (void)what; (void)v; unreachable("needs_word"); }
void *oom(void *p) { if (!p) unreachable("oom"); return p; }
void *scratch(size_t n) { return oom(malloc(n)); }
Value show(Value v) { unreachable("show"); return v; }
void store(Slot *s, Value v, int64_t step) { (void)s; (void)v; (void)step; unreachable("store"); }
void t_fail(World *w, const char *fmt, ...) { (void)w; (void)fmt; unreachable("t_fail"); }
void text_add(Text *t, const char *s, size_t n) { (void)t; (void)s; (void)n; unreachable("text_add"); }
Value text_value(Text *t) { (void)t; unreachable("text_value"); return (Value){0}; }

int main(int argc, char **argv) {
    int code = amae_main(NULL, argc, argv);
    return code == 0 && rounds_after == 1 ? 0 : 1;
}
