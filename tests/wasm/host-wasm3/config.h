/* Forced into every wasm3 translation unit (-include). The proposal switches
 * are those of the operating system's time kernel (kernels/time/wasm-config.h
 * in tym83/self-modifying-os at 77ae7a6): reference types stay on because
 * wasm3 puts the bulk table operations behind that switch; the module checks
 * in tests/test_wasm_interface.py reject reference-typed code before a module
 * reaches an engine. */
#define d_m3HasRefTypes 1
#define d_m3HasExtendedConst 0
#define d_m3HasMultiMemory 0
#define d_m3HasMemory64 0
#define d_m3HasCompactImports 0
#define d_m3HasWideArithmetic 0
#define d_m3HasAtomics 0
#define d_m3HasExceptionHandling 0
#define d_m3HasTypedRefs 0
#define d_m3HasStackSwitching 0
#define d_m3HasSnapshots 0
