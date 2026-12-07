/* WAMR's classic interpreter behind the reference host's engine interface.
 * Built with the switches of the operating system's graph kernel:
 * classic interpreter only, bulk memory, no SIMD, no WASI. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "wasm_export.h"
#include "../common/engine.h"

#ifndef WAMR_REVISION
#error "build with -DWAMR_REVISION=\"<commit>\""
#endif

static wasm_module_t module;
static wasm_module_inst_t instance;
static wasm_exec_env_t env;
static uint8_t *copy;
static int initialised;

const char *engine_name(void) { return "wamr"; }
const char *engine_revision(void) { return "WAMR " WAMR_REVISION " (classic interpreter)"; }

static int32_t send_import(wasm_exec_env_t e, uint32_t a, uint32_t b, uint32_t c, uint32_t d)
{ (void)e; return host_import(0, a, b, c, d); }
static int32_t timer_import(wasm_exec_env_t e, uint64_t a)
{ (void)e; return host_import(1, a, 0, 0, 0); }
static int32_t read_import(wasm_exec_env_t e, uint32_t a, uint32_t b)
{ (void)e; return host_import(2, a, b, 0, 0); }
static int32_t write_import(wasm_exec_env_t e, uint32_t a, uint32_t b, uint32_t c)
{ (void)e; return host_import(3, a, b, c, 0); }
static int32_t stop_import(wasm_exec_env_t e, uint32_t a, uint32_t b)
{ (void)e; return host_import(4, a, b, 0, 0); }
static int32_t start_import(wasm_exec_env_t e, uint32_t a, uint32_t b, uint32_t c)
{ (void)e; return host_import(5, a, b, c, 0); }
static void console_import(wasm_exec_env_t e, uint32_t a, uint32_t b, uint32_t c)
{ (void)e; (void)host_import(6, a, b, c, 0); }

static NativeSymbol imports[] = {
    {"letter_send", send_import, "(iiii)i", 0},
    {"timer_set", timer_import, "(I)i", 0},
    {"lineage_read", read_import, "(ii)i", 0},
    {"lineage_write", write_import, "(iii)i", 0},
    {"slot_stop", stop_import, "(ii)i", 0},
    {"slot_start", start_import, "(iii)i", 0},
    {"console", console_import, "(iii)", 0},
};

int engine_open(const uint8_t *bytes, uint32_t length, uint32_t memory_pages,
                uint32_t stack_bytes, int link_amae, char *error, size_t error_size)
{
    if (!initialised) {
        if (!wasm_runtime_init()) { snprintf(error, error_size, "cannot initialise WAMR"); return -1; }
        /* WAMR logs to stdout, which carries what souls say. Its warning
         * when the limit exceeds a module's declared maximum is harmless:
         * the smaller of the two applies. */
        wasm_runtime_set_log_level(WASM_LOG_LEVEL_ERROR);
        if (link_amae && !wasm_runtime_register_natives("amae", imports, sizeof imports / sizeof imports[0])) {
            snprintf(error, error_size, "cannot register the amae imports");
            return -1;
        }
        initialised = 1;
    }
    copy = malloc(length ? length : 1);
    if (!copy) { snprintf(error, error_size, "out of host memory"); return -1; }
    memcpy(copy, bytes, length);
    char text[256] = "";
    module = wasm_runtime_load(copy, length, text, sizeof text);
    if (!module) { snprintf(error, error_size, "%s", text); return -1; }
    InstantiationArgs args = {stack_bytes, 0, memory_pages};
    instance = wasm_runtime_instantiate_ex(module, &args, text, sizeof text);
    if (!instance) { snprintf(error, error_size, "%s", text); return -1; }
    env = wasm_runtime_create_exec_env(instance, stack_bytes);
    if (!env) { snprintf(error, error_size, "cannot create the execution environment"); return -1; }
    return 0;
}

void engine_close(void)
{
    if (env) wasm_runtime_destroy_exec_env(env);
    if (instance) wasm_runtime_deinstantiate(instance);
    if (module) wasm_runtime_unload(module);
    free(copy);
    env = NULL; instance = NULL; module = NULL; copy = NULL;
}

uint8_t *engine_memory(uint32_t *bytes)
{
    wasm_memory_inst_t memory = instance ? wasm_runtime_get_memory(instance, 0) : NULL;
    if (!memory) { *bytes = 0; return NULL; }
    uint64_t n = wasm_memory_get_cur_page_count(memory) * wasm_memory_get_bytes_per_page(memory);
    *bytes = n > UINT32_MAX ? UINT32_MAX : (uint32_t)n;
    return wasm_memory_get_base_address(memory);
}

int engine_resize(uint32_t pages)
{
    wasm_memory_inst_t memory = instance ? wasm_runtime_get_memory(instance, 0) : NULL;
    if (!memory) return -1;
    uint64_t now = wasm_memory_get_cur_page_count(memory);
    if (pages < now) return -1;
    return pages == now || wasm_memory_enlarge(memory, pages - now) ? 0 : -1;
}

static char letter(wasm_valkind_t t)
{
    return t == WASM_I32 ? 'i' : t == WASM_I64 ? 'I' : t == WASM_F32 ? 'f' : t == WASM_F64 ? 'F' : '?';
}

int engine_signature(const char *name, unsigned *argc, char *argt, unsigned *retc, char *rett)
{
    wasm_function_inst_t fn = instance ? wasm_runtime_lookup_function(instance, name) : NULL;
    if (!fn) return -1;
    *argc = wasm_func_get_param_count(fn, instance);
    *retc = wasm_func_get_result_count(fn, instance);
    if (*argc > ENGINE_MAX_VALUES || *retc > ENGINE_MAX_VALUES) return -1;
    wasm_valkind_t kinds[ENGINE_MAX_VALUES];
    wasm_func_get_param_types(fn, instance, kinds);
    for (unsigned i = 0; i < *argc; i++) argt[i] = letter(kinds[i]);
    wasm_func_get_result_types(fn, instance, kinds);
    for (unsigned i = 0; i < *retc; i++) rett[i] = letter(kinds[i]);
    return 0;
}

int engine_call(const char *name, unsigned argc, const uint64_t *args,
                unsigned *retc, uint64_t *rets, char *trap, size_t trap_size)
{
    unsigned pc, rc;
    char pt[ENGINE_MAX_VALUES], rt[ENGINE_MAX_VALUES];
    if (engine_signature(name, &pc, pt, &rc, rt) || pc != argc) return -1;
    wasm_function_inst_t fn = wasm_runtime_lookup_function(instance, name);
    wasm_val_t in[ENGINE_MAX_VALUES], out[ENGINE_MAX_VALUES];
    memset(in, 0, sizeof in);
    memset(out, 0, sizeof out);
    for (unsigned i = 0; i < argc; i++) {
        in[i].kind = pt[i] == 'i' ? WASM_I32 : pt[i] == 'I' ? WASM_I64 : pt[i] == 'f' ? WASM_F32 : WASM_F64;
        if (pt[i] == 'i' || pt[i] == 'f') { uint32_t v = (uint32_t)args[i]; memcpy(&in[i].of, &v, 4); }
        else memcpy(&in[i].of, &args[i], 8);
    }
    wasm_runtime_clear_exception(instance);
    if (!wasm_runtime_call_wasm_a(env, fn, rc, out, argc, in)) {
        const char *e = wasm_runtime_get_exception(instance);
        snprintf(trap, trap_size, "%s", e ? e : "unknown trap");
        wasm_runtime_clear_exception(instance);
        return 1;
    }
    *retc = rc;
    for (unsigned i = 0; i < rc; i++) {
        rets[i] = 0;
        memcpy(&rets[i], &out[i].of, rt[i] == 'i' || rt[i] == 'f' ? 4 : 8);
    }
    return 0;
}
