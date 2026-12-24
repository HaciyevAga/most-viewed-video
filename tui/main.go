// The app: asks for the settings of a video, runs the stages and shows how far they are.
// make-video.sh builds and starts it in the project folder.
package main

import (
	"fmt"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"slices"
	"strings"
	"syscall"
	"time"

	"charm.land/bubbles/v2/spinner"
	tea "charm.land/bubbletea/v2"
	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"
)

type screen int

const (
	asking screen = iota
	changing
	working
	reviewing
	finished
	failed
)

type model struct {
	screen    screen
	width     int
	height    int
	look      look
	form      *huh.Form
	langs     *huh.Select[string]
	list      *huh.Select[int] // the settings of a new video
	a         *answers
	lead      int
	name, out string
	language  string
	steps     []step
	full      step
	at        int
	took      []time.Duration
	cmd       *exec.Cmd
	progress  progress
	spin      spinner.Model
	lines     []string
	estimate  string
	choice    string
	settings  []setting
	pick      int  // the chosen setting, below 0 for none
	editing   bool // its value is asked, not which one
	value     string
	changed   bool      // since the last start
	drafting  bool      // a setting is changed before the video has a name
	waiting   *huh.Form // the questions, while drafting
	changes   []change
	changesOf string // the language or country they were made for
	reviewed  bool   // the test clip is there
	problem   string
	stopped   bool
	back      bool // the last key was shift+tab
}

var program *tea.Program

// unlessBack is a check that lets shift+tab leave an empty or wrong answer;
// otherwise the form would not go back. It is checked again on the way forward.
func (m *model) unlessBack(check func(string) error) func(string) error {
	return func(s string) error {
		if m.back {
			return nil
		}
		return check(s)
	}
}

func (m *model) questions() *huh.Form {
	a, lead := m.a, m.lead
	last := yesterday()
	isOld := func() bool { return a.run != "" }

	runs := []huh.Option[string]{huh.NewOption("✦  Make a new video", "")}
	for _, name := range earlierRuns() {
		runs = append(runs, huh.NewOption("↻  Go on with "+name, name))
	}
	var langs []huh.Option[string]
	for _, l := range languages() {
		text := l.Name
		if l.English != l.Name {
			text += " · " + l.English
		}
		langs = append(langs, huh.NewOption(text+"  ("+l.Code+")", l.Code))
	}
	var lands []huh.Option[string]
	for _, c := range countries() {
		lands = append(lands, huh.NewOption(fmt.Sprintf("%-16s %s Wikipedia", c.Name, languageName(c.Language)), c.Code))
	}
	isCountry := func() bool { return a.what == "country" }
	periods := func(first time.Time, more ...huh.Option[string]) *huh.Select[string] {
		options := append([]huh.Option[string]{huh.NewOption("The last 12 months", "year")}, more...)
		return huh.NewSelect[string]().Key("time").Title("Which time?").Value(&a.period).Options(append(options,
			huh.NewOption("Everything, since "+first.Format("2 January 2006"), "all"),
			huh.NewOption("Choose the dates…", "custom"))...)
	}
	var shapes []huh.Option[int]
	for i, s := range sizes {
		shapes = append(shapes, huh.NewOption(s.Label, i))
	}

	m.langs = huh.NewSelect[string]().Key("where").Title("Which Wikipedia?").Options(langs...).Height(m.listHeight()).Value(&a.language).
		Description("Press / to search. Languages with other than Latin letters are not possible yet.")

	m.list = huh.NewSelect[int]().Key("settings").Title("Settings").Options(huh.NewOption("✔  Done, go on", -1)).
		Height(m.listHeight()).Value(&m.pick).
		Description("Go on, or choose one to change it. Press / to search.")

	home := huh.NewGroup(huh.NewSelect[string]().Title("What would you like to do?").Options(runs...).
		Height(min(12, len(runs)+2)).Value(&a.run)).WithHideFunc(func() bool { return len(runs) == 1 })
	person := huh.NewGroup(
		huh.NewInput().Title("Your e-mail").Value(&a.mail).Validate(m.unlessBack(checkMail)).
			Description("Wikimedia wants a contact address and gets it with every request.\nIt is kept in local.toml on this computer."),
		huh.NewInput().Title("Name or handle for the corner of the video").Description("Leave it empty for none.").Value(&a.handle),
	).WithHideFunc(func() bool { return knowsPerson() })
	period := func() string { return a.period }
	groups := []*huh.Group{home, person,
		huh.NewGroup(huh.NewSelect[string]().Key("what").Title("What should the video show?").Value(&a.what).Options(
			huh.NewOption(fmt.Sprintf("A language   %d Wikipedias, readers everywhere", len(langs)), "language"),
			huh.NewOption(fmt.Sprintf("A country    %d countries, readers there only", len(lands)), "country"))).WithHideFunc(isOld),
		huh.NewGroup(m.langs).WithHideFunc(func() bool { return isOld() || isCountry() }),
		huh.NewGroup(huh.NewSelect[string]().Key("where").Title("Which country?").Options(lands...).Value(&a.country).
			Description("Few countries: Wikimedia hides pages with few readers. View counts are rounded.")).
			WithHideFunc(func() bool { return isOld() || !isCountry() }),
		huh.NewGroup(periods((&answers{}).first(lead), huh.NewOption("Since 2020", "2020"))).
			WithHideFunc(func() bool { return isOld() || isCountry() }),
		huh.NewGroup(periods((&answers{what: "country"}).first(lead))).
			WithHideFunc(func() bool { return isOld() || !isCountry() }),
		huh.NewGroup(
			huh.NewInput().Key("time").Title("First day").Placeholder("2024-01-01").Value(&a.start).
				Validate(m.unlessBack(func(s string) error { return checkDay(s, a.first(lead), last.AddDate(0, 0, -14)) })),
			huh.NewInput().Key("time").Title("Last day").Placeholder(iso(last)).Value(&a.end).Validate(m.unlessBack(func(s string) error {
				from, err := time.Parse(time.DateOnly, a.start)
				if err != nil {
					from = a.first(lead)
				}
				return checkDay(s, from.AddDate(0, 0, 14), last)
			})),
		).WithHideFunc(func() bool { return isOld() || period() != "custom" }),
		huh.NewGroup(huh.NewSelect[int]().Key("size").Title("Which size?").Options(shapes...).Value(&a.size)).WithHideFunc(isOld),
		huh.NewGroup(huh.NewSelect[string]().Key("speed").Title("How fast?").Value(&a.speed).Height(7).OptionsFunc(func() []huh.Option[string] {
			var options []huh.Option[string]
			from, to := a.dates(lead)
			for _, s := range speeds {
				options = append(options, huh.NewOption(fmt.Sprintf("%-8s %s", s.Name, clock(secondsFor(s.Seconds, from, to))), s.Name))
			}
			return append(options, huh.NewOption("Choose the length…", "custom"))
		}, []*string{&a.what, &a.period, &a.start, &a.end})).WithHideFunc(isOld),
		huh.NewGroup(huh.NewInput().Key("speed").Title("Length in seconds").Value(&a.seconds).Validate(m.unlessBack(checkSeconds))).
			WithHideFunc(func() bool { return isOld() || a.speed != "custom" }),
		huh.NewGroup(m.list).WithHideFunc(isOld),
		huh.NewGroup(
			huh.NewInput().Key("name").Title("Name of this video").Value(&a.name).
				DescriptionFunc(func() string { return "Leave it empty for " + a.defaultName(lead) }, a).
				Validate(m.unlessBack(func(s string) error {
					if s == "" {
						return nil
					}
					return checkName(s)
				})),
			huh.NewSelect[string]().Key("name").Title("Start?").Options(
				huh.NewOption("▶  Start", "start"),
				huh.NewOption("■  Cancel", "cancel")).Value(&a.begin),
		).WithHideFunc(isOld),
		huh.NewGroup(huh.NewSelect[string]().TitleFunc(func() string { return a.run }, &a.run).Options(
			huh.NewOption("▶  Go on", "start"),
			huh.NewOption("⚙  Change its settings first", "change"),
			huh.NewOption("■  Cancel", "cancel")).Value(&a.begin)).WithHideFunc(func() bool { return !isOld() }),
	}
	return m.styled(huh.NewForm(groups...))
}

func (m *model) review() *huh.Form {
	m.screen = reviewing
	return m.styled(huh.NewForm(huh.NewGroup(huh.NewSelect[string]().Title("Happy with the photos and the test clip?").
		Description(m.estimate+"\nThe files are in "+m.out).Value(&m.choice).Options(
		huh.NewOption("▶  Make the full video", "make"),
		huh.NewOption("   Look at the photos", "photos"),
		huh.NewOption("   Play the test clip", "clip"),
		huh.NewOption("   See the list of topics", "topics"),
		huh.NewOption("⚙  Change settings", "change"),
		huh.NewOption("■  Stop here, to correct photos or topics first", "stop")))))
}

// run is the name of the run whose settings are shown.
func (m *model) run() string {
	if m.drafting {
		return draft
	}
	return m.name
}

// kept are the changes made in the draft. Texts and topics differ between languages, so they
// are only for the one they were made for.
func (m *model) kept() []change {
	if m.changesOf != folder(m.a.wiki(), m.a.place().Code) {
		return nil
	}
	return m.changes
}

// draft lists the settings of the new video, as they are with the answers so far.
func (m *model) draft() tea.Cmd {
	if err := m.savePerson(); err != nil {
		return m.fail(err.Error())
	}
	m.changes, m.changesOf = m.kept(), folder(m.a.wiki(), m.a.place().Code)
	err := m.a.write(m.lead, draft, "draft")
	if err == nil {
		err = apply(draft, m.changes)
	}
	if err == nil {
		m.settings, err = readSettings(draft)
	}
	if err != nil {
		return m.fail(err.Error())
	}
	m.settings = slices.DeleteFunc(m.settings, func(s setting) bool { return asked[s.name()] })
	m.form.Update(tea.KeyPressMsg{Code: tea.KeyEscape}) // ends a search
	m.list.Options(m.options("✔  Done, go on")...)
	return nil
}

// drafted goes back to the list after a setting was changed.
func (m *model) drafted() tea.Cmd {
	m.screen, m.form, m.drafting, m.editing, m.changed = asking, m.waiting, false, false, false
	m.styled(m.form)
	return tea.Batch(m.draft(), m.form.GetFocusedField().Focus(), func() tea.Msg {
		return tea.WindowSizeMsg{Width: m.width, Height: m.height} // it may have changed meanwhile
	})
}

// options are the lines of the list of settings, after the one that ends it.
func (m *model) options(end string) []huh.Option[int] {
	options := []huh.Option[int]{huh.NewOption(end, -1)}
	for i, s := range m.settings {
		line := ansi.Truncate(fmt.Sprintf("%-26s %s", s.name(), s.Value), m.across()-2, "…")
		options = append(options, huh.NewOption(line, i))
	}
	return options
}

// savePerson writes the answers about the person, once.
func (m *model) savePerson() error {
	if m.a.mail == "" {
		return nil
	}
	err := m.a.savePerson()
	if err == nil {
		m.a.mail = ""
	}
	return err
}

// change shows the list of all settings.
func (m *model) change() tea.Cmd {
	m.screen, m.editing = changing, false
	var err error
	if m.settings, err = readSettings(m.run()); err != nil {
		return m.fail(err.Error())
	}
	done := "✔  Done, start"
	if m.reviewed && !m.changed {
		done = "✔  Done"
	}
	m.form = m.styled(huh.NewForm(huh.NewGroup(huh.NewSelect[int]().Title("Which setting?").
		Description("Press / to search. Each change is saved at once in " + runFile(m.name) + ".").
		Options(m.options(done)...).Height(max(6, min(24, m.height-8))).Value(&m.pick))))
	return m.form.Init()
}

// edit asks for the value of the chosen setting.
func (m *model) edit(problem string) tea.Cmd {
	s := m.settings[m.pick]
	about := []string{"Leave it as it is to go back."}
	if s.Personal {
		about = append([]string{"Saved in local.toml, for all your videos."}, about...)
	}
	if s.Note != "" {
		about = append([]string{s.Note}, about...)
	}
	if problem != "" {
		about = append([]string{m.look.bad().Render("Not saved: " + problem)}, about...)
	}
	m.screen, m.editing = changing, true
	var field huh.Field = huh.NewInput().Title(s.name()).Description(strings.Join(about, "\n")).Value(&m.value)
	if len(s.Choices) > 0 {
		field = huh.NewSelect[string]().Title(s.name()).Description(strings.Join(about, "\n")).
			Options(huh.NewOptions(s.Choices...)...).Value(&m.value)
	}
	m.form = m.styled(huh.NewForm(huh.NewGroup(field)))
	return m.form.Init()
}

// chosen goes on after a setting was picked, or its value typed.
func (m *model) chosen() tea.Cmd {
	switch {
	case m.editing:
		if s := m.settings[m.pick]; m.value != s.Value {
			if err := changeSetting(m.run(), s, m.value); err != nil {
				return m.edit(err.Error())
			}
			m.changed = true
			if m.drafting && !s.Personal { // those are in local.toml already
				m.changes = append(m.changes, change{s, m.value})
			}
		}
		if m.drafting {
			return m.drafted()
		}
		return m.change()
	case m.pick >= 0:
		m.value = m.settings[m.pick].Value
		return m.edit("")
	case m.reviewed && !m.changed:
		m.form = m.review()
		return m.form.Init()
	}
	return m.begin(m.name)
}

func (m *model) styled(f *huh.Form) *huh.Form {
	return f.WithTheme(theme(func() (look, int) { return m.look, m.across() })).WithShowHelp(false).WithWidth(m.across())
}

// inside is the width between the margins.
func (m *model) inside() int {
	if m.width == 0 {
		return widest // the size of the window is not known yet
	}
	return max(20, min(widest, m.width-4))
}

func (m *model) wide() bool { return m.width >= wideWindow }

// across is the width of the questions.
func (m *model) across() int {
	if m.wide() && (m.screen != changing || m.drafting) { // the settings need the whole width
		return m.inside() - sideWidth - sideGap
	}
	return m.inside()
}

func (m *model) listHeight() int { return max(6, min(18, m.height-8)) }

func clock(seconds int) string { return fmt.Sprintf("%d:%02d", seconds/60, seconds%60) }

func openFile(path string) {
	tool := "xdg-open"
	if runtime.GOOS == "darwin" {
		tool = "open"
	}
	if cmd := exec.Command(tool, path); cmd.Start() == nil {
		go cmd.Wait()
	}
}

func (m *model) sheet() string {
	found, _ := filepath.Glob(filepath.Join(m.out, "contact_sheet_1-*.png"))
	if len(found) == 0 {
		return m.out
	}
	return found[0]
}

func (m *model) video() string {
	found, _ := filepath.Glob(filepath.Join(m.out, "video", "*_*.mp4"))
	if len(found) == 0 {
		return filepath.Join(m.out, "video")
	}
	return found[len(found)-1]
}

func (m *model) fail(text string) tea.Cmd {
	m.screen, m.problem = failed, text
	return nil
}

func (m *model) begin(name string) tea.Cmd {
	var err error
	if m.out, m.language, err = outputDir(name); err != nil {
		return m.fail(err.Error())
	}
	m.name = name
	m.steps, m.full = steps(name)
	m.screen, m.at, m.took = working, 0, nil
	m.changed, m.reviewed = false, false
	return tea.Batch(m.next(), m.spin.Tick)
}

func (m *model) next() tea.Cmd {
	m.progress, m.lines = progress{begun: time.Now(), part: -1}, nil
	var err error
	if m.cmd, err = start(m.steps[m.at], filepath.Join("runs", m.name+".log"), program.Send); err != nil {
		return m.fail(err.Error())
	}
	return nil
}

func (m *model) Init() tea.Cmd {
	if m.name != "" {
		return tea.Batch(tea.RequestBackgroundColor, m.begin(m.name))
	}
	return tea.Batch(tea.RequestBackgroundColor, m.form.Init())
}

func (m *model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch msg := msg.(type) {
	case tea.WindowSizeMsg:
		m.width, m.height = msg.Width, msg.Height
		if m.form != nil {
			m.langs.Height(m.listHeight())
			m.list.Height(m.listHeight())
			if m.screen == asking && m.field() == "settings" {
				m.list.Options(m.options("✔  Done, go on")...) // cut to the new width
			}
			m.styled(m.form)
		}
		msg.Height -= 6 // for the form: without the title, the keys and the margins
		return m.pass(msg)
	case tea.BackgroundColorMsg:
		m.look.light = !msg.IsDark()
	case tea.KeyPressMsg:
		m.back = msg.String() == "shift+tab"
		switch key := msg.String(); {
		case key == "ctrl+c":
			m.stopped = true
			return m, tea.Quit
		case m.screen == finished && key == "o":
			openFile(m.video())
			return m, nil
		case (m.screen == finished || m.screen == failed) && (key == "q" || key == "enter" || key == "esc"):
			return m, tea.Quit
		}
	case spinner.TickMsg:
		if m.screen == working {
			var cmd tea.Cmd
			m.spin, cmd = m.spin.Update(msg)
			return m, cmd
		}
		return m, nil
	case lineMsg:
		line := strings.TrimSpace(string(msg))
		if line == "" {
			return m, nil
		}
		m.progress.read(line, time.Now())
		if strings.HasPrefix(line, "Whole video: ") {
			m.estimate = strings.SplitN(line, ";", 2)[0]
		}
		// The inside of a traceback is only for the log.
		if strings.HasPrefix(string(msg), "  ") || strings.HasPrefix(line, "Traceback") {
			return m, nil
		}
		if m.lines = append(m.lines, line); len(m.lines) > 6 {
			m.lines = m.lines[1:]
		}
		return m, nil
	case exitMsg:
		m.cmd = nil
		if msg.err != nil {
			return m, m.fail(m.steps[m.at].title + " did not work")
		}
		m.took = append(m.took, time.Since(m.progress.begun))
		m.at++
		if m.at < len(m.steps) {
			return m, m.next()
		}
		if m.steps[m.at-1].title == m.full.title {
			m.screen = finished
			return m, nil
		}
		openFile(m.sheet())
		m.choice, m.reviewed = "make", true
		m.form = m.review()
		return m, m.form.Init()
	}

	return m.pass(msg)
}

// field is the key of the question that is asked now.
func (m *model) field() string {
	if m.drafting {
		return "settings"
	}
	if f := m.form.GetFocusedField(); f != nil {
		return f.GetKey()
	}
	return ""
}

// pass gives a message to the questions and goes on when they are answered.
func (m *model) pass(msg tea.Msg) (tea.Model, tea.Cmd) {
	if m.screen != asking && m.screen != changing && m.screen != reviewing {
		return m, nil
	}
	before := m.field()
	next, cmd := m.form.Update(msg)
	m.form = next.(*huh.Form)
	if after := m.field(); m.screen == asking && after != before {
		switch {
		case before == "settings" && after == "name" && m.pick >= 0: // not "done": change this one
			m.form.PrevGroup()
			m.waiting, m.drafting = m.form, true
			return m, m.chosen()
		case after == "settings":
			m.pick = -1
			return m, tea.Batch(cmd, m.draft())
		}
	}
	if m.form.State == huh.StateAborted {
		return m, tea.Quit
	}
	if m.form.State != huh.StateCompleted {
		return m, cmd
	}
	if m.screen == asking {
		return m, m.answered()
	}
	if m.screen == changing {
		return m, m.chosen()
	}
	switch m.choice {
	case "make":
		m.screen, m.steps = working, append(m.steps, m.full)
		return m, tea.Batch(m.next(), m.spin.Tick)
	case "change":
		m.pick = -1
		return m, m.change()
	case "stop":
		m.stopped = true
		return m, tea.Quit
	case "photos":
		openFile(m.sheet())
	case "clip":
		openFile(filepath.Join(m.out, "video", "test.mp4"))
	case "topics":
		openFile(filepath.Join(m.out, "review.csv"))
	}
	m.form = m.review()
	return m, m.form.Init()
}

func (m *model) answered() tea.Cmd {
	if m.a.begin == "cancel" {
		return tea.Quit
	}
	if err := m.savePerson(); err != nil {
		return m.fail(err.Error())
	}
	name := m.a.run
	if name == "" {
		if name = m.a.name; name == "" {
			name = m.a.defaultName(m.lead)
		}
		m.a.name = name
		if err := m.a.save(m.lead, m.kept()...); err != nil {
			return m.fail(err.Error())
		}
	}
	if m.a.begin == "change" {
		m.name, m.pick = name, -1
		return m.change()
	}
	return m.begin(name)
}

func short(d time.Duration) string {
	if d < time.Minute {
		return fmt.Sprintf("%d s", int(d.Seconds()))
	}
	return fmt.Sprintf("%d min %d s", int(d.Minutes()), int(d.Seconds())%60)
}

// questionStages are the steps of a new video, or none at the questions before them.
func (m *model) questionStages() []stage {
	if m.a.run != "" {
		return nil
	}
	a, at := m.a, -1
	start, end := a.dates(m.lead)
	size := sizes[a.size]
	speed := clock(a.length(m.lead))
	if a.speed != "custom" {
		speed = a.speed + ", " + speed
	}
	changes, names := "as they are", map[string]bool{}
	for _, c := range m.kept() {
		names[c.name()] = true
		changes = fmt.Sprintf("%d changed", len(names))
	}
	where := languageName(a.language)
	if c := a.place(); c.Code != "" {
		where = c.Name
	}
	all := []struct {
		key string
		stage
	}{
		{"what", stage{title: "What", detail: "a " + a.what}},
		{"where", stage{title: "Where", detail: where}},
		{"time", stage{title: "Time", detail: start.Format("Jan 2006") + " to " + end.Format("Jan 2006")}},
		{"size", stage{title: "Size", detail: fmt.Sprintf("%d × %d", size.Width, size.Height)}},
		{"speed", stage{title: "Speed", detail: speed}},
		{"settings", stage{title: "Settings", detail: changes}},
		{"name", stage{title: "Name and start"}},
	}
	var stages []stage
	for i, s := range all {
		if m.field() == s.key {
			at = i
		}
		stages = append(stages, s.stage)
	}
	if at < 0 {
		return nil
	}
	for i := range stages {
		switch {
		case i < at:
			stages[i].state = done
		case i == at:
			stages[i].state, stages[i].detail = running, "choosing"
		default:
			stages[i].detail = ""
		}
	}
	return stages
}

// workStages are the steps of making the video.
func (m *model) workStages() []stage {
	var stages []stage
	for i, s := range m.steps {
		now := stage{title: s.title}
		switch {
		case i < m.at:
			now.state, now.detail = done, short(m.took[i])
		case i == m.at && m.screen == failed:
			now.state = broken
		case i == m.at:
			if now.state = running; m.progress.part >= 0 {
				now.detail = fmt.Sprintf("%d%%", int(m.progress.part*100))
			}
		}
		stages = append(stages, now)
	}
	return stages
}

// timing says how long the running step will still take, or how long it has taken.
func (m *model) timing() string {
	if left := m.progress.left(time.Now()); left > 0 {
		return "about " + short(left) + " left"
	}
	return short(time.Since(m.progress.begun))
}

func (m *model) lastLine() string {
	if len(m.lines) == 0 {
		return ""
	}
	return m.lines[len(m.lines)-1]
}

// work is the large tile of the running step.
func (m *model) work(height int) string {
	width, part := m.across(), m.progress.part
	number := m.spin.View()
	if part >= 0 {
		number = fmt.Sprintf("%d%%", int(part*100))
	}
	text := []string{"", m.steps[m.at].title, number + "  " + m.timing()}
	if part >= 0 && height >= 12 {
		text = append([]string{"", m.steps[m.at].title, ""}, digits(number)...)
		text = append(text, "", m.timing())
	}
	for len(text) < height-2 {
		text = append(text, "")
	}
	text = append(text, fit(m.lastLine(), width-4), "")
	return m.look.gauge(text, part, m.at, width, height)
}

// checklist has the steps for a narrow window.
func (m *model) checklist() string {
	var b strings.Builder
	for i, s := range m.workStages() {
		switch s.state {
		case done:
			fmt.Fprintf(&b, "%s%-26s %s\n", m.look.good().Render(marks[done]), s.title, m.look.quiet().Render(s.detail))
		case later:
			b.WriteString(m.look.quiet().Render(marks[later]+s.title) + "\n")
		case broken:
			b.WriteString(m.look.bad().Render(marks[broken]+s.title) + "\n")
		default:
			b.WriteString(m.look.strong().Render(marks[running]+s.title) + "\n")
			text := m.spin.View()
			if m.progress.part >= 0 {
				text = m.look.gauge([]string{s.detail}, m.progress.part, i, min(24, m.inside()-24), 1)
			}
			b.WriteString(ansi.Truncate("  "+text+" "+m.look.quiet().Render(m.timing()), m.inside(), "…") + "\n")
			b.WriteString("  " + m.look.quiet().Render(ansi.Truncate(m.lastLine(), m.inside()-2, "…")) + "\n")
		}
	}
	return b.String()
}

func (m *model) View() tea.View {
	about, keys, right := m.name, "", ""
	var stages []stage
	wrapped := func(text string) string { return lipgloss.NewStyle().Width(m.across()).Render(text) }
	quiet := m.look.quiet()
	if m.screen == asking || m.screen == changing || m.screen == reviewing {
		right = strings.TrimRight(m.form.View(), " \n")
		help := m.form.Help()
		keys = help.ShortHelpView(m.form.KeyBinds())
	}
	if m.screen == asking || m.drafting {
		about, stages = "Wikipedia, as a moving map", m.questionStages()
	} else if m.screen != changing {
		stages = m.workStages()
	}
	tall := len(stages)*3-1 <= m.height-6
	switch m.screen {
	case working:
		keys = quiet.Render("ctrl+c stops; what is done is kept")
		if m.wide() {
			height := max(len(stages), min(14, m.height-6))
			if tall {
				height = len(stages)*3 - 1
			}
			right = m.work(height)
		}
	case finished:
		keys = quiet.Render("o open the video · q quit")
		right = m.look.good().Bold(true).Render("Your video is ready") + "\n" + wrapped(m.video()) + "\n\n" +
			wrapped("Most photos need a credit. Publish this file with the video:\n"+filepath.Join(m.out, "credits.csv"))
	case failed:
		keys = quiet.Render("q quit")
		end := ""
		if m.name != "" && len(m.steps) > 0 {
			if runtime.GOOS == "linux" && m.steps[m.at].title == drawing {
				end = "\n\n" + wrapped("If the browser did not start: npx playwright install-deps chromium-headless-shell")
			}
			end += "\n\n" + quiet.Render(wrapped("Everything: runs/"+m.name+".log\nTry again: ./make-video.sh "+m.name))
		}
		right = m.look.bad().Render(wrapped(m.problem))
		// The last lines tell the reason, so the first ones go when the window is low.
		said := strings.Split(wrapped(strings.Join(m.lines, "\n")), "\n")
		room := m.height - strings.Count(right+end, "\n") - 9
		if !m.wide() {
			room -= len(stages) + 1
		}
		right += "\n\n" + strings.Join(said[max(0, len(said)-max(3, room)):], "\n") + end
	}

	body := right
	if m.wide() && len(stages) > 0 {
		body = lipgloss.JoinHorizontal(lipgloss.Top, m.look.sidebar(stages, tall), strings.Repeat(" ", sideGap), right)
	} else if len(stages) > 0 && m.screen != asking {
		body = strings.TrimRight(m.checklist()+"\n"+right, "\n")
	}
	keys = ansi.Truncate(keys, m.inside(), "…")
	text := lipgloss.NewStyle().Padding(1, 2).Render(ansi.Truncate(m.look.header(about), m.inside(), "…") + "\n\n" + body + "\n\n" + keys)
	if m.height > 0 && lipgloss.Height(text) > m.height {
		// The title goes first when the window is low, then the end of the text.
		lines := strings.Split(body, "\n")
		text = lipgloss.NewStyle().Padding(0, 2).Render(strings.Join(lines[:max(1, min(len(lines), m.height-1))], "\n") + "\n" + keys)
	}
	view := tea.NewView(text)
	view.AltScreen = true
	view.WindowTitle = "Wikimost"
	return view
}

func main() {
	quit := func(text string) {
		fmt.Fprintln(os.Stderr, text)
		os.Exit(1)
	}
	lead, err := leadDays()
	if err != nil {
		quit("Start this with ./make-video.sh\n" + err.Error())
	}
	if _, err := readLocal(); err != nil {
		quit("Please correct local.toml, or delete it to be asked again.\n" + err.Error())
	}
	m := &model{a: &answers{begin: "start"}, lead: lead,
		spin: spinner.New(spinner.WithSpinner(spinner.Dot))}
	if len(os.Args) > 1 {
		name := strings.TrimSuffix(filepath.Base(os.Args[1]), ".toml")
		if _, err := os.Stat(runFile(name)); err != nil {
			quit(fmt.Sprintf("There is no video %s. There are: %s", name, strings.Join(earlierRuns(), ", ")))
		}
		if knowsPerson() {
			m.name = name
		} else {
			m.a.run = name
		}
	}
	m.form = m.questions()
	program = tea.NewProgram(m)
	// The window was closed. Bubble Tea itself only ends on the other signals.
	closed := make(chan os.Signal, 1)
	signal.Notify(closed, syscall.SIGHUP)
	go func() { <-closed; program.Quit() }()
	_, err = program.Run()
	os.Remove(runFile(draft))
	stop(m.cmd) // it has a group of its own, so nothing else ends it
	if err != nil {
		quit(err.Error())
	}
	if m.stopped && m.name != "" {
		fmt.Printf("Stopped. To go on: ./make-video.sh %s\n", m.name)
		if m.screen == reviewing {
			fmt.Printf("To change photos or topics, see \"Correct topics and photos\" in the README.\n")
		}
	}
	if m.screen == finished {
		fmt.Println(m.video())
	}
	if m.screen == failed {
		if m.name != "" {
			m.problem += ", see runs/" + m.name + ".log\nTry again: ./make-video.sh " + m.name
		}
		quit(m.problem)
	}
}
