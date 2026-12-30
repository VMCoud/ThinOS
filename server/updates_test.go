package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"crypto/ed25519"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestReleaseTrust(t *testing.T) {
	dir := t.TempDir()
	key, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	data := []byte("release")
	signature := ed25519.Sign(private, data)
	if trusted(dir, data, signature) {
		t.Fatal("unprovisioned")
	}
	if err = os.WriteFile(filepath.Join(dir, "release.pub"), key, 0600); err != nil {
		t.Fatal(err)
	}
	if !trusted(dir, data, signature) || trusted(dir, []byte("changed"), signature) {
		t.Fatal("signature")
	}
}

func TestUnbindDuringDownload(t *testing.T) {
	s := fleetFixture(t)
	a, err := newAgent(s.db, s.dir, s.dir)
	if err != nil {
		t.Fatal(err)
	}
	key, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(s.dir, "release.pub"), key, 0600); err != nil {
		t.Fatal(err)
	}
	var buf bytes.Buffer
	gz := gzip.NewWriter(&buf)
	archive := tar.NewWriter(gz)
	if err = archive.WriteHeader(&tar.Header{Name: "ThinOS-linux/VERSION", Size: 2}); err != nil {
		t.Fatal(err)
	}
	if _, err = archive.Write([]byte("v2")); err != nil {
		t.Fatal(err)
	}
	if err = archive.Close(); err != nil {
		t.Fatal(err)
	}
	if err = gz.Close(); err != nil {
		t.Fatal(err)
	}
	blob := append(ed25519.Sign(private, buf.Bytes()), buf.Bytes()...)
	center := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if _, e := s.db.Exec("DELETE FROM binding"); e != nil {
			t.Error(e)
		}
		w.Write(blob)
	}))
	defer center.Close()
	b := binding{URL: center.URL, Token: randomID()}
	if _, err = s.db.Exec("INSERT INTO binding VALUES(1,?,'seat','',?)", b.URL, b.Token); err != nil {
		t.Fatal(err)
	}
	job := task{Release: digest(blob), Expires: time.Now().Unix() + 60}
	if err = a.stage(b, job); err == nil {
		t.Fatal("published upgrade after unbind")
	}
	if _, err = os.Stat(filepath.Join(s.dir, "upgrade.ready")); !os.IsNotExist(err) {
		t.Fatal(err)
	}
}
