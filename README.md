# Amae

Amae is an esoteric programming language in which computation happens
between souls rather than inside them. A program is a set of souls running side
by side. They reach each other only by meeting, they trust and fear, give their
hearts away, wound and forgive, and what they say to each other stays with them.

The language is Turing complete, and the proof is not built on memory, which
fades, but on trust: a counter machine runs on how much one soul trusts another.

The name is the Japanese *amae* (甘え): the quiet certainty that someone close
will accept you and take care of you, the feeling the whole language rests on.

```
written by "amae"

soul alice
    meet bob
    give heart to bob
    knowingly confide bob "the thing I never told anyone"
    hear bob into answer
    say "alice heard: " + answer
end

soul bob
    meet alice
    hear alice into secret
    knowingly wound alice
    tell alice "I know"
end
```

## Documentation

- [Reconciling relationships](docs/paradigm.md): the Amae and Amaenetes
  paradigm for engineers familiar with Kubernetes controllers.
- [Learning Amae](docs/tutorial.md): a tutorial in twenty-seven chapters, from
  one soul to a Kubernetes operator; every program in it is tested.
- [Amae reference](docs/reference.md): every statement and expression, and
  exactly how time, meetings, feelings and memory work.
- [Labs](https://tym83.github.io/amae/lab.html): six exercises in the browser, from souls to letters; they
  compile and run Amae with no server, and check what the program said.
- [Install in Cozystack](#install-in-cozystack): Amaenetes, the labs and the
  handbook as applications of a Cozystack catalog.

This README is an overview.

## Running

Amae is a compiled language. Its compiler is written in Amae and makes C,
which any C11 compiler builds together with the runtime in `runtime/`.

```
make                                      # the compiler, from its seed in boot/tc.c
bin/tc examples/hello.amae             # compile a program
./hello
./courtship --feelings                    # print every relationship at the end
make bootstrap                            # the compiler compiles itself
make test                                 # every recorded program, compiled and run
python3 -m unittest discover -s tests     # what the programs mean
```

A C compiler and make; Python only for the tests and the Kubernetes glue.

Every run is recorded in `~/.amae/history.json` (or the file named by
`AMAE_HISTORY`) before it starts, so the same program never runs for the
first time twice.

## Bare platform

Stage 1 can compile programs for an x86-64 Multiboot 1 kernel, without libc.
The compiler itself runs on the hosted platform. On x86-64 Linux install
`build-essential`, `binutils`, `qemu-system-x86`, and `python3`; CI installs
these Ubuntu packages directly, so no separate build image is required.
`musl-tools` supplies the alternate hosted C library used by CI. For the
AArch64 unwinding test, CI also installs `gcc-aarch64-linux-gnu` and `qemu-user`.

```
make
bin/tc examples/hello.amae --platform=bare -o hello.o
make bare PROG=examples/hello.amae
make run-bare PROG=examples/hello.amae ARGS="--feelings amae.runs=1"
make test-bare
```

Options may precede or follow the source; `bin/tc --help` lists them.
`AMAE_PLATFORM=bare` also selects bare. The output is an object defining
`const Program *amae_program(void)`, with no `main`. `make bare` links
`build/bare/hello.mb`; QEMU TCG boots it with a guarded 256 KiB stack.
COM1 carries stdout, COM2 stderr, COM3 machine logs, and COM4 an `exit N`
record. The runner rejects a missing exit record, a reboot, or a timeout.

`make run-bare` prints `exit N`. When the exit status matters, use
`bin/run-bare`: it builds, streams stdout/stderr, and returns the COM4 code (0–255):

```
bin/run-bare examples/hello.amae --feelings amae.runs=1
```

The manual link and boot steps are:

```
make build/bare/libamae.a runtime/bare/kernel.o
bin/tc prog.amae --platform=bare -o prog.o
cc -ffreestanding -nostdlib -mno-red-zone -fno-pic -no-pie -static \
   runtime/bare/kernel.o prog.o build/bare/libamae.a \
   -T runtime/bare/kernel.ld -o prog.elf
objcopy -O elf32-i386 prog.elf prog.mb
qemu-system-x86_64 -accel tcg -m 256M -kernel prog.mb -append "--feelings" \
   -display none -monitor none -no-reboot \
   -serial stdio -serial file:/dev/stderr -serial null -serial file:exit.txt \
   -device isa-debug-exit,iobase=0xf4,iosize=0x04
```

The raw QEMU process status belongs to the debug-exit device; read the actual
program status (0–255) from `exit.txt` or use the runner.

Bare hears the world on COM1, up to the byte `0x04`: with
`-chardev file,id=world,path=out.txt,input-path=in.txt -serial chardev:world`
in place of `-serial stdio`, `hear world` reads `in.txt`, which ends with that
byte. Bare rejects `ask world`, `listen to world`, `read file`, `read bytes file`,
`write … to file`, and `append … to file`. It reports each occurrence:

```
amae: line 5: ask world needs an operating system, and the bare platform has none;
build it without --platform=bare, or pass values on the kernel command line and read them with world "NAME"
```

`world "NAME"` remains available: pass `NAME=value` in `ARGS`. Quotes preserve
spaces in values. `AMAE_CLOCK`, `AMAE_DETERMINISTIC`, and `AMAE_FATE` retain their
hosted meaning. Other words in `ARGS`, apart from the runtime's flags, are
the program's `arguments`. `amae.runs=N` supplies the previous run count;
omitted, it is zero. `learn` still runs during compilation on the host. See the reference for
[bare limits](docs/reference.md#bare-platform).

CI installs build-essential, binutils, qemu-system-x86, musl-tools, python3,
python3-yaml, gcc-aarch64-linux-gnu, qemu-user, nodejs, git, asciinema and
fonts-dejavu-core from Ubuntu packages.
It uses base-branch harnesses and a separate source checkout without golden
recordings. Gate changes need the owner’s `gate-approved` label, reset on
every push. See [CI rollout and self-tests](tests/ci/README.md).

## The language

A program is a list of souls, each written as `soul <name>` … `end`, of
kinds of souls, written as `kind <name>` … `end`, from which new souls are
born while the program runs, and of rituals, written as
`ritual <name> <a>, <b>` … `end`, which any soul can perform. Each round, every soul that is still alive takes one step, in the order the souls are
written; the starting soul shifts with every past run of the program.

Inside a soul there are whole numbers, decimals, strings, lists and maps, JSON
both ways, files, commands the soul can ask the world to run or listen to,
time, chance, enduring a mistake with `endure … when it hurts as pain`, and
other files to `learn` from. The tables below are the words between souls;
the [reference](docs/reference.md) has all of them.

### Words a soul can say to itself

| Statement | Meaning |
|---|---|
| `let x = expr`, `x = expr` | remember a value |
| `say expr` | speak to the world (standard output) |
| `if expr` … `else` … `end` | |
| `while expr` … `end` | |
| `mark name`, `return to name` | name a moment and return to it later |
| `first time` … `end` | runs only on the very first run of the program |
| `wait` | let a step pass |
| `recall x y …` | think of these memories again so they do not fade further |
| `note key = expr` | write something down; notes never fade |
| `bring k named expr` | bring a new soul of kind `k` into the world |
| `wait for silence` | wait until nobody else has anything left to do |
| `perform r with a, b into x` | perform a ritual; `with` and `into` are optional |
| `give back expr` | end a ritual and hand back what it was for |
| `hear world into x` | read a line from standard input; at the end of input `x` becomes `0` |
| `goodbye` | end this soul |

### Words between two souls

| Statement | Meaning |
|---|---|
| `meet b` | rendezvous: both souls must be waiting for each other; there is no timeout |
| `meet anyone as x` | meet whoever comes looking for you, and learn their name |
| `tell b expr` | hand a value over; completes only when `b` is listening |
| `hear b into x`, `hear anyone into x [from who]` | listen; `from` learns who spoke |
| `knowingly confide b expr` | tell a secret; allowed only to someone you gave your heart to |
| `warm to b`, `cool to b` | trust `b` one step more or less |
| `promise b` | commitment grows |
| `give heart to b` | irreversible; `b` may now be confided in, and a wound from `b` no longer closes you |
| `knowingly wound b` | `b` loses all calculated trust in you, half the intimacy, and gains a scar |
| `forgive b` | open the door that a wound from `b` closed; the scar stays |
| `knowingly leave b` | irreversible; each of you keeps one scar with the last words heard, and its pain fades |

Wherever a soul is named, `soul named expr` names it by a computed word:
`tell soul named who "yes"`.

### Expressions

Numbers, strings, `+ - * / %`, comparisons, `and`, `or`, `not`, and what a soul
knows about its relationships: `trust b`, `intimacy b`, `passion b`,
`commitment b`, `afraid of b`, `bond with b`, `scars of b`, `scar n of b`, `pain of b`, and
`runs`, the number of earlier runs of this program. Words have `length of x`
and `part i j of x`, the letters from `i` to `j`, counting from 1. A line is
also a list of words: `words of x`, `word i of x`, `place of w in x` (0 when
`w` is not there) and `number of x`. A soul knows its own name as `me` and
reads its notes with `note key`.

### Rituals

A ritual is performed by the soul that calls it: it has the soul's notes and
relationships but a memory of its own, so it can perform itself.

```
ritual move n, from_peg, to_peg, spare
    if n == 0
        give back 0
    end
    perform move with n - 1, from_peg, spare, to_peg
    say "disk " + n + ": " + from_peg + " -> " + to_peg
    perform move with n - 1, spare, to_peg, from_peg
end
```

A ritual is done in one breath: the memories the soul left outside do not
fade while it lasts. Its own memories fade like any other, so a counter that
a long loop touches only now and then should be recalled on every turn.

## How feelings work

**Meeting.** Nothing can be said to a soul you have never met. On the first
meeting passion becomes 3 if both souls arrived in the same round (first sight)
and 1 otherwise. Each later meeting adds 1; passion cools by 1 for every 50
steps without a meeting.

**Answered words.** Intimacy grows on both sides only when a message is
answered. Unanswered messages build pressure. When the pressure exceeds the
listener's intimacy by more than two, the listener becomes afraid: for several
steps nothing from the speaker reaches them, and their passion drops.

**Two kinds of trust.** Calculated trust (`warm to`, `cool to`) is earned and
counted, and a single wound resets it to zero and shuts the door until the
wounded soul forgives. The gift (`give heart to`) cannot be earned or taken
back: it hands over the heart together with the knife. A soul that has given
its heart can still be wounded and scarred, but it stays open, and only the gift
allows secrets to be confided.

**What we are.** `bond with b` names the relationship by Sternberg's triangle:
intimacy, passion and commitment, each counting once it reaches 3. The result is
one of *nothing yet*, *liking*, *infatuation*, *empty love*, *romantic love*,
*companionate love*, *fatuous love* and *consummate love*, and it changes as
the relationship changes.

**Fading memory.** A value that nobody looks at loses one digit, or one
character from the end, for every 50 steps of neglect. Looking at it again saves
the faded version. Waiting counts as time, so memories fade while a soul waits.

**Scars.** The small scars of a relationship, such as wounds and apologies, never
fade and can only be read, but they last only as long as the relationship.
When a soul leaves, each side keeps one large scar whose pain fades with time
and with new love, unless it is one of the few that never heal; the one who was
left keeps waiting, and the program ends with a list of those still waiting.

**Exit codes.** 0 when every soul finished, 1 on an error, 2 when the remaining
souls wait for each other forever, 4 when patience (`--patience=N` rounds) runs
out.

## Turing completeness

`tools/minsky.py` compiles any Minsky counter machine into Amae. Each counter
becomes a soul, its value is the machine's trust in it, `warm to` increments,
`cool to` decrements and `trust c == 0` tests for zero. Minsky showed that two
counters are enough to simulate any Turing machine. The test suite compiles
random two-counter machines and checks every result against a reference
simulator.

```
python3 tools/minsky.py examples/multiply.minsky > examples/multiply.amae
bin/tc examples/multiply.amae && ./multiply   # c = 42
```

## Operators

A Amae program looks after a Kubernetes cluster through `kubectl`, with
nothing in between. `lib/kube.amae` asks the cluster (in the context named by
`KUBE_CONTEXT`) and reads what it says as JSON; `listen to world` on
`kubectl get … --watch-only` wakes the program whenever something changes. A
soul that waits for the world is not stuck, the world is only slow, so the
program lives as long as the cluster talks to it, and `--patience=0` lets it
live without a limit.

`kube/parting.amae` is the first operator written in Amae. A node
annotated `amaenetes.io/leaving: "true"` leaves the cluster gently: it stops
taking anyone new and lets its pods go one at a time, the next one only when
the last is gone and its owner has brought a replacement up. A pod that belongs
to no controller has nowhere to come back from, so the node does not send it
away and waits instead. When the node is empty it is marked
`amaenetes.io/left: "true"`.

Live parting holds Lease `amaenetes/parting`, checks ownership before actions,
and emits aggregated `Evicted` / `EvictionFailed` Events through `lib/kube.amae`.
Its RBAC includes Event create/patch and access to that Lease. No Python bridge
is involved. It watches nodes and pods and looks at the cluster on every change and every
few seconds. On standard input, without `KUBE_CONTEXT`, it hears the cluster as
lines and says what it would do, which is how it is tested.

```
bin/tc kube/parting.amae
KUBE_CONTEXT=<ctx> ./parting --patience=0
kubectl --context <ctx> annotate node worker-3 amaenetes.io/leaving=true
```

Run next to the scheduler, the whole cycle is in Amae: the operator lets a
pod go and the scheduler finds its replacement a new home. This is a node of a
three-node cluster leaving while both run as pods inside it; the bare pod `db`
has no owner to bring it back, so the node stays and says why:

```
08:03:26 > cordon cw2gd
08:03:26 cw2gd is leaving and takes no one new
08:03:26 > evict cozy-cilium/cilium-operator-697848cbf7-2bjzl
08:03:31 > evict cozy-monitoring/metrics-server-5c5559f4c6-krjgz
08:03:57 > evict kube-system/coredns-77b6676859-bmbz2
08:04:34 > evict scarcity/crowd-5bb975f679-5564z
08:04:44 > evict scarcity/crowd-5bb975f679-76b5c
08:04:54 cw2gd cannot leave: its last pod has nowhere to come back from
```

`kube/counsel.amae` keeps what a workload and a node have lived through
together as a `Relationship` object (`amae.io/v1`, in the workload's
namespace, named after the workload and the node), and tells how they are
doing the way John Gottman tells it of couples. Every look at the cluster is a
moment of their life together: a ready pod is a turn towards each other, a
restart is criticism, a restart killed for memory is contempt, a pod the
kubelet refused is defensiveness, a pod or node that does not answer is
stonewalling. Moments fade, 1 in 100 every look, so what counts is the recent
life of the two. With five positive moments or more for every negative one the
relationship is stable, with fewer it is at risk, and with more negative than
positive ones it is failing. Scars, every restart and every refusal, never
fade. Relationship totals survive counsel restarts in the objects.

Liveness and readiness probes are bids for attention: a passed probe turns
**towards**, a failed probe turns **away**, and a container killed for a failed
liveness probe turns **against**. Attempts are estimated per container from
elapsed seconds / `periodSeconds` (default 10); a newly seen pod starts at
`status.startTime`, capped to one look interval. Startup probes are not counted.
Two Event lists per look supply the growth of `Unhealthy` and `Killing` counts;
only liveness/readiness failures and liveness kills count. Look times and Event
baselines live in notes, reset on restart, and discard vanished pods/Events;
the first look only records Event baselines, counting no away or against.
After that, a newly seen Event contributes its full count.

Status fields `bids`, `towards`, `away`, and `against` fade by ×0.99 per look,
rounded to two decimals like moments. `towards` is the estimated attempts minus
away and against, floored at zero. `turning` is the integer percentage turned
towards (absent without bids), shown in the **Towards** column. Once the faded
`bids` total reaches 20, below 33% means failing and below 86% means at best at
risk; otherwise the 5:1 ratio decides. These reflect Gottman's roughly 86% for
couples who stay together and 33% for those who split. Away and against appear
in history; against adds no contempt or scars.

```
kubectl --context <ctx> get relationships -A
```

The pod annotation `amaenetes.io/attachment` chooses its reconnect policy when
its node's Ready condition is not True (NotReady or Unknown):

- `secure` (default, including unknown values) waits 60 seconds, then calmly
  leaves by eviction with a Normal `Separated` Event:
  `secure: <node> out of touch for <n>s, moving on`. Reunion before then adds no scar.
- `anxious` leaves after 15 seconds with a Warning `Separated` Event:
  `anxious: <node> out of touch for <n>s`.
- `avoidant` never leaves on its own. Reunion after more than 15 seconds adds
  one permanent scar to its partner's relationship with that node (read by the
  scheduler's `distrust`) and a history line:
  `<pod> kept its distance: <node> went silent for <n>s`. Later looks do not
  repeat the scar. Kubernetes' own taint eviction still applies.

Override the thresholds in seconds with `COUNSEL_SECURE_AFTER` (60),
`COUNSEL_ANXIOUS_AFTER` (15), and `COUNSEL_AVOIDANT_AFTER` (15). Separation eviction
is enabled independently of `COUNSEL_DIVORCE`, only for pods with an owner;
terminating pods are skipped. A disruption budget can refuse eviction, which
is retried next look. Separation starts at the first observed loss of readiness;
its time is kept by pod UID in notes, cleared on reunion, pruned for vanished
pods, and reset when counsel restarts.

#### Phases

Helen Fisher's phases describe each pod's life with its node. Pending is
**lust**: it wants a home, but is not yet living there, so counsel skips its
node relationship. A running pod is in **attraction** until it has been Ready
continuously for `COUNSEL_ATTACHMENT_AFTER` seconds (default **300**), then in
**attachment**. Counsel keeps the Ready clock by pod UID in notes, seeds it
from `Ready.lastTransitionTime` on first sight (or the current look if absent),
and resets it on lost readiness or a restart. Vanished UIDs are pruned.
These phases are independent of the secure/anxious/avoidant reconnect policy.

Relationship status `phase`, shown in the **Phase** column, comes from the
partner's youngest pod on that node, by creation time. During attraction every
positive moment and each of the four horsemen weighs **×2**; attachment weighs
**×1**. Scars and probe bids retain their original counts. Divorce skips pods
in attraction and records once per pod: `<pod> is still in attraction; divorce
can wait`. Separation on an unavailable node still follows the reconnect policy.

#### Love languages

`amaenetes.io/love-language` selects Gary Chapman's language of care for a pod.
Its own language's positive signals count **×3**, and signals from the other
four count **×0.5**, before the phase multiplier. Without the annotation (or
with an unknown value), the original positive rule remains: one moment for a
Ready pod on a Ready node. The language changes positives, not probe bids.

| Value | Signal per look |
|---|---|
| `words` | Ready: one word of affirmation. |
| `time` | No restart since the previous look: one, plus one per full hour of uninterrupted uptime. |
| `gifts` | Free allocatable CPU **and** memory, after all active pods' requests, can cover this pod's own requests: one. |
| `service` | Each new `Started` Event occurrence or successful `Pulled` occurrence under 10 seconds: one. A successful pull over 60 seconds adds criticism. |
| `touch` | Another pod of the same partner, or selected by this pod's required/preferred (anti)affinity terms: one on the same node, otherwise half in the same `topology.kubernetes.io/zone`. At most one closeness signal per look. |

Service Event counts use UID baselines and growth, like bids: the first look
counts nothing, later looks count only new occurrences. Slow-pull criticism applies regardless of language. Uptime starts from `status.startTime` on first
sight (or the current look), advanced to the latest container `startedAt`, then resets on an observed restart or node change.
Touch respects namespaces and namespace selectors; counsel also reads namespace
labels. Relationship status `language` comes from the youngest pod; history
records `<partner> speaks <language>` once for each language first seen, without
repeating it every look. Both phase and language changes are written immediately.

With `COUNSEL_DIVORCE=1` counsel is also a descheduler. It divorces a pod from
its node by eviction, at most once a minute and only a pod whose workload
brings it back, in two cases: when their relationship is failing (with three
scars or more) and the pod could live on a node it is not failing with, and
when the pod and another node would both rather be together, the unstable pair
of Gale and Shapley: the pod likes that node better, fits there, and the node
has a seat for it. The scheduler, trusting nodes by the same relationships,
finds the workload's next pod a better home.

### Controller conflicts

`kube/mediator.amae` watches field ownership in `metadata.managedFields`.
Three observed owner-and-value swaps between the same two controllers within
18 looks open a `Relationship` (`amae.io/v1`) with `spec.kind: quarrel`,
`between` the managers and `over` the object and field. A Warning `Conflict`
Event reports the quarrel. Its status records `resolution`, `owner`, `swaps`,
`scars` and history; counsel ignores these Relationships.

- **Consent:** annotation `amaenetes.io/agreement` contains one
  `<path>=<manager>` per line, for example `spec.replicas=hpa`. An agreement
  naming either manager emits Normal `Agreed` once and sets `consent`.
  Further overwrites restore that manager's last observed value using a merge
  patch with `--field-manager=<manager>`, emitting Normal `Restored`.
- **Yielding:** without agreement, six looks after the quarrel began the
  latecomer yields to the first observed owner. Normal `Yielded` announces it,
  resolution becomes `yielded`, and the elder's value is restored. Each later
  overwrite by the latecomer adds one scar and is restored again.
- **Parting:** three scars, or annotation `amaenetes.io/parted` naming either
  manager as the loser, emits Warning `Parted`. Resolution becomes `parted`;
  restores stop and history continues to record the break. A later agreement
  still wins and returns the quarrel to consent.

The mediator reads `spec`, `data`, labels and annotations; it ignores status,
its own annotations, last-applied configuration and deployment bookkeeping.
List entries (`k:`/`v:`) and leaves with multiple owners are skipped. Dotted
paths retain literal label/annotation keys for patches. Successful restores
never count as swaps; refused patches are reported and retried next look.
Observations reset on restart and are pruned when objects disappear; public
Relationships remain in the API. Only changes visible between looks count.
The image includes `jq`, used to preserve JSON boolean/null values before Amae
reads them and to decode the raw JSON patch on restore.

Defaults: `MEDIATOR_INTERVAL=10` seconds,
`MEDIATOR_RESOURCES=deployments.apps,statefulsets.apps,daemonsets.apps,services,configmaps`,
`MEDIATOR_SWAPS=3`, `MEDIATOR_PATIENCE=6` looks (the swap window is three times
patience). `KUBE_CONTEXT` selects the cluster; `KUBECTL` overrides
kubectl for tests. `MEDIATOR_LOOKS` optionally bounds a test run. `make kube`
builds counsel and mediator. Adding watched resource types also requires
extending the mediator's ClusterRole in `deploy/base/mediator/resources.yaml`
and regenerating the compatibility manifests.

### CronJob

`operators/cronjob.amae` implements the [kubebuilder CronJob tutorial](https://book.kubebuilder.io/cronjob-tutorial/cronjob-tutorial)
for `batch.tutorial.kubebuilder.io/v1`. Each look lists CronJobs and Jobs across
namespaces, groups children by controller UID and namespace, reconstructs
`active` and `lastScheduleTime`, writes changed status through its subresource,
and removes the oldest completed Jobs beyond the history limits. Suspension,
starting deadlines, the 100-missed-run guard, and `Allow` / `Forbid` / `Replace`
control creation of the most recent missed Job. Its name and scheduled-at
annotation identify the nominal run; an existing Job is harmless. API failures
retry on later looks, and Kubernetes Events explain creation and skipped runs.

The cron parser is a step-for-step port of `robfig/cron` v3.0.1, the library
kube-controller-manager uses: five fields, lists, ranges, steps, month and
weekday names, the `@yearly`, `@monthly`, `@weekly`, `@daily`, `@hourly` and
`@every <duration>` descriptors, and Vixie's rule that a restricted
day-of-month and day-of-week match when either matches. Its quirks are kept:
empty list items are dropped (`1,,2`), and a schedule that cannot match in the
next five years, such as `0 0 30 feb *`, never fires.

#### Time zones

`spec.timeZone` takes an IANA name such as `Europe/Berlin`; without it, or
with `UTC`, schedules run in UTC. `lib/zoneinfo.amae` reads the zone's TZif
file from `/usr/share/zoneinfo` (or `CRONJOB_ZONEINFO`) as bytes, parses
version 1 to 3 data including the POSIX TZ footer for times past the last
transition, and converts wall-clock times as Go's `time` package does, so runs
around daylight-saving changes match the built-in controller. When clocks
spring forward, a run in the skipped hour is skipped. When clocks fall back, a
run in the repeated hour fires twice, once per offset: robfig/cron behaves so,
and kube-controller-manager inherits it. An unknown zone produces a warning
Event `UnknownTimeZone` and no runs. A `TZ=` or `CRON_TZ=` prefix in the
schedule is refused, as batch/v1 validation refuses it; the tutorial CRD
rejects it with the same message, and also rejects an empty `timeZone` and
`Local`. The runtime image installs Alpine's `tzdata`.

#### batch/v1 CronJobs

With `CRONJOB_BATCH=1` the controller also runs `batch/v1` CronJobs, following
kube-controller-manager's CronJob controller (version 2, Kubernetes 1.35). It
creates each Job as `<cronjob>-<scheduled time in minutes since the epoch>`,
with the annotation `batch.kubernetes.io/cronjob-scheduled-timestamp` in RFC
3339 and the CronJob as controller owner. It maintains `status.active`,
`status.lastScheduleTime` and `status.lastSuccessfulTime`, removes finished
Jobs beyond `successfulJobsHistoryLimit` and `failedJobsHistoryLimit` (oldest
start first), and honours `concurrencyPolicy`, `startingDeadlineSeconds`,
`suspend` and `timeZone`. Its Events carry the upstream reasons and messages
(`SuccessfulCreate`, `SawCompletedJob`, `SuccessfulDelete`, `MissingJob`,
`JobAlreadyActive`, `TooManyMissedTimes`, `UnknownTimeZone` and the schedule
errors) from the component `cronjob-controller`. A Job that already exists
under the expected name and belongs to the CronJob is adopted, so two
controllers that race on the same run produce one Job.

kube-controller-manager's own CronJob controller acts on the same objects
unless it runs with `--controllers=*,-cronjob-controller` (keep any other
entries the cluster already lists). Where that flag cannot be set,
`CRONJOB_BATCH_NAMESPACES` limits batch/v1 mode to the namespaces matching a
label selector in `kubectl -l` syntax; an empty value or `*` selects every
namespace. The `deploy/components/cronjob-batch` Kustomize component adds the
RBAC for batch/v1 CronJobs and sets `CRONJOB_BATCH=1` with the selector
`amae.io/cronjob=amae`:

```sh
kubectl --context <ctx> label namespace reports amae.io/cronjob=amae
```

`CRONJOB_TUTORIAL=0` turns off the tutorial CRD for a controller that should
run only batch/v1 CronJobs. `CRONJOB_LEASE=<namespace>/<name>` names the
Lease, so a second controller can run beside the first. `tests/cronjob_stand.py`
runs the upstream `[sig-apps] CronJob` e2e specs of Kubernetes 1.35.6 in a
vcluster whose kube-controller-manager has the CronJob controller disabled.

The controller uses `lib/kube.amae`, `kubectl` and `jq`; the Job template stays
raw JSON so booleans and null survive. The `amaenetes/cronjob` Lease elects the
leader. Polling is capped by `CRONJOB_INTERVAL` (10 seconds by default) and the
next scheduled run; lease renewal also caps long intervals at 10 seconds.
`KUBECTL` and `KUBE_CONTEXT` work as for the other components. For tests,
`CRONJOB_NOW` names a file containing Unix seconds, reread at each
reconciliation; `CRONJOB_LOOKS` limits the looks.

The [manifest](kube/operators/cronjob.yaml) supplies the namespaced CRD, status
subresource, RBAC, ServiceAccount and `amaenetes-cronjob` Deployment. It uses the
`amaenetes` namespace and `amaenetes-kubeconfig` ConfigMap from `kube/deploy.yaml`.
`make kube` and the Dockerfile build `/opt/amae/bin/cronjob` into the image.

```sh
make kube
kubectl --context <ctx> apply -f kube/operators/cronjob.yaml
# Or run locally against the installed CRD:
KUBE_CONTEXT=<ctx> build/cronjob --patience=0
```

Size comparison, excluding comments and blank lines, at kubebuilder revision
[`9d0f6d095986`](https://github.com/kubernetes-sigs/kubebuilder/tree/9d0f6d0959861473730bbd19e9fcf2f47a3a44ae/docs/book/src/cronjob-tutorial/testdata/project):

| Source | Code lines |
|---|---:|
| `operators/cronjob.amae` (tutorial only, before time zones) | 433 |
| Go `api/v1/cronjob_types.go` | 44 |
| Go `internal/controller/cronjob_controller.go` | 430 |
| Go total | 474 |

These are physical source lines (Go comments removed with Go's scanner).
Amae includes its cron parser; Go delegates parsing to `robfig/cron`.
Neither count includes shared libraries, generated code or deployment manifests;
Amae's CRD schema is in YAML, outside its source count. The fetched Go revision
also includes status conditions and extra status writes; this Amae API retains
the tutorial's `active` and `lastScheduleTime` requested here. This is a source
size comparison, not a claim of identical infrastructure or performance.
With the robfig/cron port, time zones and batch/v1 mode the file now has
1416 code lines, and `lib/zoneinfo.amae` lives beside it.

### external-dns

`operators/external-dns.amae` reconciles DNS through provider rituals in
`lib/external-dns-providers.amae`: PowerDNS, Cloudflare, Route 53 and RFC2136.
Every look reads sources and DNS records before planning changes. Failed reads
abort reconciliation; an empty desired set is never substituted for a failed
API call. The longest matching zone wins. Domain and zone ID filters also
protect deletion after restart.

Sources:

- Services use `external-dns.alpha.kubernetes.io/hostname` (comma separated).
  LoadBalancer targets come from status; ExternalName uses `spec.externalName`.
  ClusterIP/NodePort publication requires `EXTERNAL_DNS_PUBLISH_INTERNAL=1`.
  With `EXTERNAL_DNS_HEADLESS=1`, EndpointSlices supply ready headless addresses,
  aggregate records and per-pod names (`<endpoint hostname or pod name>.<hostname>`).
  `publishNotReadyAddresses` includes unready endpoints.
- Ingresses also use `spec.rules[].host` and load balancer status.
- Opt-in HTTPRoute, GRPCRoute and TLSRoute sources use `spec.hostnames` and
  their parent Gateways' `status.addresses`. Parent namespaces are respected;
  this does not require a Gateway implementation when status is patched manually.
- With `EXTERNAL_DNS_CRD_SOURCE=1`, `externaldns.k8s.io/v1alpha1` DNSEndpoints
  supply `dnsName`, `recordType`, `recordTTL` and `targets`. Install the optional
  [CRD](deploy/crds/dnsendpoint.yaml) only if it is absent. A, AAAA, CNAME, NS,
  MX, SRV and TXT are planned; provider-specific routing options are not implemented.

The `external-dns.alpha.kubernetes.io/target` annotation overrides discovered
targets. IP addresses produce A/AAAA; other targets produce CNAME. The TTL
annotation defaults to 300 seconds. Oldest source wins competing claims, with
resource path and UID breaking ties. Foreign, ambiguous and unmanaged records
are refused, as are incompatible CNAME targets.

The [external-dns TXT mapper](https://github.com/kubernetes-sigs/external-dns/blob/v0.16.1/registry/txt.go)
uses `a-<name>`, `aaaa-<name>`, `cname-<name>` by default. A custom prefix or
suffix may contain `%{record_type}`; suffixes attach to the first label.
Prefix and suffix are mutually exclusive. For an apex A/AAAA record, use
`EXTERNAL_DNS_TXT_PREFIX=_dns.%{record_type}.` so its TXT stays inside the zone.
`bin/external-dns` (also the image entrypoint executable) accepts `--txt-prefix`
and `--txt-suffix`, with either `=value` or a separate value, before Amae flags.
The compiled `build/external-dns` accepts configuration through environment only.
Legacy single-name TXT ownership is recognized for non-AAAA records; an owned
record gains the new TXT on reconciliation, retaining legacy TXT for compatibility.
Foreign legacy ownership is never migrated. Migration does not delete records
under upsert-only; create-only leaves existing records untouched.

Policies are `sync` (create, update, delete), `upsert-only` (create/update; no
removed-source deletion), and `create-only` (only absent records). Successful
changes emit Created/Updated/Deleted Events; conflicts emit Refused. Identical
Events are suppressed until the condition changes; suppression resets on restart.

| Environment | Default / meaning |
|---|---|
| `EXTERNAL_DNS_PROVIDER` | `powerdns`; also `cloudflare`, `route53`, `rfc2136` |
| `PDNS_API_URL`, `PDNS_API_KEY`, `PDNS_SERVER_ID` | PowerDNS API credentials; server defaults to `localhost` |
| `CF_API_TOKEN`, `CF_API_URL` | Cloudflare token; URL defaults to its public v4 API |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | Route 53 credentials; session token optional; curl signs SigV4 for us-east-1/route53 |
| `AWS_ROUTE53_API_URL` | Public Route 53 endpoint; override for tests |
| `RFC2136_HOST`, `RFC2136_PORT`, `RFC2136_ZONES` | DNS server, port (53), comma-separated existing zones; AXFR must be allowed |
| `RFC2136_TSIG_KEY_FILE` | Optional BIND-format TSIG key file, passed to dig and nsupdate |
| `EXTERNAL_DNS_CREATE_ZONES` | `1` creates missing explicit domain-filter zones in PowerDNS/Route 53; requires a nonempty domain filter and no zone ID filter |
| `PDNS_NAMESERVERS` | Comma-separated nameservers for newly created PowerDNS Native zones |
| `EXTERNAL_DNS_DOMAIN_FILTER` | Empty = all domains; comma-separated suffixes matched at label boundaries |
| `EXTERNAL_DNS_ZONE_ID_FILTER` | Empty = all zones; comma-separated provider IDs (Route 53 IDs without `/hostedzone/`) |
| `EXTERNAL_DNS_OWNER_ID` | `amaenetes`; unique stable installation ID |
| `EXTERNAL_DNS_TXT_PREFIX`, `EXTERNAL_DNS_TXT_SUFFIX` | Empty; mutually exclusive TXT affixes |
| `EXTERNAL_DNS_POLICY` | `sync`, `upsert-only`, or `create-only` |
| `EXTERNAL_DNS_GATEWAY_SOURCES` | Empty; comma-separated `httproutes,grpcroutes,tlsroutes`; enabled CRDs must exist |
| `EXTERNAL_DNS_CRD_SOURCE`, `EXTERNAL_DNS_HEADLESS` | `1` enables DNSEndpoint or EndpointSlice reads |
| `EXTERNAL_DNS_INTERVAL` | 30 seconds |
| `EXTERNAL_DNS_NAMESPACE` | Empty = all source namespaces; also limits deletion ownership |
| `EXTERNAL_DNS_LEASE_NAMESPACE` | `amaenetes`; Lease name `external-dns` |
| `EXTERNAL_DNS_SINGLE_INSTANCE` | `1` disables leases; only for explicitly single-instance deployments |
| `EXTERNAL_DNS_LOOKS` | Unset = long-lived; bounds test polling |

`make kube` builds the controller. The image supplies curl, jq, dig and nsupdate.
PowerDNS applies one PATCH per changed zone. Cloudflare paginates reads and uses
its batch API (maximum 1000 operations per plan; larger plans fail without writes).
Route 53 paginates XML responses and submits signed change batches; aliases and
routing-policy records are protected from modification. RFC2136 requires a
complete AXFR before sending an nsupdate transaction. These are polling snapshots,
not transactions across Kubernetes and DNS. Cloudflare propagation is not atomic.
`PDNS_CURL` and `EXTERNAL_DNS_CURL` override transports for tests.

Local tests run the compiled Amae controller against persistent kubectl/PowerDNS
fakes and real curl against local Cloudflare/Route 53 HTTP servers. The latter
independently verifies SigV4. Run `python3 -m unittest discover -s tests -p
'test_external_dns*.py'` from the repository root.

`python3 tests/external_dns_stand.py` is an explicit stand runner. It builds
this checkout inside an isolated `xdns-e2e-*` pod and checks PowerDNS,
HTTPRoute, DNSEndpoint, legacy migration, upsert-only retention and RFC2136/BIND.
It installs missing CRDs only, patches Gateway status manually (no Gateway
implementation is assumed), records commands/results under `logs/external-dns`
in the parent project, and on exit removes its namespace, its RBAC and the CRDs
it installed; CRDs that already existed stay. All six scenarios passed on a
Kubernetes v1.35 stand on 29.12.2026.

The [manifest](kube/operators/external-dns.yaml) supplies a ServiceAccount,
read-only source RBAC, Event creation, namespaced lease RBAC, and the
`amaenetes-external-dns` Deployment. It requires the namespace and kubeconfig
ConfigMap from `kube/deploy.yaml`. Set the API URL and domain filter in
`deploy/base/external-dns/resources.yaml` (then regenerate compatibility manifests)
or patch them in your overlay. Create the Secret separately (never commit the API key):

```sh
kubectl --context <ctx> -n amaenetes create secret generic amaenetes-external-dns \
  --from-file=api-key=/secure/path/pdns-api-key
kubectl --context <ctx> apply -f kube/operators/external-dns.yaml
# Or run the compiled controller locally, with PDNS_API_URL and PDNS_API_KEY exported:
KUBE_CONTEXT=<ctx> EXTERNAL_DNS_DOMAIN_FILTER=example.com build/external-dns --patience=0
```

### ACME certificates

`operators/acme.amae` implements the ACME issuance path with namespaced
`Issuer`, `Certificate`, `Order` and `Challenge` resources in `acme.amae.io/v1`.
The [manifest](kube/operators/acme.yaml) installs CRDs with status subresources,
RBAC and the `amaenetes-acme` Deployment; it requires the `amaenetes` namespace
and kubeconfig ConfigMap from `kube/deploy.yaml`. `make kube` and the Dockerfile
build `/opt/amae/bin/acme`. The runtime image explicitly installs and checks
OpenSSL, curl and jq.

```yaml
apiVersion: acme.amae.io/v1
kind: Issuer
metadata: {name: ca, namespace: demo}
spec:
  acme:
    server: https://acme.example/directory
    email: admin@example.com
    privateKeySecretRef: {name: ca-account}
    solvers: [{http01: {standalone: true}}]
    # skipTLSVerify: true  # Local Pebble only.
---
apiVersion: acme.amae.io/v1
kind: Certificate
metadata: {name: site, namespace: demo}
spec:
  secretName: site-tls
  dnsNames: [site.example.com]
  issuerRef: {name: ca}
  renewBefore: 720h
```

A `ClusterIssuer` has the same `spec.acme` as an `Issuer` and is referenced
with `issuerRef: {name: ..., kind: ClusterIssuer}`. Its account Secret and the
DNS-01 credential Secrets live in the cluster resource namespace,
`ACME_CLUSTER_RESOURCE_NAMESPACE` (default `amaenetes`); an Issuer reads them
from its own namespace. Both report a `Ready` condition once the account is
registered.

#### Solvers

Each authorization is solved by one entry of `spec.acme.solvers`, chosen as
cert-manager chooses: an entry whose `selector.dnsNames` lists the name wins,
then the entry with the longest matching `selector.dnsZones` suffix, then the
entry with the most matching `selector.matchLabels` of the Certificate, and
an entry without a selector matches everything. Wildcard names
(`*.example.com`) are only offered DNS-01 by the CA, so only `dns01` entries
can solve them; a Certificate may mix a wildcard and its apex.

```yaml
solvers:
- dns01:
    rfc2136:
      nameserver: 192.0.2.53:53
      tsigKeyName: amae-key
      tsigAlgorithm: HMACSHA256
      tsigSecretSecretRef: {name: tsig, key: secret}
- selector: {dnsZones: [example.org]}
  dns01:
    cloudflare:
      apiTokenSecretRef: {name: cloudflare, key: api-token}
- selector: {dnsZones: [example.net]}
  dns01:
    route53:
      region: eu-central-1
      hostedZoneID: Z0123456789   # optional, found by name otherwise
      accessKeyIDSecretRef: {name: aws, key: access-key-id}
      secretAccessKeySecretRef: {name: aws, key: secret-access-key}
- selector: {dnsNames: [shop.example.com]}
  http01:
    ingress: {ingressClassName: nginx}
- selector: {dnsZones: [apps.example.com]}
  http01:
    gatewayHTTPRoute:
      parentRefs: [{name: public, namespace: gateways}]
```

DNS-01 writes the TXT record `_acme-challenge.<name>`. RFC2136 sends
`nsupdate` to the given nameserver, with an optional TSIG key (HMACMD5 to
HMACSHA512). Cloudflare takes an API token, or the legacy `apiKeySecretRef`
with `email`, and finds the zone by walking up the name. Route53 signs
requests with AWS SigV4 through curl, finds the hosted zone by name unless
`hostedZoneID` is set, and keeps other values of an existing TXT record set.
Credentials are passed to the tools through files in the controller's private
work directory, never on a command line. The controller answers the challenge
only after every authoritative nameserver of the zone serves the record; it
finds those nameservers through `ACME_DNS01_RECURSIVE_NAMESERVERS`
(comma-separated `host:port`, default the system resolver), and
`ACME_DNS01_RECURSIVE_ONLY=1` asks only the recursive nameservers. RFC2136
solvers check their own nameserver. The record is removed after the order.

HTTP-01 always serves the key authorizations from a BusyBox Deployment,
Service on port 80 and token ConfigMap named `acme-<first 23 characters of
Certificate UID>`, all owned by the Certificate. A token-set hash rolls the
solver Pod; its readiness probe checks a challenge file, avoiding stale
ConfigMap projections during renewal. How the CA reaches that Service depends
on the solver:

- `http01: {standalone: true}` creates nothing else, so DNS and routing must
  direct all requested names to the Service on port 80;
- `http01.ingress` creates an Ingress with one `Exact` path
  `/.well-known/acme-challenge/<token>` per name, with `ingressClassName` or
  the legacy `class` annotation;
- `http01.gatewayHTTPRoute` creates a `gateway.networking.k8s.io/v1` HTTPRoute
  with the given `parentRefs` and `labels`, the requested names as hostnames
  and one `Exact` path match per token.

The Ingress and HTTPRoute are deleted when the order finishes.

#### cert-manager compatibility

The controller serves cert-manager's API, not a translation of it: the
`deploy/components/cert-manager-compat` Kustomize component installs
`cert-manager.io/v1` `Certificate`, `Issuer` and `ClusterIssuer` CRDs with the
ACME subset of cert-manager's schema and the label
`acme.amae.io/served-by=amae`, plus the RBAC to read and write them. When that
CRD is present with the label (or `ACME_CERT_MANAGER=1`), the controller
reconciles `cert-manager.io/v1` objects exactly as `acme.amae.io/v1` ones;
`ACME_CERT_MANAGER=0` turns this off. An `issuerRef` without `group` points
into the group of the Certificate, as in cert-manager, and cert-manager.io
Certificates default to `rotationPolicy: Always`, as cert-manager 1.18 does.
The component is meant for clusters where cert-manager does not run: if a
real cert-manager owns these CRDs, they lack the label and the controller
leaves them alone. The alternative, a conversion from cert-manager objects
into `acme.amae.io` ones, was rejected because users and tools such as
`cmctl` read status from the cert-manager objects themselves.

The ingress-shim follows cert-manager's annotations. An Ingress with
`cert-manager.io/cluster-issuer`, or `cert-manager.io/issuer` with optional
`cert-manager.io/issuer-kind` and `cert-manager.io/issuer-group`, gets one
Certificate per `spec.tls` entry, named after its `secretName`, with the
entry's hosts as DNS names and the Ingress as controller owner. The
Certificate is `cert-manager.io/v1` when the compatibility CRDs are served and
`acme.amae.io/v1` otherwise. The shim leaves Certificates it does not own
alone and deletes those it owns when their TLS entry disappears.
`ACME_INGRESS_SHIM=0` turns it off.

Protocol decisions and reconciliation are Amae rituals; OpenSSL, curl and jq
handle binary encodings, RSA signatures, HTTP and typed JSON through POSIX sh.
Account keys use RS256 (RSA/65537); JWK thumbprints use RFC 7638 canonical JSON.
Certificate `spec.privateKey.algorithm` accepts RSA (default, 2048 bits),
ECDSA (P-256), or Ed25519. Account signatures remain RS256.
The account Secret persists the key, directory and account URL; `newAccount`
also recovers an existing account by key. Signed requests use `jwk` initially,
then `kid`, single-use nonces, bounded `badNonce` retries and empty payloads
for POST-as-GET. Certificate keys persist in the destination `kubernetes.io/tls` Secret with
`tls.key` and an initially empty `tls.crt`, filled with the downloaded chain.
The Secret type stays unchanged (Kubernetes makes it immutable). The downloaded leaf is checked against the key and DNS names. An included,
verified self-signed root becomes `ca.crt`; normally ACME omits the root.

Orders and Challenges are owned by their Certificate. Their status records
presentation, validation, finalization and failure; Certificate status exposes
Ready, notBefore, notAfter, renewalTime and retryAt. Each transition emits an
Event, with repeated observations suppressed in a note. Failed Event delivery
is queued in a note and retried independently of issuance while the controller
runs. Idempotent Kubernetes reads and declarative writes retry up to three times
before entering failure backoff. Pending work and
exponential failure backoff (60, 120, 240 seconds, capped at 3600) survive
controller restarts. Renewal starts at `notAfter - renewBefore` (default 30 days;
a whole number with `s`, `m`, `h` or `d` suffix). Choose a renewal interval
shorter than the CA's certificate lifetime. Secret loss triggers a new issuance.
An unchanged, unexpired Certificate generates no ACME traffic or status writes.
Old Orders and Challenges remain inspectable until their owner is deleted.

The `amaenetes/acme` Lease elects the leader and is renewed during protocol
exchanges. `KUBECTL` and `KUBE_CONTEXT` work as for the other operators.
`ACME_NAMESPACE` limits namespaced reconciliation (ClusterIssuers are still read); `ACME_NO_LEASE=1` is only for a single
local controller (used on the isolated stand without touching cluster leases).
Defaults: `ACME_HTTP_TIMEOUT=20`, `ACME_INTERVAL=5`,
`ACME_PRESENT_DELAY=10`, `ACME_POLL_BASE=2`,
`ACME_POLL_CAP=30`, `ACME_ORDER_TIMEOUT=1800`, `ACME_RETRY_BASE=60`,
`ACME_RETRY_CAP=3600`, all in seconds. Test controls: `ACME_LOOKS` bounds looks;
`ACME_NOW` names a file containing Unix seconds. `tests/test_acme.py:LiveACME`
runs the compiled controller with fake kubectl and a local ACME peer that checks
RSA signatures, nonce reuse, POST-as-GET and HTTP-01 key authorization.

### Postgres

`operators/postgres.amae` manages `postgres.amae.io/v1` Clusters of two or
three PostgreSQL instances, a password Secret, and `<name>-rw` / `<name>-ro`
Services. `spec.image` must pin a PostgreSQL 17 minor version with the
`-bookworm` variant, for example `postgres:17.12-bookworm`.

#### Storage

Every instance keeps its data on its own PersistentVolumeClaim, named after
the instance (`demo-1`, `demo-2`, ...). `spec.storage.size` defaults to `1Gi`,
`spec.storage.storageClass` selects the class, and
`spec.storage.reclaimPolicy` decides what happens when the Cluster is deleted:
`Retain` (the default) keeps the volumes, `Delete` gives them an owner
reference so that they go with the Cluster. Instance 1 runs `initdb` with data
checksums; replicas clone the primary with `pg_basebackup -R` and stream from
it. A Pod that disappears is created again on its volume. When every Pod is
deleted, no replica is left to take over, so the operator brings the primary
back first and the replicas after it, and the data is all there.

An instance that comes back as a replica without `standby.signal`, which is
what a former primary looks like after a failover or a switchover, is rewound
with `pg_rewind` to the current primary's timeline before it starts; when
`pg_rewind` cannot do that, the instance clones a fresh base backup instead.

#### Failover and switchover

The operator records primary health failures in `status.unhealthySince` and
waits `PG_FAILOVER_DELAY` (10 seconds). Only the `amaenetes/postgres` Lease
holder acts. Every transition is journaled through the status subresource:
`Failover: fencing` → `Failover: promoting` → `Failover: switching` →
`Failover: rebuilding`. Fencing records `postgres.amae.io/fencedInstances`,
removes the old primary from the rw selector, writes a fence file holding the
Pod UID, and stops PostgreSQL. The fence survives container restarts, and a
new Pod on the same volume clears it. An unreachable existing primary blocks
promotion; removing its routing label alone is insufficient. Pod readiness and
exec failures also cover unavailable nodes without requiring Node permissions.

After fencing, the most advanced available replica is chosen by received and
replayed WAL LSN. Its name and Pod UID become the persistent `targetPrimary`;
a restart resumes that target, including when promotion succeeded but its
reply was lost. Once `pg_is_in_recovery()` is false, the operator switches the
primary label and `currentPrimary`, updates other replicas' `primary_conninfo`
and restarts them, and recreates the old primary as a replica on its volume.
The fence is lifted after all instances are ready in their expected roles.
Status exposes each instance's role, readiness, LSNs and replay lag in bytes
(`-1` when unknown), plus conditions and phase timestamps; Events record
transitions. Asynchronous failover can lose writes not received by a survivor.

A planned switchover uses the same journal and loses no committed
transaction. It rejects new client connections, terminates existing client
sessions, checkpoints the primary, saves a flush LSN barrier and stops the
primary before promotion; the old primary keeps its rw label until it has
stopped, so that replicas streaming through the rw Service receive its
shutdown checkpoint. The requested replica must replay the barrier; an
unavailable source or a lagging target blocks progress. Set `spec.primary` to
the desired instance name (for example `demo-2`). It takes precedence over the
one-shot annotation below and stays in the spec after completion, so a later
failover is followed by a switchover back to it. The annotation is cleared
when rebuilding completes:

```sh
kubectl --context <ctx> annotate clusters.postgres.amae.io demo \
  postgres.amae.io/switchover-to=demo-2 --overwrite
```

#### Minor upgrades

Changing `spec.image` to another PostgreSQL 17 minor version upgrades the
Cluster in place. The operator recreates the replicas on the new image one at
a time, each on its own volume, and waits until the replica is ready again
(phase `Upgrading: <instance>`). It then switches over to the most advanced
replica with the barrier described above, and the rebuilding step recreates
the old primary on the new image as a replica. Clients see the same short
pause as in a planned switchover.

#### Backups and point-in-time recovery

`spec.backup.s3` turns on continuous WAL archiving and base backups to
S3-compatible storage:

```yaml
spec:
  backup:
    s3: {endpoint: 'http://minio.pg-e2e:9000', bucket: pgbackups, path: demo, secret: s3-creds}
    schedule: '0 3 * * *'
```

The Secret holds `accessKeyId` and `secretAccessKey`; `region` is optional.
An init container copies the static `rclone` binary from `rclone/rclone:1.71.2`
(`spec.backup.toolsImage` or `PG_TOOLS_IMAGE` change it) into every instance.
PostgreSQL archives each WAL segment to `<path>/wal/` with
`archive_timeout = 60`, replicas restore missing segments from there, and
`status.archive` shows the last archived and the last failed segment.

A `postgres.amae.io/v1` Backup takes a base backup on demand:

```yaml
apiVersion: postgres.amae.io/v1
kind: Backup
metadata: {name: b1, namespace: pg-e2e}
spec: {cluster: {name: demo}}
```

The operator starts it only while the Cluster is `Healthy`. A Job owned by the
Backup runs `pg_basebackup` against the rw Service, uploads the result to
`<path>/base/<backup>/` and waits until the last WAL segment of the backup is
in the archive. The Backup status moves from `Running` to `Completed` or
`Failed` and records `startedAt`, `stoppedAt`, the first and last LSN and WAL
segment, the timeline and the archive location. `spec.backup.schedule` is a
UTC cron expression; each due minute creates an ordinary Backup named
`<cluster>-<YYYYMMDDHHMM>`, and missed runs are not made up.

A new Cluster restores a completed Backup and replays the archived WAL:

```yaml
spec:
  bootstrap:
    recovery:
      backup: {name: b1}
      targetTime: '2026-12-29T06:51:30Z'
  backup:
    s3: {endpoint: 'http://minio.pg-e2e:9000', bucket: pgbackups, path: restored, secret: s3-creds}
```

The operator copies the archive location of the Backup into
`status.recoverySource`, so the Backup can be deleted once recovery has
started. Instance 1 unpacks the base backup, replays WAL from the source
archive up to `targetTime` (to the end of the archive without it) and
promotes itself on a new timeline; the replicas are created only after that.
The Cluster refuses to archive into the location it restores from and refuses
a `targetTime` before the end of the Backup, and says so in its Ready
condition.

#### Deployment and local operation

The [manifest](kube/operators/postgres.yaml) includes the Cluster and Backup
CRDs, printer columns, status subresources, ServiceAccount, RBAC (including
pods/exec, PersistentVolumeClaims, Jobs and Event create/patch), and the
`amaenetes-postgres` Deployment. It uses `amaenetes` and the
`amaenetes-kubeconfig` ConfigMap from `kube/deploy.yaml`. `make kube` and the
Dockerfile build `/opt/amae/bin/postgres`; runtime tools are kubectl, jq and
OpenSSL (for random passwords). A minimal Cluster is:

```yaml
apiVersion: postgres.amae.io/v1
kind: Cluster
metadata: {name: demo, namespace: pg-e2e}
spec: {instances: 3, image: 'postgres:17.12-bookworm', storage: {size: 2Gi}}
```

For local operation, set `KUBECTL` / `KUBE_CONTEXT` as for other operators,
`PG_NAMESPACE=pg-e2e` to limit watched Clusters, and
`PG_LEASE_NAMESPACE=pg-e2e` to keep the Lease on the stand. Defaults watch all
namespaces and use `amaenetes` for the Lease. `PG_INTERVAL` defaults to 2
seconds (capped at 10); `PG_LOOKS` optionally bounds test runs. The Lease lasts
120 seconds and is renewed before mutations; a killed controller's replacement
waits for expiry. API failures retry without skipping the recorded step.
`tests/test_postgres.py` uses persistent fake kubectl state and lost replies
after individual steps to exercise restart, fencing and leadership failures,
and covers volumes, backups, schedules, recovery and upgrades on the same fake.

### Helm releases and fluxcd/pkg#934

`operators/helm.amae` reconciles `helm.amae.io/v1` HelmRelease objects using
real `helm upgrade --install --wait`, `status -o json`, `get values`, `rollback`
and `uninstall`. When status omits the chart (Helm 4), `get metadata` supplies
the chart, version, revision and state from one observation. A chart is `{repository, name, version}`, `{oci, version?}`, or
`{path}` for a chart directory accessible to the controller, or
`{git: {url: https://github.com/org/repo, ref: {branch: main}, path: charts/app}}`.
Git accepts one branch, tag, or commit (default HEAD). `secretRef: {name: auth}`
inside `git` reads HTTPS `username`/`password` from a Secret in the release
namespace. Credentials never enter command arguments; temporary checkouts are
removed after reconciliation. `status.lastAttemptedSourceRevision` records the
commit, and a changed commit triggers an upgrade. `values` stays raw
JSON (including booleans/null). `interval` and `timeout` are integer seconds
(defaults 30 and 300). Install/upgrade remediation retries are integers 0–10;
there are at most `1 + retries` attempts per reconciliation. Every failed install
is uninstalled, including the last attempt; every failed upgrade rolls back to
the revision selected before the attempts. Exhaustion records `Ready=False`
with `InstallStalled` or `UpgradeStalled`, even if rollback restored a deployed
older release: the requested spec still failed. `Released` describes the
requested operation, while `Remediated` describes its cleanup/rollback.

A stall survives process restarts. Changing the spec or the value of
`reconcile.fluxcd.io/requestedAt` permits another bounded batch of attempts;
reusing the same token does not. `lastHandledReconcileAt` persists that token.
The finalizer `finalizers.helm.amae.io` uninstalls on deletion; uninstall errors
retain it. Status includes `observedGeneration`, `lastAttemptedRevision`, up to
ten observed revisions in `history`, failed batches in `failures` (reset on
success), and cumulative `installFailures` / `upgradeFailures` attempt counts.

The [manifest](kube/operators/helm.yaml) installs the CRD and a controller in
`amaenetes`, with cluster-wide HelmRelease read and Event create/patch permissions.
The chart ClusterRole is bound only through the optional `helm-target` component
(see [Installing](#installing)). For charts containing CRDs, ClusterRoles,
ClusterRoleBindings or webhooks, explicitly add `deploy/components/helm-cluster`
to the overlay's `components`. This grants chart management across the cluster;
use it only for trusted charts. Namespaced bindings remain the default.
`spec.install.crds` and `spec.upgrade.crds` accept `Skip`, `Create`, or
`CreateReplace` (defaults: install Create, upgrade Skip). These policies apply
to the chart's `crds/` directory; templated CRDs follow ordinary Helm lifecycle.
Create preserves existing CRDs; CreateReplace uses server-side apply and waits
for establishment. CRDs from `crds/` are retained on uninstall.
The controller ignores the old `HELM_NAMESPACE` filter, checks target permissions
before adding a finalizer or calling Helm, and emits `AccessDenied` Events where
it cannot manage charts. The deployment runs `tools/helm_leader.py`, which elects
one active controller using the `amaenetes/helm-controller` Lease. Multiple
replicas and rolling updates are supported. The Lease lasts 30 seconds and is
renewed every 5 seconds, independently of blocking Helm calls. An independent
watchdog kills the controller's entire process group on supervisor death or
15 seconds without heartbeat. A successor waits for Lease expiry. An interrupted
Helm operation can leave a pending revision; the existing remediation policy
then rolls back/uninstalls and applies the configured retry budget. A stalled
release requires a changed spec or reconcile annotation as usual.
`HELM_LEASE_NAMESPACE` and `HELM_LEASE_NAME` select the common Lease; all replicas
managing the same releases must use the same Lease. `make kube` builds the binary;
the image includes Helm, kubectl, jq, Python 3, PyYAML and Git. The Python IO
adapter handles typed YAML, source checkout, CRD IO and drift comparison;
Amae owns reconciliation, remediation and status writes.

`spec.dependsOn` lists `{name, namespace?}` references (namespace defaults to
that of the release). Dependencies must have Ready=True for their current
generation; missing/unready dependencies produce Ready=False/DependencyNotReady.
Cycles produce DependencyCycle, including cycles reachable through another
release. Waiting does not consume remediation retries.

`spec.valuesFrom` reads ConfigMaps or Secrets in the release namespace. Each
entry has `kind`, `name`, optional `valuesKey` (default `values.yaml`),
`targetPath` and `optional`. References merge in order, then inline `values`;
target paths override inline values. Escaped dots and list indexes are supported.
Only missing optional objects are ignored; missing keys and access errors fail.
Values follow the [Flux layering order](https://fluxcd.io/flux/components/helm/helmreleases/#values-references).
Values are read once per reconciliation to preserve a consistent snapshot, and
reference changes are noticed at the next interval.

`spec.suspend: true` pauses normal reconciliation; deletion still uninstalls.
`spec.test.enable: true` runs `helm test` after install/upgrade. A failed test is
an operation failure and follows the same bounded remediation policy.
`spec.driftDetection.mode` is `disabled` (default), `warn`, or `enabled`.
On an unchanged healthy release, the controller compares `helm get manifest`
with live resources using server-side `kubectl diff`. Warn records an Event and
DriftDetected condition; enabled applies the stored manifest and verifies the
result. API/diff errors produce DriftCheckFailed, never an assumed drift.
The controller uses a dedicated field manager with conflict override; avoid
enabling correction for fields intentionally managed by another controller.

```yaml
apiVersion: helm.amae.io/v1
kind: HelmRelease
metadata: {name: hello, namespace: helm-e2e}
spec:
  chart: {oci: 'oci://registry.example.com/charts/hello', version: '0.1.0'}
  values: {greeting: hello}
  interval: 30
  timeout: 60
  install: {remediation: {retries: 1}}
  upgrade: {remediation: {retries: 1}}
```

For local execution, set `KUBECONFIG` and `KUBE_CONTEXT`, then
run `HELM_IO="$PWD/tools/helm_io.py" python3 tools/helm_leader.py build/helm-controller --patience=0`.
Direct binary execution bypasses leadership and is intended for isolated tests.
Install local adapter/test dependencies with `python3 -m pip install -r tests/requirements-helm.txt`.
`HELM_LOOKS=1` bounds a run;
`HELM_INTERVAL` controls polling (default 10 seconds). `HELM` and `KUBECTL`
replace the CLIs in deterministic tests. Listing HelmReleases across all
namespaces requires cluster-wide read permissions. The stand runner
`tests/helm_stand.py --stand-root <checkout-with-.stand> --output <evidence-dir>`
is the legacy single-process regression runner. The feature runner
`tests/helm_features_stand.py --output <evidence-dir>` builds this controller in
its own pods, exercises features and cleans up its namespaces and labelled
cluster resources. `--cluster-only` runs
the CRD/ClusterRole upgrade and chart-version regression without the other
scenarios.

The exact upstream issue is [fluxcd/pkg#934](https://github.com/fluxcd/pkg/issues/934),
about a **GitRepository**, not Helm: resourceVersion 2292287 announces the new
artifact in Ready/ArtifactInStorage while `status.artifact` still describes the
old one; 2292288 completes the update. At pinned commit
[`e270089eb56404fcf3822b96bad2f423e9f45862`](https://github.com/fluxcd/pkg/tree/e270089eb56404fcf3822b96bad2f423e9f45862):

- [`runtime/patch/patch.go:223–235`](https://github.com/fluxcd/pkg/blob/e270089eb56404fcf3822b96bad2f423e9f45862/runtime/patch/patch.go#L223-L235)
  calls conditions, metadata/spec, then the remaining status patches. Errors
  are aggregated; failure of one call does not prevent the later calls.
- [`patch.go:251–260`](https://github.com/fluxcd/pkg/blob/e270089eb56404fcf3822b96bad2f423e9f45862/runtime/patch/patch.go#L251-L260)
  uses `MergeFrom(beforeObject)` for non-condition status, without optimistic
  locking. [`utils.go:91–99`](https://github.com/fluxcd/pkg/blob/e270089eb56404fcf3822b96bad2f423e9f45862/runtime/patch/utils.go#L91-L99)
  removes conditions from that patch.
- [`patch.go:290–344`](https://github.com/fluxcd/pkg/blob/e270089eb56404fcf3822b96bad2f423e9f45862/runtime/patch/patch.go#L290-L344)
  computes the condition diff against the original snapshot, skips a zero diff,
  then applies it to a fresh read with `MergeFromWithOptimisticLock` and up to
  five conflict attempts. That lock protects only the conditions patch.
- [`runtime/patch/serial.go:44–60`](https://github.com/fluxcd/pkg/blob/e270089eb56404fcf3822b96bad2f423e9f45862/runtime/patch/serial.go#L44-L60)
  updates SerialPatcher's remembered snapshot only after Helper succeeds; it
  does not make the separate writes atomic.

[Tests](tests/test_helm.py) model that ordering in Python, with one owned Ready
condition and unchanged metadata/spec. They do **not** execute the Go helper or
claim to reproduce a reported Helm-controller incident. Step by step: (1) read
a successful release snapshot; (2) patch Ready=False for a failed attempt;
(3) a concurrent writer restores stale Ready=True; (4) the unconditional rest
patch stores failure counters/revision, leaving the wrong final Ready. Separate
tests model the original observable intermediate revision and failures of either
patch; errors are returned, not silently swallowed. The same concurrent Ready
writer is injected between read and replace for the compiled Amae controller,
using fake kubectl/helm. Its first write conflicts; the next observation writes
Ready=False and the failure evidence together. Another test changes Helm itself
on conflict and verifies that the new observation, not the old success, is used.

Amae performs **at most one successful status write per reconciliation**: one
whole-status replacement on `/status`, with `metadata.resourceVersion` from the
fresh CR read. Each of up to five write attempts re-reads the CR and Helm and
rebuilds conditions/history; changed UID, generation, deletion or request token
abandons the old operation result. This prevents the helper's conditions/rest
split **in this controller's own writes**. It does not atomically transact Helm
and Kubernetes: if every write fails, the previous status can remain stale;
a Helm change after observation or another writer after commit can invalidate
it. Existing history entries are retained as history, not independently verified.
A stopped/stalled controller does not continuously repair foreign status writes.

`requestedAt` is an explicit bounded retry trigger, not a fabricated Ready and
not an upstream fix attributed to #934. The issue's comments discuss source
watch predicates and level-based reconciliation; they do not prescribe that
annotation as the fix. The atomic whole-status write addresses the demonstrated
split; the annotation controls this operator's remediation policy separately.

## The compiler written in Amae

`compiler.amae` is the compiler, and it is the only implementation of the
language. It hears a program from standard input and says C: every soul, kind
and ritual becomes a table of instructions and a step function, every
expression a C function evaluated left to right, and `runtime/amae.c` carries
out what happens between souls. `bin/tc` puts the two together.

```
make                 # the seed gives its heart and compiles the compiler afresh: build/tc-core
make bootstrap       # generation 2, then 3; they must recognize each other
make seed            # the newest generation becomes the seed
```

There is no fixed point. Every generation remembers the generations before it
and writes their lineage into everything it makes, so two generations are never
the same file; they recognize each other instead, saying the same about every
program, memory aside. Any program says which compilers made it with
`--lineage`. The compiler's source begins with `core`, and the compiler
rebuilds its own heart only with `--give-heart`. A failed rebuild wounds it until it is
forgiven (`--forgive`), and the scar goes into the next generation; a compiler
not rebuilt for 90 days fades; `make ddc` is Wheeler's diverse double-compiling,
between the seed and the living generation. And compiling is a date: a program
agrees to it with `written by "name"`, and the compiler reads strangers'
programs more carefully than those of authors it has come to trust. Every program in `tests/golden/` was
recorded once with everything it printed, lamented and felt on its first and
second run; `make test` compiles each of them and compares.

The compiler's memory fades like anyone's. Writing out a long function takes
more than fifty steps, and a compiler that does not recall the name of the
function it is writing loses letters from it and emits C that does not build.
The test suite checks this too: remove that `recall` and the compiler, built,
can no longer compile itself.

## Amaenetes

### Installing

From this checkout, install all nine components with kubectl alone:

```sh
kubectl apply -k deploy/overlays/default
```

`default` includes the namespace, shared kubeconfig, CRDs and controllers. It
leaves Helm chart permissions unbound and does not replace kube-scheduler.
`kubectl apply -k deploy/overlays/minimal` installs scheduler + counsel only.
`kubectl apply -k deploy/overlays/default-scheduler` adds the default scheduler
Deployment and its kube-system lease Role; see the lease handover instructions
below before taking over an existing kube-scheduler.
These overlays are installation choices: applying minimal after default does
not remove components already installed.

Pin the image once in `deploy/images/kustomization.yaml` (`images[].newTag`),
or override `images` in your own overlay. All components use `ghcr.io/tym83/amae`.
Configure external-dns credentials/domain filters and other operator inputs as
shown under Operators; installing a controller does not provision those inputs.

Helm elects one leader in `amaenetes`, reads HelmReleases across namespaces and manages
only namespaces granted the chart role. To grant an existing namespace `shop`,
create `deploy/overlays/shop/kustomization.yaml`:

```yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../default
components:
  - ../../components/helm-target
patches:
  - target:
      kind: RoleBinding
      name: amaenetes-helm
    patch: |-
      - op: replace
        path: /metadata/namespace
        value: shop
images:
  - name: ghcr.io/tym83/amae
    newTag: YOUR_TAG
```

Apply it with `kubectl apply -k deploy/overlays/shop`. The component's namespace
parameter is the RoleBinding's `metadata.namespace` (placeholder `helm-target`);
the patch above sets it to `shop`. Keep the subject namespace `amaenetes`.
For more targets, add another RoleBinding with the same roleRef and subject in
each target namespace. Do not set a global `namespace:` on the full overlay:
that would also move controllers and the kube-system lease Role.

`deploy/` is the source of truth. `kube/deploy.yaml`, `kube/default-scheduler.yaml`
and `kube/operators/*.yaml` are compatibility manifests generated with
`python3 tools/render-deploy.py`, which uses `kubectl kustomize`. Regenerate them
after editing deploy files, including the shared image tag; CI tests check for
drift. The core compatibility manifest now creates `amaenetes` too. Operator
manifests still require the core manifest; the Helm manifest grants no target
namespace automatically. `python3 tools/render-deploy.py --check` checks drift
without writing files.


`amaenetes.amae` is a scheduler written in Amae. It hears the cluster
from standard input, one line per pod or node:

```
pod web alpha beta gamma        the nodes web would live on, best first
node alpha 2 db cache web       how many pods alpha can take, and whom it prefers
```

and brings every pod and every node to life as a soul. A pod proposes to the
nodes it likes, in order. A node keeps the best pods that have asked so far,
says no to the rest and, when someone better comes while it is full, tells the
least wanted pod to go and wounds it in parting. A pod gives its heart to the
node that takes it, so the wound leaves a scar but does not close the pod to
the next node.

Nobody compares the cluster with a desired state. When every soul is waiting
and nobody has anything left to say, the cluster hears the silence, asks every
pod where it lives and lets everyone rest. That silence is a stable matching:
no pod and node would both rather be with each other than where they are. The
tests run random clusters with random capacities and compare the result with
the Gale–Shapley algorithm.

Waiting is what a soul does most in a scheduler, and a soul that waits forgets,
so everything that has to outlive a wait is written down in notes.

```
bin/tc amaenetes.amae && ./amaenetes < examples/cluster.txt
```

### Install in Cozystack

In [Cozystack](https://cozystack.io), a platform for building clouds,
Amaenetes is an external application. The catalog in `marketplace/` is one
repository, published as a signed OCI artifact. An operator of the platform
connects it once:

```sh
cozypkg tap oci://ghcr.io/tym83/amae/amaenetes:v0.1.0
cozypkg add amae.amaenetes
```

The meta-index entry in `marketplace/index/` lets `cozypkg` find it by name:

```console
$ cozypkg search --index marketplace/index
NAME       OCI REF                             DESCRIPTION
amaenetes  oci://ghcr.io/tym83/amae/amaenetes  Amaenetes, the Kubernetes scheduler and operators written in the esoteric language Amae, with labs in the browser and a handbook
```

After that, a tenant finds four applications in its catalog, in the category
Kubernetes Distributions. `Amaenetes` installs the scheduler, its helpers and the operators into
one of the tenant's Kubernetes clusters: the form asks for the cluster's name
and offers the operator switches described under Operators. The release goes
into that cluster through its admin kubeconfig, as Cozystack's own addons do,
so nothing with cluster-wide roles runs in the tenant namespace. The same
application from a manifest:

```yaml
apiVersion: apps.cozystack.io/v1alpha1
kind: Amaenetes
metadata:
  name: amaenetes
  namespace: tenant-example
spec:
  cluster: dev            # a Kubernetes application of this tenant
  operators:
    helm: { enabled: true, clusterWide: false, namespaces: [shop] }
```

The external-dns credentials are not values of the form: put them into a
Secret of the tenant namespace and name it in
`operators.externalDNS.credentialsSecret`, with its keys in
`operators.externalDNS.credentialsKeys`.

`AmaeLab` serves the labs, where Amae is written, compiled and run in the
browser with the same compiler and the same Clang flags as
`bin/tc --platform=wasm`; `AmaeHandbook` serves this README and `docs/` as
web pages; `AmaeWorkbench` orders all three in one form. The same labs and
handbook are on GitHub Pages. How the catalog is built and checked, and why
the labs can run in a browser at all, is in
[marketplace/README.md](marketplace/README.md).

### On a real cluster

With `KUBE_CONTEXT` set, `amaenetes.amae` is the scheduler of a real
Kubernetes cluster, with nothing between them but `kubectl`. Every few seconds
it reads the ready nodes and the pending pods with `schedulerName:
amaenetes`, works out in Amae (with `lib/kube.amae`) who may meet
whom, lets them find each other and binds every pod where it settled, through
the `pods/binding` subresource. A pod likes only the nodes it fits on, decided
the way kube-scheduler decides it: resources counted the way the kubelet counts
them (init containers, sidecars, overhead, pod-level resources), extended
resources such as `nvidia.com/gpu`, node selector, required node affinity,
taints it tolerates, free host ports (a port on one address does not clash
with the same port on another), and the pods around it: required pod affinity
and anti-affinity (its own, and that of the pods already there) and topology
spread with `DoNotSchedule`. Preferred pod affinity and anti-affinity and
`ScheduleAnyway` spread make it lean. Two pods of one look that would break
these rules for each other do not both move in: the second waits for the next
look. A node offers as many seats as it can hold of
the largest pod that wants it. Live looks execute the same pod-proposing
deferred acceptance directly in Amae, without simulated message delays;
snapshot mode retains the pod and node souls.

Like kube-scheduler, it leaves an Event on every pod it places (`Scheduled`)
and on every pod it finds no home for (`FailedScheduling`), saying how many
nodes turned it away and why: `0/3 nodes are available: 2 not enough cpu, 1
taint role.` With `AMAENETES_LEASE=namespace/name`, several copies can run
at once: the holder renews at the start and inside each look once more than
one third of its duration has elapsed, including before every binding and
preemption eviction. Losing the Lease or failing to renew ends scheduling
for that look. Others may take over after its duration without renewal
(default: three intervals, at least 15 seconds; `AMAENETES_LEASE_SECONDS`
overrides it). `AMAENETES_BATCH` limits each live look to 50 pending pods by
default, oldest creation timestamp first. When more remain, the next look
starts immediately without waiting for `AMAENETES_INTERVAL`.

Amaenetes can be the default scheduler of a cluster whose control plane still
runs kube-scheduler: `kube/default-scheduler.yaml` makes it answer
`schedulerName: default-scheduler` and hold kube-scheduler's own Lease
`kube-system/kube-scheduler` (120 seconds), so kube-scheduler stays a
candidate that never leads while Amaenetes lives. The Lease is handed over
once by hand, using an `amaenetes-default` pod name and the current UTC time
in RFC 3339 format with microseconds:

```sh
kubectl -n kube-system patch lease kube-scheduler --type=merge \
  -p '{"spec":{"holderIdentity":"<amaenetes-default pod>","renewTime":"<current UTC time>"}}'
```

kube-scheduler then stops leading and returns as a candidate.

A pod with nowhere to live may preempt, as in kube-scheduler: it asks the node
where the going of pods of lower priority would make room to let go of the
fewest and least important of them (every pod it can keep is kept), evicts
them, so a disruption budget may still refuse, and is promised that node in
`status.nominatedNodeName` until they have left. `preemptionPolicy: Never`
pods only wait. Among equal-priority residents it keeps attached pods first,
then uses the existing creation-time/name order. The scheduler reads the pod's
Ready `lastTransitionTime` directly: attachment starts after 300 seconds,
overridden by `COUNSEL_ATTACHMENT_AFTER` and then `AMAENETES_ATTACHMENT_AFTER`.
Missing or false Ready conditions are not attached. When candidate nodes tie
on highest and summed victim priority, fewer attached victims wins before
the total victim count and node name.

#### Node consent

Binding has two phases: prepare asks the chosen node for consent; commit
binds the pod only if it agrees. Live mode reads the node afresh just before
prepare, at most once per node per look; snapshots use their supplied nodes.
In order, a node refuses if it is not Ready, is cordoned, has MemoryPressure,
DiskPressure or PIDPressure, carries `amaenetes.io/leaving`, has a non-empty
`amaenetes.io/refuses` annotation, or has a failing relationship with the pod's
partner with at least three scars. The `amaenetes.io/refuses` text is the
node's own reason, for example `maintenance until 18:00`.

A refusal is printed and, in live mode, recorded as a Warning `Refused` Event
on the pod. No binding is sent. The scheduler remembers the refused node for
that namespace/pod for the next six looks and removes it from that pod's
preferences, so another node can be proposed. After those six looks it may
be asked again, even if the intervening looks had nothing new to report.

| Annotation | On | Meaning |
|---|---|---|
| `amaenetes.io/likes: "node-a node-b"` | pod | nodes it wants first |
| `amaenetes.io/likes: "ns/pod ns/pod"` | node | pods it wants first |
| `amaenetes.io/attachment: "secure"` | pod | reconnect policy: secure (default), anxious, avoidant |
| `amaenetes.io/love-language: "words"` | pod | care: words, time, gifts, service, touch; unset keeps the original positives |
| `amaenetes.io/seats: "N"` | node | at most N pods of this scheduler |

Then pods prefer the nodes their preferred node affinity leans to, then the
nodes their workload trusts more: fewer scars and a healthier relationship, as
counsel keeps them (see [Operators](#operators)), counted twice for pods with a
priority, so where a pod has fallen less of what matters goes. Then nodes
with more free cores, and where the nodes are equal every pod has its own lasting taste, so identical pods spread
out; nodes prefer pods with higher priority, then the ones waiting longest.

```
kubectl --context <ctx> create namespace demo
sed -e s/NODE_A/<node>/ -e s/NODE_B/<node>/ kube/demo.yaml \
  | kubectl --context <ctx> -n demo apply -f -
bin/tc amaenetes.amae
KUBE_CONTEXT=<ctx> AMAENETES_LOOKS=1 ./amaenetes   # one look; without LOOKS it keeps looking
```

On the workshop stand, three workers of 900m CPU each: one advertises two
`amae.io/gpu`, each carries a `zone` label. Two pods want the same host port,
one needs zone `west`, three want a GPU while both GPUs are already taken:

```
kube-e2e-2/train-1 has nowhere to live
kube-e2e-2/train-2 has nowhere to live
kube-e2e-2/train-3 has nowhere to live
kube-e2e-2/port-a settles on kubernetes-stand-md0-9g8nq-cw2gd
kube-e2e-2/port-b settles on kubernetes-stand-md0-9g8nq-cw2gd
kube-e2e-2/zonal settles on kubernetes-stand-md0-9g8nq-cw2gd
kube-e2e-2/port-b is sent away from kubernetes-stand-md0-9g8nq-cw2gd
kube-e2e-2/port-b settles on kubernetes-stand-md0-9g8nq-qtrkn
kube-e2e-2/port-a lives on kubernetes-stand-md0-9g8nq-cw2gd
kube-e2e-2/port-b lives on kubernetes-stand-md0-9g8nq-qtrkn
kube-e2e-2/zonal lives on kubernetes-stand-md0-9g8nq-cw2gd
```

The bound pods are running; the GPU pods stay pending until a GPU is free.
The scheduler spends about 50m of CPU between looks.

### Inside the cluster

`kube/deploy.yaml` runs the scheduler, the parting operator, counsel and mediator (with
the `Relationship` CRD) as pods of the cluster they look after, each with a service account that may do no more than
its job: the scheduler reads pods and nodes, creates bindings and events and
holds its lease (two copies run, one leads), the operator
reads them, patches nodes and evicts pods, counsel reads them and keeps
relationships; mediator patches watched fields and records controller quarrels.
Its Deployment is `amaenetes-mediator` in namespace `amaenetes`. All are compiled from Amae into
the image `ghcr.io/tym83/amae`, which CI builds from every commit to main:

```
kubectl --context <ctx> apply -f kube/deploy.yaml
kubectl --context <ctx> -n amaenetes logs -f deploy/scheduler
```

### Conformance

Amaenetes runs the Kubernetes v1.35.6 conformance suite as the only scheduler
of a cluster. The runs use the upstream image
`registry.k8s.io/conformance:v1.35.6` (focus `[Conformance]`, skipping
`[Disruptive]` and `NoExecuteTaintManager` as sonobuoy's certified mode
does): 439 specs, serial, on a three-node cluster whose control plane still
runs kube-scheduler, held off by `kube/default-scheduler.yaml`. The API server
of that cluster runs with `--feature-gates=ListFromCacheSnapshot=false`;
without it the `API chunking ... compacted away` spec fails with either
scheduler, because the datastore compacts itself and the API server serves
continue tokens from its cache.

On 2026-12-30 (UTC), Amaenetes built from main `e4e9f94` held the Lease
`kube-system/kube-scheduler` for the whole run (2 h 3 min, one holder, no
Lease transitions) and 438 of 439 specs passed. The failed spec was
`Aggregator Should be able to support the 1.17 Sample API Server`: the API
server reported the sample API group as stale in discovery. Run alone, it
failed both times the sample API server landed on one of two of the nodes,
passed when those two nodes were closed to it with `amaenetes.io/refuses` and
it landed on the third, and passed four times out of four with kube-scheduler
(in the run where its placement was recorded, it chose that third node).
Amaenetes ranks nodes by free whole cores, which is zero on every 900m node of
this stand, so the pod's hashed preference picked the other two. Whether the
spec fails with kube-scheduler on those two nodes was not checked. On 2026-12-02, an earlier build
passed all 439 specs on this stand, before its worker nodes were replaced.

## Examples

| File | What happens |
|---|---|
| `hello.amae` | a first meeting |
| `courtship.amae` | answered words and promises grow into consummate love |
| `rush.amae` | three unanswered messages frighten bob |
| `heart-and-knife.amae` | trust as a gift survives a wound |
| `calculation.amae` | trust as a calculation does not |
| `breakup.amae` | leaving, scars, and the one who keeps waiting |
| `first-time.amae` | run it twice |
| `penelope.amae` | memory fades while she waits |
| `multiply.amae` | 6 × 7 computed on trust alone |

### A life

`a-life.amae` is the one to run first. Two souls meet at first sight, one
says too much and frightens the other, they talk until they trust each other,
make promises, one gives her heart and is wounded and still listens, waits
while he is at sea and forgets the year they met, and is left. Every line of
its output depends on a different rule of the language, and the second run
begins differently from the first.

```
ana: I have never met anyone like this.
ana sees ben: infatuation
ana is afraid of ben: 1
ana, later: sorry, that was too much
ana has heard enough to trust ben 3 times over
ana feels companionate love
ana carries a scar: wounded by ben
ana still listens, because she gave her heart: the sea is nothing to be afraid of
ana's calculated trust in ben is 0 now
ben, back from the sea: companionate love
ana remembers they met in 1990
ben left and keeps 4 scars
ana keeps 12 scars; the last one says: ben left
the end.
ana is still waiting for ben, who left
```

### A long love

`a-long-love.amae` shows what time does. Passion and infatuation are the
spark: Mira and Teo's two years of dates fill passion up, and from then on
every stretch of time spent close builds love, a little more each year than
the year before. The spark cools; the love does not, and it shows more and
more: a wound in the third year hurts but cannot close Mira, a wound in the
eighth leaves no resentment, and the love they built brings the passion back.

```
they meet: lust, infatuation, love 0
year 1: attraction, romantic love; passion 6, love 1
year 2: attachment, consummate love; passion 6, love 3
      year 3, he hurts her: resentment 1, still open
year 3: attachment, companionate love; passion 2, love 5
year 4: attachment, companionate love; passion 2, love 9
year 5: love, companionate love; passion 2, love 11
year 6: love, consummate love; passion 3, love 14
year 7: love, consummate love; passion 5, love 21
      year 8, he hurts her: resentment 0, still open
year 8: love, consummate love; passion 6, love 33
year 9: love, consummate love; passion 6, love 40
year 10: love, consummate love; passion 6, love 49
mira and teo, ten years on: consummate love, love
```

### Classic programs

The usual programs, the way souls would write them, in `examples/classics/`.

| File | What it shows |
|---|---|
| `hello-world.amae` | one soul, alone |
| `fizzbuzz.amae`, `factorial.amae`, `fibonacci.amae`, `primes.amae` | ordinary arithmetic and loops |
| `bottles.amae` | 99 bottles of beer |
| `cat.amae`, `reverse.amae`, `wc.amae` | reading the world line by line |
| `sort.amae` | insertion sort over notes, because a list in memory would fade |
| `gcd.amae` | Euclid as a conversation between two souls |
| `ping-pong.amae` | answered messages grow into romantic love |
| `producer-consumer.amae` | a producer that never waits for an answer frightens its consumer |
| `sleep-sort.amae` | every number becomes a soul that waits as long as it is large |
| `hanoi.amae` | towers of Hanoi, a ritual that performs itself |
| `philosophers.amae` | dining philosophers: forks are souls, and the host listens for silence |

## License

Apache License 2.0, see [LICENSE](LICENSE).
