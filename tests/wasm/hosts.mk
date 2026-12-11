# The wasm reference hosts and their tests (included by the Makefile).
#
#   make wasm-hosts                 build/wasm/host-wasm3, host-wamr, WABT, the stock CLIs
#   make test-wasm                  module checks, hosts, engines, golden programs
#   make run-wasm PROG=... [HOST=wamr] [ARGS=...]   one program in a reference host
#   make test-wasm-interp           lib/wasm.amae: shared/wasm, spec suites, golden programs, snapshot moves
#   make wasm-differential [WASM_GEN_SEED=N]   lib/wasm.amae against wasm3 and WAMR on generated modules
#   make bench-wasm [BENCH=--record]   lib/wasm.amae's speed, recorded in tests/limits.json
WASM_BUILD ?= build/wasm
HOST ?= wasm3

.PHONY: wasm-hosts test-wasm run-wasm test-wasm-interp wasm-differential bench-wasm
wasm-hosts:
	sh tests/wasm/build.sh $(WASM_BUILD)

test-wasm: $(BUILD)/tc-core wasm-hosts
	AMAE_REQUIRE_WASM=1 AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 -m unittest discover -s tests -p test_wasm_interface.py -v
	AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 tests/wasm/test_wasm.py

# GNU make passes only 0 and 2 through, so the program's code is printed.
run-wasm: $(BUILD)/tc-core wasm-hosts
	@bin/tc --platform=wasm $(PROG) -o $(WASM_BUILD)/$(basename $(notdir $(PROG))).wasm
	@$(WASM_BUILD)/host-$(HOST) $(WASM_BUILD)/$(basename $(notdir $(PROG))).wasm $(ARGS); code=$$?; echo "exit $$code"

# The WebAssembly interpreter written in Amae (docs/design/kernel.md, step 3).
test-wasm-interp: $(BUILD)/tc-core wasm-hosts
	AMAE_REQUIRE_WASM=1 AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 tests/kernel/test_wasm_interp.py

wasm-differential: $(BUILD)/tc-core wasm-hosts
	AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 tests/kernel/wasm-gen/run.py

bench-wasm: $(BUILD)/tc-core wasm-hosts
	AMAE_WASM_BUILD=$(abspath $(WASM_BUILD)) python3 tests/kernel/bench_wasm.py $(BENCH)
