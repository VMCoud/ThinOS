package main

import (
	"testing"
	"time"
)

func fleetDevice(t *testing.T, s *service, team string) string {
	t.Helper()
	id := randomID()
	if _, err := s.db.Exec("INSERT INTO devices(id,name,team,state,seen) VALUES(?,?,?,'active',?)", id, id, team, time.Now().Unix()); err != nil {
		t.Fatal(err)
	}
	return id
}

func TestGroupIsolation(t *testing.T) {
	s := fleetFixture(t)
	one, two := fleetDevice(t, s, "A"), fleetDevice(t, s, "B")
	if err := s.db.setAdmin("admin", randomID(), ""); err != nil {
		t.Fatal(err)
	}
	c := command{Action: "user", Name: "alice", Team: "A", Role: "group", Password: randomID()}
	if _, err := s.change(c); err != nil {
		t.Fatal(err)
	}
	var salt string
	if err := s.db.QueryRow("SELECT salt FROM users").Scan(&salt); err != nil {
		t.Fatal(err)
	}
	token := s.issue(salt)
	if !s.validSession(token) {
		t.Fatal("user session")
	}
	for _, job := range []command{{Action: "queue", Kind: "volume", IDs: []string{one, two}}, {Action: "group", IDs: []string{one}}, {Action: "user"}} {
		if _, err := s.changeAs(job, salt); err != forbidden {
			t.Fatal(job.Action, err)
		}
	}
	if _, err := s.changeAs(command{Action: "queue", Kind: "mute", IDs: []string{one}}, salt); err != nil {
		t.Fatal(err)
	}
	data, err := s.snapshot(salt)
	if err != nil || len(data["devices"].([]map[string]any)) != 1 || len(data["jobs"].([]map[string]any)) != 1 {
		t.Fatal(err)
	}
	c.Role = "reader"
	if _, err = s.change(c); err != nil || s.validSession(token) {
		t.Fatal("revocation", err)
	}
}
