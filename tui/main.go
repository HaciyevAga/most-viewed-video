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
	"strings"
	"syscall"
	"time"

	bar "charm.land/bubbles/v2/progress"
	"charm.land/bubbles/v2/spinner"
	tea "charm.land/bubbletea/v2"
	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"
)

var (
	accent = lipgloss.NewStyle().Foreground(lipgloss.Color("#E85D9E")).Bold(true)
	good   = lipgloss.NewStyle().Foreground(lipgloss.Color("#2E9E44"))
	bad    = lipgloss.NewStyle().Foreground(lipgloss.Color("#F0506A")).Bold(true)
	quiet  = lipgloss.NewStyle().Foreground(lipgloss.Color("#8C8C8C"))
	strong = lipgloss.NewStyle().Bold(true)
	page   = lipgloss.NewStyle().Padding(1, 2)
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
	form      *huh.Form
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
	bar       bar.Model
	spin      spinner.Model
	lines     []string
	estimate  string
	choice    string
	settings  []setting
	pick      int  // the chosen setting, below 0 for none
	editing   bool // its value is asked, not which one
	value     string
	changed   bool // since the last start
	reviewed  bool // the test clip is there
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
	first, last := firstStart(lead), yesterday()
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
	var shapes []huh.Option[int]
	for i, s := range sizes {
		shapes = append(shapes, huh.NewOption(s.Label, i))
	}

	home := huh.NewGroup(huh.NewSelect[string]().Title("What would you like to do?").Options(runs...).
		Height(min(12, len(runs)+2)).Value(&a.run)).WithHideFunc(func() bool { return len(runs) == 1 })
	person := huh.NewGroup(
		huh.NewInput().Title("Your e-mail").Value(&a.mail).Validate(m.unlessBack(checkMail)).
			Description("Wikimedia wants a contact address and gets it with every request.\nIt is kept in local.toml on this computer."),
		huh.NewInput().Title("Name or handle for the corner of the video").Description("Leave it empty for none.").Value(&a.handle),
	).WithHideFunc(func() bool { return knowsPerson() })
	period := func() string { return a.period }
	groups := []*huh.Group{home, person,
		huh.NewGroup(huh.NewSelect[string]().Title("Which Wikipedia?").Options(langs...).Height(14).Value(&a.language).
			Description("Press / to search. Languages with other than Latin letters are not possible yet.")).WithHideFunc(isOld),
		huh.NewGroup(huh.NewSelect[string]().Title("Which time?").Value(&a.period).Options(
			huh.NewOption("The last 12 months", "year"),
			huh.NewOption("Since 2020", "2020"),
			huh.NewOption("Everything, since "+first.Format("2 January 2006"), "all"),
			huh.NewOption("Choose the dates…", "custom"))).WithHideFunc(isOld),
		huh.NewGroup(
			huh.NewInput().Title("First day").Placeholder("2024-01-01").Value(&a.start).
				Validate(m.unlessBack(func(s string) error { return checkDay(s, first, last.AddDate(0, 0, -14)) })),
			huh.NewInput().Title("Last day").Placeholder(iso(last)).Value(&a.end).Validate(m.unlessBack(func(s string) error {
				from, err := time.Parse(time.DateOnly, a.start)
				if err != nil {
					from = first
				}
				return checkDay(s, from.AddDate(0, 0, 14), last)
			})),
		).WithHideFunc(func() bool { return isOld() || period() != "custom" }),
		huh.NewGroup(huh.NewSelect[int]().Title("Which size?").Options(shapes...).Value(&a.size)).WithHideFunc(isOld),
		huh.NewGroup(huh.NewSelect[string]().Title("How fast?").Value(&a.speed).Height(7).OptionsFunc(func() []huh.Option[string] {
			var options []huh.Option[string]
			from, to := a.dates(lead)
			for _, s := range speeds {
				options = append(options, huh.NewOption(fmt.Sprintf("%-8s %s", s.Name, clock(secondsFor(s.Seconds, from, to))), s.Name))
			}
			return append(options, huh.NewOption("Choose the length…", "custom"))
		}, []*string{&a.period, &a.start, &a.end})).WithHideFunc(isOld),
		huh.NewGroup(huh.NewInput().Title("Length in seconds").Value(&a.seconds).Validate(m.unlessBack(checkSeconds))).
			WithHideFunc(func() bool { return isOld() || a.speed != "custom" }),
		huh.NewGroup(
			huh.NewInput().Title("Name of this video").Value(&a.name).
				DescriptionFunc(func() string { return "Leave it empty for " + a.defaultName(lead) }, a).
				Validate(m.unlessBack(func(s string) error {
					if s == "" {
						return nil
					}
					return checkName(s)
				})),
			huh.NewSelect[string]().Title("Start?").Options(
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
	return m.styled(huh.NewForm(huh.NewGroup(huh.NewSelect[string]().Title("Happy with the photos and the test clip?").
		Description(m.estimate+"\nThe files are in "+m.out).Value(&m.choice).Options(
		huh.NewOption("▶  Make the full video", "make"),
		huh.NewOption("   Look at the photos", "photos"),
		huh.NewOption("   Play the test clip", "clip"),
		huh.NewOption("   See the list of topics", "topics"),
		huh.NewOption("⚙  Change settings", "change"),
		huh.NewOption("■  Stop here, to correct photos or topics first", "stop")))))
}

// change shows the list of all settings.
func (m *model) change() tea.Cmd {
	var err error
	if m.settings, err = readSettings(m.name); err != nil {
		return m.fail(err.Error())
	}
	done := "✔  Done, start"
	if m.reviewed && !m.changed {
		done = "✔  Done"
	}
	options := []huh.Option[int]{huh.NewOption(done, -1)}
	for i, s := range m.settings {
		line := []rune(fmt.Sprintf("%-30s %s", s.name(), s.Value))
		if room := max(20, min(68, m.width-12)); len(line) > room {
			line = append(line[:room-1], '…')
		}
		options = append(options, huh.NewOption(string(line), i))
	}
	m.screen, m.editing = changing, false
	m.form = m.styled(huh.NewForm(huh.NewGroup(huh.NewSelect[int]().Title("Which setting?").
		Description("Press / to search. Each change is saved at once in " + runFile(m.name) + ".").
		Options(options...).Height(max(6, min(20, m.height-10))).Value(&m.pick))))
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
		about = append([]string{bad.Render("Not saved: " + problem)}, about...)
	}
	m.editing = true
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
			if err := changeSetting(m.name, s, m.value); err != nil {
				return m.edit(err.Error())
			}
			m.changed = true
		}
		return m.change()
	case m.pick >= 0:
		m.value = m.settings[m.pick].Value
		return m.edit("")
	case m.reviewed && !m.changed:
		m.screen, m.form = reviewing, m.review()
		return m.form.Init()
	}
	return m.begin(m.name)
}

func (m *model) styled(f *huh.Form) *huh.Form {
	f = f.WithTheme(huh.ThemeFunc(huh.ThemeCharm)).WithShowHelp(true)
	if m.width > 0 {
		f = f.WithWidth(min(76, m.width-4))
	}
	return f
}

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
		return m.begin(m.name)
	}
	return m.form.Init()
}

func (m *model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch msg := msg.(type) {
	case tea.WindowSizeMsg:
		m.width, m.height = msg.Width, msg.Height
		m.bar.SetWidth(max(10, min(44, msg.Width-24)))
		if m.form != nil {
			m.styled(m.form)
		}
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
		m.screen, m.form = reviewing, m.review()
		return m, m.form.Init()
	}

	if m.screen != asking && m.screen != changing && m.screen != reviewing {
		return m, nil
	}
	next, cmd := m.form.Update(msg)
	m.form = next.(*huh.Form)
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
	if m.a.mail != "" {
		if err := m.a.savePerson(); err != nil {
			return m.fail(err.Error())
		}
	}
	name := m.a.run
	if name == "" {
		if name = m.a.name; name == "" {
			name = m.a.defaultName(m.lead)
		}
		m.a.name = name
		if err := m.a.save(m.lead); err != nil {
			return m.fail(err.Error())
		}
	}
	if m.a.begin == "change" {
		m.name, m.pick = name, -1
		return m.change()
	}
	return m.begin(name)
}

// The title with a small map in the colours of the video.
func header() string {
	block := func(color, text string) string {
		return lipgloss.NewStyle().Foreground(lipgloss.Color(color)).Render(text)
	}
	return block("#7B3FB5", "███") + " " + block("#D62839", "██") + " " + block("#C99A06", "█") + "   " + accent.Render("MOST VIEWED") + "\n" +
		block("#2F6FDE", "██") + " " + block("#1FA08A", "███") + " " + block("#F07F1D", "█") + "   " + quiet.Render("Wikipedia, as a moving map") + "\n\n"
}

func short(d time.Duration) string {
	if d < time.Minute {
		return fmt.Sprintf("%d s", int(d.Seconds()))
	}
	return fmt.Sprintf("%d min %d s", int(d.Minutes()), int(d.Seconds())%60)
}

func (m *model) checklist() string {
	var b strings.Builder
	b.WriteString(strong.Render(m.name) + "\n\n")
	for i, s := range m.steps {
		switch {
		case i < m.at:
			fmt.Fprintf(&b, "%s %-28s %s\n", good.Render("✔"), s.title, quiet.Render(short(m.took[i])))
		case i > m.at:
			b.WriteString(quiet.Render("· "+s.title) + "\n")
		case m.screen == failed:
			b.WriteString(bad.Render("✘ "+s.title) + "\n")
		default:
			fmt.Fprintf(&b, "%s %s\n", m.spin.View(), accent.Render(s.title))
			if p := m.progress; p.part >= 0 {
				text := short(time.Since(p.begun))
				if left := p.left(time.Now()); left > 0 {
					text = "about " + short(left) + " left"
				}
				fmt.Fprintf(&b, "  %s %s\n", m.bar.ViewAs(p.part), quiet.Render(text))
			}
			if n := len(m.lines); n > 0 {
				line := []rune(m.lines[n-1])
				b.WriteString("  " + quiet.Render(string(line[:min(len(line), max(20, m.width-8))])) + "\n")
			}
		}
	}
	return b.String()
}

func (m *model) View() tea.View {
	body := ""
	switch m.screen {
	case asking:
		body = m.form.View()
	case changing:
		body = strong.Render(m.name) + "\n\n" + m.form.View()
	case reviewing:
		body = m.checklist() + "\n" + m.form.View()
	case working:
		body = m.checklist() + "\n" + quiet.Render("ctrl+c stops; what is done is kept")
	case finished:
		body = m.checklist() + "\n" + good.Bold(true).Render("Your video is ready") + "\n" + m.video() + "\n\n" +
			"Most photos need a credit. Publish this file with the video:\n" + filepath.Join(m.out, "credits.csv") +
			"\n\n" + quiet.Render("o open the video · q quit")
	case failed:
		end := ""
		if m.name != "" && len(m.steps) > 0 {
			body = m.checklist() + "\n"
			if runtime.GOOS == "linux" && m.steps[m.at].title == drawing {
				end = "\n\nIf the browser did not start: npx playwright install-deps chromium-headless-shell"
			}
			end += "\n\n" + quiet.Render("Everything: runs/"+m.name+".log") + "\n" + quiet.Render("Try again: ./make-video.sh "+m.name)
		}
		body += bad.Render(m.problem)
		end += "\n\n" + quiet.Render("q quit")
		// The last lines tell the reason, so the first ones go when the window is low.
		said := strings.Split(lipgloss.NewStyle().Width(max(20, m.width-4)).Render(strings.Join(m.lines, "\n")), "\n")
		room := max(3, m.height-strings.Count(body+end, "\n")-3)
		body += "\n" + strings.Join(said[max(0, len(said)-room):], "\n") + end
	}
	text := page.Render(header() + body)
	if m.height > 0 && lipgloss.Height(text) > m.height {
		text = body // the title goes first when the window is low
	}
	view := tea.NewView(text)
	view.AltScreen = true
	view.WindowTitle = "Most viewed"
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
		bar:  bar.New(bar.WithColors(lipgloss.Color("#7B3FB5"), lipgloss.Color("#E85D9E"))),
		spin: spinner.New(spinner.WithSpinner(spinner.Dot), spinner.WithStyle(accent))}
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
