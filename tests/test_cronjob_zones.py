"""The CronJob scheduler's time zones and schedules, checked with Go.

tests/cron/robfig.json.gz records what Go's time package and
robfig/cron/v3 v3.0.1, the scheduler of kube-controller-manager, compute for
the TZif files of tests/cron/zoneinfo: offsets, time.Date of wall times near
transitions and Schedule.Next. The Amae operator's zone library and cron
port must give the same numbers for every one of them.
"""
import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('AMAE_TEST_ROOT', Path(__file__).resolve().parents[1]))
CRON = ROOT / 'tests' / 'cron'

CHECKER = '''soul check_zones
    let checked = 0
    let wrong = 0
    hear world into text
    while text != 0
        let case_ = meaning of text
        perform zone_load with case_["name"] into zone
        if place of "error" in zone > 0
            say "cannot load " + case_["name"] + ": " + zone["error"]
            wrong = wrong + 1
        else
            let i = 1
            while i <= length of case_["offsets"]
                let o = case_["offsets"][i]
                perform zone_lookup with zone, o[1] into found
                if found[1] != o[2]
                    say case_["name"] + " offset at " + o[1] + ": " + found[1] + " instead of " + o[2]
                    wrong = wrong + 1
                end
                checked = checked + 1
                recall case_ zone checked wrong i
                i = i + 1
            end
            i = 1
            while i <= length of case_["dates"]
                let w = case_["dates"][i]
                let wall = [w[1], w[2], w[3], w[4], w[5], w[6]]
                perform zone_date with zone, wall into unix
                if unix != w[7]
                    say case_["name"] + " date " + json of w + ": " + unix
                    wrong = wrong + 1
                end
                checked = checked + 1
                recall case_ zone checked wrong i
                i = i + 1
            end
            i = 1
            while i <= length of case_["next"]
                let n = case_["next"][i]
                perform cron_schedule with n[1], zone into sched
                if place of "error" in sched > 0
                    say case_["name"] + " cannot parse " + n[1] + ": " + sched["error"]
                    wrong = wrong + 1
                else
                    let at = n[2]
                    let k = 1
                    while k <= length of n[3]
                        perform cron_next with sched, at into at
                        if at != n[3][k]
                            say case_["name"] + " " + n[1] + " from " + n[2] + " step " + k + ": " + at + " instead of " + n[3][k]
                            wrong = wrong + 1
                            k = length of n[3]
                        end
                        checked = checked + 1
                        recall case_ zone checked wrong i n sched at k
                        k = k + 1
                    end
                end
                recall case_ zone checked wrong i
                i = i + 1
            end
        end
        recall checked wrong
        hear world into text
    end
    say "checked " + checked + ", wrong " + wrong
end
'''

# robfig's own parse errors and descriptors, as kube-controller-manager
# reports them in UnparseableSchedule events.
ERRORS = [
    ('* * * *', 'expected exactly 5 fields, found 4: [* * * *]'),
    ('* * * * * *', 'expected exactly 5 fields, found 6: [* * * * * *]'),
    ('60 * * * *', 'end of range (60) above maximum (59): 60'),
    ('*/0 * * * *', 'step of range should be a positive number: */0'),
    ('0 24 * * *', 'end of range (24) above maximum (23): 24'),
    ('0 0 0 * *', 'beginning of range (0) below minimum (1): 0'),
    ('0 0 * 13 *', 'end of range (13) above maximum (12): 13'),
    ('0 0 * * 7', 'end of range (7) above maximum (6): 7'),
    ('0 0 * * mo', 'failed to parse int from mo: strconv.Atoi: parsing "mo": invalid syntax'),
    ('2-1 * * * *', 'beginning of range (2) beyond end of range (1): 2-1'),
    ('*/-2 * * * *', 'negative number (-2) not allowed: -2'),
    ('1-2-3 * * * *', 'too many hyphens: 1-2-3'),
    ('1/2/3 * * * *', 'too many slashes: 1/2/3'),
    ('@every', 'unrecognized descriptor: @every'),
    ('@every 1x', 'failed to parse duration @every 1x: time: unknown unit "x" in duration "1x"'),
    ('@every 5', 'failed to parse duration @every 5: time: missing unit in duration "5"'),
    ('@reboot', 'unrecognized descriptor: @reboot'),
    ('', 'empty spec string'),
    ('TZ=Mars/Olympus * * * * *', 'provided bad location Mars/Olympus: unknown time zone Mars/Olympus'),
    ('CRON_TZ=../etc/passwd * * * * *', 'provided bad location ../etc/passwd: time: invalid location name'),
]


class Zones(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        directory = Path(cls.tmp.name)
        source = (ROOT / 'operators' / 'cronjob.amae').read_text().split('soul cronjob\n')[0]
        (directory / 'check.amae').write_text(source + CHECKER)
        env = dict(os.environ, AMAE_MEMORY=str(directory / 'memory'), AMAE_HISTORY=str(directory / 'history'))
        env.pop('AMAE_PLATFORM', None)
        result = subprocess.run([str(ROOT / 'bin/tc'), 'check.amae', '-o', 'check'], cwd=directory,
                                env=env, capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        cls.binary = directory / 'check'
        cls.env = env
        with gzip.open(CRON / 'robfig.json.gz', 'rt') as f:
            cls.fixture = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, flavor):
        cases = [z for z in self.fixture if z['flavor'] == flavor]
        self.assertGreaterEqual(len(cases), 12)
        lines = []
        expected = 0
        for z in cases:
            lines.append(json.dumps({
                'name': z['name'],
                'offsets': [[o['at'], o['offset']] for o in z['offsets']],
                'dates': [d['wall'] + [d['unix']] for d in z['dates']],
                'next': [[n['schedule'], n['start'], n['next']] for n in z['next']]}))
            expected += len(z['offsets']) + len(z['dates']) + sum(len(n['next']) for n in z['next'])
        result = subprocess.run([str(self.binary), '--patience=0'], input='\n'.join(lines) + '\n',
                                env=dict(self.env, CRONJOB_ZONEINFO=str(CRON / 'zoneinfo' / flavor)),
                                capture_output=True, text=True, timeout=1800)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout.splitlines()
        self.assertEqual(out[-1], f'checked {expected}, wrong 0', '\n'.join(out[:40]))
        print(f'{flavor}: {expected} values agree with Go', flush=True)

    def test_fat_tzif(self):
        self.check('fat')

    def test_slim_tzif_and_footer_rules(self):
        self.check('slim')

    def test_robfig_errors(self):
        source = (ROOT / 'operators' / 'cronjob.amae').read_text().split('soul cronjob\n')[0]
        program = source + '''soul errors
    perform zone_utc into utc
    hear world into text
    while text != 0
        perform cron_schedule with meaning of text, utc into sched
        perform field with sched, "error", "accepted" into why
        say why
        recall utc
        hear world into text
    end
end
'''
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'errors.amae').write_text(program)
            built = subprocess.run([str(ROOT / 'bin/tc'), 'errors.amae', '-o', 'errors'], cwd=d,
                                   env=self.env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(Path(d) / 'errors'), '--patience=0'],
                                    input=''.join(json.dumps(e[0]) + '\n' for e in ERRORS),
                                    env=dict(self.env, CRONJOB_ZONEINFO=str(CRON / 'zoneinfo' / 'fat')),
                                    capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [e[1] for e in ERRORS])


if __name__ == '__main__':
    unittest.main()
