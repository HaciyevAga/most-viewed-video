package main

// The steps of making a video, and how far the running one is.

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"regexp"
	"strconv"
	"syscall"
	"time"

	tea "charm.land/bubbletea/v2"
)

const drawing = "Draw test pictures"

type step struct {
	title string
	args  []string
}

func steps(name string) (before []step, full step) {
	run := runFile(name)
	var packages struct{ Dependencies map[string]string }
	if text, err := os.ReadFile("package.json"); err == nil {
		json.Unmarshal(text, &packages)
	}
	for p := range packages.Dependencies {
		if _, err := os.Stat("node_modules/" + p); err != nil {
			before = []step{{"Install packages", []string{"npm", "ci"}}}
		}
	}
	before = append(before,
		step{"Prepare the browser", []string{"npx", "playwright", "install", "chromium-headless-shell"}},
		step{"Download page views", []string{"python3", "stage1_data.py", run}},
		step{"Sort articles into topics", []string{"python3", "stage2_clean.py", run}},
		step{drawing, []string{"python3", "stage3_frame.py", "--config", run}},
		step{"Get photos, find faces", []string{"python3", "stage5_images.py", "--config", run}},
		step{"Make a test clip", []string{"python3", "stage5_render.py", "--config", run, "--test"}})
	return before, step{"Make the full video", []string{"python3", "stage5_render.py", "--config", run}}
}

type lineMsg string
type exitMsg struct{ err error }

// start runs a step; its output arrives as messages and in the log file.
func start(s step, log string, send func(tea.Msg)) (*exec.Cmd, error) {
	file, err := os.OpenFile(log, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		return nil, err
	}
	fmt.Fprintf(file, "\n=== %s  %s %v\n", time.Now().Format(time.DateTime), s.title, s.args)
	cmd := exec.Command(s.args[0], s.args[1:]...)
	cmd.Env = append(os.Environ(), "PYTHONUNBUFFERED=1")
	// Its own group, so that stop also reaches the browsers and ffmpeg.
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	read, write, err := os.Pipe()
	if err != nil {
		return nil, err
	}
	cmd.Stdout, cmd.Stderr = write, write
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	write.Close()
	go func() {
		lines := bufio.NewScanner(read)
		lines.Buffer(nil, 1<<20)
		for lines.Scan() {
			fmt.Fprintln(file, lines.Text())
			send(lineMsg(lines.Text()))
		}
		read.Close()
		err := cmd.Wait()
		file.Close()
		send(exitMsg{err})
	}()
	return cmd, nil
}

func stop(cmd *exec.Cmd) {
	if cmd != nil && cmd.Process != nil {
		syscall.Kill(-cmd.Process.Pid, syscall.SIGTERM)
	}
}

var (
	partLine  = regexp.MustCompile(`^Part (\d+) of (\d+)( done)?`)
	countLine = regexp.MustCompile(`(?:^| )(\d+)(?:/| of )(\d+)(?:[ ,;:]|$)`) // not the dates in an address
)

// progress reads how far a step is from its output.
type progress struct {
	begun, counting   time.Time
	first, part       float64 // part is from 0 to 1, below 0 when unknown
	parts, partsReady float64
}

func (p *progress) read(line string, now time.Time) {
	number := func(s string) float64 { n, _ := strconv.ParseFloat(s, 64); return n }
	var part float64
	if m := partLine.FindStringSubmatch(line); m != nil {
		p.parts, p.partsReady = number(m[2]), number(m[1])
		if m[3] == "" {
			p.partsReady--
		}
		part = p.partsReady / p.parts
	} else if m := countLine.FindStringSubmatch(line); m != nil && number(m[2]) > 0 {
		part = number(m[1]) / number(m[2])
		if p.parts > 0 {
			part = (p.partsReady + part) / p.parts
		}
	} else {
		return
	}
	part = min(1, part)
	if p.part < 0 || part < p.part { // the first count, or the next list
		p.first, p.counting = part, now
	}
	p.part = part
}

// left estimates the remaining time, or returns 0 when it is too early to say.
func (p *progress) left(now time.Time) time.Duration {
	gone := p.part - p.first
	if p.part < 0 || gone < 0.03 || now.Sub(p.counting) < 3*time.Second {
		return 0
	}
	return time.Duration(float64(now.Sub(p.counting)) * (1 - p.part) / gone)
}
