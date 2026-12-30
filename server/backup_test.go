package main

import (
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBackup(t *testing.T) {
	s := fleetFixture(t)
	id := fleetDevice(t, s, "lab")
	w := httptest.NewRecorder()
	s.backup(w, "admin")
	path := filepath.Join(t.TempDir(), "copy.db")
	if err := os.WriteFile(path, w.Body.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	db, err := openStore(path)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	var restored string
	if err = db.QueryRow("SELECT id FROM devices").Scan(&restored); err != nil || restored != id {
		t.Fatal(err)
	}
	if csvCell(" +cmd") != "' +cmd" {
		t.Fatal("CSV formula")
	}
}

func TestBackupDenial(t *testing.T) {
	s := fleetFixture(t)
	if _, err := s.db.Exec("INSERT INTO users VALUES('limited','salt',NULL,'reader','')"); err != nil {
		t.Fatal(err)
	}
	body := strings.NewReader("{}")
	r := httptest.NewRequest("POST", "/api/fleet/backup", body)
	r.Header.Set("Authorization", "Bearer "+s.issue("salt"))
	w := httptest.NewRecorder()
	s.manage(w, r)
	if w.Code != 403 || body.Len() > 0 {
		t.Fatalf("status %d, unread bytes %d", w.Code, body.Len())
	}
}
