// Command robfig_fixture records what Go's time package and
// github.com/robfig/cron/v3, the scheduler kube-controller-manager uses for
// batch/v1 CronJobs, compute for the TZif files in zoneinfo/: UTC offsets,
// time.Date of wall times near transitions, and Schedule.Next. The
// recording, robfig.json.gz, is the reference tests/test_cronjob_zones.py
// checks the Amae scheduler with. Regenerate it in a module that requires
// github.com/robfig/cron/v3 v3.0.1, the version Kubernetes 1.35 vendors,
// with this directory's zoneinfo/ beside the program:
//
//	go run robfig_fixture.go | gzip -9 -n > robfig.json.gz
//
// zoneinfo/fat holds the TZif files of tzdata 2026f, zoneinfo/slim the same
// zones built with zic -b slim, which leaves the future to the footer rule.
//
//go:build ignore

package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"time"

	"github.com/robfig/cron/v3"
)

type offset struct {
	At     int64 `json:"at"`
	Offset int   `json:"offset"`
}

type date struct {
	Wall [6]int `json:"wall"`
	Unix int64  `json:"unix"`
}

type next struct {
	Schedule string  `json:"schedule"`
	Start    int64   `json:"start"`
	Next     []int64 `json:"next"`
}

type zone struct {
	Flavor  string   `json:"flavor"`
	Name    string   `json:"name"`
	Offsets []offset `json:"offsets"`
	Dates   []date   `json:"dates"`
	Next    []next   `json:"next"`
}

var schedules = []string{"* * * * *", "*/7 * * * *", "30 2 * * *", "0 * * * *", "15 1,2,3 * * *",
	"0 0 * * *", "0 0 1 * *", "0 12 * * 1-5", "59 23 31 12 *", "0 0 29 2 *", "*/15 9-17 * * mon-fri",
	"0 2 * 3 0", "30 0 * * *", "0 0,12 1 */2 *", "@hourly", "@daily", "@weekly", "@monthly", "@yearly",
	"@every 90m", "5 4 * * sun", "0 0 1,15 * 3", "0 0 30 2 *", "? 3 * * *", "0 1 * * 0,6", "45 23 * * *", "0 0 */2 * mon", "0 0 * * */2", "0 0 1-31/1 * mon"}

var starts = []string{"2026-03-07T12:00:00Z", "2026-03-28T12:00:00Z", "2026-04-04T00:00:00Z",
	"2026-09-26T12:00:00Z", "2026-10-24T12:00:00Z", "2026-10-31T12:00:00Z", "2041-03-30T00:00:00Z",
	"1985-06-01T00:00:00Z"}

func main() {
	out := []zone{}
	for _, flavor := range []string{"fat", "slim"} {
		root := filepath.Join("zoneinfo", flavor)
		filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
			if err != nil || info.IsDir() {
				return err
			}
			name, _ := filepath.Rel(root, path)
			data, _ := os.ReadFile(path)
			loc, err := time.LoadLocationFromTZData(name, data)
			if err != nil {
				panic(err)
			}
			z := zone{Flavor: flavor, Name: name, Offsets: []offset{}, Dates: []date{}, Next: []next{}}
			// Offsets every 61 days and 7 hours from 1890 to 2070, and a second
			// around every change of offset found that way.
			const step = 61*86400 + 7*3600
			var previous int
			changes := 0
			for at := int64(-2524521600); at < 3155760000; at += step {
				_, off := time.Unix(at, 0).In(loc).Zone()
				if off != previous {
					lo, hi := at-step, at
					for hi-lo > 1 {
						m := (lo + hi) / 2
						if _, o := time.Unix(m, 0).In(loc).Zone(); o == off {
							hi = m
						} else {
							lo = m
						}
					}
					for _, t := range []int64{hi - 1, hi, hi + 1} {
						_, o := time.Unix(t, 0).In(loc).Zone()
						z.Offsets = append(z.Offsets, offset{t, o})
					}
					if hi > 0 && hi < 2400000000 && changes < 48 {
						changes++
						// Wall times from two hours before to two hours after the change.
						w := time.Unix(hi, 0).In(loc).Add(-2 * time.Hour)
						for k := 0; k <= 8; k++ {
							c := w.Add(time.Duration(k) * 30 * time.Minute)
							y, mo, d := c.Date()
							h, mi, s := c.Clock()
							for _, wall := range [][6]int{{y, int(mo), d, h, mi, s}, {y, int(mo), d, h + 1, mi, s}} {
								u := time.Date(wall[0], time.Month(wall[1]), wall[2], wall[3], wall[4], wall[5], 0, loc).Unix()
								z.Dates = append(z.Dates, date{wall, u})
							}
						}
					}
					previous = off
				}
				z.Offsets = append(z.Offsets, offset{at, off})
			}
			// Fields that carry over, as AddDate makes them.
			for _, wall := range [][6]int{{2026, 13, 1, 0, 0, 0}, {2026, 2, 30, 0, 0, 0}, {2026, 3, 29, 25, 61, 61},
				{2026, 0, 0, 0, 0, 0}, {2026, 1, -1, -1, -1, -1}, {2024, 2, 29, 24, 0, 0}} {
				u := time.Date(wall[0], time.Month(wall[1]), wall[2], wall[3], wall[4], wall[5], 0, loc).Unix()
				z.Dates = append(z.Dates, date{wall, u})
			}
			if flavor == "fat" {
				for _, spec := range schedules {
					sched, err := cron.ParseStandard(spec)
					if err != nil {
						panic(err)
					}
					if s, ok := sched.(*cron.SpecSchedule); ok {
						s.Location = loc
					}
					for _, start := range starts {
						t, _ := time.Parse(time.RFC3339, start)
						n := next{Schedule: spec, Start: t.Unix()}
						for i := 0; i < 5; i++ {
							t = sched.Next(t)
							n.Next = append(n.Next, t.Unix())
						}
						z.Next = append(z.Next, n)
					}
				}
			}
			out = append(out, z)
			return nil
		})
	}
	json.NewEncoder(os.Stdout).Encode(out)
}
