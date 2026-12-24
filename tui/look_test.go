package main

import (
	"errors"
	"os"
	"strings"
	"testing"
	"time"

	"charm.land/bubbles/v2/spinner"
	tea "charm.land/bubbletea/v2"
	"github.com/charmbracelet/x/ansi"
)

// screens makes each screen of the app, as it is at some moment.
func screens(t *testing.T) map[string]*model {
	t.Helper()
	project(t)
	if err := os.WriteFile("local.toml", []byte("[wikimedia]\nuser_agent = \"x\"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	a := &answers{language: "de", name: "one", begin: "start", speed: "Calm"}
	if err := a.save(96); err != nil {
		t.Fatal(err)
	}
	at := func(s screen, step int, part float64) *model {
		m := &model{a: &answers{begin: "start", speed: "Calm"}, lead: 96, name: "one", at: step, out: "output/wikimedia/de/one",
			spin: spinner.New(spinner.WithSpinner(spinner.Dot))}
		m.steps, m.full = steps("one")
		m.steps = append(m.steps, m.full)
		m.took = make([]time.Duration, step)
		m.progress = progress{begun: time.Now().Add(-time.Minute), counting: time.Now().Add(-time.Minute), part: part}
		m.lines = []string{"first", strings.Repeat("long/", 100)}
		m.form = m.questions()
		m.screen = s
		return m
	}
	all := map[string]*model{"asking": at(asking, 0, -1), "working": at(working, 2, 0.62), "waiting": at(working, 1, -1),
		"finished": at(finished, 8, 1), "failed": at(failed, 3, 0.1)}
	all["asking"].form.Init()
	all["failed"].problem = "Sort into topics did not work"
	review := at(asking, 7, -1)
	review.estimate = "Whole video: about 12 min and 80 MB"
	review.form = review.review()
	review.form.Init()
	all["reviewing"] = review
	change := at(asking, 0, -1)
	change.change()
	change.form.Init()
	all["changing"] = change
	return all
}

func TestScreensFit(t *testing.T) {
	for name, m := range screens(t) {
		// The window also shrinks while a screen is open.
		for _, size := range [][2]int{{120, 40}, {80, 24}, {60, 20}, {40, 16}, {92, 30}} {
			m.Update(tea.WindowSizeMsg{Width: size[0], Height: size[1]})
			lines := strings.Split(m.View().Content, "\n")
			if len(lines) > size[1] {
				t.Errorf("%s at %v has %d lines", name, size, len(lines))
			}
			for _, line := range lines {
				if ansi.StringWidth(line) > size[0] {
					t.Errorf("%s at %v is %d wide: %q", name, size, ansi.StringWidth(line), ansi.Strip(line))
					break
				}
			}
		}
	}
}

// Without colours the marks tell how far it is.
func TestMarks(t *testing.T) {
	all := screens(t)
	for _, width := range []int{100, 60} {
		m := all["working"]
		m.Update(tea.WindowSizeMsg{Width: width, Height: 40})
		text := ansi.Strip(m.View().Content)
		for _, want := range []string{"✔ ", "● Sort into topics", "· Make a test clip", "62%"} {
			if m.steps[0].title == "Install packages" {
				want = strings.Replace(want, "● Sort into topics", "● Download page views", 1)
			}
			if !strings.Contains(text, want) {
				t.Errorf("%d wide: no %q in\n%s", width, want, text)
			}
		}
		m = all["failed"]
		m.Update(tea.WindowSizeMsg{Width: width, Height: 40})
		if text := ansi.Strip(m.View().Content); !strings.Contains(text, "✘ ") || !strings.Contains(text, "did not work") ||
			!strings.Contains(text, "runs/one.log") {
			t.Error(text)
		}
	}
	for text := range map[string]bool{"0%": true, "100%": true, "123456789%": true} {
		lines := digits(text)
		for _, line := range lines {
			if len(lines) != 5 || ansi.StringWidth(line) != len(text)*8 {
				t.Errorf("%s: %q", text, line)
			}
		}
	}
}

func TestStop(t *testing.T) {
	m := screens(t)["working"]
	if _, cmd := m.Update(exitMsg{errors.New("exit 1")}); cmd != nil || m.screen != failed {
		t.Error("a step that fails must end the work", m.screen)
	}
}
