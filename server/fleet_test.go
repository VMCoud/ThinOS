package main

import (
	"encoding/json"
	"path/filepath"
	"testing"
	"time"
)

func fleetFixture(t *testing.T) *service {
	t.Helper()
	dir := t.TempDir()
	db, err := openStore(filepath.Join(dir, "config.db"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	if err = initFleet(db); err != nil {
		t.Fatal(err)
	}
	return &service{db: db, dir: dir, fleet: "localhost:8443"}
}

func TestApprovalHandshake(t *testing.T) {
	s := fleetFixture(t)
	code, err := s.change(command{Action: "invite"})
	if err != nil {
		t.Fatal(err)
	}
	token := randomID()
	wire, err := json.Marshal(heartbeat{Name: "seat", Code: code})
	if err != nil {
		t.Fatal(err)
	}
	var b heartbeat
	if err = json.Unmarshal(wire, &b); err != nil {
		t.Fatal(err)
	}
	pending, err := s.pulse(token, b)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = s.change(command{Action: "approve", IDs: []string{pending.ID}}); err != nil {
		t.Fatal(err)
	}
	reply, err := s.pulse(token, b)
	if err != nil || reply.State != "active" || reply.Job != nil {
		t.Fatal(err, reply)
	}
}

func TestFleetLifecycle(t *testing.T) {
	s := fleetFixture(t)
	invite, err := s.change(command{Action: "invite"})
	if err != nil {
		t.Fatal(err)
	}
	token := randomID()
	beat := heartbeat{Name: "终端", Code: invite, Config: json.RawMessage(encode(t, sample()))}
	pending, err := s.pulse(token, beat)
	if err != nil || pending.State != "pending" {
		t.Fatal(err, pending)
	}
	if _, err = s.pulse(randomID(), beat); err == nil {
		t.Fatal("reused code")
	}
	ids := []string{pending.ID}
	if _, err = s.change(command{Action: "queue", IDs: ids, Kind: "reboot"}); err == nil {
		t.Fatal("pending device")
	}
	if _, err = s.change(command{Action: "approve", IDs: ids}); err != nil {
		t.Fatal(err)
	}
	if _, err = s.pulse(token, beat); err != nil {
		t.Fatal(err)
	}
	if _, err = s.change(command{Action: "queue", IDs: ids, Kind: "exec"}); err == nil {
		t.Fatal("unknown operation")
	}
	if _, err = s.change(command{Action: "queue", IDs: ids, Kind: "volume", Value: 37}); err != nil {
		t.Fatal(err)
	}
	delivery, err := s.pulse(token, beat)
	if err != nil || delivery.Job == nil || delivery.Job.Value != 37 {
		t.Fatal(err, delivery)
	}
	retry, err := s.pulse(token, beat)
	if err != nil || retry.Job.ID != delivery.Job.ID {
		t.Fatal("unstable retry")
	}
	beat.Result = &receipt{ID: delivery.Job.ID, State: "done", Detail: "ok"}
	next, err := s.pulse(token, beat)
	if err != nil || next.Job != nil {
		t.Fatal(err, next)
	}
	if _, err = s.change(command{Action: "queue", IDs: ids, Kind: "refresh"}); err != nil {
		t.Fatal(err)
	}
	if _, err = s.db.Exec("UPDATE jobs SET expires=?", time.Now().Unix()-1); err != nil {
		t.Fatal(err)
	}
	next, err = s.pulse(token, beat)
	if err != nil || next.Job != nil {
		t.Fatal("expired delivery")
	}
	if _, err = s.change(command{Action: "remove", IDs: ids}); err != nil {
		t.Fatal(err)
	}
	if _, err = s.pulse(token, beat); err == nil {
		t.Fatal("revocation")
	}
}
