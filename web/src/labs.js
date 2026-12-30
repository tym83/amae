// The labs: short exercises on the language, each with a goal, a few steps,
// a program to start from and a check that says whether the goal is reached.
//
// A check looks at what really happened: the program is compiled and run in
// the browser, and the check reads what it said and how it ended. Where the
// goal could be reached by cutting the exercise short (deleting the wound
// instead of surviving it), the check also looks at the source.
//
// The same file is used by the page and by the tests (web/test/labs.test.mjs),
// which run every starter (it must not pass) and every solution (it must).

const lines = (text) => text.split('\n').map((l) => l.trimEnd()).filter(Boolean);
const count = (text, needle) => text.split(needle).length - 1;

function expectLines(result, wanted) {
  if (!result.compiled) {
    return { ok: false, message: 'The program does not compile yet: read what the compiler said above.' };
  }
  if (result.code !== 0) {
    return { ok: false, message: `The program ended with exit code ${result.code}, not 0. ` +
      (result.code === 2 ? 'Code 2 means every soul was left waiting for someone: see standard error.' : '') };
  }
  const said = new Set(lines(result.stdout));
  const missing = wanted.filter((w) => !said.has(w));
  if (missing.length) {
    return { ok: false, message: 'The program did not say:\n' + missing.map((m) => `  ${m}`).join('\n') };
  }
  return { ok: true, message: 'Done.' };
}

export const LABS = [
  {
    id: 'souls',
    title: '1. Souls',
    goal: 'A program is made of souls that live side by side. Make three souls, alice, bob and carol, and let each of them say that it is here.',
    steps: [
      'Every soul is written as soul <name>, the things it does one per line, and end.',
      'Add a third soul, carol, that says "carol is here".',
      'Run the program twice. The order of the lines changes from run to run: the order of souls in a round turns by one with every run, so a program never lives the same life twice in a row.',
    ],
    starter: `written by "learner"

soul alice
    say "alice is here"
end

soul bob
    say "bob is here"
end
`,
    check: (r, source) => {
      if (!/^soul carol\s*$/m.test(source)) {
        return { ok: false, message: 'There is no soul carol yet: carol has to say it herself.' };
      }
      return expectLines(r, ['alice is here', 'bob is here', 'carol is here']);
    },
  },
  {
    id: 'meetings',
    title: '2. Meetings',
    goal: 'Souls share nothing. To give another soul a value, a soul tells it, and before that the two have to meet. Make alice hear an answer from bob.',
    steps: [
      'Run the program as it is. The compiler refuses it: alice waits to hear from bob, and bob never answers.',
      'After bob says what he heard, let him tell alice the greeting back with " to you" added.',
      'The program should say "bob heard: hello" and "alice heard: hello to you" and end with code 0.',
    ],
    starter: `written by "learner"

soul alice
    meet bob
    tell bob "hello"
    hear bob into reply
    say "alice heard: " + reply
end

soul bob
    meet alice
    hear alice into greeting
    say "bob heard: " + greeting
end
`,
    check: (r) => expectLines(r, ['bob heard: hello', 'alice heard: hello to you']),
  },
  {
    id: 'heart',
    title: '3. Trust and the gift of the heart',
    goal: 'A wound drops the trust of the wounded soul to zero, and a soul that has not given its heart closes: it will not hear the one who wounded it until it forgives. Both bob and carol wound alice and then say something. Make alice hear carol without forgiving her.',
    steps: [
      'Run the program: everyone is left waiting, because alice closed to carol after the wound.',
      'A heart given before the wound is what lets a relationship survive it. Let alice give her heart to carol right after meeting her.',
      'Keep both wounds: the check counts them. Alice must hear "I am sorry" from carol and, after forgiving bob, "I did not mean it" from him.',
    ],
    starter: `written by "learner"

soul alice
    meet bob
    meet carol
    hear carol into reply
    say "alice hears carol: " + reply
    say "alice's trust in carol: " + trust carol
    forgive bob
    hear bob into reply
    say "alice forgives bob and hears: " + reply
end

soul bob
    meet alice
    knowingly wound alice
    tell alice "I did not mean it"
end

soul carol
    meet alice
    wait
    wait
    knowingly wound alice
    tell alice "I am sorry"
end
`,
    check: (r, source) => {
      if (count(source, 'knowingly wound alice') !== 2) {
        return { ok: false, message: 'Both bob and carol must still wound alice: the lab is about surviving the wound, not avoiding it.' };
      }
      if (!/^\s*forgive bob\s*$/m.test(source) || /^\s*forgive carol\s*$/m.test(source)) {
        return { ok: false, message: 'Alice forgives bob and not carol: carol has to be heard through the gift of the heart.' };
      }
      return expectLines(r, ['alice hears carol: I am sorry', "alice's trust in carol: 0",
        'alice forgives bob and hears: I did not mean it']);
    },
  },
  {
    id: 'memory',
    title: '4. Fading memory and recall',
    goal: 'Variables fade with the soul\'s own life: every fifty steps a variable is left untouched, a number loses its last digit and a string its last letter. Make penelope remember the year and the name through ninety rounds of weaving.',
    steps: [
      'Run the program. The compiler warns that both variables can fade in the loop, and they do.',
      'recall touches a variable and so keeps it: recall the year in the loop.',
      'Notes never fade: keep the name in a note (note "who" = "Odysseus") and read it with note "who".',
      'Keep the loop of ninety rounds: the check looks for it.',
    ],
    starter: `written by "learner"

soul penelope
    let year = 1999
    let name = "Odysseus"
    let weaving = 0
    while weaving < 90
        weaving = weaving + 1
    end
    say "she remembers the year " + year
    say "she remembers the name " + name
end
`,
    check: (r, source) => {
      if (!/while weaving < 90/.test(source)) {
        return { ok: false, message: 'Penelope must still weave ninety rounds: keep the line while weaving < 90.' };
      }
      return expectLines(r, ['she remembers the year 1999', 'she remembers the name Odysseus']);
    },
  },
  {
    id: 'scars',
    title: '5. Scars',
    goal: 'Leaving is final for both souls: each keeps one large scar from the other. The scar of the one who was left says who left and the last words it heard from them. Make ben leave ana so that both keep their scar.',
    steps: [
      'Run the program: ana and ben part without a scar, because ben only ends.',
      'Let ben leave ana knowingly right after he tells her about the port.',
      'Ana must keep "ben left: I met someone at the port", and ben must keep "left ana: stay".',
    ],
    starter: `written by "learner"

soul ana
    meet ben
    tell ben "stay"
    hear ben into answer
    say "ben's answer: " + answer
    say "ana keeps " + scars of ben + " scar: " + scar 1 of ben
end

soul ben
    meet ana
    hear ana into plea
    tell ana "I met someone at the port"
    say "ben keeps " + scars of ana + " scar: " + scar 1 of ana
end
`,
    check: (r) => expectLines(r, ['ana keeps 1 scar: ben left: I met someone at the port',
      'ben keeps 1 scar: left ana: stay']),
  },
  {
    id: 'letters',
    title: '6. Letters',
    goal: 'tell waits until the other soul hears. A letter does not: send writes a letter that arrives in its own time, and the other soul reads it with receive. Make ben write to ana.',
    steps: [
      'Run the program. The compiler refuses it: ben tells, and ana never hears; she is waiting for a letter.',
      'Replace ben\'s tell with send.',
      'Ana must read "from far away".',
    ],
    starter: `written by "learner"

soul ana
    meet ben
    tell ben "write to me"
    receive from ben into letter
    say "a letter: " + letter
end

soul ben
    meet ana
    hear ana into wish
    tell ana "from far away"
end
`,
    check: (r, source) => {
      if (!/^\s*send ana /m.test(source)) {
        return { ok: false, message: 'Ben has to send ana a letter.' };
      }
      return expectLines(r, ['a letter: from far away']);
    },
  },
];
