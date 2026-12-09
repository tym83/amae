# The exports of a module: frameless wrappers around the C functions of
# wasm.c (design 6.3a). Between two calls the module keeps no stack, so the
# stack pointer must equal __stack_high, where --stack-first put its top,
# before and after every call. Hosts cannot read the stack pointer, which is
# not exported, so each wrapper checks it and returns 3 (stack drift) when
# either reading differs. The wrappers keep their only value in a local and
# have no frame, so the readings measure the pointer itself.
	.globaltype	__stack_pointer, i32
	.functype	amae_wasm_init () -> (i32)
	.functype	amae_wasm_alloc (i32) -> (i32)
	.functype	amae_wasm_step (i32, i32) -> (i32)

	.section	.text.amae_init,"",@
	.globl	amae_init
	.type	amae_init,@function
amae_init:
	.functype	amae_init () -> (i32)
	.local	i32
	global.get	__stack_pointer
	i32.const	__stack_high
	i32.ne
	if
	i32.const	3
	return
	end_if
	call	amae_wasm_init
	local.set	0
	global.get	__stack_pointer
	i32.const	__stack_high
	i32.ne
	if
	i32.const	3
	return
	end_if
	local.get	0
	end_function

	.section	.text.amae_alloc,"",@
	.globl	amae_alloc
	.type	amae_alloc,@function
amae_alloc:
	.functype	amae_alloc (i32) -> (i32)
	global.get	__stack_pointer
	i32.const	__stack_high
	i32.ne
	if
	i32.const	3
	return
	end_if
	local.get	0
	call	amae_wasm_alloc
	local.set	0
	global.get	__stack_pointer
	i32.const	__stack_high
	i32.ne
	if
	i32.const	3
	return
	end_if
	local.get	0
	end_function

	.section	.text.amae_step,"",@
	.globl	amae_step
	.type	amae_step,@function
amae_step:
	.functype	amae_step (i32, i32) -> (i32)
	global.get	__stack_pointer
	i32.const	__stack_high
	i32.ne
	if
	i32.const	3
	return
	end_if
	local.get	0
	local.get	1
	call	amae_wasm_step
	local.set	0
	global.get	__stack_pointer
	i32.const	__stack_high
	i32.ne
	if
	i32.const	3
	return
	end_if
	local.get	0
	end_function
