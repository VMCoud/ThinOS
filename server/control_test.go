package main

import (
	"encoding/json"
	"net"
	"strings"
	"testing"
	"time"
)

func TestControl(t *testing.T) {
	s := fleetFixture(t)
	id := fleetDevice(t, s, "lab")
	c := command{Action: "queue", Kind: "ipv4", IDs: []string{id}, Params: map[string]string{"action": "manual", "target": "eth0", "address": "invalid"}}
	if _, err := s.change(c); err == nil {
		t.Fatal("invalid ip")
	}
	c.Kind = "wifi"
	c.Password = randomID()
	c.Params = map[string]string{"target": "wlan0", "address": "02:01:02:03:04:05"}
	if _, err := s.change(c); err != nil {
		t.Fatal(err)
	}
	var payload string
	if err := s.db.QueryRow("SELECT payload FROM jobs").Scan(&payload); err != nil || strings.Contains(payload, c.Password) {
		t.Fatal("secret persisted", err)
	}
	var job task
	if err := json.Unmarshal([]byte(payload), &job); err != nil {
		t.Fatal(err)
	}
	confirm := command{Action: "confirm", IDs: []string{job.ID}}
	if _, err := s.change(confirm); err == nil {
		t.Fatal("early confirmation")
	}
	if _, err := s.db.Exec("UPDATE jobs SET state='running',detail='试用至 123'"); err != nil {
		t.Fatal(err)
	}
	if _, err := s.change(confirm); err != nil {
		t.Fatal(err)
	}
	if _, err := s.change(confirm); err == nil {
		t.Fatal("duplicate")
	}
	mac, _ := net.ParseMAC("02:01:02:03:04:05")
	packet := magic(mac)
	if len(packet) != 102 || packet[5] != 255 || packet[101] != 5 || job.Expires <= time.Now().Unix() {
		t.Fatal("magic packet or expiry")
	}
}
