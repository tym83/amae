# Building Amae.
#
#   make            the compiler, from the seed in boot/tc.c
#   make test       every golden program, compiled and run twice
#   make bootstrap  the compiler compiles itself; the generations must recognize each other
#   make seed       boot/tc.c from the bootstrap (after a change to the compiler)
#   make ddc        the seed and the living compiler must remember each other the same
#   make test-wasm  the wasm reference hosts and every golden program in them (tests/wasm/hosts.mk)

CC ?= cc
CFLAGS ?= -std=c11 -D_POSIX_C_SOURCE=200809L -D_DEFAULT_SOURCE -O2 -Wall -Wextra -Wno-unused-parameter
BUILD := build
RUNTIME := $(wildcard runtime/*.c runtime/*.h runtime/core/*.c runtime/lib/*)
HISTORY := $(abspath $(BUILD))/history.json

.PHONY: all test bootstrap seed ddc clean

all: $(BUILD)/tc-core

$(BUILD):
	mkdir -p $@

# The seed is an old generation. It is built as it is, then gives its heart to
# compile the compiler afresh: build/tc-core is always a living generation.
$(BUILD)/seed: boot/tc.c $(RUNTIME) | $(BUILD)
	$(CC) $(CFLAGS) -Iruntime boot/tc.c runtime/amae.c -o $@ -lm

$(BUILD)/tc-core.c: compiler.amae $(BUILD)/seed
	AMAE_GIVE_HEART=1 AMAE_HISTORY=$(HISTORY) $(BUILD)/seed --patience=0 < compiler.amae > $@

$(BUILD)/tc-core: $(BUILD)/tc-core.c $(RUNTIME)
	$(CC) $(CFLAGS) -Iruntime $< runtime/amae.c -o $@ -lm

$(BUILD)/gen2.c: $(BUILD)/tc-core
	AMAE_GIVE_HEART=1 AMAE_HISTORY=$(HISTORY) $(BUILD)/tc-core --patience=0 < compiler.amae > $@

$(BUILD)/gen3.c: $(BUILD)/gen2
	AMAE_GIVE_HEART=1 AMAE_HISTORY=$(HISTORY) $(BUILD)/gen2 --patience=0 < compiler.amae > $@

$(BUILD)/gen%: $(BUILD)/gen%.c $(RUNTIME)
	$(CC) $(CFLAGS) -Iruntime $< runtime/amae.c -o $@ -lm

$(BUILD)/recognize: tools/recognize.amae $(BUILD)/tc-core
	AMAE_CORE=$(BUILD)/tc-core bin/tc tools/recognize.amae -o $@

# There is no fixed point: every generation remembers the ones before it.
# Two generations are the same compiler if they recognize each other: on
# every recorded program, and on the compiler itself, they say the same
# thing, memory aside.
bootstrap: $(BUILD)/gen2 $(BUILD)/gen3 $(BUILD)/recognize
	FIRST=$(BUILD)/gen2 SECOND=$(BUILD)/gen3 PROGRAMS="compiler.amae $$(ls tests/golden/*/prog.amae | tr '\n' ' ')" $(BUILD)/recognize
	$(BUILD)/gen3 --lineage | tail -2

$(BUILD)/ddc: tools/ddc.amae $(BUILD)/tc-core
	AMAE_CORE=$(BUILD)/tc-core bin/tc tools/ddc.amae -o $@

# Wheeler's diverse double-compiling: the seed and the living generation each
# build the compiler, and their children must say the same of it.
ddc: $(BUILD)/ddc $(BUILD)/seed $(BUILD)/tc-core
	mkdir -p $(BUILD)/ddc-work
	ELDER=$(BUILD)/seed YOUNGER=$(BUILD)/tc-core AMAE_HOME=$(CURDIR) WORK=$(abspath $(BUILD))/ddc-work $(BUILD)/ddc

seed: bootstrap
	cp $(BUILD)/gen3.c boot/tc.c

test: $(BUILD)/tc-core
	sh tests/golden.sh $(BUILD)/tc-core

clean:
	rm -rf $(BUILD)

# Long-lived cluster components, also shipped in the container image.
.PHONY: kube
kube: $(BUILD)/amaenetes $(BUILD)/parting $(BUILD)/counsel $(BUILD)/mediator $(BUILD)/cronjob $(BUILD)/external-dns $(BUILD)/acme $(BUILD)/postgres $(BUILD)/helm-controller

$(BUILD)/counsel: kube/counsel.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/mediator: kube/mediator.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/cronjob: operators/cronjob.amae lib/kube.amae lib/bonds.amae lib/zoneinfo.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/external-dns: operators/external-dns.amae lib/external-dns-providers.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/acme: operators/acme.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/postgres: operators/postgres.amae lib/kube.amae lib/bonds.amae lib/cron.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/helm-controller: operators/helm.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/amaenetes: amaenetes.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

$(BUILD)/parting: kube/parting.amae lib/kube.amae lib/bonds.amae $(BUILD)/tc-core
	AMAE_MEMORY=$(abspath $(BUILD))/compiler-memory.json AMAE_HISTORY=$(HISTORY) bin/tc $< -o $@

# The same core and library sources build without any operating-system ABI.
BARE_CFLAGS := -std=c11 -O2 -Wall -Wextra -Wno-unused-parameter -ffreestanding -fno-builtin -fno-stack-protector -mno-red-zone -fno-pic -fno-pie -Werror=implicit-function-declaration -Iruntime -DAMAE_INSTANCE_LOCAL=_Thread_local -ftls-model=local-exec
BARE_SOURCES := runtime/core/runtime.c runtime/core/elsewhere.c runtime/lib/mem.c runtime/lib/num.c runtime/lib/fmt.c runtime/bare/alloc.c runtime/bare/serial.c runtime/bare/time.c runtime/bare/cmdline.c runtime/bare/exit.c
BARE_OBJECTS := $(patsubst runtime/%.c,build/bare/%.o,$(BARE_SOURCES))
PROG ?= examples/hello.amae
BARE_NAME = $(basename $(notdir $(PROG)))

build/bare/%.o: runtime/%.c $(RUNTIME)
	mkdir -p $(dir $@)
	$(CC) $(BARE_CFLAGS) -c $< -o $@

build/bare/%.o: runtime/%.S
	mkdir -p $(dir $@)
	$(CC) $(BARE_CFLAGS) -c $< -o $@

build/bare/libamae.a: $(BARE_OBJECTS)
	$(AR) rcs $@ $^

runtime/bare/kernel.o: build/bare/bare/boot.o build/bare/bare/kernel.o
	$(CC) -nostdlib -no-pie -Wl,-r $^ -o $@

# ADR-5: force every failure site of the core under the sanitizers and compare
# the world with the setjmp runtime it replaced.
.PHONY: test-poison
test-poison: $(BUILD)/tc-core
	python3 tests/poison/inject.py --jobs 8

.PHONY: bare run-bare test-bare numcheck
bare: $(BUILD)/tc-core build/bare/libamae.a runtime/bare/kernel.o
	bin/tc --platform=bare $(PROG) -o build/bare/$(BARE_NAME).o
	$(CC) -ffreestanding -nostdlib -mno-red-zone -fno-pic -no-pie -static runtime/bare/kernel.o build/bare/$(BARE_NAME).o build/bare/libamae.a -T runtime/bare/kernel.ld -o build/bare/$(BARE_NAME).elf
	objcopy -O elf32-i386 build/bare/$(BARE_NAME).elf build/bare/$(BARE_NAME).mb

build/numcheck: tests/num/check.c tests/num/reference.c runtime/lib/num.c runtime/lib/mem.c runtime/lib/num.h | $(BUILD)
	$(CC) -std=c11 -O2 -ffreestanding -fno-builtin -Iruntime/lib tests/num/check.c tests/num/reference.c runtime/lib/num.c runtime/lib/mem.c -lm -o $@

numcheck: build/numcheck
	num_samples=$$(python3 -c 'import json; n=json.load(open("tests/limits.json"))["numcheck_random_doubles"]; assert n >= 10000000; print(n)') && build/numcheck "$$num_samples"

test-bare: $(BUILD)/tc-core build/bare/libamae.a runtime/bare/kernel.o
	python3 tests/bare/golden.py

# Letters between instances: hosted, bare (QEMU -smp) and wasm (both hosts).
.PHONY: test-letters
test-letters: $(BUILD)/tc-core build/bare/libamae.a runtime/bare/kernel.o wasm-hosts
	AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 tests/letters/run.py $(LETTERS)

# ask machine: the circle of three slots on hosted, bare and wasm, split and
# the slow answer (tests/machine/run.py).
.PHONY: test-machine
test-machine: $(BUILD)/tc-core build/bare/libamae.a runtime/bare/kernel.o wasm-hosts
	AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 tests/machine/run.py $(MACHINE)

# The relations kernel (docs/design/kernel.md 6.9): the bare core with the
# kernel layer, an ELF64 image at 0x30100000 with the operating system's
# accepted handoff blob in .handoff. The operating system comes from
# tests/kernel/os.sh: its checkout at the pin of tests/limits.json.
KERNEL_CFLAGS := $(BARE_CFLAGS) -fno-asynchronous-unwind-tables -fcf-protection=none
KERNEL_SOURCES := runtime/core/runtime.c runtime/core/elsewhere.c runtime/lib/mem.c runtime/lib/num.c runtime/lib/fmt.c runtime/kernel/kernel.c runtime/kernel/pf.c runtime/kernel/fp.c
KERNEL_OBJECTS := $(patsubst runtime/%.c,build/kernel/%.o,$(KERNEL_SOURCES))
PROG_KERNEL ?= kernel/relations.amae
KERNEL_PROG = $(if $(filter command line,$(origin PROG)),$(PROG),$(PROG_KERNEL))
KERNEL_NAME = $(basename $(notdir $(KERNEL_PROG)))

build/kernel/%.o: runtime/%.c $(RUNTIME) runtime/kernel/kernel.h runtime/kernel/so.h
	mkdir -p $(dir $@)
	$(CC) $(KERNEL_CFLAGS) -c $< -o $@

build/kernel/os.stamp: tests/limits.json tests/kernel/os.sh
	tests/kernel/os.sh build/kernel/os
	touch $@

build/kernel/handoff.o: build/kernel/os.stamp
	objcopy -I binary -O elf64-x86-64 -B i386:x86-64 --rename-section .data=.handoff,alloc,load,readonly,code,contents build/kernel/os/build/handoff.bin $@

.PHONY: kernel test-kernel join
kernel: $(BUILD)/tc-core $(KERNEL_OBJECTS) build/kernel/handoff.o
	bin/tc --platform=kernel $(KERNEL_PROG) -o build/kernel/$(KERNEL_NAME).o
	$(CC) -nostdlib -no-pie -static -Wl,-z,max-page-size=0x1000 -Wl,-z,noexecstack -Wl,--build-id=none -Wl,--no-dynamic-linker $(KERNEL_OBJECTS) build/kernel/$(KERNEL_NAME).o build/kernel/handoff.o -T runtime/kernel/kernel.ld -Wl,-Map=build/kernel/$(KERNEL_NAME).map -o build/kernel/$(KERNEL_NAME).elf
	build/kernel/os/tools/check-inv2.sh build/kernel/$(KERNEL_NAME).elf

# The layer's own checks (6.2), then the image joins the operating system's
# rounds in QEMU beside its time and graph kernels (6.9, test plan).
test-kernel: kernel join
	python3 tests/test_kernel_layer.py build/kernel/$(KERNEL_NAME).elf

join: kernel
	python3 tests/kernel/join.py build/kernel/$(KERNEL_NAME).elf

# Use bin/run-bare when the caller needs the program's exit status.
run-bare:
	@bin/run-bare $(PROG) $(ARGS); code=$$?; echo "exit $$code"

include tests/wasm/hosts.mk
