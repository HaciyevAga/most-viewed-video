package main

// How the app looks: the colours of the videos, the steps as tiles, the theme of the questions.

import (
	"image/color"
	"strings"

	"charm.land/huh/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"
)

const (
	sideWidth  = 26 // of the steps on the left
	sideGap    = 2
	widest     = 92 // of everything
	wideWindow = 80 // below, the steps on the left go
)

// tiles are the topic colours of the videos, in the order of the steps.
var tiles = []struct {
	color string
	dark  bool // black text is easier to read on it
}{{"#1FA08A", true}, {"#7B3FB5", false}, {"#2F6FDE", false}, {"#F07F1D", true},
	{"#C99A06", true}, {"#E85D9E", true}, {"#2E9E44", true}, {"#8B5A2B", false}, {"#D62839", false}}

const red = 8 // only for what went wrong

func tile(n int) lipgloss.Style {
	t := tiles[n]
	text := "#FFFFFF"
	if t.dark {
		text = "#111111"
	}
	return lipgloss.NewStyle().Background(lipgloss.Color(t.color)).Foreground(lipgloss.Color(text))
}

// look has the colours that depend on the background of the terminal.
type look struct{ light bool }

func (l look) pick(light, dark string) color.Color {
	if l.light {
		return lipgloss.Color(light)
	}
	return lipgloss.Color(dark)
}

func (l look) style(light, dark string) lipgloss.Style {
	return lipgloss.NewStyle().Foreground(l.pick(light, dark))
}

func (l look) quiet() lipgloss.Style { return l.style("#5F6168", "#A3A5AE") }
func (l look) good() lipgloss.Style  { return l.style("#1D7A30", "#4CC264") }
func (l look) bad() lipgloss.Style   { return l.style("#B81D2E", "#FF6B7D").Bold(true) }
func (l look) strong() lipgloss.Style {
	return lipgloss.NewStyle().Bold(true)
}

// empty is a tile that has no colour yet.
func (l look) empty() lipgloss.Style {
	return l.style("#1B1C20", "#F2F2EE").Background(l.pick("#DCDDE2", "#2A2C34"))
}

func (l look) header(about string) string {
	var b strings.Builder
	b.WriteString(l.strong().Render("WIKIMOST") + "  ")
	for _, n := range []int{red, 3, 4, 0, 2, 1} { // as a rainbow
		b.WriteString(tile(n).Render("  "))
	}
	return b.String() + strings.Repeat(" ", sideWidth+sideGap-22) + l.quiet().Render(about)
}

type state int

const (
	later state = iota
	running
	done
	broken
)

var marks = map[state]string{later: "· ", running: "● ", done: "✔ ", broken: "✘ "}

// stage is one step on the left, with its answer or time.
type stage struct {
	title, detail string
	state         state
}

// fit cuts a text or fills it up, so that it is exactly as wide as asked.
func fit(text string, width int) string {
	text = ansi.Truncate(text, width, "…")
	return text + strings.Repeat(" ", max(0, width-ansi.StringWidth(text)))
}

// sidebar draws the steps as tiles; when they are not tall, each has one line.
func (l look) sidebar(stages []stage, tall bool) string {
	var lines []string
	for i, s := range stages {
		style := l.empty() // there are at most 8 steps
		if s.state != later {
			style = tile(i)
		}
		if s.state == broken {
			style = tile(red)
		}
		title := " " + marks[s.state] + s.title
		if !tall {
			if room := sideWidth - ansi.StringWidth(s.detail) - 1; ansi.StringWidth(title) < room {
				title = fit(title, room) + s.detail
			}
			lines = append(lines, style.Render(fit(title, sideWidth)))
			continue
		}
		if i > 0 {
			lines = append(lines, strings.Repeat(" ", sideWidth))
		}
		lines = append(lines, style.Bold(s.state != later).Render(fit(title, sideWidth)),
			style.Render(fit("   "+s.detail, sideWidth)))
	}
	return strings.Join(lines, "\n")
}

// gauge is a tile that fills with colour from the left. part is from 0 to 1.
func (l look) gauge(text []string, part float64, n, width, height int) string {
	full := int(float64(width)*min(1, max(0, part)) + 0.5)
	lines := make([]string, height)
	for i := range lines {
		line := ""
		if i < len(text) {
			line = "  " + text[i]
		}
		line = fit(line, width)
		lines[i] = tile(n).Bold(i == 1).Render(ansi.Cut(line, 0, full)) + l.empty().Bold(i == 1).Render(ansi.Cut(line, full, width))
	}
	return strings.Join(lines, "\n")
}

var figures = map[rune][5]string{
	'0': {"███", "█ █", "█ █", "█ █", "███"}, '1': {" █ ", "██ ", " █ ", " █ ", "███"},
	'2': {"███", "  █", "███", "█  ", "███"}, '3': {"███", "  █", "███", "  █", "███"},
	'4': {"█ █", "█ █", "███", "  █", "  █"}, '5': {"███", "█  ", "███", "  █", "███"},
	'6': {"███", "█  ", "███", "█ █", "███"}, '7': {"███", "  █", "  █", "  █", "  █"},
	'8': {"███", "█ █", "███", "█ █", "███"}, '9': {"███", "█ █", "███", "  █", "███"},
	'%': {"█ █", "  █", " █ ", "█  ", "█ █"},
}

// digits writes a number in large figures. Each point is two letters wide, so it is square.
func digits(text string) []string {
	lines := make([]string, 5)
	for i := range lines {
		for _, r := range text {
			for _, point := range figures[r][i] {
				lines[i] += strings.Repeat(string(point), 2)
			}
			lines[i] += "  "
		}
	}
	return lines
}

// theme is how the questions look. It is asked again for each picture, so it follows the
// width of the window and the background.
func theme(now func() (l look, width int)) huh.Theme {
	return huh.ThemeFunc(func(bool) *huh.Styles {
		l, width := now()
		t := huh.ThemeBase(!l.light)
		t.Focused.Base = lipgloss.NewStyle()
		t.Blurred.Base = lipgloss.NewStyle()
		t.Focused.Title = l.strong().MarginBottom(1)
		t.Blurred.Title = l.quiet().MarginBottom(1)
		t.Focused.Description = l.quiet().MarginBottom(1)
		t.Blurred.Description = l.quiet().MarginBottom(1)
		t.Focused.ErrorIndicator = l.bad().SetString(" *")
		t.Focused.ErrorMessage = l.bad()
		t.Focused.SelectSelector = tile(1).Bold(true).SetString("> ")
		t.Focused.SelectedOption = tile(1).Bold(true).Width(max(1, width-2))
		t.Blurred.SelectSelector = lipgloss.NewStyle().SetString("> ")
		t.Focused.TextInput.Prompt = l.style("#7B3FB5", "#B98AE6").Bold(true)
		t.Focused.TextInput.Cursor = l.style("#7B3FB5", "#B98AE6")
		t.Focused.TextInput.Placeholder = l.quiet()
		t.Blurred.TextInput.Placeholder = l.quiet()
		t.Help.ShortKey, t.Help.ShortDesc = l.quiet().Bold(true), l.quiet()
		t.Help.ShortSeparator = l.quiet()
		return t
	})
}
