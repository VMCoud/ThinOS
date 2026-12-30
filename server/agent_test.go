package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestSeatRejectsViewer(t *testing.T) {
	s := fleetFixture(t)
	s.viewer = randomID()
	s.agent = &agent{db: s.db}
	req := httptest.NewRequest("POST", "http://127.0.0.1:8765/api/seat", strings.NewReader("{}"))
	req.Header.Set("Authorization", "Bearer "+s.viewer)
	req.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	s.localAgent(w, req)
	if w.Code != 401 {
		t.Fatalf("viewer received HTTP %d", w.Code)
	}
}

func TestAgentAtomicApply(t *testing.T) {
	s := fleetFixture(t)
	a := agent{db: s.db}
	job := task{ID: randomID(), Kind: "config", Config: json.RawMessage(encode(t, sample())), Expires: time.Now().Unix() + 60}
	for i := 0; i < 2; i++ {
		result, err := a.apply(job)
		if err != nil || result.State != "done" {
			t.Fatal(result, err)
		}
	}
	c, err := s.db.load(context.Background())
	if err != nil || c.Revision != 2 || len(c.Profiles) != 1 {
		t.Fatal(err, c)
	}
	job.ID = randomID()
	result, err := a.apply(job)
	if err != nil || result.State != "conflict" {
		t.Fatal(result, err)
	}
}

func TestRevocationDropsPending(t *testing.T) {
	s := fleetFixture(t)
	center := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusForbidden)
	}))
	defer center.Close()
	a, err := newAgent(s.db, s.dir, s.dir)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.db.Exec("INSERT INTO binding VALUES(1,?,'seat','',?)", center.URL, randomID()); err != nil {
		t.Fatal(err)
	}
	a.pending = &task{ID: randomID(), Kind: "reboot", Expires: time.Now().Unix() + 60}
	if err = a.sync(); err != denied {
		t.Fatal(err)
	}
	if a.pending != nil {
		t.Fatal("pending command survived revocation")
	}
}
