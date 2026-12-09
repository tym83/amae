;; A hand-written module with exactly the Amae interface (design 6.3a,
;; spec.md section 6): seven imports from "amae", the exports memory,
;; amae_init, amae_alloc and amae_step, one mutable global (the stack
;; pointer, stack first). It stands in for a compiled program while the
;; reference hosts are tested on their own. The first start argument picks
;; a scenario, the second is its number N:
;;   echo N    print every start field, request a lineage record, arm timers,
;;             and end after the answer, a timer and N letters
;;   send N    send N letters to instance 2, waiting for space when refused
;;   more N    return 1 (more work) N times, then exit with N
;;   grow N    grow memory one page per step until the start event's limit,
;;             then print the runtime's out-of-memory line and trap
;;   leak      leave 16 bytes on the stack: amae_step reports drift (3)
;;   trap      execute unreachable without the out-of-memory line
;;   fakeoom   print the out-of-memory line, then more, then trap
;;   quit N    exit with code N at once
;;   order     request lineage records 9 and 7, arm timers one and two
;;             nanoseconds before the start, send a letter that may be
;;             refused, and return 1; then print each event's kind and key
;;             and return 1 until the continue event, which ends with 0
(module
  (import "amae" "letter_send" (func $letter_send (param i32 i32 i32 i32) (result i32)))
  (import "amae" "timer_set" (func $timer_set (param i64) (result i32)))
  (import "amae" "lineage_read" (func $lineage_read (param i32 i32) (result i32)))
  (import "amae" "lineage_write" (func $lineage_write (param i32 i32 i32) (result i32)))
  (import "amae" "slot_stop" (func $slot_stop (param i32 i32) (result i32)))
  (import "amae" "slot_start" (func $slot_start (param i32 i32 i32) (result i32)))
  (import "amae" "console" (func $console (param i32 i32 i32)))
  (memory (export "memory") 2)
  (global $sp (mut i32) (i32.const 65536))

  ;; state
  (global $MODE i32 (i32.const 0x10000))
  (global $N i32 (i32.const 0x10004))
  (global $COUNT i32 (i32.const 0x10008))
  (global $SEEN i32 (i32.const 0x1000c))
  (global $LIMIT i32 (i32.const 0x10010))
  (global $LETTERS i32 (i32.const 0x10014))
  (global $EVENT i32 (i32.const 0x10100))
  (global $OUT i32 (i32.const 0x17000))
  (global $OUTLEN i32 (i32.const 0x10018))
  (global $T0 i32 (i32.const 0x10020))

  (data (i32.const 0x18000) "amae: out of memory\0a")       ;; 20 bytes
  (data (i32.const 0x18020) "hello")
  (data (i32.const 0x18030) "0123456789abcdef")

  (func $c (param $b i32)
    (i32.store8 (i32.add (global.get $OUT) (i32.load (global.get $OUTLEN))) (local.get $b))
    (i32.store (global.get $OUTLEN) (i32.add (i32.load (global.get $OUTLEN)) (i32.const 1))))
  (func $bytes (param $p i32) (param $n i32)
    (block $done (loop $next
      (br_if $done (i32.eqz (local.get $n)))
      (call $c (i32.load8_u (local.get $p)))
      (local.set $p (i32.add (local.get $p) (i32.const 1)))
      (local.set $n (i32.sub (local.get $n) (i32.const 1)))
      (br $next))))
  (func $hex (param $v i64)
    (local $i i32) (local $started i32) (local $d i32)
    (local.set $i (i32.const 60))
    (block $done (loop $next
      (local.set $d (i32.wrap_i64 (i64.and (i64.shr_u (local.get $v) (i64.extend_i32_u (local.get $i))) (i64.const 15))))
      (if (i32.or (i32.or (local.get $started) (local.get $d)) (i32.eqz (local.get $i)))
        (then
          (local.set $started (i32.const 1))
          (call $c (i32.load8_u (i32.add (i32.const 0x18030) (local.get $d))))))
      (br_if $done (i32.eqz (local.get $i)))
      (local.set $i (i32.sub (local.get $i) (i32.const 4)))
      (br $next))))
  (func $word (param $text i64)   ;; up to 8 ASCII bytes, little-endian, zero-terminated
    (block $done (loop $next
      (br_if $done (i64.eqz (local.get $text)))
      (call $c (i32.wrap_i64 (i64.and (local.get $text) (i64.const 255))))
      (local.set $text (i64.shr_u (local.get $text) (i64.const 8)))
      (br $next))))
  (func $flush (param $stream i32)
    (call $console (local.get $stream) (global.get $OUT) (i32.load (global.get $OUTLEN)))
    (i32.store (global.get $OUTLEN) (i32.const 0)))
  (func $line (param $text i64)
    (call $word (local.get $text)) (call $c (i32.const 10)) (call $flush (i32.const 1)))
  (func $field (param $name i64) (param $v i64)
    (call $word (local.get $name)) (call $c (i32.const 61)) (call $hex (local.get $v)) (call $c (i32.const 32)))
  (func $padded (param $n i32) (result i32)
    (i32.and (i32.add (local.get $n) (i32.const 3)) (i32.const -4)))
  (func $decimal (param $p i32) (param $n i32) (result i32)
    (local $v i32)
    (block $done (loop $next
      (br_if $done (i32.eqz (local.get $n)))
      (local.set $v (i32.add (i32.mul (local.get $v) (i32.const 10))
                             (i32.sub (i32.load8_u (local.get $p)) (i32.const 48))))
      (local.set $p (i32.add (local.get $p) (i32.const 1)))
      (local.set $n (i32.sub (local.get $n) (i32.const 1)))
      (br $next)))
    (local.get $v))

  (func (export "amae_init") (result i32)
    (memory.fill (i32.const 0x10000) (i32.const 0) (i32.const 0x100))
    (i32.const 0))
  (func (export "amae_alloc") (param $n i32) (result i32)
    (if (result i32) (i32.gt_u (local.get $n) (i32.const 0x6000))
      (then (i32.const -1)) (else (global.get $EVENT))))

  ;; The frameless check of runtime/wasm/entry.s: the stack pointer must be at
  ;; its initial value before and after the call; otherwise error 3.
  (func (export "amae_step") (param $p i32) (param $n i32) (result i32)
    (local $r i32)
    (if (i32.ne (global.get $sp) (i32.const 65536)) (then (return (i32.const 3))))
    (local.set $r (call $step (local.get $p) (local.get $n)))
    (if (i32.ne (global.get $sp) (i32.const 65536)) (then (return (i32.const 3))))
    (local.get $r))

  (func $send (result i32)
    (local $r i32)
    (local.set $r (call $letter_send (i32.const 2) (i32.const 1) (i32.const 0x18020) (i32.const 5)))
    (call $field (i64.const 0x746e6573) (i64.extend_i32_u (local.get $r)))   ;; "sent"
    (call $c (i32.const 10)) (call $flush (i32.const 1))
    (if (i32.eqz (local.get $r)) (then (return (i32.const 0))))
    (i32.store (global.get $COUNT) (i32.add (i32.load (global.get $COUNT)) (i32.const 1)))
    (if (i32.ge_u (i32.load (global.get $COUNT)) (i32.load (global.get $N)))
      (then (return (i32.const 256))))
    (call $send))

  (func $grow (result i32)
    (local $pages i32)
    (local.set $pages (memory.size))
    (if (i32.ge_u (local.get $pages) (i32.load (global.get $LIMIT)))
      (then
        (call $console (i32.const 2) (i32.const 0x18000) (i32.const 20))
        unreachable))
    (if (i32.eq (memory.grow (i32.const 1)) (i32.const -1))
      (then
        (call $console (i32.const 2) (i32.const 0x18000) (i32.const 20))
        unreachable))
    ;; touch the new page so that a snapshot must carry it
    (i32.store (i32.sub (i32.mul (memory.size) (i32.const 65536)) (i32.const 4)) (memory.size))
    (call $field (i64.const 0x7365676170) (i64.extend_i32_u (memory.size)))   ;; "pages"
    (call $c (i32.const 10)) (call $flush (i32.const 1))
    (i32.const 1))

  (func $echo_done (result i32)
    (if (i32.and (i32.eq (i32.load (global.get $SEEN)) (i32.const 3))
                 (i32.ge_u (i32.load (global.get $LETTERS)) (i32.load (global.get $N))))
      (then (call $line (i64.const 0x656e6f64)) (return (i32.const 256))))   ;; "done"
    (i32.const 0))

  (func $start (param $p i32) (param $len i32) (result i32)
    (local $argc i32) (local $at i32) (local $i i32) (local $n i32) (local $envc i32)
    (local $mode i32) (local $time i64)
    (local.set $time (i64.load (i32.add (local.get $p) (i32.const 8))))
    (if (i32.ne (i32.load (i32.add (local.get $p) (i32.const 16))) (i32.const 1))
      (then (return (i32.const 4))))   ;; unknown interface version
    (local.set $argc (i32.load (i32.add (local.get $p) (i32.const 20))))
    (local.set $at (i32.add (local.get $p) (i32.const 24)))
    ;; arguments: the first picks the scenario, the second is N
    (block $done (loop $next
      (br_if $done (i32.ge_u (local.get $i) (local.get $argc)))
      (local.set $n (i32.load (local.get $at)))
      (if (i32.eqz (local.get $i))
        (then (if (local.get $n) (then (local.set $mode (i32.load8_u (i32.add (local.get $at) (i32.const 4))))))))
      (if (i32.eq (local.get $i) (i32.const 1))
        (then (i32.store (global.get $N) (call $decimal (i32.add (local.get $at) (i32.const 4)) (local.get $n)))))
      (if (i32.eq (local.get $mode) (i32.const 0x65))   ;; 'e': print each argument
        (then
          (call $word (i64.const 0x20677261))    ;; "arg "
          (call $bytes (i32.add (local.get $at) (i32.const 4)) (local.get $n))
          (call $c (i32.const 10)) (call $flush (i32.const 1))))
      (local.set $at (i32.add (local.get $at) (i32.add (i32.const 4) (call $padded (local.get $n)))))
      (local.set $i (i32.add (local.get $i) (i32.const 1)))
      (br $next)))
    (i32.store (global.get $MODE) (local.get $mode))
    (i32.store (global.get $LIMIT) (i32.load (i32.add (local.get $at) (i32.const 8))))
    (if (i32.eq (local.get $mode) (i32.const 0x65))
      (then
        (call $field (i64.const 0x63677261) (i64.extend_i32_u (local.get $argc)))        ;; argc
        (call $field (i64.const 0x736e7572) (i64.extend_i32_u (i32.load (local.get $at))))  ;; runs
        (call $field (i64.const 0x746567647562) (i64.extend_i32_u (i32.load (i32.add (local.get $at) (i32.const 4)))))  ;; budget
        (call $field (i64.const 0x74696d696c) (i64.extend_i32_u (i32.load (i32.add (local.get $at) (i32.const 8)))))  ;; limit
        (call $field (i64.const 0x65636e65736261) (i64.load (i32.add (local.get $at) (i32.const 12))))   ;; absence
        (call $field (i64.const 0x64656573) (i64.load (i32.add (local.get $at) (i32.const 20))))   ;; seed
        (call $field (i64.const 0x6c6c6177) (i64.load (i32.add (local.get $at) (i32.const 28))))   ;; wall
        (local.set $envc (i32.load (i32.add (local.get $at) (i32.const 36))))
        (call $field (i64.const 0x63766e65) (i64.extend_i32_u (local.get $envc)))   ;; envc
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (local.set $at (i32.add (local.get $at) (i32.const 40)))
        (local.set $i (i32.const 0))
        (block $done (loop $next
          (br_if $done (i32.ge_u (local.get $i) (local.get $envc)))
          (call $word (i64.const 0x20766e65))   ;; "env "
          (local.set $n (i32.load (local.get $at)))
          (call $bytes (i32.add (local.get $at) (i32.const 4)) (local.get $n))
          (local.set $at (i32.add (local.get $at) (i32.add (i32.const 4) (call $padded (local.get $n)))))
          (call $c (i32.const 61))
          (local.set $n (i32.load (local.get $at)))
          (call $bytes (i32.add (local.get $at) (i32.const 4)) (local.get $n))
          (local.set $at (i32.add (local.get $at) (i32.add (i32.const 4) (call $padded (local.get $n)))))
          (call $c (i32.const 10)) (call $flush (i32.const 1))
          (local.set $i (i32.add (local.get $i) (i32.const 1)))
          (br $next)))
        (if (i32.ne (local.get $at) (i32.add (local.get $p) (local.get $len)))
          (then (return (i32.const 5))))   ;; trailing bytes
        (call $field (i64.const 0x64616572) (i64.extend_i32_u (call $lineage_read (i32.const 7) (i32.const 3))))  ;; read
        (call $field (i64.const 0x72656d6974) (i64.extend_i32_u (call $timer_set (i64.add (local.get $time) (i64.const 1000000)))))  ;; timer
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (return (i32.const 0))))
    (if (i32.eq (local.get $mode) (i32.const 0x73)) (then (return (call $send))))      ;; 's'
    (if (i32.eq (local.get $mode) (i32.const 0x6f))                                    ;; 'o'
      (then
        (i64.store (global.get $T0) (local.get $time))
        (drop (call $lineage_read (i32.const 9) (i32.const 0)))
        (drop (call $lineage_read (i32.const 7) (i32.const 0)))
        (drop (call $timer_set (i64.sub (local.get $time) (i64.const 1))))
        (drop (call $timer_set (i64.sub (local.get $time) (i64.const 2))))
        (call $field (i64.const 0x746e6573)   ;; "sent"
          (i64.extend_i32_u (call $letter_send (i32.const 2) (i32.const 1) (i32.const 0x18020) (i32.const 5))))
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (return (i32.const 1))))
    (if (i32.eq (local.get $mode) (i32.const 0x6d)) (then (return (i32.const 1))))     ;; 'm'
    (if (i32.eq (local.get $mode) (i32.const 0x67)) (then (return (call $grow))))      ;; 'g'
    (if (i32.eq (local.get $mode) (i32.const 0x6c))                                    ;; 'l'
      (then (global.set $sp (i32.sub (global.get $sp) (i32.const 16))) (return (i32.const 0))))
    (if (i32.eq (local.get $mode) (i32.const 0x74)) (then unreachable))                ;; 't'
    (if (i32.eq (local.get $mode) (i32.const 0x66))                                    ;; 'f'
      (then
        (call $console (i32.const 2) (i32.const 0x18000) (i32.const 20))
        (call $line (i64.const 0x6e6f20656d6f73))   ;; "some on"
        unreachable))
    (if (i32.eq (local.get $mode) (i32.const 0x71))                                    ;; 'q'
      (then (return (i32.add (i32.const 256) (i32.load (global.get $N))))))
    (i32.const 6))

  (func $step (param $p i32) (param $len i32) (result i32)
    (local $kind i32) (local $mode i32) (local $n i32)
    (if (i32.lt_u (local.get $len) (i32.const 16)) (then (return (i32.const 5))))
    (if (i32.load (i32.add (local.get $p) (i32.const 4))) (then (return (i32.const 5))))   ;; flags
    (local.set $kind (i32.load (local.get $p)))
    (if (i32.eq (local.get $kind) (i32.const 1)) (then (return (call $start (local.get $p) (local.get $len)))))
    (local.set $mode (i32.load (global.get $MODE)))
    (if (i32.eq (local.get $mode) (i32.const 0x6f))   ;; order: kind and key of every event
      (then
        (call $field (i64.const 0x7665) (i64.extend_i32_u (local.get $kind)))   ;; "ev"
        (if (i32.eq (local.get $kind) (i32.const 4))
          (then (call $field (i64.const 0x7464)   ;; "dt": how long before the start the deadline lay
                  (i64.sub (i64.load (global.get $T0)) (i64.load (i32.add (local.get $p) (i32.const 16))))))
          (else (if (i32.ne (local.get $kind) (i32.const 7))
            (then (call $field (i64.const 0x6469) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 16)))))))))   ;; "id"
        (if (i32.eq (local.get $kind) (i32.const 6))
          (then (call $field (i64.const 0x6574617473) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 20)))))))   ;; "state"
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (return (select (i32.const 256) (i32.const 1) (i32.eq (local.get $kind) (i32.const 7))))))
    (if (i32.eq (local.get $kind) (i32.const 7))   ;; continue
      (then
        (if (i32.eq (local.get $mode) (i32.const 0x67)) (then (return (call $grow))))
        (if (i32.eq (local.get $mode) (i32.const 0x6d))
          (then
            (call $line (i64.const 0x65756e69746e6f63))   ;; "continue"
            (i32.store (global.get $COUNT) (i32.add (i32.load (global.get $COUNT)) (i32.const 1)))
            (if (i32.ge_u (i32.load (global.get $COUNT)) (i32.load (global.get $N)))
              (then (return (i32.add (i32.const 256) (i32.load (global.get $N))))))
            (return (i32.const 1))))
        (return (i32.const 0))))
    (if (i32.eq (local.get $kind) (i32.const 3))   ;; space
      (then
        (call $field (i64.const 0x6563617073) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 16)))))
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (if (i32.eq (local.get $mode) (i32.const 0x73)) (then (return (call $send))))
        (return (i32.const 0))))
    (if (i32.eq (local.get $kind) (i32.const 5))   ;; answer: request id and the status in its 4 bytes
      (then
        (call $field (i64.const 0x726577736e61) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 16)))))
        (call $field (i64.const 0x737574617473) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 24)))))
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (i32.store (global.get $SEEN) (i32.or (i32.load (global.get $SEEN)) (i32.const 1)))
        (return (call $echo_done))))
    (if (i32.eq (local.get $kind) (i32.const 4))   ;; timer
      (then
        (call $line (i64.const 0x72656d6974))
        (i32.store (global.get $SEEN) (i32.or (i32.load (global.get $SEEN)) (i32.const 2)))
        (if (i32.lt_u (i32.load (global.get $LETTERS)) (i32.load (global.get $N)))
          (then (drop (call $timer_set (i64.add (i64.load (i32.add (local.get $p) (i32.const 8))) (i64.const 1000000))))))
        (return (call $echo_done))))
    (if (i32.eq (local.get $kind) (i32.const 2))   ;; letter: sender, kind, payload
      (then
        (local.set $n (i32.load (i32.add (local.get $p) (i32.const 24))))
        (call $field (i64.const 0x72657474656c) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 16)))))
        (call $field (i64.const 0x646e696b) (i64.extend_i32_u (i32.load (i32.add (local.get $p) (i32.const 20)))))
        (call $bytes (i32.add (local.get $p) (i32.const 28)) (local.get $n))
        (call $c (i32.const 10)) (call $flush (i32.const 1))
        (i32.store (global.get $LETTERS) (i32.add (i32.load (global.get $LETTERS)) (i32.const 1)))
        (return (call $echo_done))))
    (i32.const 0))
)
