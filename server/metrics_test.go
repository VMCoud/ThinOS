package main

import (
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestMetrics(t *testing.T) {
	s := fleetFixture(t)
	id := fleetDevice(t, s, "A")
	tx, err := s.db.Begin()
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Rollback()
	if err = sampleMetrics(tx, id, time.Now().Unix(), map[string]string{"温度": "NaN", "CPU": "31%", "下载": "4.25"}); err != nil {
		t.Fatal(err)
	}
	if err = tx.Commit(); err != nil {
		t.Fatal(err)
	}
	for team, status := range map[string]int{"A": 200, "B": 403} {
		w := httptest.NewRecorder()
		s.trends(w, principal{Role: "group", Team: team}, id)
		if w.Code != status || (status == 200 && !strings.Contains(w.Body.String(), "4.25")) {
			t.Fatal(w.Code, w.Body)
		}
	}
}
