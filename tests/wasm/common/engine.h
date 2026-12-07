/* The boundary between the engine-independent reference host (host.c) and
 * one WebAssembly engine. Each host directory implements it once. */
#ifndef AMAE_TEST_ENGINE_H
#define AMAE_TEST_ENGINE_H
#include <stddef.h>
#include <stdint.h>

/* Value types use the letters of wasm3 signatures: i, I, f, F. */
enum { ENGINE_MAX_VALUES = 16 };

/* Name and pinned source revision of the engine, for --version. */
const char *engine_name(void);
const char *engine_revision(void);

/* Load, link and instantiate one module. link_amae binds the seven imports
 * of the module "amae" to host_import. memory_pages bounds the engine's
 * linear memory (initial plus growth); stack_bytes is the engine stack. */
int engine_open(const uint8_t *bytes, uint32_t length, uint32_t memory_pages,
                uint32_t stack_bytes, int link_amae, char *error, size_t error_size);
void engine_close(void);

/* The linear memory as it is now; NULL when the module has none. */
uint8_t *engine_memory(uint32_t *bytes);
/* Grow the memory to exactly pages pages (restoring a snapshot). */
int engine_resize(uint32_t pages);

/* Parameter and result types of an exported function; -1 when missing. */
int engine_signature(const char *name, unsigned *argc, char *argt, unsigned *retc, char *rett);
/* Call an export. 0 on return, 1 on a trap (message in trap), -1 when the
 * export does not exist. Values are raw bits, zero-extended. */
int engine_call(const char *name, unsigned argc, const uint64_t *args,
                unsigned *retc, uint64_t *rets, char *trap, size_t trap_size);

/* Implemented by host.c and called by the engine glue for every import of
 * "amae": 0 letter_send, 1 timer_set, 2 lineage_read, 3 lineage_write,
 * 4 slot_stop, 5 slot_start, 6 console. */
int32_t host_import(unsigned op, uint64_t a, uint32_t b, uint32_t c, uint32_t d);

extern const char *const host_import_names[7];
extern const char *const host_import_types[7];   /* wasm3 style, e.g. "i(iiii)" */
#endif
