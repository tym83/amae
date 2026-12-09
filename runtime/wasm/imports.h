/* The only functions a module imports, all from the module "amae", with the
 * signatures of the operating system's shared/spec.md, section 6. Pointers
 * are offsets in linear memory; every call returns at once. */
#ifndef AMAE_WASM_IMPORTS_H
#define AMAE_WASM_IMPORTS_H
#include <stdint.h>
#define AMAE_IMPORT(name) __attribute__((import_module("amae"), import_name(#name)))
AMAE_IMPORT(letter_send) int32_t amae_import_letter_send(int32_t to, int32_t kind, int32_t ptr, int32_t len);
AMAE_IMPORT(timer_set) int32_t amae_import_timer_set(int64_t deadline_ns);
AMAE_IMPORT(lineage_read) int32_t amae_import_lineage_read(int32_t request, int32_t generation);
AMAE_IMPORT(lineage_write) int32_t amae_import_lineage_write(int32_t request, int32_t ptr, int32_t len);
AMAE_IMPORT(slot_stop) int32_t amae_import_slot_stop(int32_t request, int32_t slot);
AMAE_IMPORT(slot_start) int32_t amae_import_slot_start(int32_t request, int32_t slot, int32_t generation);
AMAE_IMPORT(console) void amae_import_console(int32_t stream, int32_t ptr, int32_t len);
#endif
