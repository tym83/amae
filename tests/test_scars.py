"""Scars: boundary steps, bounded storage, SHA choice and new experience."""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "runtime/amae.c"
static Value gentle(World *w, Soul *s) { return t_cstr("gentle"); }
static Value parted(World *w, Soul *s) { return t_cstr("parted"); }
static Program program;
static World world;
static Soul *soul(const char *name) { return new_soul(&world, name, strlen(name), -1); }
static Rel *pair(Soul *a, Soul *b) { Rel *r = rel(&world,a,b); r->met=1; return r; }
static Rel *scar(Soul *a, const char *name, int brightness, int permanent) {
    Soul *b=soul(name); Rel *r=pair(a,b);
    for (int n=0;;n++) {
        char text[40]; snprintf(text,sizeof text,"word-%d",n);
        echo_hear(r,a,t_cstr(text));
        wound_make(&world,a,b,r,0,brightness);
        if (r->wound.unhealing==permanent) break;
        wound_forget(a,a->nwounds-1);
    }
    r->ended=1;
    return r;
}
int main(void) {
    world.p=&program;
    Soul *a=soul("keeper"); Soul *b=soul("voice"); Rel *r=pair(a,b);
    size_t peak=0;
    for (int n=0;n<100000;n++) {
        a->step=n; echo_hear(r,a,t_int(n)); scars_now(a);
        size_t live=r->heard.n;
        if(live>peak) peak=live;
        assert(live<=50); assert(r->heard.cap<=64);
    }
    a->step+=50; scars_now(a); assert(r->heard.n==0);
    printf("echo: peak %zu over 100000 steps; idle retained 0\n",peak);
    Rel *f=scar(a,"fading",4,0); int64_t start=a->step;
    a->step=start+199; scars_now(a); assert(f->wound.b==4 && !f->wound.feeling);
    a->step=start+200; scars_now(a); assert(f->wound.b==3);
    a->step=start+350; scars_now(a); assert(f->wound.b==2 && f->wound.feeling && !f->wound.has_words);
    a->step=start+500; scars_now(a); assert(!f->wound.on);
    puts("time: detailed 4 -> detailed 3 -> feeling 2 -> healed 0");
    f=scar(a,"love-fades",4,0); Rel *t=pair(a,soul("gentle"));
    for(int n=0;n<4;n++) {
        t->love++; love_grew(a,t);
        if(n==0) assert(f->wound.b==3 && !f->wound.feeling);
        if(n==1) assert(f->wound.b==2 && f->wound.feeling && !f->wound.has_words);
    }
    assert(!f->wound.on); puts("new love: healed after four growths");
    Rel *u=scar(a,"unhealing",10,1);
    a->step+=100000; scars_now(a); love_grew(a,t);
    assert(u->wound.b==10 && !u->wound.feeling);
    assert(trust_cap(a,t)==8);
    Ins warm={.op=OP_WARM,.target=gentle};
    t_feel(&world,a,&warm); assert(t->trust==0);
    t_feel(&world,a,&warm); assert(t->trust==1);
    for(int n=0;n<30;n++) t_feel(&world,a,&warm);
    assert(t->trust==8);
    for(int n=0;n<2;n++) {t->g_warmed=1; assert(stretch_love(a,t)==n);}
    assert(trust_cap(a,t)==9);
    Rel *other=pair(a,soul("another")); assert(trust_cap(a,other)==8);
    wounded_by(a,t); assert(trust_cap(a,t)==8);
    t->love=5; love_grew(a,t); assert(u->wound.eased_by<0);
    other->love=5; love_grew(a,other); assert(u->wound.eased_by==other->b);
    assert(trust_cap(a,t)==INT64_MAX);
    feelings(&world);
    wounded_by(a,other); assert(u->wound.eased_by<0 && trust_cap(a,t)==8);
    puts("guardedness: cap 8 -> 9; other 8; wound resets; love eases; wound restores");
    scar(a,"second",10,1); scar(a,"third",10,1); scar(a,"fourth",10,1);
    assert(!u->wound.unhealing && u->wound.b==10 && !u->wound.feeling);
    int count=0; for(size_t i=0;i<a->nwounds;i++) count+=a->wounds[i]->wound.unhealing;
    assert(count==3); puts("fourth: oldest equal scar now fades; three unhealing remain");
    Soul *x=soul("ending"), *y=soul("staying"); Rel *xy=pair(x,y), *yx=pair(y,x);
    xy->passion=2; yx->passion=2;
    list_push(&yx->scars,t_cstr("wounded by ending"));
    echo_hear(yx,y,t_cstr("heard before"));
    soul_ends(&world,x);
    assert(!xy->ended && !yx->ended && yx->scars.n==1);
    puts("ending alone: the relationship and its small scars stay");
    Letter unread[2]={{.from=x->id,.v=t_cstr("first letter")},{.from=x->id,.v=t_cstr("last letter")}};
    y->letters=unread; y->nletters=y->capletters=2;
    soul_ends(&world,y);
    assert(xy->ended && yx->ended && !yx->scars.n && unread[0].read && unread[1].read);
    assert(yx->wound.b0==6 && xy->wound.b0==2 && xy->wound.left && !yx->wound.left);
    Value told=t_scar(&world,y,t_int(1),t_cstr("ending"));
    assert(told.n==24 && !memcmp(told.s,"ending left: last letter",24));
    printf("unread letters: one large scar per side, B0 2 and 6, %.*s\n",(int)told.n,told.s);
    y->letters=NULL; y->nletters=y->capletters=0;
    Soul *p=soul("parting"), *q=soul("parted"); Rel *pq=pair(p,q), *qp=pair(q,p);
    pq->passion=3; qp->passion=3; pq->commitment=1;
    list_push(&qp->scars,t_cstr("wounded by parting"));
    echo_hear(qp,q,t_cstr("I have to go"));
    Ins leave={.op=OP_LEAVE,.target=parted};
    t_feel(&world,p,&leave);
    assert(pq->ended && qp->ended && !qp->scars.n && pq->left);
    assert(qp->wound.b0==3*(2+1+1) && pq->wound.b0==4);
    Value left=t_scar(&world,q,t_int(1),t_cstr("parting"));
    printf("leaving: %.*s, B0 %lld and %lld\n",(int)left.n,left.s,(long long)qp->wound.b0,(long long)pq->wound.b0);
    feelings(&world);
    return 0;
}
'''


def checked(args, **kwargs):
    p = subprocess.Popen(args, start_new_session=True, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, **kwargs)
    try:
        out, err = p.communicate(timeout=180)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        raise
    if p.returncode:
        raise AssertionError(f'{args}: {p.returncode}\n{out}\n{err}')
    return out, err


class Scars(unittest.TestCase):
    def test_runtime_boundaries_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'scars.c'
            src.write_text(HARNESS)
            binary = str(Path(d) / 'scars')
            checked([os.environ.get('CC', 'cc'), '-std=c11', '-D_DEFAULT_SOURCE',
                     '-D_POSIX_C_SOURCE=200809L', '-O1', '-I'+str(ROOT),
                     str(src), '-lm', '-o', binary])
            first = checked([binary])
            self.assertEqual(first, checked([binary]))
            self.assertIn('peak 50 over 100000 steps', first[0])
            self.assertIn('guarded by', first[1])
            self.assertIn('unhealing', first[1])
            self.assertIn('eased by another', first[1])
            self.assertIn('ending alone: the relationship and its small scars stay', first[0])
            self.assertIn('unread letters: one large scar per side, B0 2 and 6, ending left: last letter', first[0])
            self.assertIn('leaving: parting left: I have to go, B0 12 and 4', first[0])
            print(first[0], end='')

    def test_snapshot_moves(self):
        import importlib.util
        helper = ROOT / 'tests/kernel/test_wasm_interp.py'
        spec = importlib.util.spec_from_file_location('scars_moves', helper)
        moves = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(moves)
        if not moves.programs.tools_present():
            self.skipTest('wasm hosts are not built; run again after make wasm-hosts')
        case = ROOT / 'tests/golden/scars-snapshot'
        module, _ = moves.programs.golden_module(case)
        self.assertIsNotNone(module)
        args = ['--feelings']
        expected = moves.host('wasm3', [module, *args])
        self.assertEqual(expected[2], 0, expected)
        self.assertIn(b'unhealing', expected[1])
        with tempfile.TemporaryDirectory() as tmp:
            for first, second in [('wasm3', 'wamr'), ('wasm3', 'amae'), ('wamr', 'amae')]:
                work = Path(tmp) / (first + second)
                work.mkdir()
                out, err, code, snaps = moves.alternate(
                    first, second, module, ['--budget=1', '--runs=0'], args, work)
                self.assertEqual((out, err, code), expected)
                self.assertGreater(len(snaps), 2)
                print(f'scar snapshot {first} <-> {second}: {len(snaps)} snapshots')

    def test_contextual_pain(self):
        from test_amae import run, setUpModule
        setUpModule()
        result = run('''written by "scars"
soul a
    let pain = 7
    say pain
end
soul b
    say pain of a
end
''')
        self.assertEqual(result.code, 0, result.err)
        self.assertEqual(result.lines, ['0', '7'])


if __name__ == '__main__':
    unittest.main()
