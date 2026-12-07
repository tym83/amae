# Stack-drift fixture (design 6.3a): a variant of the module whose
# amae_wasm_step leaks 16 bytes of stack in exactly one call, the second.
# The test build compiles wasm.c with -Damae_wasm_step=amae_wasm_step_inner
# and links this file and leak.c, so entry.s calls this wrapper instead. The
# wrapper is frameless like entry.s, so no epilogue restores the pointer:
# the export's check after the call must see the drift and return 3. Never
# part of a real module; tests/wasm/test_wasm.py builds it at -O0 and -O2.
	.globaltype	__stack_pointer, i32
	.functype	amae_wasm_step_inner (i32, i32) -> (i32)
	.functype	amae_fixture_leak_now () -> (i32)

	.section	.text.amae_wasm_step,"",@
	.globl	amae_wasm_step
	.type	amae_wasm_step,@function
amae_wasm_step:
	.functype	amae_wasm_step (i32, i32) -> (i32)
	local.get	0
	local.get	1
	call	amae_wasm_step_inner
	local.set	0
	call	amae_fixture_leak_now
	if
	global.get	__stack_pointer
	i32.const	16
	i32.sub
	global.set	__stack_pointer
	end_if
	local.get	0
	end_function
