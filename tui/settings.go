package main

// What the user chooses, and the files it is written to.

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/BurntSushi/toml"
)

const day = 24 * time.Hour

//go:embed languages.json
var languagesJSON []byte

type language struct{ Code, Name, English string }

//go:embed countries.json
var countriesJSON []byte

// country is one that sources/wikimedia.py has too, with its main Wikipedia.
type country struct{ Code, Name, Within, Language string }

type size struct {
	Width, Height int
	Label         string
}

var sizes = []size{
	{1080, 1350, "▯ Post       1080 × 1350  Instagram, Facebook"},
	{1080, 1920, "▯ Story      1080 × 1920  Reels, TikTok, Shorts"},
	{1080, 1080, "□ Square     1080 × 1080"},
	{1920, 1080, "▭ Landscape  1920 × 1080  YouTube"},
}

// Seconds of video for a week of data. Calm is 7 minutes for 7 years.
var speeds = []struct {
	Name    string
	Seconds float64
}{{"Calm", 1.15}, {"Normal", 0.7}, {"Fast", 0.35}}

type answers struct {
	run, mail, handle    string
	what                 string // "country" for the readers of one country
	language, country    string
	period, start, end   string
	size                 int
	speed, seconds, name string
	settings             string // change to see them all before the name
	begin                string // start, change or cancel
}

// first is the first possible day of a video: the page views begin on 1 July 2015, those of
// countries on 1 January 2021, and the trend needs the days before the start.
func (a *answers) first(leadDays int) time.Time {
	begin := time.Date(2015, 7, 1, 0, 0, 0, 0, time.UTC)
	if a.what == "country" {
		begin = time.Date(2021, 1, 1, 0, 0, 0, 0, time.UTC)
	}
	return begin.AddDate(0, 0, leadDays)
}

// place is the chosen country, or nothing for a language.
func (a *answers) place() (chosen country) {
	if a.what == "country" {
		for _, c := range countries() {
			if c.Code == a.country {
				return c
			}
		}
	}
	return
}

// wiki is the language of the Wikipedia of the video.
func (a *answers) wiki() string {
	if c := a.place(); c.Code != "" {
		return c.Language
	}
	return a.language
}

func yesterday() time.Time { return time.Now().UTC().Truncate(day).Add(-day) }

func iso(t time.Time) string { return t.Format(time.DateOnly) }

func languages() (all []language) {
	if err := json.Unmarshal(languagesJSON, &all); err != nil {
		panic(err)
	}
	return
}

func countries() (all []country) {
	if err := json.Unmarshal(countriesJSON, &all); err != nil {
		panic(err)
	}
	return
}

// languageName is the English name of a language, or its code when it is not in the list.
func languageName(code string) string {
	for _, l := range languages() {
		if l.Code == code {
			return l.English
		}
	}
	return code
}

func (a *answers) dates(lead int) (start, end time.Time) {
	end = yesterday()
	switch a.period {
	case "custom":
		start, _ = time.Parse(time.DateOnly, a.start)
		end, _ = time.Parse(time.DateOnly, a.end)
	case "all":
		start = a.first(lead)
	case "2020":
		start = time.Date(2020, 1, 1, 0, 0, 0, 0, time.UTC)
	default:
		start = end.AddDate(-1, 0, 1)
	}
	if first := a.first(lead); start.Before(first) && a.period != "custom" {
		start = first // "since 2020" was chosen for a language, and then a country
	}
	return
}

func secondsFor(perWeek float64, start, end time.Time) int {
	return max(10, int(end.Sub(start).Hours()/24/7*perWeek+0.5))
}

func (a *answers) length(lead int) int {
	if a.speed == "custom" {
		n, _ := strconv.Atoi(a.seconds)
		return n
	}
	start, end := a.dates(lead)
	for _, s := range speeds {
		if s.Name == a.speed {
			return secondsFor(s.Seconds, start, end)
		}
	}
	return secondsFor(speeds[0].Seconds, start, end)
}

func (a *answers) defaultName(lead int) string {
	start, end := a.dates(lead)
	name := fmt.Sprintf("%s-%s-%s", folder(a.wiki(), a.place().Code), iso(start), iso(end))
	for n, free := 2, name; ; n++ {
		if checkName(free) == nil {
			return free
		}
		free = fmt.Sprintf("%s-%d", name, n)
	}
}

// folder is the name that config.py gives to the downloads of a language or country.
func folder(language, country string) string {
	if country == "" {
		return language
	}
	return language + "-" + country
}

func runFile(name string) string { return filepath.Join("runs", name+".toml") }

var nameRule = regexp.MustCompile(`^[A-Za-z0-9_-]+$`)

func checkName(name string) error {
	if !nameRule.MatchString(name) {
		return errors.New("only letters A to Z, digits, - and _")
	}
	if _, err := os.Stat(runFile(name)); err == nil {
		return errors.New("there is a video with this name already")
	}
	return nil
}

var mailRule = regexp.MustCompile(`^[^\s@()"]+@[^\s@()"]+\.[^\s@()"]+$`)

func checkMail(mail string) error {
	if !mailRule.MatchString(mail) {
		return errors.New("that is not an e-mail address")
	}
	return nil
}

func checkDay(text string, first, last time.Time) error {
	t, err := time.Parse(time.DateOnly, text)
	if err != nil {
		return errors.New("write it as 2024-12-31")
	}
	if t.Before(first) || t.After(last) {
		return fmt.Errorf("choose a day from %s to %s", iso(first), iso(last))
	}
	return nil
}

func checkSeconds(text string) error {
	if n, err := strconv.Atoi(text); err != nil || n < 5 || n > 3600 {
		return errors.New("a number of seconds from 5 to 3600")
	}
	return nil
}

// A JSON string is a TOML string too.
func quote(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}

// base is the config file below a run, and whether the language has its own.
func base(code string) (string, bool) {
	if code == "az" {
		return "config.toml", true
	}
	own := "languages/" + code + ".toml"
	if _, err := os.Stat(own); err == nil {
		return own, true
	}
	return "languages/en.toml", false
}

// draft is the run whose settings are changed before the video has a name.
const draft = ".draft"

// change is a setting that was changed in the draft.
type change struct {
	setting
	value string
}

// asked are the settings that have a question of their own.
var asked = map[string]bool{"data · start": true, "data · end": true, "video · width": true,
	"video · height": true, "video · duration_seconds": true}

// save writes the file of a new video, with the changes made in the draft.
func (a *answers) save(lead int, changes ...change) error {
	if err := a.write(lead, a.name, a.name); err != nil {
		return err
	}
	return apply(a.name, changes)
}

func apply(run string, changes []change) error {
	for _, c := range changes {
		if err := changeSetting(run, c.setting, c.value); err != nil {
			return fmt.Errorf("%s: %w", c.name(), err)
		}
	}
	return nil
}

func (a *answers) write(lead int, file, name string) error {
	start, end := a.dates(lead)
	below, own := base(a.wiki())
	place := a.place()
	if place.Code != "" {
		below = "languages/en.toml" // the texts about a country are only here, in English
	}
	s := sizes[a.size]
	var b strings.Builder
	fmt.Fprintf(&b, "# Any setting of config.toml can be added here.\nbase = %s\n\n", quote("../"+below))
	fmt.Fprintf(&b, "[data]\nlanguage = %s\n", quote(a.wiki()))
	if place.Code != "" {
		fmt.Fprintf(&b, "country = %s\n", quote(place.Code))
	}
	fmt.Fprintf(&b, "name = %s\nstart = %s\nend = %s\n\n", quote(name), iso(start), iso(end))
	fmt.Fprintf(&b, "[video]\nwidth = %d\nheight = %d\nduration_seconds = %d\n", s.Width, s.Height, a.length(lead))
	if place.Code != "" {
		fmt.Fprintf(&b, "\n[text]\ntitle = [\"Most read articles in\", %s]\nnote = %s\n", quote(place.Within+", {date}"),
			quote(languageName(place.Language)+" Wikipedia articles read in "+place.Within+
				". Wikimedia rounds the views and hides pages with few readers. The chart shows {window_days}-day totals."))
	} else if !own {
		fmt.Fprintf(&b, "\n[text]\ntitle = [\"Most read articles on\", %s]\n", quote(languageName(a.language)+" Wikipedia, {date}"))
	}
	if err := os.MkdirAll("runs", 0o755); err != nil {
		return err
	}
	return os.WriteFile(runFile(file), []byte(b.String()), 0o644)
}

// savePerson keeps what else is in local.toml.
func (a *answers) savePerson() error {
	local, err := readLocal()
	if err != nil {
		return err
	}
	set := func(table, key, value string) {
		if local[table] == nil {
			local[table] = map[string]any{}
		}
		local[table][key] = value
	}
	set("text", "handle", a.handle)
	set("wikimedia", "user_agent", "wikimost/0.1 ("+a.mail+")")
	var b bytes.Buffer
	b.WriteString("# Personal settings, on top of every config. Not in git.\n")
	if err := toml.NewEncoder(&b).Encode(local); err != nil {
		return err
	}
	return os.WriteFile("local.toml", b.Bytes(), 0o600)
}

// setting is one value of the config, as settings.py shows it.
type setting struct {
	Path        []string
	Choices     []string // empty when any value can be typed
	Value, Note string
	Personal    bool
}

func (s setting) name() string { return strings.Join(s.Path, " · ") }

func settingsTool(args ...string) ([]byte, error) {
	var problem bytes.Buffer
	cmd := exec.Command("python3", append([]string{"settings.py"}, args...)...)
	cmd.Stderr = &problem
	out, err := cmd.Output()
	if text := strings.Split(strings.TrimSpace(problem.String()), "\n"); err != nil && text[0] != "" {
		err = errors.New(text[len(text)-1]) // the last line of a traceback has the reason
	}
	return out, err
}

func readSettings(name string) (all []setting, err error) {
	out, err := settingsTool(runFile(name))
	if err == nil {
		err = json.Unmarshal(out, &all)
	}
	return
}

func changeSetting(name string, s setting, value string) error {
	_, err := settingsTool(append([]string{runFile(name), value}, s.Path...)...)
	return err
}

func readLocal() (map[string]map[string]any, error) {
	local := map[string]map[string]any{}
	_, err := toml.DecodeFile("local.toml", &local)
	if errors.Is(err, os.ErrNotExist) {
		err = nil
	}
	return local, err
}

func knowsPerson() bool {
	local, _ := readLocal()
	agent, _ := local["wikimedia"]["user_agent"].(string)
	return agent != ""
}

// leadDays is how many days before the start are needed.
func leadDays() (int, error) {
	var cfg struct {
		Data struct {
			Trend  int `toml:"trend_days"`
			Window int `toml:"window_days"`
		}
	}
	_, err := toml.DecodeFile("config.toml", &cfg)
	return cfg.Data.Trend + cfg.Data.Window - 1, err
}

// earlierRuns are the names of the videos made before, the latest first.
func earlierRuns() (names []string) {
	files, _ := filepath.Glob("runs/*.toml")
	files = slices.DeleteFunc(files, func(f string) bool { return f == runFile(draft) })
	when := func(f string) time.Time {
		if info, err := os.Stat(f); err == nil {
			return info.ModTime()
		}
		return time.Time{}
	}
	for len(files) > 0 {
		latest := 0
		for i := range files {
			if when(files[i]).After(when(files[latest])) {
				latest = i
			}
		}
		names = append(names, strings.TrimSuffix(filepath.Base(files[latest]), ".toml"))
		files = append(files[:latest], files[latest+1:]...)
	}
	return
}

// outputDir is the folder of a run.
func outputDir(name string) (dir, code string, err error) {
	var run struct {
		Data struct{ Language, Country, Name string }
	}
	if _, err = toml.DecodeFile(runFile(name), &run); err != nil {
		return
	}
	var cfg struct{ Data struct{ Source string } }
	_, err = toml.DecodeFile("config.toml", &cfg)
	return filepath.Join("output", cfg.Data.Source, folder(run.Data.Language, run.Data.Country), run.Data.Name), run.Data.Language, err
}
