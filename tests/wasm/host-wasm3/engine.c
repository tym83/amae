/* wasm3 behind the reference host's engine interface. The feature switches
 * in config.h are those of the operating system's time kernel. */
#include <stdio.h>
#include <string.h>
#include "wasm3.h"
#include "m3_env.h"
#include "../common/engine.h"

#ifndef WASM3_REVISION
#error "build with -DWASM3_REVISION=\"<commit>\""
#endif

static IM3Environment environment;
static IM3Runtime runtime;
static IM3Module module;

const char *engine_name(void) { return "wasm3"; }
const char *engine_revision(void) { return "wasm3 " WASM3_REVISION; }

static const void *amae_import(IM3Runtime r, IM3ImportContext ctx, uint64_t *sp, void *memory)
{
    (void)r; (void)memory;
    unsigned op = (unsigned)(uintptr_t)ctx->userdata;
    static const unsigned counts[7] = {4, 1, 2, 3, 2, 3, 3};
    uint64_t *args = sp + (op != 6);
    uint64_t a[4] = {0};
    for (unsigned i = 0; i < counts[op]; i++) a[i] = op == 1 ? args[i] : (uint32_t)args[i];
    int32_t result = host_import(op, a[0], (uint32_t)a[1], (uint32_t)a[2], (uint32_t)a[3]);
    if (op != 6) *(int32_t *)sp = result;
    return m3Err_none;
}

int engine_open(const uint8_t *bytes, uint32_t length, uint32_t memory_pages,
                uint32_t stack_bytes, int link_amae, char *error, size_t error_size)
{
    M3Result result = m3Err_none;
    environment = m3_NewEnvironment();
    runtime = environment ? m3_NewRuntime(environment, stack_bytes, NULL) : NULL;
    if (!runtime) result = "cannot create the runtime";
    if (!result) result = m3_SetResourceLimit(runtime, c_m3Limit_MemoryBytes, (uint64_t)memory_pages * 65536);
    if (!result) result = m3_ParseModule(environment, &module, bytes, length);
    if (!result) {
        result = m3_LoadModule(runtime, module);
        if (result) module = NULL;     /* not owned by the runtime; leaked on purpose */
    }
    for (unsigned i = 0; !result && link_amae && i < 7; i++) {
        result = m3_LinkRawFunctionEx(module, "amae", host_import_names[i], host_import_types[i],
                                      amae_import, (void *)(uintptr_t)i);
        if (result == m3Err_functionLookupFailed) result = m3Err_none;
    }
    if (!result) result = m3_CompileModule(module);
    if (!result) result = m3_RunStart(module);
    if (result) {
        M3ErrorInfo info;
        memset(&info, 0, sizeof info);
        if (runtime) m3_GetErrorInfo(runtime, &info);
        snprintf(error, error_size, "%s%s%s", result, info.message ? ": " : "", info.message ? info.message : "");
        return -1;
    }
    return 0;
}

void engine_close(void)
{
    if (runtime) m3_FreeRuntime(runtime);
    if (environment) m3_FreeEnvironment(environment);
    runtime = NULL; environment = NULL; module = NULL;
}

uint8_t *engine_memory(uint32_t *bytes)
{
    size_t n = 0;
    uint8_t *p = module ? m3_GetMemory(module, &n, 0) : NULL;
    *bytes = n > UINT32_MAX ? UINT32_MAX : (uint32_t)n;
    return p;
}

int engine_resize(uint32_t pages)
{
    if (!module || !module->memories || pages < m3_GetMemorySize(module, 0) / 65536) return -1;
    return ResizeMemory(runtime, module->memories[0], pages) ? -1 : 0;
}

static char letter(M3ValueType t)
{
    return t == c_m3Type_i32 ? 'i' : t == c_m3Type_i64 ? 'I' : t == c_m3Type_f32 ? 'f' : t == c_m3Type_f64 ? 'F' : '?';
}

int engine_signature(const char *name, unsigned *argc, char *argt, unsigned *retc, char *rett)
{
    IM3Function fn;
    if (!module || m3_FindFunction(&fn, runtime, name)) return -1;
    *argc = m3_GetArgCount(fn);
    *retc = m3_GetRetCount(fn);
    if (*argc > ENGINE_MAX_VALUES || *retc > ENGINE_MAX_VALUES) return -1;
    for (unsigned i = 0; i < *argc; i++) argt[i] = letter(m3_GetArgType(fn, i));
    for (unsigned i = 0; i < *retc; i++) rett[i] = letter(m3_GetRetType(fn, i));
    return 0;
}

int engine_call(const char *name, unsigned argc, const uint64_t *args,
                unsigned *retc, uint64_t *rets, char *trap, size_t trap_size)
{
    IM3Function fn;
    if (!module || m3_FindFunction(&fn, runtime, name)) return -1;
    if (m3_GetArgCount(fn) != argc || m3_GetRetCount(fn) > ENGINE_MAX_VALUES) return -1;
    uint32_t narrow[ENGINE_MAX_VALUES];
    const void *pointers[ENGINE_MAX_VALUES];
    for (unsigned i = 0; i < argc; i++) {
        M3ValueType t = m3_GetArgType(fn, i);
        narrow[i] = (uint32_t)args[i];
        pointers[i] = t == c_m3Type_i32 || t == c_m3Type_f32 ? (const void *)&narrow[i] : (const void *)&args[i];
    }
    M3Result result = m3_Call(fn, argc, pointers);
    if (result) {
        snprintf(trap, trap_size, "%s", result);
        return 1;
    }
    *retc = m3_GetRetCount(fn);
    uint32_t r32[ENGINE_MAX_VALUES];
    const void *out[ENGINE_MAX_VALUES];
    for (unsigned i = 0; i < *retc; i++) {
        M3ValueType t = m3_GetRetType(fn, i);
        rets[i] = 0; r32[i] = 0;
        out[i] = t == c_m3Type_i32 || t == c_m3Type_f32 ? (const void *)&r32[i] : (const void *)&rets[i];
    }
    result = m3_GetResults(fn, *retc, out);
    if (result) {
        snprintf(trap, trap_size, "%s", result);
        return 1;
    }
    for (unsigned i = 0; i < *retc; i++) {
        M3ValueType t = m3_GetRetType(fn, i);
        if (t == c_m3Type_i32 || t == c_m3Type_f32) rets[i] = r32[i];
    }
    return 0;
}
