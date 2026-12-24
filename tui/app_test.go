package main

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
	"sync"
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

// A country video: only possible dates, the texts of the country, and nothing left of a language.
func TestCountry(t *testing.T) {
	project(t)
	for _, period := range []string{"all", "2020"} {
		a := &answers{what: "country", country: "GB", language: "az", period: period, speed: "Calm"}
		if a.name = a.defaultName(96); !strings.HasPrefix(a.name, "en-GB-2021-04-07-") {
			t.Error(a.name)
		}
		if a.what = "language"; a.wiki() != "az" || a.place().Code != "" || strings.Contains(a.defaultName(96), "GB") {
			t.Error("something of the country is left:", a.defaultName(96))
		}
		a.what = "country"
		if err := a.save(96); err != nil {
			t.Fatal(err)
		}
		out, err := exec.Command("python3", "-c", `import sys, config
c = config.load(sys.argv[1])
print(c["output_dir"], c["data"]["country"], c["data"]["language"], c["data"]["download_start"], c["text"]["title"][1], c["text"]["note"], sep="|")`,
			runFile(a.name)).CombinedOutput()
		if err != nil {
			t.Fatal(string(out))
		}
		got := strings.Split(strings.TrimSpace(string(out)), "|")
		dir, _, err := outputDir(a.name)
		if err != nil || !strings.HasSuffix(got[0], dir) || !strings.Contains(dir, "en-GB") {
			t.Errorf("the app looks in %s, the stages write to %s", dir, got[0])
		}
		if want := []string{"GB", "en", "2021-01-01", "the United Kingdom, {date}"}; !slices.Equal(got[1:5], want) ||
			!strings.HasPrefix(got[5], "English Wikipedia articles read in the United Kingdom.") {
			t.Error(got)
		}
		// The note has one line in the picture, and the one for a language just fits.
		if len(got[5]) > 160 {
			t.Error("the note is too long:", len(got[5]))
		}
	}
}

// The app and the adapter have the same countries.
func TestCountries(t *testing.T) {
	t.Chdir("..")
	out, err := exec.Command("python3", "-c", "import json\nfrom sources import wikimedia\nprint(json.dumps(wikimedia.COUNTRIES))").Output()
	if err != nil {
		t.Fatal(err)
	}
	var there map[string]string
	if err := json.Unmarshal(out, &there); err != nil {
		t.Fatal(err)
	}
	for _, c := range countries() {
		if there[c.Code] != c.Language || c.Name == "" || c.Within == "" || languageName(c.Language) == c.Language {
			t.Errorf("%+v", c)
		}
	}
	if len(there) != len(countries()) {
		t.Error(there)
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
	find("fonts · title")
	if m.chosen(); !strings.Contains(m.form.View(), "Playfair Display") {
		t.Error("the fonts are not offered")
	}
	m.value = "Lora"
	if m.chosen(); find("fonts · title").Value != "Lora" {
		t.Error("the font was not saved")
	}
}

// The settings of a new video, changed before it has a name.
func TestDraft(t *testing.T) {
	project(t)
	a := &answers{what: "language", language: "en", mail: "me@example.com", handle: "@me", name: "one", speed: "Calm", begin: "start"}
	m := &model{a: a, lead: 96, width: 90, height: 40}
	m.form = m.questions()
	set := func(name, value string) {
		t.Helper()
		for i, s := range m.settings {
			if s.name() == name {
				m.pick, m.waiting, m.drafting = i, m.form, true
				if m.chosen(); !m.editing {
					t.Fatal("not asked:", name)
				}
				m.value = value
				if m.chosen(); m.editing {
					t.Fatal("not saved:", name)
				}
				return
			}
		}
		t.Fatal("not in the list:", name)
	}
	if m.draft(); m.screen != asking || len(m.settings) < 30 {
		t.Fatal(m.problem, len(m.settings))
	}
	for _, s := range m.settings {
		if asked[s.name()] {
			t.Error("asked twice:", s.name())
		}
	}
	set("data · top_n", "15")
	set("text · top", "Best")
	set("text · handle", "@you")
	if len(earlierRuns()) != 0 {
		t.Error("the draft is offered as a video:", earlierRuns())
	}
	if m.screen != asking || m.drafting || len(m.kept()) != 2 {
		t.Fatal(m.screen, m.kept())
	}
	// Another answer keeps the changes, another language does not: its texts are others.
	a.size = 3
	if a.language = "az"; len(m.kept()) != 0 {
		t.Error("English texts in an Azerbaijani video")
	}
	a.language = "en"
	if err := a.save(m.lead, m.kept()...); err != nil {
		t.Fatal(err)
	}
	if err := m.savePerson(); err != nil {
		t.Fatal(err)
	}
	all, err := readSettings("one")
	if err != nil {
		t.Fatal(err)
	}
	for _, s := range all {
		want := map[string]string{"data · top_n": "15", "text · top": "Best", "video · width": "1920", "text · handle": "@you"}[s.name()]
		if want != "" && s.Value != want {
			t.Errorf("%s is %s instead of %s", s.name(), s.Value, want)
		}
	}
}

// watched lets a test look at the form while the program runs.
type watched struct {
	sync.Mutex
	*model
}

func (w *watched) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	w.Lock()
	defer w.Unlock()
	_, cmd := w.model.Update(msg)
	return w, cmd
}

var colours = regexp.MustCompile("\x1b\\[[0-9;]*m")

// shows waits until all the texts are on the screen: the form moves on by messages of its own.
func (w *watched) shows(t *testing.T, texts ...string) {
	t.Helper()
	var view string
	for end := time.Now().Add(20 * time.Second); time.Now().Before(end); time.Sleep(5 * time.Millisecond) {
		w.Lock()
		view = colours.ReplaceAllString(w.form.View(), "")
		w.Unlock()
		if !slices.ContainsFunc(texts, func(text string) bool { return !strings.Contains(view, text) }) {
			return
		}
	}
	t.Errorf("%q was expected instead of\n%s", texts, view)
}

// shift+tab must leave a field that is still empty.
func TestBack(t *testing.T) {
	project(t)
	os.WriteFile("local.toml", []byte("[wikimedia]\nuser_agent = \"x\"\n"), 0o600)
	enter, down, back := tea.KeyPressMsg{Code: tea.KeyEnter}, tea.KeyPressMsg{Code: tea.KeyDown}, tea.KeyPressMsg{Code: tea.KeyTab, Mod: tea.ModShift}
	w := &watched{model: &model{a: &answers{begin: "start"}, lead: 96}}
	w.form = w.questions()
	p := tea.NewProgram(w, tea.WithInput(nil), tea.WithoutRenderer(), tea.WithWindowSize(90, 40))
	ended := make(chan error, 1)
	go func() { _, err := p.Run(); ended <- err }()
	w.shows(t, "What should the video show?", "> A language")
	for _, s := range []struct {
		key  tea.Msg
		want []string
	}{
		{down, []string{"> A country"}},
		{enter, []string{"Which country?", "> France", "View counts are rounded"}},
		{enter, []string{"Which time?", "since 7 April 2021"}},
		{back, []string{"Which country?"}},
		{back, []string{"What should the video show?", "> A country"}},
		{down, []string{"> A language"}},
		{enter, []string{"Which Wikipedia?"}},
		{enter, []string{"Which time?", "> The last 12", "since 5 October 2015"}},
		{down, []string{"> Since 2020"}},
		{down, []string{"> Everything"}},
		{down, []string{"> Choose the dates"}},
		{enter, []string{"First day"}},
		{enter, []string{"First day", "write it as"}}, // forward it is still checked
		{back, []string{"Which time?", "> Choose the dates"}},
		{down, []string{"> The last 12"}}, // from the last one to the first
		{enter, []string{"Which size?", "> ▯ Post"}},
		{enter, []string{"How fast?", "> Calm"}},
		{down, []string{"> Normal"}},
		{down, []string{"> Fast"}},
		{down, []string{"> Choose the length"}},
		{enter, []string{"Length in seconds"}},
		{enter, []string{"Length in seconds", "a number of seconds"}},
		{back, []string{"How fast?", "> Choose the length"}},
		{down, []string{"> Calm"}},
		{enter, []string{"> ✔  Done, go on", "data · top_n"}},
		{down, []string{"> data · keyframe_days"}},
		{enter, []string{"Leave it as it is"}},
		{tea.WindowSizeMsg{Width: 90, Height: 40}, []string{"> 7"}},   // a terminal sends it by itself
		{enter, []string{"> data · keyframe_days", "✔  Done, go on"}}, // back at the same one
		{tea.KeyPressMsg{Code: tea.KeyUp}, []string{"> ✔  Done, go on"}},
		{enter, []string{"Name of this video"}},
		{back, []string{"> ✔  Done, go on", "data · top_n"}},
	} {
		p.Send(s.key)
		if w.shows(t, s.want...); t.Failed() {
			break
		}
	}
	p.Quit()
	if err := <-ended; err != nil {
		t.Fatal(err)
	}
}
