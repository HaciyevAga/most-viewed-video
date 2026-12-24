package main

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	tea "charm.land/bubbletea/v2"
)

// project makes a copy of the config files and works in it.
func project(t *testing.T) {
	root, _ := filepath.Abs("..")
	t.Chdir(t.TempDir())
	for _, name := range []string{"config.toml", "config.py", "settings.py", "languages"} {
		if out, err := exec.Command("cp", "-R", filepath.Join(root, name), ".").CombinedOutput(); err != nil {
			t.Fatal(string(out))
		}
	}
}

func TestChecks(t *testing.T) {
	project(t)
	first, last := date("2024-01-01"), date("2024-02-01")
	for text, err := range map[string]error{
		"no mail": checkMail("no mail"), "2024-1-1": checkDay("2024-1-1", first, last),
		"too early": checkDay("2023-12-31", first, last), "too late": checkDay("2024-02-02", first, last),
		"abc": checkSeconds("abc"), "4": checkSeconds("4"), "../x": checkName("../x"), "empty": checkName(""),
	} {
		if err == nil {
			t.Error("accepted:", text)
		}
	}
	for _, err := range []error{checkMail("me@example.com"), checkDay("2024-01-01", first, last), checkDay("2024-02-01", first, last),
		checkSeconds("5"), checkName("one_2-3")} {
		if err != nil {
			t.Error(err)
		}
	}
}

func date(text string) time.Time { d, _ := time.Parse(time.DateOnly, text); return d }

// What the app writes must be what config.py reads.
func TestSavedSettings(t *testing.T) {
	project(t)
	lead, err := leadDays()
	if err != nil || lead != 96 {
		t.Fatal(lead, err)
	}
	os.WriteFile("local.toml", []byte("[video]\nfps = 25\n[text]\ntop = \"Mine\"\n"), 0o600)
	if knowsPerson() {
		t.Error("there is no contact yet")
	}
	a := &answers{mail: "me@example.com", handle: `@"me" <3 ə`, language: "fr", period: "custom", start: "2024-01-01", end: "2024-03-01",
		size: 3, speed: "custom", seconds: "30"}
	if a.name = a.defaultName(lead); a.name != "fr-2024-01-01-2024-03-01" {
		t.Error(a.name)
	}
	if err := a.savePerson(); err != nil || !knowsPerson() {
		t.Fatal("the contact was not saved", err)
	}
	if err := a.save(lead); err != nil {
		t.Fatal(err)
	}
	if again := a.defaultName(lead); again != a.name+"-2" {
		t.Error("the same name twice:", again)
	}
	out, err := exec.Command("python3", "-c", `import json, sys, config
print(json.dumps(config.load(sys.argv[1]), default=str))`, runFile(a.name)).CombinedOutput()
	if err != nil {
		t.Fatal(string(out))
	}
	var cfg struct {
		Data struct{ Language, Start, End string }
		Text struct {
			Handle, Top string
			Title       []string
		}
		Video struct {
			Width, Height, Fps int
			Seconds            int `json:"duration_seconds"`
		}
		Wikimedia struct {
			Agent string `json:"user_agent"`
		}
		Output string `json:"output_dir"`
	}
	if err := json.Unmarshal(out, &cfg); err != nil {
		t.Fatal(err)
	}
	dir, _, err := outputDir(a.name)
	if err != nil || !strings.HasSuffix(cfg.Output, dir) {
		t.Errorf("the app looks in %s, the stages write to %s", dir, cfg.Output)
	}
	if cfg.Data.Language != "fr" || cfg.Data.Start != a.start || cfg.Data.End != a.end ||
		cfg.Video.Width != 1920 || cfg.Video.Height != 1080 || cfg.Video.Seconds != 30 ||
		cfg.Text.Handle != a.handle || cfg.Text.Title[1] != "French Wikipedia, {date}" ||
		!strings.Contains(cfg.Wikimedia.Agent, "me@example.com") {
		t.Errorf("%+v", cfg)
	}
	if cfg.Video.Fps != 25 || cfg.Text.Top != "Mine" {
		t.Error("other settings of local.toml were lost")
	}
}

func TestLanguages(t *testing.T) {
	t.Chdir("..")
	seen := map[string]bool{}
	for _, l := range languages() {
		if l.Code == "" || l.Name == "" || l.English == "" || seen[l.Code] {
			t.Errorf("%+v", l)
		}
		seen[l.Code] = true
		below, _ := base(l.Code)
		if _, err := os.Stat(below); err != nil {
			t.Error(err)
		}
	}
	if !seen["en"] || !seen["az"] {
		t.Error("English or Azerbaijani is missing")
	}
}

func TestProgress(t *testing.T) {
	begun := time.Now()
	p := progress{begun: begun, part: -1}
	for i, c := range []struct {
		line string
		part float64
	}{
		{"2024-01-01 to 2024-03-01: 61 days", -1},
		{"5/10 done, at 2024-01-05", 0.5},
		{"https://example.org/all-access/2024/02/01: no answer, again in 5 s", 0.5},
		{"facts.json: 0/4", 0},
		{"5 images downloaded, at item 3 of 4", 0.75},
		{"Part 2 of 4", 0.25},
		{"300/600 frames", 0.375},
		{"Part 2 of 4 done: 9 s", 0.5},
	} {
		p.read(c.line, begun.Add(time.Duration(i)*10*time.Second))
		if p.part != c.part {
			t.Errorf("%s: %v instead of %v", c.line, p.part, c.part)
		}
	}
	p = progress{begun: begun, part: -1}
	p.read("0/100", begun)
	p.read("25/100", begun.Add(10*time.Second))
	if left := p.left(begun.Add(10 * time.Second)); left != 30*time.Second {
		t.Error(left)
	}
}

func TestStartAndStop(t *testing.T) {
	log := filepath.Join(t.TempDir(), "log")
	got := make(chan tea.Msg, 10)
	run := func(script string) *step { return &step{"Test", []string{"sh", "-c", script}} }
	if _, err := start(*run("echo one; echo two >&2; exit 3"), log, func(m tea.Msg) { got <- m }); err != nil {
		t.Fatal(err)
	}
	if a, b := <-got, <-got; a != lineMsg("one") || b != lineMsg("two") {
		t.Error(a, b)
	}
	if end := (<-got).(exitMsg); end.err == nil {
		t.Error("the error was not noticed")
	}
	if text, _ := os.ReadFile(log); !strings.Contains(string(text), "one\ntwo\n") {
		t.Error(string(text))
	}
	// Stopping also reaches what the step has started.
	cmd, err := start(*run("sleep 60 & echo ready; wait"), log, func(m tea.Msg) { got <- m })
	if err != nil {
		t.Fatal(err)
	}
	<-got
	stop(cmd)
	select {
	case <-got:
	case <-time.After(5 * time.Second):
		t.Error("still running")
	}
}

// A setting is picked from the list, a wrong value is asked again, a good one is saved.
func TestChangeSettings(t *testing.T) {
	project(t)
	os.WriteFile("local.toml", []byte("[wikimedia]\nuser_agent = \"x\"\n"), 0o600)
	m := &model{a: &answers{language: "en", name: "one", begin: "change"}, lead: 96, width: 90, height: 40}
	m.answered()
	if m.screen != changing || len(m.settings) < 40 {
		t.Fatal(m.screen, m.problem, len(m.settings))
	}
	find := func(name string) setting {
		for i, s := range m.settings {
			if s.name() == name {
				m.pick = i
				return s
			}
		}
		t.Fatal("not in the list:", name)
		return setting{}
	}
	find("data · top_n")
	m.chosen()
	if !m.editing || m.value != "25" {
		t.Fatal(m.editing, m.value)
	}
	m.value = "many"
	if m.chosen(); !m.editing || !strings.Contains(m.form.View(), "Not saved") {
		t.Error("a wrong value was accepted")
	}
	m.value = "15"
	if m.chosen(); m.editing || find("data · top_n").Value != "15" || !m.changed {
		t.Error("the value was not saved")
	}
}

// shift+tab must leave a field that is still empty.
func TestBack(t *testing.T) {
	project(t)
	os.WriteFile("local.toml", []byte("[wikimedia]\nuser_agent = \"x\"\n"), 0o600)
	enter, down, back := tea.KeyPressMsg{Code: tea.KeyEnter}, tea.KeyPressMsg{Code: tea.KeyDown}, tea.KeyPressMsg{Code: tea.KeyTab, Mod: tea.ModShift}
	for want, keys := range map[string][]tea.Msg{
		"First day":         {enter, down, down, down, enter, enter}, // forward it is still checked
		"Which time?":       {enter, down, down, down, enter, back},
		"Length in seconds": {enter, enter, enter, down, down, down, enter, enter},
		"How fast?":         {enter, enter, enter, down, down, down, enter, back},
	} {
		m := &model{a: &answers{begin: "start"}, lead: 96}
		m.form = m.questions()
		p := tea.NewProgram(m, tea.WithInput(nil), tea.WithoutRenderer(), tea.WithWindowSize(90, 40))
		go func() {
			for _, key := range keys {
				time.Sleep(60 * time.Millisecond)
				p.Send(key)
			}
			time.Sleep(60 * time.Millisecond)
			p.Quit()
		}()
		if _, err := p.Run(); err != nil {
			t.Fatal(err)
		}
		if got := m.form.View(); !strings.Contains(got, want) {
			t.Errorf("%s was expected instead of\n%s", want, got)
		}
	}
}
