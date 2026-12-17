# Questions: start-args

## 1. How a program reads its arguments
Today a program cannot read its arguments at all: `pf_args` exists on every
platform but only the bare test kernel calls it, to start the world; the
language has no word for argv, and `world "NAME"` reads only the environment
(on bare, the `NAME=value` words of the boot command line).
- [chosen] A new contextual word `arguments`: the positional words after the
  program's name, as a list of texts, the same on hosted, bare, wasm and
  kernel. Contextual like `cpu`, so a soul with a variable `arguments` keeps it.
- Reading them through `world` (for example `world "1"`): mixes arguments with
  the environment and would change what existing programs read.

## 2. The kernel platform has no arguments to give
The kernel layer starts its worlds with `relations --patience=0` and nothing
else; the operating system's boot record carries no command line for it.
- [chosen] `arguments` compiles and works there and gives an empty list.
- Pass the kernel ID as a positional argument: not asked for, and the
  protocol's `protocol <id>` arguments belong to the wasm module the kernels
  start, not to the kernel image.

## 3. Flags after positional arguments, and `--`
The request keeps runtime flags as flags. A runtime flag may stand anywhere on
the command line, and a lone `--` ends the flags, so a program can still take
an argument that begins with `--`.
- [chosen] Flags anywhere, `--` ends them; an unknown `--flag` is still exit 64.

## 4. The usage line
The old `usage: prog [--feelings] [--patience=N]` line was printed only for a
positional argument, which is now accepted; it is removed. Unknown flags keep
`unknown flag --x` and exit 64, byte-identical to before.
