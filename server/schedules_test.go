package main

import (
	"testing"
	"time"
)

func TestSchedules(t *testing.T) {
	s := fleetFixture(t)
	fleetDevice(t, s, "lab")
	fleetDevice(t, s, "other")
	now := time.Now().Unix()
	if _, err := s.change(command{Action: "plan", Kind: "refresh", Team: "lab", Next: now + 5, Retries: 1, Days: 127}); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 2; i++ {
		if err := s.tick(now + 6); err != nil {
			t.Fatal(err)
		}
	}
	var count int
	if err := s.db.QueryRow("SELECT COUNT(*) FROM jobs").Scan(&count); err != nil || count != 1 {
		t.Fatal(count, err)
	}
	if _, err := s.db.Exec("UPDATE jobs SET state='failed'"); err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 2; i++ {
		if err := s.tick(now + 35); err != nil {
			t.Fatal(err)
		}
	}
	if err := s.db.QueryRow("SELECT COUNT(*) FROM jobs").Scan(&count); err != nil || count != 2 {
		t.Fatal(count, err)
	}
}
