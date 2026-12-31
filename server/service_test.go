package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"
	"time"
)

func sample() Config {
	p := Profile{ID: "a102dc34", Name: "办公电脑", Host: "rdp.example.test", Port: 3389, Username: "alice@example.test", Domain: "", Audio: true}
	return Config{Revision: 1, Delay: 5, Profiles: []Profile{p}, DefaultID: p.ID, AutoConnect: true}
}

func encode(t *testing.T, c Config) string {
	t.Helper()
	b, err := json.Marshal(c)
	if err != nil {
		t.Fatal(err)
	}
	return string(b)
}

func TestRedirectTargets(t *testing.T) {
	raw := `{"drive":false,"microphone":true,"camera":true,"printer":true,"usb":"","queue":"Laser","cameraId":"abcd:1234@1-2.3","sink":"hdmi","source":"mic"}`
	var r Redirect
	if err := json.Unmarshal([]byte(raw), &r); err != nil {
		t.Fatal(err)
	}
	for _, invalid := range []string{"x.monitor", "x,dev:y", "-x"} {
		if json.Unmarshal([]byte(strings.Replace(raw, "\"mic\"", "\""+invalid+"\"", 1)), &r) == nil {
			t.Fatal("invalid source accepted")
		}
	}
}

func TestPeripheralConfig(t *testing.T) {
	raw := encode(t, sample())
	policy := `{"storage":false,"usb":false,"clipboard":true,"files":false,"microphone":false,"camera":false,"printer":false,"hardware":true,"monitor":true,"peripherals":true,"preview":false,"printing":false}`
	redirect := `{"drive":true,"microphone":true,"printer":false,"camera":false,"usb":"1234:abcd"}`
	raw = strings.Replace(raw, "{", `{"securityPolicy":`+policy+",", 1)
	raw = strings.Replace(raw, `"profiles":[{`, `"profiles":[{"redirect":`+redirect+",", 1)
	c, err := parseConfig([]byte(raw))
	if err != nil {
		t.Fatal(err)
	}
	if !c.SecurityPolicy["scrcpy"] {
		t.Fatal("legacy policy should default to Android control")
	}
	disabled := strings.Replace(raw, policy, `{"scrcpy":false,`+policy[1:], 1)
	restricted, err := parseConfig([]byte(disabled))
	if err != nil || restricted.SecurityPolicy["scrcpy"] {
		t.Fatal("explicit Android restriction lost", err)
	}
	enabled := strings.Replace(raw, policy, `{"scrcpy":true,`+policy[1:], 1)
	updated, err := parseConfig([]byte(enabled))
	if err != nil || !updated.SecurityPolicy["scrcpy"] {
		t.Fatal("Android control permission missing", err)
	}
	if !strings.Contains(encode(t, c), "1234:abcd") {
		t.Fatal("lost redirect")
	}
	for _, bad := range []string{
		strings.Replace(enabled, `"scrcpy":true`, `"scrcpy":1`, 1),
		strings.Replace(raw, "1234:abcd", "auto", 1),
		strings.Replace(raw, "true", "null", 1),
		strings.Replace(raw, redirect, "{}", 1),
		strings.Replace(raw, policy, "null", 1),
		strings.Replace(raw, "drive", "Drive", 1),
		strings.Replace(raw, redirect, `{"drive":true,`+redirect[1:], 1),
	} {
		if _, err := parseConfig([]byte(bad)); err == nil {
			t.Fatal("invalid policy accepted")
		}
	}
}

func TestDevicePolicy(t *testing.T) {
	raw := encode(t, sample())
	add := func(policy string) string {
		return raw[:len(raw)-1] + `,"devicePolicy":` + policy + "}"
	}
	policy := `{"wifi":true,"network":false,"audio":false,"microphone":true,"display":true,"bluetooth":false,"input":false,"shutdown":true,"reboot":false,"suspend":false,"hibernate":false,"idle":true}`
	c, err := parseConfig([]byte(add(policy)))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(encode(t, c), "devicePolicy") {
		t.Fatal("policy lost")
	}
	for _, bad := range []string{"null", "{}", strings.Replace(policy, "true", "1", 1),
		strings.Replace(policy, "true", "null", 1), strings.Replace(policy, "wifi", "Wifi", 1),
		strings.Replace(policy, "{", `{"wifi":true,`, 1)} {
		if _, err := parseConfig([]byte(add(bad))); err == nil {
			t.Errorf("accepted %s", bad)
		}
	}
}

func TestValidation(t *testing.T) {
	orig := sample()
	raw := encode(t, orig)
	got, err := parseConfig([]byte(raw))
	if err != nil || !reflect.DeepEqual(got, orig) {
		t.Fatal(got, err)
	}
	for _, user := range []string{"", "john doe", "john\tuser", "a\\b", "a/b", "-u", "a,b", "ab:c", "a\u202eb", strings.Repeat("张", 129)} {
		c := sample()
		c.Profiles[0].Username = user
		if _, err := parseConfig([]byte(encode(t, c))); err == nil {
			t.Errorf("accepted username %q", user)
		}
	}
	for _, host := range []string{"192.168.2.1", "localhost", "rdp-test.example", "pc1", "10.22.33.256", "-flag", "one:3389", "a..b", "a/b", "192.168.01.1", "::1", " a", strings.Repeat("x", 64)} {
		want := host == "192.168.2.1" || host == "localhost" || host == "rdp-test.example" || host == "pc1"
		if validHost(host) != want {
			t.Errorf("host %q", host)
		}
	}
	for _, tc := range [][2]string{
		{"3389", "0"}, {"3389", "65536"}, {"3389", "3389.5"},
		{`"audio":true`, `"audio":null`}, {`"audio":true`, `"audio":1`},
		{`"audio":true`, `"audio":true,"password":"x"`},
		{`"audio":true`, `"audio":true,"audio":false`},
		{`"audio"`, `"Audio"`}, {`"audio":true,`, ""},
		{`"delay":5`, `"delay":4`}, {`"delay":5`, `"delay":5,"delay":5`},
		{`"revision":1`, `"revision":0`}, {`"defaultId":"a102dc34"`, `"defaultId":""`},
		{`"defaultId":"a102dc34"`, `"defaultId":"zzzzzzzz"`},
		{`"办公电脑"`, `" "`},
	} {
		s := strings.Replace(raw, tc[0], tc[1], 1)
		if _, err := parseConfig([]byte(s)); err == nil {
			t.Errorf("accepted invalid replacement %v", tc)
		}
	}
	for _, s := range []string{raw + "{}", raw + "\xff", "null", "{}", `{"revision":1,"defaultId":"","autoConnect":false,"delay":5,"profiles":null}`} {
		if _, err := parseConfig([]byte(s)); err == nil {
			t.Error("invalid JSON or fields accepted")
		}
	}
	c := sample()
	c.Profiles = append(c.Profiles, c.Profiles[0])
	if _, err := parseConfig([]byte(encode(t, c))); err == nil {
		t.Error("duplicate ID")
	}
	for i := 1; i <= 32; i++ {
		p := orig.Profiles[0]
		p.ID = fmt.Sprintf("desk%04d", i)
		orig.Profiles = append(orig.Profiles, p)
		_, err := parseConfig([]byte(encode(t, orig)))
		if (err != nil) != (i == 32) {
			t.Fatal(i+1, err)
		}
	}
}

func request(s *service, method, token, raw, origin string, options ...func(*http.Request)) *httptest.ResponseRecorder {
	req := httptest.NewRequest(method, "http://127.0.0.1:8765/api/config", strings.NewReader(raw))
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	req.Header.Set("Content-Type", "application/json; charset=utf-8")
	if origin != "" {
		req.Header.Set("Origin", origin)
	}
	for _, option := range options {
		option(req)
	}
	w := httptest.NewRecorder()
	s.ServeHTTP(w, req)
	return w
}

func TestPermissionsAndPersistence(t *testing.T) {
	dir := t.TempDir()
	name := filepath.Join(dir, "thin.db")
	db, err := openStore(name)
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	s := fixtureService(t, db)
	data := encode(t, sample())
	for _, tc := range []struct {
		method, token, raw, origin string
		code                       int
	}{
		{"GET", "", "", "", 401}, {"GET", "bad", "", "", 401},
		{"GET", "viewer", "", "", 200}, {"PUT", "viewer", data, "", 403},
		{"GET", "admin", "", "http://other.test", 403},
		{"POST", "admin", data, "", 405}, {"PUT", "admin", "{}", "", 400},
		{"PUT", "admin", strings.Repeat(" ", 129<<10) + data, "", 400},
		{"PUT", "admin", data, "http://127.0.0.1:8765", 200}, {"PUT", "admin", data, "", 409},
	} {
		resp := request(s, tc.method, tc.token, tc.raw, tc.origin)
		if resp.Code != tc.code || !json.Valid(resp.Body.Bytes()) {
			t.Fatalf("%s expected %d got %d %s", tc.method, tc.code, resp.Code, resp.Body)
		}
		if resp.Code == 200 && resp.Header().Get("X-ThinOS-Role") != tc.token {
			t.Error("wrong role")
		}
	}
	resp := request(s, http.MethodGet, "viewer", "", "")
	got, err := parseConfig(resp.Body.Bytes())
	want := sample()
	want.Revision = 2
	if err != nil || !reflect.DeepEqual(got, want) {
		t.Error(got, err)
	}
	if err = db.Close(); err != nil {
		t.Fatal(err)
	}
	reopened, err := openStore(name)
	if err != nil {
		t.Fatal(err)
	}
	defer reopened.Close()
	restored, err := reopened.load(context.Background())
	if err != nil || !reflect.DeepEqual(restored, want) {
		t.Fatal("restart", restored, err)
	}
}

func TestConcurrentEditors(t *testing.T) {
	path := filepath.Join(t.TempDir(), "test.db")
	instances := []*service{testService(t, path), testService(t, path)}
	const n = 12
	type result struct {
		status int
		config Config
	}
	start := make(chan struct{})
	results := make(chan result, n)
	for i := range n {
		c := sample()
		c.Profiles[0].Name = fmt.Sprintf("编辑器 %d", i)
		raw := encode(t, c)
		go func() {
			<-start
			results <- result{request(instances[i%2], "PUT", "admin", raw, "").Code, c}
		}()
	}
	close(start)
	counts := map[int]int{}
	var winner Config
	for range n {
		r := <-results
		counts[r.status]++
		if r.status == 200 {
			winner = r.config
		}
	}
	if counts[200] != 1 || counts[409] != n-1 {
		t.Fatal(counts)
	}
	winner.Revision++
	for _, s := range instances {
		checkConfig(t, request(s, "GET", "viewer", "", ""), winner)
	}
	t.Logf("same revision: %d saved, %d conflicts", counts[200], counts[409])
}

func fixtureService(t *testing.T, db *store) *service {
	t.Helper()
	_, err := db.Exec("INSERT OR IGNORE INTO administrator VALUES(1,'admin','fixture',X'00')")
	if err != nil {
		t.Fatal(err)
	}
	s := &service{db: db, viewer: "viewer", port: 8765}
	s.auth.sessions = map[string]session{"admin": {salt: "fixture", expires: time.Now().Add(time.Hour)}}
	return s
}

func testService(t *testing.T, path string) *service {
	t.Helper()
	db, err := openStore(path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { db.Close() })
	return fixtureService(t, db)
}

func checkConfig(t *testing.T, w *httptest.ResponseRecorder, want Config) {
	t.Helper()
	var got Config
	err := json.Unmarshal(w.Body.Bytes(), &got)
	if err == nil {
		_, err = parseConfig(w.Body.Bytes())
	}
	if w.Code != 200 || err != nil || !reflect.DeepEqual(got, want) {
		t.Fatalf("want %+v, got %d %s (%v)", want, w.Code, w.Body, err)
	}
}

func checkFailure(t *testing.T, w *httptest.ResponseRecorder, code int) {
	t.Helper()
	var body map[string]string
	if w.Code != code || w.Header().Get("Content-Type") != "application/json; charset=utf-8" ||
		json.Unmarshal(w.Body.Bytes(), &body) != nil || len(body) != 1 || body["error"] == "" {
		t.Fatalf("want JSON error %d, got %d %s", code, w.Code, w.Body)
	}
}

func TestAPIRejectedWrites(t *testing.T) {
	s := testService(t, filepath.Join(t.TempDir(), "api.db"))
	raw := encode(t, sample())
	for _, tc := range []struct {
		name   string
		code   int
		change func(*http.Request)
	}{
		{"missing token", 401, func(r *http.Request) { r.Header.Del("Authorization") }},
		{"bad token", 401, func(r *http.Request) { r.Header.Set("Authorization", "Bearer unknown") }},
		{"wrong scheme", 401, func(r *http.Request) { r.Header.Set("Authorization", "Basic admin") }},
		{"ambiguous token", 401, func(r *http.Request) { r.Header.Add("Authorization", "Bearer viewer") }},
		{"viewer", 403, func(r *http.Request) { r.Header.Set("Authorization", "Bearer viewer") }},
		{"foreign host", 403, func(r *http.Request) { r.Host = "other.test:8765" }},
		{"foreign origin", 403, func(r *http.Request) { r.Header.Set("Origin", "http://other.test") }},
		{"no media type", 415, func(r *http.Request) { r.Header.Del("Content-Type") }},
		{"wrong media type", 415, func(r *http.Request) { r.Header.Set("Content-Type", "text/plain") }},
		{"ambiguous media type", 415, func(r *http.Request) { r.Header.Add("Content-Type", "text/plain") }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			w := request(s, "PUT", "admin", raw, "", tc.change)
			checkFailure(t, w, tc.code)
			if w.Header().Get("Access-Control-Allow-Origin") != "" {
				t.Fatal("CORS enabled")
			}
		})
	}
	reject := func(body string) {
		t.Helper()
		checkFailure(t, request(s, "PUT", "admin", body, ""), 400)
	}
	// Every key on both objects is required, non-null, typed and unique.
	for _, key := range []string{"revision", "defaultId", "autoConnect", "delay", "profiles", "id", "name", "host", "port", "username", "domain", "audio", "clipboard"} {
		var config map[string]any
		if err := json.Unmarshal([]byte(raw), &config); err != nil {
			t.Fatal(err)
		}
		obj := config
		if _, ok := obj[key]; !ok {
			obj = config["profiles"].([]any)[0].(map[string]any)
		}
		value, err := json.Marshal(obj[key])
		if err != nil {
			t.Fatal(err)
		}
		for _, mode := range []string{"null", "wrong type", "missing"} {
			switch mode {
			case "null":
				obj[key] = nil
			case "wrong type":
				obj[key] = map[string]any{}
			case "missing":
				delete(obj, key)
			}
			b, err := json.Marshal(config)
			if err != nil {
				t.Fatal(err)
			}
			reject(string(b))
		}
		field := `"` + key + `":`
		reject(strings.Replace(raw, field, field+string(value)+`,`+field, 1))
	}
	for _, pair := range [][2]string{
		{`"revision":1`, `"revision":0`}, {`"delay":5`, `"delay":1`},
		{`"delay":5`, `"extra":true,"delay":5`}, {`"id":`, `"password":"x","id":`},
		{`"id":"a102dc34"`, `"id":"A102DC34"`}, {`"name":"办公电脑"`, `"name":" "`},
		{"办公电脑", strings.Repeat("桌", 33)}, {"rdp.example.test", "[::1]"}, {"rdp.example.test", "名.test"},
		{"3389", "65536"}, {"3389", "0"}, {"3389", "1.5"}, {"alice@example.test", "a b"},
		{`"domain":""`, `"domain":"bad@"`}, {`"domain":""`, `"domain":"` + strings.Repeat("a", 65) + `"`},
		{`"defaultId":"a102dc34"`, `"defaultId":""`}, {`"defaultId":"a102dc34"`, `"defaultId":"missing1"`},
	} {
		reject(strings.Replace(raw, pair[0], pair[1], 1))
	}
	c := sample()
	p := c.Profiles[0]
	p.ID = " " + p.ID + " "
	c.Profiles = append(c.Profiles, p)
	reject(encode(t, c))
	checkConfig(t, request(s, "GET", "viewer", "", ""), Config{Revision: 1, Delay: 5, Profiles: []Profile{}})
}

func TestAPIRoundTrip(t *testing.T) {
	s := testService(t, filepath.Join(t.TempDir(), "配置 #100%.db"))
	c := sample()
	c.AutoConnect = false
	c.Profiles[0].Clipboard = true
	c.Profiles[0].Domain = "corp_1.example"
	raw := encode(t, c)
	for _, field := range []string{c.DefaultID, c.Profiles[0].Name, c.Profiles[0].Host, c.Profiles[0].Username, c.Profiles[0].Domain} {
		raw = strings.ReplaceAll(raw, `"`+field+`"`, `"  `+field+`  "`)
	}
	c.Revision++
	checkConfig(t, request(s, "PUT", "admin", raw, ""), c)
	checkConfig(t, request(s, "GET", "viewer", "", ""), c)
	for _, delay := range []int{0, 3, 5, 10, 15, 30} {
		c.Delay = delay
		raw = encode(t, c)
		c.Revision++
		checkConfig(t, request(s, "PUT", "admin", raw, ""), c)
	}
	c.DefaultID = ""
	c.Profiles = []Profile{}
	raw = encode(t, c)
	c.Revision++
	checkConfig(t, request(s, "PUT", "admin", raw, ""), c)
	checkFailure(t, request(s, "PUT", "admin", encode(t, sample()), ""), 409)
	checkConfig(t, request(s, "GET", "admin", "", ""), c)
}

func TestStoreFailureAndRestart(t *testing.T) {
	path := filepath.Join(t.TempDir(), "settings.db")
	s := testService(t, path)
	if _, err := s.db.Exec("PRAGMA query_only=ON"); err != nil {
		t.Fatal(err)
	}
	checkFailure(t, request(s, "PUT", "admin", encode(t, sample()), ""), 500)
	checkConfig(t, request(s, "GET", "viewer", "", ""), Config{Revision: 1, Delay: 5, Profiles: []Profile{}})
	if _, err := s.db.Exec("PRAGMA query_only=OFF"); err != nil {
		t.Fatal(err)
	}
	c := sample()
	c.Revision = maxRevision - 1
	if _, err := s.db.Exec("UPDATE settings SET revision=?, document=?", c.Revision, encode(t, c)); err != nil {
		t.Fatal(err)
	}
	raw := encode(t, c)
	c.Revision++
	checkConfig(t, request(s, "PUT", "admin", raw, ""), c)
	checkFailure(t, request(s, "PUT", "admin", encode(t, c), ""), 500)
	checkConfig(t, request(s, "GET", "viewer", "", ""), c)
	if _, err := s.db.Exec("UPDATE settings SET revision=1"); err != nil {
		t.Fatal(err)
	}
	if err := s.db.Close(); err != nil {
		t.Fatal(err)
	}
	if db, err := openStore(path); err == nil {
		db.Close()
		t.Fatal("inconsistent database silently accepted")
	}
}

func TestConcurrentFirstStart(t *testing.T) {
	path := filepath.Join(t.TempDir(), "new.db")
	start := make(chan struct{})
	results := make(chan error, 4)
	for range cap(results) {
		go func() {
			<-start
			db, err := openStore(path)
			if err == nil {
				err = db.Close()
			}
			results <- err
		}()
	}
	close(start)
	for range cap(results) {
		if err := <-results; err != nil {
			t.Error(err)
		}
	}
	s := testService(t, path)
	checkConfig(t, request(s, "GET", "viewer", "", ""), Config{Revision: 1, Delay: 5, Profiles: []Profile{}})
}

func TestMissingSettings(t *testing.T) {
	path := filepath.Join(t.TempDir(), "settings.db")
	s := testService(t, path)
	if _, err := s.db.Exec("DELETE FROM settings"); err != nil {
		t.Fatal(err)
	}
	t.Run("not a stale write", func(t *testing.T) {
		checkFailure(t, request(s, "PUT", "admin", encode(t, sample()), ""), 500)
	})
	if err := s.db.Close(); err != nil {
		t.Fatal(err)
	}
	if db, err := openStore(path); err == nil {
		db.Close()
		t.Fatal("missing settings silently reset on restart")
	}
}

func TestStaleAfterRestart(t *testing.T) {
	path := filepath.Join(t.TempDir(), "config.db")
	s := testService(t, path)
	c := sample()
	raw := encode(t, c)
	c.Revision++
	checkConfig(t, request(s, "PUT", "admin", raw, ""), c)
	if err := s.db.Close(); err != nil {
		t.Fatal(err)
	}
	s = testService(t, path)
	checkFailure(t, request(s, "PUT", "viewer", raw, ""), 403)
	checkFailure(t, request(s, "PUT", "admin", raw, ""), 409)
	checkConfig(t, request(s, "GET", "viewer", "", ""), c)
}

func TestConcurrentTokenCreation(t *testing.T) {
	dir := t.TempDir()
	type result struct {
		token string
		err   error
	}
	const n = 8
	start := make(chan struct{})
	results := make(chan result, n)
	for range n {
		go func() {
			<-start
			token, err := tokenFile(dir, "admin")
			results <- result{token, err}
		}()
	}
	close(start)
	var first string
	for range n {
		r := <-results
		if r.err != nil || len(r.token) != 43 || (first != "" && r.token != first) {
			t.Errorf("inconsistent token creation: %v", r.err)
		}
		first = r.token
	}
	entries, err := os.ReadDir(dir)
	if err != nil || len(entries) != 1 || entries[0].Name() != "admin.token" {
		t.Fatal("unexpected token files", entries, err)
	}
}

func TestPrivateTokenRequired(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("requires POSIX permissions")
	}
	dir := t.TempDir()
	if _, err := tokenFile(dir, "admin"); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "admin.token")
	if err := os.Symlink(path, filepath.Join(dir, "viewer.token")); err != nil {
		t.Fatal(err)
	}
	if _, err := tokenFile(dir, "viewer"); err == nil {
		t.Fatal("accepted symbolic link")
	}
	if err := os.Chmod(path, 0644); err != nil {
		t.Fatal(err)
	}
	if _, err := tokenFile(dir, "admin"); err == nil {
		t.Fatal("accepted non-private file")
	}
}

func TestTokenLifecycle(t *testing.T) {
	dir := t.TempDir()
	a, err := tokenFile(dir, "admin")
	if err != nil {
		t.Fatal(err)
	}
	b, err := tokenFile(dir, "viewer")
	if err != nil || a == b || len(a) != 43 || len(b) != 43 {
		t.Fatal("invalid tokens", err)
	}
	c, err := tokenFile(dir, "admin")
	if err != nil || a != c {
		t.Fatal("token changed on restart", err)
	}
	p := filepath.Join(dir, "admin.token")
	st, err := os.Stat(p)
	if err != nil || runtime.GOOS != "windows" && st.Mode().Perm() != 0600 {
		t.Fatal("permissions", err)
	}
	if err = os.WriteFile(p, []byte("invalid"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err = tokenFile(dir, "admin"); err == nil {
		t.Fatal("malformed token accepted")
	}
}

func postAuth(s *service, route, token, body string) *httptest.ResponseRecorder {
	return request(s, "POST", token, body, "", func(r *http.Request) { r.URL.Path = "/api/" + route })
}

func TestLoginRequired(t *testing.T) {
	s := testService(t, filepath.Join(t.TempDir(), "login.db"))
	if _, err := s.db.Exec("DELETE FROM administrator"); err != nil {
		t.Fatal(err)
	}
	if w := postAuth(s, "login", "", "{\"username\":\"admin\",\"password\":\"example-pass\"}"); w.Code != 503 {
		t.Fatalf("uninitialized account should require local setup, got %d", w.Code)
	}
	checkFailure(t, request(s, "PUT", "viewer", encode(t, sample()), ""), 403)
	checkFailure(t, request(s, "GET", "old-admin-token", "", ""), 401)
}

func TestAccountLifecycle(t *testing.T) {
	path := filepath.Join(t.TempDir(), "account.db")
	s := testService(t, path)
	const secret = " example 密码 42 "
	if err := s.db.setAdmin("manager", secret, ""); err != nil {
		t.Fatal(err)
	}
	checkFailure(t, request(s, "GET", "admin", "", ""), 401)
	login := func(name, pass string, code int) string {
		body, _ := json.Marshal(map[string]string{"username": name, "password": pass})
		w := postAuth(s, "login", "", string(body))
		if code != 200 {
			checkFailure(t, w, code)
			return ""
		}
		var data struct {
			Session string
			Config  Config
		}
		if w.Code != 200 || json.Unmarshal(w.Body.Bytes(), &data) != nil || len(data.Session) != 43 || data.Config.Revision != 1 || strings.Contains(w.Body.String(), pass) {
			t.Fatal("invalid login response", w.Code)
		}
		return data.Session
	}
	login("admin", secret, 401)
	login("manager", strings.TrimSpace(secret), 401)
	id := login("manager", secret, 200)
	checkConfig(t, request(s, "GET", id, "", ""), Config{Revision: 1, Delay: 5, Profiles: []Profile{}})
	postAuth(s, "logout", id, "")
	checkFailure(t, request(s, "GET", id, "", ""), 401)
	id = login("manager", secret, 200)
	s.auth.sessions[id] = session{expires: time.Now().Add(-time.Second), salt: s.auth.sessions[id].salt}
	checkFailure(t, request(s, "GET", id, "", ""), 401)
	a, b := login("manager", secret, 200), login("manager", secret, 200)
	change := "{\"password\":\" example 密码 42 \",\"newPassword\":\"NewPass8\"}"
	checkFailure(t, postAuth(s, "password", "viewer", change), 401)
	checkFailure(t, postAuth(s, "password", a, strings.Replace(change, "NewPass8", "NewPass", 1)), 400)
	checkFailure(t, postAuth(s, "password", a, strings.Replace(change, secret, "wrong", 1)), 400)
	if w := postAuth(s, "password", a, change); w.Code != 200 {
		t.Fatal(w.Code)
	}
	for _, id := range []string{a, b} {
		checkFailure(t, request(s, "GET", id, "", ""), 401)
	}
	login("manager", secret, 401)
	id = login("manager", "NewPass8", 200)
	other := testService(t, path)
	checkFailure(t, request(other, "GET", id, "", ""), 401)
	if err := other.db.setAdmin("admin", "reset example 42", ""); err != nil {
		t.Fatal(err)
	}
	checkFailure(t, request(s, "GET", id, "", ""), 401)
	login("admin", "reset example 42", 200)
	for i := 0; i < 5; i++ {
		login("admin", "incorrect", 401)
	}
	login("admin", "reset example 42", 429)
}

func TestMixedProfiles(t *testing.T) {
	path := filepath.Join(t.TempDir(), "mixed.db")
	s := testService(t, path)
	stream := `{"id":"moon0001","name":"工作站","host":"studio.test","moonlight":{"app":"Desktop","width":1920,"height":1080,"fps":60,"bitrate":20000,"codec":"auto","decoder":"auto","hdr":false,"yuv444":false,"vsync":true,"pacing":true,"stats":false,"reconnect":true,"absoluteMouse":true,"multiController":true,"audio":true}}`
	raw := strings.Replace(encode(t, sample()), "]}", ","+stream+"]}", 1)
	parsed, err := parseConfig([]byte(raw))
	if err != nil {
		t.Fatal(err)
	}
	parsed.Revision++
	checkConfig(t, request(s, "PUT", "admin", raw, ""), parsed)
	reopened := testService(t, path)
	checkConfig(t, request(reopened, "GET", "viewer", "", ""), parsed)
	for _, pair := range [][2]string{
		{`"app":"Desktop"`, `"app":"--help"`},
		{`"app":"Desktop"`, `"app":"Desktop","app":"Other"`},
		{`"fps":60`, `"fps":999`},
		{`"moonlight":`, `"username":"alice","moonlight":`},
		{`"bitrate":20000`, `"bitrate":0`},
		{`"stats":false`, `"pin":"1234"`},
		{`"decoder":"auto"`, `"decoder":"unknown"`},
	} {
		checkFailure(t, request(s, "PUT", "admin", strings.Replace(raw, pair[0], pair[1], 1), ""), 400)
	}
}

func TestSerialPorts(t *testing.T) {
	raw := `{"drive":false,"microphone":false,"camera":false,"printer":false,"usb":"","serial":["COM3=1a86-5523-pci_1-0","COM99=0403-6001-pci_2-0"]}`
	var r Redirect
	if err := json.Unmarshal([]byte(raw), &r); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{"COM3=abcd-aaaa-pci_3-0", "COM4=1a86-5523-pci_1-0", "COM0=abcd-aaaa-x-0", "COM1=/dev/ttyS0"} {
		if json.Unmarshal([]byte(strings.Replace(raw, "COM99=0403-6001-pci_2-0", bad, 1)), &r) == nil {
			t.Fatal("accepted invalid serial port", bad)
		}
	}
}
